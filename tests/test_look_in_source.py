"""Looking in a source, whatever for: the list, and the first bytes of files.

``test_recognise.py`` has the look for databases and apps, which uses all of it, and
``test_functional.py`` the same over SSH.
"""

import shutil

import pytest

from backup_server.look_in_source import ask, list_source, name_in_list, rules, script
from backup_server.stop import StopSignal

ODD = "a [b] *'s \"$c\".img"


@pytest.fixture()
def source(tmp_path):
    if not shutil.which("rsync"):
        pytest.skip("rsync is not installed")
    (tmp_path / "vm" / "conf").mkdir(parents=True)
    for name, text in {ODD: b"QFI\xfb\x00\x01", "b.img": b"KDMV\x00", "c.img": b"\x00\xff",
                       "d.img": b"", "vm/e.img": b"QFI", "vm/f.txt": b"QFI",
                       "vm/conf/app.ini": b""}.items():
        (tmp_path / name).write_bytes(text)
    return tmp_path


def test_only_what_was_asked_for_is_listed(source):
    listing = list_source(str(source), ["/b.img"], rules(["conf/app.ini"], ["*.img"]), None,
                          StopSignal(), 5)
    assert set(listing.files) == {ODD, "c.img", "d.img", "vm/e.img", "vm/conf/app.ini"}
    assert listing.files[ODD] == 6 and listing.files["d.img"] == 0
    assert listing.folders == {"", "vm", "vm/conf"}
    assert listing.in_time and not listing.error


def test_files_are_told_apart_by_how_they_begin(source):
    files = [ODD, "b.img", "c.img", "d.img", "vm/e.img", "not there"]
    text = script({"qcow2": "QFI", "vmdk": "KDMV"}, "echo and this\n")
    answer = ask(str(source), files, text, None, StopSignal(), 5)
    assert answer.begins == {"qcow2": [ODD, "vm/e.img"], "vmdk": ["b.img"]}
    assert answer.unread == ["not there"] and answer.lines == ["and this"]
    assert answer.root == str(source) and answer.in_time


def test_a_name_in_a_list_is_put_together_from_its_bytes():
    assert name_in_list(r"new\#012line") == "new\nline"
    assert name_in_list("\udcc2\\#205") == "\x85"            # one sign of two bytes
    assert name_in_list(r"back\#134#012") == r"back\#012"
