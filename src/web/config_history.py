"""The history of the configuration: every version of ``backup_config.yml``.

Every write of the configuration from the web UI goes through
``write_config()``, which keeps the file as it was written as a version. A
version is a plain file in ``config_history/`` next to the configuration,
named after the moment it was kept and where it came from, such as
``20261221-113005-123456-editor.yml``; it can be put back with ``cp`` alone.

A change made outside Mnemosynce, such as an edit of the file on the server,
is kept too: before a write, a file that differs from the last version kept
is kept first, marked ``outside``. The first time, with no version kept yet,
the file as it is then is kept as ``found``.

Versions are only added, never changed or removed: a configuration is a few
kilobytes, so years of changes take little space.
"""

import difflib
import os
import re
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backup_server.export_file import HISTORY_DIR
from web.i18n import N_, _

# Where a version came from, as the history page says it
SOURCES = {
    "editor": N_("Configuration editor"),
    "setup": N_("Setup wizard"),
    "task_form": N_("Task form"),
    "settings_form": N_("General page"),
    "import": N_("Imported from another server"),
    "schedule": N_("Schedule page"),
    "restore": N_("Put back from an earlier version"),
    "outside": N_("Changed outside Mnemosynce"),
    "found": N_("As it was before the history began"),
}

_NAME_RE = re.compile(r"^(\d{8}-\d{6}-\d{6})-([a-z_]+)\.yml$")
_lock = threading.RLock()


def history_dir(config: Path) -> Path:
    """The folder of the versions of ``config``, next to it."""
    return Path(config).parent / HISTORY_DIR


def _versions(config: Path) -> list[Path]:
    """The version files, oldest first."""
    folder = history_dir(config)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if _NAME_RE.match(p.name))


def _parts(path: Path) -> tuple[datetime, str]:
    """When a version was kept, and where it came from, by its name."""
    match = _NAME_RE.match(path.name)
    if match is None:
        raise ValueError(f"Not the name of a version: {path.name}")
    return _moment(match.group(1)), match.group(2)


def _keep(config: Path, text: str, source: str) -> str:
    """Keep ``text`` as the newest version; returns its id."""
    folder = history_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC)
    newest = _versions(config)
    # Always after the newest, also when the clock went back or two writes
    # fall in the same microsecond, so the order of the names is the order
    if newest:
        last = _parts(newest[-1])[0]
        if stamp <= last:
            stamp = last + timedelta(microseconds=1)
    version_id = f"{stamp:%Y%m%d-%H%M%S-%f}-{source}"
    _write_atomic(folder / f"{version_id}.yml", text)
    return version_id


def _moment(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y%m%d-%H%M%S-%f").replace(tzinfo=UTC)


def _write_atomic(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` so that a reader sees the old or the new
    file, never half of one."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def keep_outside_change(config: Path) -> None:
    """Keep the file as it is when it differs from the last version kept:
    a change made outside Mnemosynce, or, before the first version, the file
    as it was found."""
    config = Path(config)
    with _lock:
        if not config.exists():
            return
        current = config.read_text(encoding="utf-8")
        versions = _versions(config)
        if not versions:
            _keep(config, current, "found")
        elif versions[-1].read_text(encoding="utf-8") != current:
            _keep(config, current, "outside")


def write_config(config: Path, text: str, source: str, *, check_outside: bool = True) -> None:
    """Write the configuration and keep it as a version.

    Args:
        config: The path of ``backup_config.yml``.
        text: The file as it is to be written.
        source: Where the change came from, a key of ``SOURCES``.
        check_outside: Keep the file as it is first when it differs from the
            newest version; an import does that itself, before it adds the
            versions of the other server.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source of a configuration change: {source}")
    config = Path(config)
    with _lock:
        if check_outside:
            keep_outside_change(config)
        _write_atomic(config, text)
        versions = _versions(config)
        if not versions or versions[-1].read_text(encoding="utf-8") != text:
            _keep(config, text, source)


def versions(config: Path) -> list[dict]:
    """The versions, newest first, each with ``id``, ``time`` (a Unix
    timestamp), ``source`` and ``label`` (where it came from, in words)."""
    found = []
    for path in reversed(_versions(config)):
        moment, source = _parts(path)
        found.append({"id": path.stem, "time": moment.timestamp(), "source": source,
                      "label": _(SOURCES[source]) if source in SOURCES else source})
    return found


def read_version(config: Path, version_id: str) -> str | None:
    """The text of a version; None when there is no such version.

    The id is looked up among the versions in the folder, so no path is
    made from it: an id from a request never reaches the file system."""
    path = next((p for p in _versions(config) if p.stem == version_id), None)
    return path.read_text(encoding="utf-8") if path and path.is_file() else None


def change(old: str, new: str) -> list[dict]:
    """What changed from ``old`` to ``new``, as lines: each with ``kind``,
    ``"removed"``, ``"added"``, ``"same"`` (a line around a change) or
    ``"skip"`` (lines left out between two changes), and ``text``."""
    lines: list[dict] = []
    diff = difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=2)
    for number, line in enumerate(diff):
        if number < 2:          # the --- and +++ lines that name the files
            continue
        if line.startswith("@@"):
            if lines:
                lines.append({"kind": "skip", "text": "…"})
            continue
        kind = {"-": "removed", "+": "added"}.get(line[:1], "same")
        lines.append({"kind": kind, "text": line[1:]})
    return lines
