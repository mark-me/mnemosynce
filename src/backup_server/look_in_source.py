"""Look in the source of a task, on this machine or another: which folders and files are there,
and what the first bytes of some files are. It only reads.

What is looked for is up to the caller, such as ``look.py``:

- ``rules(signs, names)`` and ``list_source()``: rsync lists the source with what the task leaves
  out, so the list is of what a backup would copy, on this machine and over SSH alike; rsync is
  on both already. Only the folders and the files that were asked for are listed, ``DEPTH``
  folders deep.
- ``script(beginnings, after)`` and ``ask()``: one ``sh`` script on the machine of the source reads
  the first bytes of the files it is given, and runs what the caller puts after that.

Both end within the time they get, and say what they did not see.
"""

import posixpath
import re
import shlex
import subprocess
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .backup_task import SSH_OPTIONS, what_went_wrong
from .dumps import rsync_literal, source_dir
from .remote import remote
from .shell import run_script
from .stop import StopSignal

#: How many seconds a look may take, and what of it is kept for the script
TIME_LIMIT = 10
FOR_SCRIPT = 3

#: How many folders deep something is found
DEPTH = 4

#: The most files whose first bytes are read
MOST_FILES = 300


def is_near(folder: str) -> bool:
    """Whether a folder of the source is not too deep to be looked in."""
    return not folder or folder.count("/") < DEPTH


# --- the list of the source ---------------------------------------------------


@dataclass
class Listing:
    """What is in a source, each path from there."""

    #: With the length of each in bytes
    files: dict[str, int] = field(default_factory=dict)
    #: "" is the source itself
    folders: set[str] = field(default_factory=set)
    #: The folders that may not be read
    unread: list[str] = field(default_factory=list)
    #: Whether it was done in time
    in_time: bool = True
    #: Why there is no list at all
    error: str | None = None


# drwxr-xr-x          4,096 2026/12/26 17:00:00 the name
_ENTRY_RE = re.compile(r"([-d])\S{9,} +([\d,.]+) \d{4}/\d\d/\d\d \d\d:\d\d:\d\d (.+)")
_UNREAD_RE = re.compile(r'rsync: .*opendir "(.*)" failed: Permission denied')


def rules(signs: Iterable[str], names: Iterable[str]) -> list[str]:
    """The rsync rules after the task's own, of which the first that fits counts: down to
    ``DEPTH`` folders, there only the folders that tell something, and only the files that do.

    Args:
        signs: Files that say something from a folder, such as ``config/config.php``; one that
            ends in a slash is a folder.
        names: The names of files to list, as patterns.
    """
    signs = set(signs)
    deeper = set()
    for sign in signs:
        folders = sign.rstrip("/").split("/") if sign.endswith("/") else sign.split("/")[:-1]
        deeper |= {"/".join(folders[:n]) for n in range(1, len(folders) + 1)}
    deepest = "/*" * DEPTH
    most = max(folder.count("/") for folder in deeper) + 2
    return [
        *(f"--include={deepest}/{folder}/" for folder in sorted(deeper)),
        *(f"--exclude={deepest}{'/*' * more}/" for more in range(1, most + 1)),
        "--include=*/",
        *(f"--include={sign}" for sign in sorted(signs) if not sign.endswith("/")),
        *(f"--include={name}" for name in names),
        "--exclude=*",
    ]


def only_these(files: Iterable[str]) -> list[str]:
    """The rsync rules to list these files alone, each by its path from the source."""
    keep = set()
    for path in files:
        parts = path.split("/")
        keep |= {"/".join(parts[:number]) + "/" for number in range(1, len(parts))} | {path}
    return [*(f"--include=/{rsync_literal(path)}" for path in sorted(keep)), "--exclude=*"]


