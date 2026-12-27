"""The groups of the modules in ``src``, and what each may use of the others.

This is the one place where they are written down; ``tests/test_code_groups.py`` keeps the code to
it. "The groups of modules" in the developer guide says how to choose a group for a new module, and
what to do when the test fails.
"""

from __future__ import annotations

import ast
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"


@dataclass(frozen=True)
class Group:
    """Modules that belong together, and the other groups that they may use."""

    name: str
    about: str
    modules: tuple[str, ...]
    uses: tuple[str, ...] = ()


def _in(package: str, names: str) -> tuple[str, ...]:
    return tuple(f"{package}.{name}" for name in names.split())


_ENGINE = ("Base", "Machines", "Stores", "Settings", "Recognise", "Messages", "Restore and check",
           "Backup")

#: Each group only uses groups above it. No group of the engine may use one of the web app
GROUPS = (
    # The engine
    Group("Base", "What every part needs: the language, the texts, stopping, the settings of the "
          "app itself",
          ("backup_server", "config",
           *_in("backup_server", "language logging_config messages stop"),
           *_in("config", "config files key_hosts version"))),
    Group("Machines", "Reaching another machine and running a script there",
          _in("backup_server", "remote shell"),
          ("Base",)),
    Group("Stores", "What is kept: the run history, the snapshots and what is known of them",
          _in("backup_server", "database large_files pins retention snapshot_entries space "
              "store_marker trial_log"),
          ("Base", "Machines")),
    Group("Settings", "What the configuration says",
          _in("backup_server", "config_file dumps locations"),
          ("Base", "Machines", "Stores")),
    Group("Recognise", "What is in a source: databases, apps and large files",
          _in("backup_server", "large_file_choices look look_in_source proposals recognise "
              "virtual_disks"),
          ("Base", "Machines", "Stores", "Settings")),
    Group("Messages", "The emails and notifications",
          _in("backup_server", "check_report config_problem email_message email_report "
              "mail_server notify run_warning stale_warning store_warning trial_report "
              "weekly_summary"),
          ("Base", "Stores", "Settings")),
    Group("Restore and check", "Getting something back, and looking whether that works",
          _in("backup_server", "check export_file remote_download remote_restore "
              "remote_snapshots restore settings_copy settings_trial sqlite_trial trial "
              "trial_run"),
          ("Base", "Machines", "Stores", "Settings", "Recognise")),
    Group("Backup", "Making a backup, from the first step to the report",
          _in("backup_server", "backup_task main"),
          ("Base", "Machines", "Stores", "Settings", "Messages", "Restore and check")),
    # The web app
    Group("Web base", "What every page needs: the language, the login, the clock, the help",
          ("web",
           *_in("web", "auth clock csrf docs i18n login_limit messages redirects "
                "translations.update vendor version zip_archive")),
          ("Base",)),
    Group("Forms", "Reading and saving what a person fills in",
          _in("web", "config_file config_forms config_history config_save config_text "
              "keeping_less machines more_settings retention_form settings_form setup_guard "
              "setup_state ssh_keys task_form transfer"),
          (*_ENGINE, "Web base")),
    Group("Show", "Working out what a page shows",
          _in("web", "dashboard_data dashboard_now found_in_source large_in_source "
              "remote_browser snapshot_browser snapshot_chart snapshot_compare snapshot_folder "
              "snapshot_stores"),
          (*_ENGINE, "Web base", "Forms")),
    Group("Run and schedule", "Starting work, by hand or by the clock, and telling how it went",
          _in("web", "checks health mail missed_runs monthly_check restore_start run_kinds "
              "run_state runs scheduler settings_copy stale store tell trials weekly_summary"),
          (*_ENGINE, "Web base", "Forms", "Show")),
    Group("Routes", "Reading a request and giving the answer. No route uses another",
          ("web.app", "web.routes",
           *_in("web.routes", "activity config_editor connections dashboard general machines main "
                "progress remote_snapshots schedule settings_copy setup_wizard snapshots ssh_keys "
                "tasks transfer trials")),
          (*_ENGINE, "Web base", "Forms", "Show", "Run and schedule")),
)

_GENERAL = "Something general that happens to be in backup_task.py; it moves out with #463"
_NOTIFICATIONS = "The card for the notifications is on three pages, and its texts are in one route"

