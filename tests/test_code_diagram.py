"""The diagram of the groups on the architecture page is that of the code of today
(``tests/code_diagram.py``)."""

from tests.code_diagram import (
    COMMAND,
    END,
    PAGE,
    START,
    diagram,
    misfit_table,
    section,
    shortest,
    table,
    used_groups,
    with_section,
)
from tests.code_groups import GROUPS, Group

LOW = Group("Low", "Below", ("backup_server.low",))
MID = Group("Mid", "Between", ("backup_server.mid",), ("Low",))
TOP = Group("Top", "Above", ("web.top", "web.other"), ("Low", "Mid"))
USES = {"backup_server.low": ["web.top"], "backup_server.mid": ["backup_server.low"],
        "web.top": ["backup_server.mid", "backup_server.low", "web.other"], "web.other": []}
ODD = {("backup_server.low", "web.top"): "For now"}


def test_the_page_is_up_to_date():
    page = PAGE.read_text(encoding="utf-8")
    assert page.count(START) == page.count(END) == 1
    assert page == with_section(page, section()), (
        f"The groups on the architecture page are out of date. Make them again: {COMMAND}")


def test_every_group_and_module_is_on_the_page():
    made = section()
    for group in GROUPS:
        assert f'["{group.name}"]' in made and f"| **{group.name}** |" in made
        for module in group.modules:
            assert f"`{module.removeprefix('backup_server.').removeprefix('web.')}`" in made


def test_what_a_group_uses_is_without_itself_and_the_exceptions():
    assert used_groups(USES, [LOW, MID, TOP], ODD) == {
        "Low": set(), "Mid": {"Low"}, "Top": {"Mid", "Low"}}


def test_an_arrow_that_others_lead_to_is_left_out():
    assert shortest({"a": set(), "b": {"a"}, "c": {"a", "b"}, "d": {"a", "c"}, "e": {"a"}}) == {
        "a": set(), "b": {"a"}, "c": {"b"}, "d": {"c"}, "e": {"a"}}


def test_the_diagram_has_the_web_app_and_the_engine_apart():
    assert diagram(USES, [LOW, MID, TOP], ODD) == """```mermaid
flowchart TD
    subgraph WEB["The web app"]
        G2["Top"]
    end
    subgraph ENGINE["The engine"]
        G1["Mid"]
        G0["Low"]
    end
    G2 --> G1
    G1 --> G0
```
"""


def test_the_table_says_what_each_may_use():
    lines = table([LOW, MID, TOP]).splitlines()[2:]
    assert lines == ["| **Top** | Above | the whole engine | `other`, `top` |",
                     "| **Mid** | Between | Low | `mid` |", "| **Low** | Below | – | `low` |"]


def test_what_does_not_fit_is_told_with_its_reason():
    told = misfit_table(USES, ODD)
    assert "| `backup_server.low` | `web.top` | For now |" in told
    assert "| `a`, `b` | `c` | Alike |" in misfit_table({"a": []}, {
        ("b", "c"): "Alike", ("a", "c"): "Alike", ("a", "d"): "Alike"})
    assert "- In a circle: `backup_server.low`, `backup_server.mid`, `web.top`" in told
    assert misfit_table({"a": []}, {}) == "Everything fits.\n"
