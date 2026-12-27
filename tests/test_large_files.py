"""Large files that keep changing: found in the snapshots while the space is counted, and as
virtual disks in a source without snapshots.

The files are sparse with a little data at the start; ``LARGE`` is made smaller where what they
take on the disk counts. ``test_functional.py`` has a virtual disk over SSH.
"""

import os
import shutil
import subprocess
import sys
from datetime import date, timedelta

import pytest

from backup_server import large_files
from backup_server.backup_task import BackupTask
from backup_server.database import LogDB
from backup_server.large_files import Changes, ChangingFile
from backup_server.look import SCRIPT, look
from backup_server.look_in_source import ask
from backup_server.space import count_task
from backup_server.stop import StopSignal
from backup_server.virtual_disks import VirtualDisk

KIB = 1024
ODD = "vm/a [b] *'s \"$c\" é.img"


@pytest.fixture()
def small(monkeypatch):
    """A file is large from 64 KiB."""
    monkeypatch.setattr(large_files, "LARGE", 64 * KIB)


def _snapshots(task_dir, files: dict[str, str], names=None) -> list[str]:
    """Snapshots as rsync makes them. Per file a character per snapshot: another letter is
    another file, the same one a hard link, and a dash is not there."""
    count = len(next(iter(files.values())))
    names = names or [f"2026-12-{day:02}" for day in range(1, count + 1)]
    for number, name in enumerate(names):
        (task_dir / name).mkdir(parents=True)
        for path, versions in files.items():
            file, letter = task_dir / name / path, versions[number]
            if letter == "-":
                continue
            file.parent.mkdir(parents=True, exist_ok=True)
            before = task_dir / names[number - 1] / path
            if number and versions[number - 1] == letter:
                os.link(before, file)
            else:
                file.write_bytes(letter.encode() * 100 * KIB)
    return names


def _found(task_dir) -> dict[str, ChangingFile]:
    changes = Changes(task_dir)
    space = count_task(task_dir, on_file=changes.see)
    return {one.path: one for one in changes.found([s.name for s in space.snapshots])}


@pytest.mark.parametrize("versions, changed, compared", [
    ("abcdefghij", 7, 7),               # each time, of which the last seven count
    ("aaaaaaabcd", None, None),         # three of the last seven
    ("aaaaaabcde", 4, 7),               # four of them
    ("abc", 2, 2),
    ("--------ab", None, None),         # new, and changed once
    ("-------abc", 2, 2),               # new, and changed each time since
    ("abcdefghi-", None, None),         # gone, or left out by now
    ("aaaaaaaaaa", None, None),         # a film
    ("---------a", None, None),         # a film of yesterday
    ("ab", None, None),
    ("a", None, None),
])
def test_which_file_keeps_changing(tmp_path, small, versions, changed, compared):
    _snapshots(tmp_path, {ODD: versions, "keeps": "a" * len(versions)})
    found = _found(tmp_path)
    if changed is None:
        assert found == {}
        return
    one = found.pop(ODD)
    assert found == {} and (one.changed, one.compared) == (changed, compared)
    # What du says of these files alone
    here = [str(path) for path in tmp_path.glob("*/vm/*")]
    du = subprocess.run(["du", "-c", "-B1", *here], capture_output=True, text=True).stdout
    assert one.copies == int(du.splitlines()[-1].split()[0])
    assert one.size == (tmp_path / f"2026-12-{len(versions):02}" / ODD).stat().st_blocks * 512


def test_what_is_not_large_or_cannot_be_named(tmp_path, small):
    _snapshots(tmp_path, {"line\nend": "abcd", "b.img": "abcd", "a.img": "abcd",
                          os.fsdecode(b"no text \xff"): "abcd"})
    for name in os.listdir(tmp_path):
        (tmp_path / name / "small").write_bytes(b"x" * 10 * KIB)
        with open(tmp_path / name / "sparse.img", "wb") as file:
            file.truncate(10**10)       # says that it is large, and takes nothing
        os.symlink("a.img", tmp_path / name / "link")
    assert list(_found(tmp_path)) == ["a.img", "b.img"]


def test_no_snapshots(tmp_path):
    assert _found(tmp_path) == {}


