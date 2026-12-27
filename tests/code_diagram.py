"""The diagram and the table of the groups of modules, on the architecture page.

They are made from the code and from ``tests/code_groups.py``. Make them again after a change::

    uv run python -m tests.code_diagram

``tests/test_code_diagram.py`` fails when the page is out of date.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from tests.code_groups import EXCEPTIONS, GROUPS, Group, circles, imports

PAGE = Path(__file__).resolve().parent.parent / "docs-site/docs/developer/architecture.md"
START = "<!-- Made by tests/code_diagram.py: do not change by hand -->\n"
END = "<!-- End of what tests/code_diagram.py makes -->\n"
COMMAND = "uv run python -m tests.code_diagram"


def used_groups(uses: dict[str, Collection[str]], groups: Collection[Group],
                leave_out: Collection[tuple[str, str]] = ()) -> dict[str, set[str]]:
    """Per group the others that its modules use, without the pairs of modules in *leave_out*."""
    group_of = {module: group.name for group in groups for module in group.modules}
    found: dict[str, set[str]] = {group.name: set() for group in groups}
    for module, used in uses.items():
        found[group_of[module]] |= {group_of[other] for other in used
                                    if (module, other) not in leave_out}
    return {name: used - {name} for name, used in found.items()}


def shortest(uses: dict[str, set[str]]) -> dict[str, set[str]]:
    """*uses* without an arrow to what the other arrows lead to already. There is no circle in it:
    a group only uses groups above it."""
    beyond: dict[str, set[str]] = {}

    def below(name: str) -> set[str]:
        if name not in beyond:
            beyond[name] = uses[name].union(*(below(other) for other in uses[name]))
        return beyond[name]

    return {name: {one for one in used if not any(one in below(other) for other in used)}
            for name, used in uses.items()}


def _is_web(group: Group) -> bool:
    return any(module.startswith("web.") for module in group.modules)


def diagram(uses: dict[str, Collection[str]], groups: Collection[Group],
            exceptions: Collection[tuple[str, str]]) -> str:
    """The groups as a mermaid flowchart, from the routes down to the base."""
    ids = {group.name: f"G{number}" for number, group in enumerate(groups)}
    arrows = shortest(used_groups(uses, groups, exceptions))
    lines = ["```mermaid", "flowchart TD"]
    for title, web in (("The web app", True), ("The engine", False)):
        lines.append(f'    subgraph {"WEB" if web else "ENGINE"}["{title}"]')
        lines += [f'        {ids[group.name]}["{group.name}"]'
                  for group in reversed(groups) if _is_web(group) is web]
        lines.append("    end")
    lines += [f"    {ids[group.name]} --> {ids[other.name]}" for group in reversed(groups)
              for other in reversed(groups) if other.name in arrows[group.name]]
    return "\n".join([*lines, "```"]) + "\n"


def _short(module: str) -> str:
    """The name of a module on the page: that of the engine or the web app goes without saying."""
    return "`" + module.removeprefix("backup_server.").removeprefix("web.") + "`"


def _may_use(group: Group, groups: Collection[Group]) -> str:
    engine = [one.name for one in groups if not _is_web(one)]
    if _is_web(group) and set(engine) <= set(group.uses):
        return ", ".join(["the whole engine", *(u for u in group.uses if u not in engine)])
    return ", ".join(group.uses) or "–"


def table(groups: Collection[Group]) -> str:
    """Per group what it is for, what it may use and its modules."""
    rows = [f"| **{group.name}** | {group.about} | {_may_use(group, groups)} | "
            f"{', '.join(_short(module) for module in sorted(group.modules))} |"
            for group in reversed(groups)]
    return "\n".join(["| Group | What it is for | May use | Modules |",
                      "| ----- | -------------- | ------- | ------- |", *rows]) + "\n"


def misfit_table(uses: dict[str, Collection[str]],
                 exceptions: dict[tuple[str, str], str]) -> str:
    """What does not fit in the groups today, and the circles between modules."""
    alike: dict[tuple[str, str], list[str]] = {}
    for (module, other), why in exceptions.items():
        alike.setdefault((other, why), []).append(f"`{module}`")
    rows = [f"| {', '.join(sorted(those))} | `{other}` | {why} |"
            for (other, why), those in alike.items()]
    found = [f"- In a circle: {', '.join(f'`{module}`' for module in sorted(one))}"
             for one in sorted(circles(uses), key=sorted)]
    parts = ["\n".join(["| Modules | Use | Why it is so |", "| ------- | --- | ------------ |",
                        *rows]) if rows else "", "\n".join(found)]
    return "\n\n".join(filter(None, parts)) + "\n" if rows or found else "Everything fits.\n"


def section() -> str:
    """All that the page has between ``START`` and ``END``."""
    uses = imports()
    return "\n".join([
        diagram(uses, GROUPS, EXCEPTIONS),
        "An arrow says that a group uses another. One that the other arrows lead to already is "
        "left out, so the table has what each group may use.\n",
        table(GROUPS), "### What does not fit today {#what-does-not-fit}\n",
        misfit_table(uses, EXCEPTIONS)])


def with_section(page: str, made: str) -> str:
    """*page* with *made* between the two marks."""
    before, rest = page.split(START)
    return f"{before}{START}\n{made}\n{END}{rest.split(END)[1]}"


if __name__ == "__main__":
    PAGE.write_text(with_section(PAGE.read_text(encoding="utf-8"), section()), encoding="utf-8")
    print(f"Written in {PAGE}")
