"""The modules keep to their groups (``tests/code_groups.py``), and use each other in no circle."""

from collections import Counter

import pytest

from tests.code_groups import (
    CIRCLES,
    EXCEPTIONS,
    GROUPS,
    Group,
    circles,
    imports,
    misfits,
    modules,
)

HELP = ('See "When the test fails" in docs-site/docs/developer/architecture.md. The groups are '
        "in tests/code_groups.py.")


def _told(what: str, lines) -> str:
    return "\n".join([what, *(f"- {line}" for line in sorted(lines)), HELP])


@pytest.fixture(scope="module")
def uses():
    return imports()


def test_every_module_is_in_one_group():
    listed = Counter(module for group in GROUPS for module in group.modules)
    there = set(modules())
    assert not (none := there - set(listed)), _told("In no group; choose one:", none)
    assert not (gone := set(listed) - there), _told("In a group, but no longer in src:", gone)
    assert not (twice := [m for m, n in listed.items() if n > 1]), _told("In two groups:", twice)


def test_a_group_only_uses_groups_above_it():
    """So the groups themselves form no circle."""
    above: set[str] = set()
    for group in GROUPS:
        assert set(group.uses) <= above, group.name
        assert group.name not in above
        above.add(group.name)


def test_the_engine_uses_nothing_of_the_web_app(uses):
    """Whatever the groups say, and without exceptions."""
    found = [f"{module} uses {other}" for module, used in uses.items() for other in used
             if not module.startswith("web") and other.split(".")[0] == "web"]
    assert not found, _told("The engine knows nothing of the web app:", found)


def test_every_module_uses_only_what_its_group_may(uses):
    found = misfits(uses)
    new = [why for pair, why in found.items() if pair not in EXCEPTIONS]
    assert not new, _told("Not allowed:", new)


def test_every_exception_is_still_needed(uses):
    over = [f"{module} uses {other}" for module, other in set(EXCEPTIONS) - set(misfits(uses))]
    assert not over, _told("These fit now; take them off EXCEPTIONS:", over)
    assert all(EXCEPTIONS.values()) and all(CIRCLES.values()), "an exception has a reason"


def test_no_modules_use_each_other_in_a_circle(uses):
    found = circles(uses)
    new = [", ".join(sorted(one)) for one in found - set(CIRCLES)]
    assert not new, _told("These use each other in a circle:", new)
    over = [", ".join(sorted(one)) for one in set(CIRCLES) - found]
    assert not over, _told("This circle is gone or changed; change CIRCLES:", over)


# The reading of the imports itself, on code that is made for it


def _make(src, **files):
    for name, text in files.items():
        path = src / (name.replace("__", "/") + ".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        (path.parent / "__init__.py").touch()
        path.write_text(text)
    return imports(src)


@pytest.mark.parametrize("text", [
    "import a.two",
    "import os, a.two as x",
    "from a import two",
    "from a.two import something",
    "from . import two",
    "from .two import something",
    "from ..a.two import something",
    "def late():\n    from a.two import something",
    "try:\n    pass\nfinally:\n    from a import two",
])
def test_each_way_to_import_is_seen(tmp_path, text):
    found = _make(tmp_path, a__one=text, a__two="something = 1")
    assert list(found["a.one"]) == ["a.two"]
    assert found["a.two"] == {}


def test_a_package_is_used_by_what_it_holds(tmp_path):
    found = _make(tmp_path, a__one="from a import SOMETHING\nimport os.path")
    assert found["a.one"] == {"a": 1}


def test_what_is_not_allowed_is_told_with_the_line_and_why():
    groups = [Group("Low", "", ("low",)), Group("Mid", "", ("mid",), ("Low",)),
              Group("Routes", "", ("web.routes.x", "web.routes.y"), ("Low",))]
    found = misfits({"low": {"mid": 7}, "mid": {"low": 1, "new": 2},
                     "web.routes.x": {"web.routes.y": 3, "mid": 4, "low": 5}}, groups)
    assert list(found.values()) == [
        "low (line 7) uses mid: Low may not use Mid, only: nothing outside it",
        "web.routes.x (line 3) uses web.routes.y: a route uses no other route",
        "web.routes.x (line 4) uses mid: Routes may not use Mid, only: Low",
    ]


def test_a_circle_is_found_without_what_only_leads_to_it():
    assert circles({"a": "b", "b": "c", "c": "ab", "in": "a", "out": "", "d": "e", "e": "d"}) == {
        frozenset("abc"), frozenset("de")}
    assert circles({"a": "bc", "b": "c", "c": ""}) == set()
