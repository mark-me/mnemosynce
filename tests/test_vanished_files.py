"""Files that disappear from the source while the backup runs, as in one that is in use."""
import os
import shutil
import subprocess
from datetime import date

import pytest

from backup_server.backup_task import BackupTask

RSYNC = shutil.which("rsync")
pytestmark = pytest.mark.skipif(RSYNC is None, reason="rsync is not installed")


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run a whole task. *during* is shell that runs in the source before rsync does; what it
    removes counts as gone after rsync listed it."""
    source = tmp_path / "source"
    source.mkdir()
    for name in ("a.txt", "b.txt", "folder/c.txt"):
        (source / name).parent.mkdir(exist_ok=True)
        (source / name).write_text(name)
    fakes = tmp_path / "bin"
    fakes.mkdir()

    def start(name, during="") -> dict:
        # A real rsync that sends what is left, and says of the rest what rsync says
        (fakes / "rsync").write_text(f"""#!/bin/sh
case "$*" in
*/source/*) ;;
*) exec {RSYNC} "$@" ;;
esac
cd {source}
before=$(find . -type f | sort)
{during}
{RSYNC} "$@"
rc=$?
for f in $before; do
    [ -e "$f" ] || {{ echo "file has vanished: \\"$PWD/$f\\"" >&2; gone=1; }}
done
[ $rc = 0 ] && [ -n "$gone" ] && {{
    echo "rsync warning: some files vanished before they could be transferred (code 24)" >&2
    rc=24
}}
exit $rc
""")
        (fakes / "rsync").chmod(0o755)
        monkeypatch.setenv("PATH", f"{fakes}{os.pathsep}{os.environ['PATH']}")
        work = tmp_path / "local" / name
        work.mkdir(parents=True, exist_ok=True)
        return BackupTask({"name": name, "dir_source": str(source)}, str(tmp_path / "local"),
                          str(tmp_path / "remote"), work_dir=work).start()
    return start


def _files(tmp_path, name, store="local") -> list[str]:
    snapshot = tmp_path / store / name / date.today().isoformat()
    return sorted(str(p.relative_to(snapshot)) for p in snapshot.rglob("*") if p.is_file())


def test_the_snapshot_is_made_without_the_files_that_are_gone(run, tmp_path, caplog):
    caplog.set_level("INFO")
    assert run("vanish-some", "rm a.txt folder/c.txt")["success"] is True
    assert _files(tmp_path, "vanish-some") == _files(tmp_path, "vanish-some", "remote") == ["b.txt"]
    log = (tmp_path / "local" / "vanish-some" / "backup.log").read_text()
    assert "a.txt" in log and "not in the snapshot: 2\n" in log
    assert "Backup completed successfully" in log
    assert "disappeared during the backup" in caplog.text


def test_when_nothing_is_left_the_good_snapshot_stays(run, tmp_path):
    name = "vanish-all"
    assert run(name)["success"] is True
    backup = run(name, "rm -r a.txt b.txt folder")["steps"][0]
    assert backup["success"] is False
    assert "its drive may not be mounted" in backup["skip_reason"]
    assert len(_files(tmp_path, name)) == 3


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_another_error_still_fails_the_backup(run, tmp_path):
    name = "vanish-and-error"
    backup = run(name, "rm a.txt; chmod 0 b.txt")["steps"][0]
    assert backup["success"] is False
    assert "b.txt" in backup["skip_reason"] and "Permission denied" in backup["skip_reason"]
    assert _files(tmp_path, name) == []


def test_the_words_are_those_of_rsync(tmp_path):
    """The script counts these lines: rsync itself says them of what it cannot find any more."""
    (tmp_path / "source").mkdir()
    for i in range(3000):
        (tmp_path / "source" / f"{i:04}").write_text("x" * 100)
    # Slow enough to be overtaken: all are listed first, and then sent at 100 kB a second
    with subprocess.Popen([RSYNC, "-a", "--whole-file", "--bwlimit=100", "--no-inc-recursive",
                           f"{tmp_path}/source/", f"{tmp_path}/target/"],
                          stderr=subprocess.PIPE, text=True) as rsync:
        while not list(tmp_path.glob("target/*")):
            assert rsync.poll() is None
        for i in range(1000, 3000):
            (tmp_path / "source" / f"{i:04}").unlink()
        stderr = rsync.communicate(timeout=60)[1]
    assert rsync.returncode == 24, stderr[-500:]
    assert "file has vanished: " in stderr