#: What does not fit today: the module, what it uses, and why it is so. The list only gets shorter
EXCEPTIONS = {
    ("backup_server.shell", "backup_server.backup_task"): _GENERAL,
    ("backup_server.look", "backup_server.backup_task"): _GENERAL,
    ("backup_server.look_in_source", "backup_server.backup_task"): _GENERAL,
    ("backup_server.large_file_choices", "backup_server.backup_task"): _GENERAL,
    ("backup_server.remote_download", "backup_server.backup_task"): _GENERAL,
    ("backup_server.remote_snapshots", "backup_server.backup_task"): _GENERAL,
    ("backup_server.restore", "backup_server.backup_task"): _GENERAL,
    ("backup_server.settings_copy", "backup_server.backup_task"): _GENERAL,
    ("backup_server.trial", "backup_server.backup_task"): _GENERAL,
    ("backup_server.check_report", "backup_server.check"):
        "The email names the kinds of difference that a check finds, which are in check.py",
    ("backup_server.trial_report", "backup_server.sqlite_trial"):
        "The email tells which databases failed, by a constant of the trial",
    ("web.messages", "backup_server.trial_report"):
        "What a trial tried has one name in the emails and on the pages",
    ("web.config_save", "web.scheduler"):
        "Saving the configuration registers the jobs again",
    ("web.config_save", "web.settings_copy"):
        "Saving the configuration sends a new copy of the settings",
    ("web.keeping_less", "web.snapshot_browser"):
        "A save that keeps less names the snapshots that would go",
    ("web.routes.general", "web.routes.connections"): _NOTIFICATIONS,
    ("web.routes.setup_wizard", "web.routes.connections"): _NOTIFICATIONS,
    ("web.routes.config_editor", "web.routes.setup_wizard"):
        "Both show a configuration that cannot be used in the same way",
}

#: Modules that use each other in a circle today, and why
CIRCLES = {
    frozenset({"web.scheduler", "web.missed_runs", "web.monthly_check", "web.stale"}):
        "The scheduler starts the other three, and they ask it to read a schedule",
}


def modules(src: Path = SRC) -> dict[str, Path]:
    """Every module in *src*, by the name it is imported by. A package is its ``__init__.py``."""
    found = {}
    for path in sorted(src.rglob("*.py")):
        parts = path.relative_to(src).with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


def imports(src: Path = SRC) -> dict[str, dict[str, int]]:
    """Per module in *src* the others there that it uses, each with the first line that does.

    An import inside a function counts too: it is often there to get around a circle.
    """
    there = modules(src)
    found: dict[str, dict[str, int]] = {}
    for module, path in there.items():
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        lines: dict[str, int] = {}
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            for used in _used(node, package, there):
                if used != module:
                    lines[used] = min(node.lineno, lines.get(used, node.lineno))
        found[module] = lines
    return found


def _used(node: ast.AST, package: str, there: Collection[str]) -> Iterator[str]:
    """The modules of *there* that *node* imports, in a module of *package*."""
    if isinstance(node, ast.Import):
        names = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        start = node.module or ""
        if node.level:
            above = package.split(".")
            start = ".".join([*above[:len(above) - node.level + 1], *filter(None, [node.module])])
        # ``from web import runs`` uses the module runs, and ``from web.runs import x`` too
        names = [f"{start}.{alias.name}" for alias in node.names]
    else:
        return
    for name in names:
        while name and name not in there:
            name = name.rpartition(".")[0]
        if name:
            yield name


def circles(uses: dict[str, Collection[str]]) -> set[frozenset[str]]:
    """The modules that get back to themselves by what they use, with those on the way."""
    reached = {module: _reached(module, uses) for module in uses}
    return {frozenset(other for other in seen if module in reached[other])
            for module, seen in reached.items() if module in seen}


def _reached(module: str, uses: dict[str, Collection[str]]) -> set[str]:
    seen: set[str] = set()
    todo = list(uses[module])
    while todo:
        if (one := todo.pop()) not in seen:
            seen.add(one)
            todo.extend(uses[one])
    return seen


def misfits(uses: dict[str, dict[str, int]], groups: Collection[Group] = GROUPS,
            ) -> dict[tuple[str, str], str]:
    """What a module uses and may not, by the two modules: why that is not allowed, in words."""
    group_of = {module: group for group in groups for module in group.modules}
    found = {}
    for module, used in uses.items():
        for other, line in used.items():
            mine, its = group_of.get(module), group_of.get(other)
            if mine is None or its is None:
                continue  # it is told by itself that a module has no group
            if _is_route(module) and _is_route(other):
                why = "a route uses no other route"
            elif mine is not its and its.name not in mine.uses:
                why = (f"{mine.name} may not use {its.name}, only: "
                       f"{', '.join(mine.uses) or 'nothing outside it'}")
            else:
                continue
            found[module, other] = f"{module} (line {line}) uses {other}: {why}"
    return found


def _is_route(module: str) -> bool:
    return module.startswith("web.routes.")
