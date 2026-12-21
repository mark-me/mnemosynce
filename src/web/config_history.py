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

HISTORY_DIR = "config_history"

# Where a version came from, as the history page says it
SOURCES = {
    "editor": "Configuration editor",
    "setup": "Setup wizard",
    "schedule": "Schedule page",
    "restore": "Put back from an earlier version",
    "outside": "Changed outside Mnemosynce",
    "found": "As it was before the history began",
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


def _keep(config: Path, text: str, source: str) -> str:
    """Keep ``text`` as the newest version; returns its id."""
    folder = history_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC)
    newest = _versions(config)
    # Always after the newest, also when the clock went back or two writes
    # fall in the same microsecond, so the order of the names is the order
    if newest:
        last = _moment(_NAME_RE.match(newest[-1].name).group(1))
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


def write_config(config: Path, text: str, source: str) -> None:
    """Write the configuration and keep it as a version.

    Args:
        config: The path of ``backup_config.yml``.
        text: The file as it is to be written.
        source: Where the change came from, a key of ``SOURCES``.
    """
    if source not in SOURCES:
        raise ValueError(f"Unknown source of a configuration change: {source}")
    config = Path(config)
    with _lock:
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
        stamp, source = _NAME_RE.match(path.name).groups()
        found.append({"id": path.stem, "time": _moment(stamp).timestamp(), "source": source,
                      "label": SOURCES.get(source, source)})
    return found


def read_version(config: Path, version_id: str) -> str | None:
    """The text of a version; None when there is no such version."""
    if not _NAME_RE.match(f"{version_id}.yml"):
        return None
    path = history_dir(config) / f"{version_id}.yml"
    return path.read_text(encoding="utf-8") if path.is_file() else None


def previous(config: Path, version_id: str) -> str | None:
    """The id of the version before ``version_id``; None for the first."""
    ids = [p.stem for p in _versions(config)]
    if version_id not in ids:
        return None
    index = ids.index(version_id)
    return ids[index - 1] if index else None


def change(old: str, new: str) -> list[dict]:
    """What changed from ``old`` to ``new``, as lines: each with ``kind``,
    ``"removed"``, ``"added"``, ``"same"`` (a line around a change) or
    ``"skip"`` (lines left out between two changes), and ``text``."""
    lines = []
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
