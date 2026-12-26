"""Another machine for the tests of the connections, without a network or Docker.

The programs that reach a machine (``ping``, ``ssh``, ``ssh-keyscan`` and ``sshpass``) are
replaced by this file under their names, on a ``PATH`` of their own. What ``ssh`` is asked to
run there really runs, with ``sh``, in a home folder of its own: so a test sees what an action
does on the machine, not which command it was. ``ssh-keygen`` stays the real one.

It logs in with a key once ``~/.ssh/authorized_keys`` there has a line that is exactly the key,
or without looking when ``any_key`` is set.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

PROGRAMS = ("ping", "ssh", "ssh-keyscan", "sshpass")
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + "A" * 43
PASSWORD = "the password there"


class OtherMachine:
    """The machine ``pc`` with the login ``me``, and what was asked of it."""

    def __init__(self, folder: Path):
        self.bin, self.home = folder / "bin", folder / "home"
        self.bin.mkdir(parents=True)
        self.home.mkdir()
        self._settings, self._calls = folder / "settings.json", folder / "calls"
        self._now = {"home": str(self.home), "on": True, "ping": True, "any_key": True,
                     "key": "", "calls": str(self._calls)}
        for name in PROGRAMS:
            program = self.bin / name
            program.write_text(f"#!{sys.executable} -IS\n" + Path(__file__).read_text())
            program.chmod(0o755)
        self.set()

    def set(self, **settings) -> None:
        self._now |= settings
        self._settings.write_text(json.dumps(self._now))

    def calls(self, program: str) -> list[list[str]]:
        """The arguments of each call of *program*, first to last."""
        if not self._calls.exists():
            return []
        calls = [json.loads(line) for line in self._calls.read_text().splitlines()]
        return [args for name, *args in calls if name == program]

    @property
    def keys(self) -> Path:
        return self.home / ".ssh" / "authorized_keys"


def _fail(code: int, text: str) -> None:
    print(text, file=sys.stderr)
    sys.exit(code)


def _run(name: str, args: list[str]) -> None:
    now = json.loads((Path(sys.argv[0]).parent.parent / "settings.json").read_text())
    with open(now["calls"], "a", encoding="utf-8") as calls:
        calls.write(json.dumps([name, *args]) + "\n")
    if name == "ping":
        sys.exit(0 if now["on"] and now["ping"] else 1)
    if name == "ssh-keyscan":
        if now["on"]:
            print(args[-1], HOST_KEY)
        sys.exit(0)
    if name == "sshpass":
        os.execvp(args[1], args[1:])     # keeps SSHPASS, which ssh below looks at
    quiet, rest = "-q" in args, [a for a in args if a != "-q"]
    user = ""
    while rest and rest[0] in ("-o", "-F", "-l"):
        user = f"{rest[1]}@" if rest[0] == "-l" else user        # as rsync gives the login
        rest = rest[2:]
    login, command = user + rest[0], " ".join(rest[1:])
    if not now["on"]:
        _fail(255, "" if quiet else "ssh: connect to host pc port 22: Connection timed out")
    keys = Path(now["home"]) / ".ssh" / "authorized_keys"
    known = keys.read_text().splitlines() if keys.exists() else []
    allowed = os.environ["SSHPASS"] == PASSWORD if "SSHPASS" in os.environ \
        else now["any_key"] or now["key"] in known
    if login != "me@pc" or not allowed:
        _fail(255, "" if quiet else f"{login}: Permission denied (publickey,password).")
    done = subprocess.run(["sh", "-c", command], cwd=now["home"],
                          env={"HOME": now["home"], "PATH": "/usr/bin:/bin"}, check=False)
    sys.exit(done.returncode)


if __name__ == "__main__":
    _run(Path(sys.argv[0]).name, sys.argv[1:])