def list_source(source: str, excludes: list[str], only: list[str], ssh_config: Path | None,
                stop: StopSignal, timeout: float) -> Listing:
    """The folders and the files that ``only`` asks for, from ``rules()`` or ``only_these()``, as
    rsync would copy them without *excludes*."""
    listing = Listing()
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".lst") as file:
        file.write("\n".join(map(str, excludes)))
        file.flush()
        cmd = ["rsync", "-r", "--list-only", "-8", "--outbuf=L", f"--exclude-from={file.name}",
               *only]
        if remote(source):
            cmd += ["-e", _rsync_ssh(ssh_config)]
        cmd.append(source.rstrip("/") + "/")
        try:
            result = stop.run(cmd, text=True, errors="surrogateescape", timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            result = subprocess.CompletedProcess(cmd, 0, exc.stdout or "", exc.stderr or "")
            listing.in_time = False
        except OSError as exc:
            listing.error = f"rsync could not be started: {exc}"
            return listing
    stop.check()
    lines = result.stdout.splitlines()
    if not listing.in_time and not result.stdout.endswith("\n"):
        lines = lines[:-1]  # cut off in the middle
    for line in lines:
        if match := _ENTRY_RE.fullmatch(line):
            path = name_in_list(match[3])
            if match[1] == "d":
                listing.folders.add("" if path == "." else path)
            else:
                listing.files[path] = int(re.sub(r"\D", "", match[2]))
    if not listing.folders:
        listing.error = (what_went_wrong(result) if listing.in_time
                         else f"no answer within {timeout:g} seconds")
        return listing
    # rsync names them in full, and the source as it is on that machine
    there = [match[1] for match in map(_UNREAD_RE.match, result.stderr.splitlines()) if match]
    root = source_dir(source)
    for path in there:
        rest = [folder for folder in listing.folders
                if path == posixpath.normpath(posixpath.join(root, folder))
                or (not root.startswith("/") and folder and path.endswith(f"/{folder}"))]
        listing.unread += rest[:1]
    listing.unread.sort()
    return listing


def name_in_list(text: str) -> str:
    """A name as it is, from a list of rsync, which writes a byte that is no text as a number."""
    name = re.sub(rb"\\#([0-3][0-7]{2})", lambda code: bytes([int(code[1], 8)]),
                  text.encode(errors="surrogateescape"))
    return name.decode(errors="surrogateescape")


def _rsync_ssh(ssh_config: Path | None) -> str:
    """The ssh command for rsync's ``-e``, which splits it on spaces and knows quotes, but no
    backslashes."""
    cmd = " ".join(["ssh", *SSH_OPTIONS])
    if ssh_config is None:
        return cmd
    quote = '"' if "'" in str(ssh_config) else "'"
    return f"{cmd} -F {quote}{ssh_config}{quote}"


# --- what the machine says ----------------------------------------------------


@dataclass
class Answer:
    """What the script said on the machine of the source."""

    #: The full path of the source there
    root: str = ""
    #: The files that begin as they were asked for, per word of the ``beginnings``
    begins: dict[str, list[str]] = field(default_factory=dict)
    #: The files that may not be read
    unread: list[str] = field(default_factory=list)
    #: The other lines, from what the caller put in the script
    lines: list[str] = field(default_factory=list)
    in_time: bool = True


def script(beginnings: dict[str, str], after: str = "") -> str:
    """The script for ``ask()``: it gets the source and the files whose first bytes it reads.

    Args:
        beginnings: Per word, the text that such a file begins with.
        after: What else to run there. The lines it prints must not begin with ``root``,
            ``unread`` or ``begins``.
    """
    most = max(map(len, beginnings.values()))
    cases = "\n".join(f'            {shlex.quote(text)}*) echo "begins $number {word}" ;;'
                      for word, text in beginnings.items())
    return f"""
cd "$1" 2>/dev/null && printf 'root %s\\n' "$(pwd -P)"
shift
number=0
for file; do
    number=$((number + 1))
    if ! [ -r "$file" ]; then
        echo "unread $number"
    else
        case "$(head -c {most} "$file" 2>/dev/null)" in
{cases}
        esac
    fi
done
{after}"""


def ask(source: str, files: list[str], text: str, ssh_config: Path | None, stop: StopSignal,
        timeout: float) -> Answer:
    """Run a script of ``script()`` on the machine of the source, for these files in it."""
    in_time = True
    try:
        output = run_script(remote(source), text, [source_dir(source), *(f"./{f}" for f in files)],
                            ssh_config, stop, timeout).stdout
    except subprocess.TimeoutExpired as exc:
        output, in_time = exc.stdout or "", False
    except OSError:
        output = ""
    stop.check()
    answer = Answer(in_time=in_time)
    for line in output.splitlines():
        word, _space, rest = line.partition(" ")
        try:
            if word == "root":
                answer.root = rest
            elif word == "unread":
                answer.unread.append(files[int(rest) - 1])
            elif word == "begins":
                number, _space, what = rest.partition(" ")
                answer.begins.setdefault(what, []).append(files[int(number) - 1])
            else:
                answer.lines.append(line)
        except (ValueError, IndexError):
            continue  # cut off, or not from the script
    return answer