@pytest.mark.skipif(not shutil.which("rsync"), reason="rsync is not installed")
def test_a_backup_notes_them_and_the_next_one_forgets(tmp_path, small, monkeypatch):
    """A whole run: with the count, in the history, and gone once the file is left out."""
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "source"
    source.mkdir()
    (source / "disk.img").write_bytes(b"z" * 120 * KIB)
    (source / "notes.txt").write_text("stays")
    days = [(date.today() - timedelta(days=back)).isoformat() for back in (3, 2, 1)]
    _snapshots(tmp_path / "local" / "vms", {"disk.img": "abc"}, days)
    task = {"name": "vms", "dir_source": str(source)}
    with LogDB(str(tmp_path / "log.db")) as db:
        for excludes, expected in (([], [("disk.img", 3, 3)]), (["/disk.img"], [])):
            status = BackupTask({**task, "excludes": excludes}, str(tmp_path / "local"),
                                str(tmp_path / "remote"),
                                work_dir=tmp_path / "local" / "vms").start()
            assert status["success"], status["steps"]
            db.add_task_run(status)
            assert [(one.path, one.changed, one.compared) for one in db.changing_files("vms")] \
                == expected
        assert db.changing_files("another") == []


# --- in a source without snapshots ------------------------------------------------

#: The first bytes that qemu-img writes, and those of a disk of VirtualBox
HEADS = {
    "a.qcow2": b"QFI\xfb\x00\x00\x00\x03", "vm/b.vmdk": b"KDMV\x01\x00\x00\x00",
    "vm/c.vdi": b"<<< QEMU VM Virtual Disk Image >>>\n",
    "vm/d.vdi": b"<<< Oracle VM VirtualBox Disk Image >>>\n",
    "e.vhdx": b"vhdxfileQ\x00E\x00", ODD.replace(".img", ".vhd"): b"conectix\x00\x00\x00\x02",
}


def _file(path, head: bytes, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        file.write(head)
        file.truncate(size)


@pytest.fixture()
def source(tmp_path):
    if not shutil.which("rsync"):
        pytest.skip("rsync is not installed")
    (tmp_path / "source").mkdir()
    return tmp_path / "source"


def _disks(source, **task) -> list[tuple[str, int]]:
    result = look({"name": "x", "dir_source": str(source), **task})
    assert result.error is None and result.in_time
    return [(disk.path, disk.size) for disk in result.disks]


def test_a_large_virtual_disk_is_known_by_name_and_beginning(source):
    for number, (path, head) in enumerate(HEADS.items()):
        _file(source / path, head, 10**9 + number)
    _file(source / "small.qcow2", HEADS["a.qcow2"], 10**9 - 1)
    _file(source / "a film.mkv", HEADS["a.qcow2"], 10**10)
    _file(source / "no disk.vmdk", b"\x00" * 100, 10**10)
    _file(source / "1/2/3/4/5/deep.vdi", HEADS["vm/c.vdi"], 10**10)
    expected = [(path, 10**9 + number) for number, path in enumerate(HEADS)]
    assert _disks(source) == expected[::-1]
    assert _disks(source, excludes=["vm/", "/e.vhdx"]) == [("a.qcow2", 10**9)]


def test_a_disk_and_a_database_in_one_look(source):
    _file(source / "vm/a.qcow2", HEADS["a.qcow2"], 10**9)
    (source / "app.db").write_bytes(b"SQLite format 3\x00")
    result = look({"name": "x", "dir_source": str(source)})
    assert result.disks == [VirtualDisk("vm/a.qcow2", 10**9)]
    assert [(one.kind, one.path) for one in result.found] == [("sqlite", "app.db")]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_a_disk_that_may_not_be_read(source):
    _file(source / "a.qcow2", HEADS["a.qcow2"], 10**9)
    (source / "a.qcow2").chmod(0)
    result = look({"name": "x", "dir_source": str(source)})
    assert result.disks == [] and result.unread == ["a.qcow2"]


@pytest.mark.parametrize("shell", [["bash"], ["dash"], ["busybox", "sh"]], ids=" ".join)
def test_the_script_in_each_shell(source, tmp_path, monkeypatch, shell):
    """Another machine can have any of these as its sh."""
    if not (there := shutil.which(shell[0])):
        pytest.skip(f"{shell[0]} is not installed")
    for path, head in HEADS.items():
        _file(source / path, head, 4096)
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin" / "sh"
    program.write_text(f"#!{sys.executable}\nimport os, sys\n"
                       f"os.execv({there!r}, {[*shell]!r} + sys.argv[1:])\n")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    answer = ask(str(source), list(HEADS), SCRIPT, None, StopSignal(), 5)
    assert sorted(sum(answer.begins.values(), [])) == sorted(HEADS)


@pytest.mark.skipif(not shutil.which("qemu-img"), reason="qemu-img is not installed")
def test_what_the_real_tool_writes(source):
    kinds = {"qcow2": [], "vmdk": [], "vdi": [], "vhdx": [], "vpc": []}
    for kind in kinds:
        path = source / f"disk.{'vhd' if kind == 'vpc' else kind}"
        subprocess.run(["qemu-img", "create", "-q", "-f", kind, str(path), "8G"], check=True)
        os.truncate(path, 10**9)
    assert len(_disks(source)) == len(kinds)
