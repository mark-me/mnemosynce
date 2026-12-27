"""Which files in the source of a task are large virtual disks: they will probably change every day,
and are then kept again as a whole each time (see ``large_files.py``).

``look.look()`` looks in the source, for what is asked here: the names, and how they begin.
"""

import fnmatch
import posixpath
from dataclasses import dataclass

from .large_files import LARGE, can_be_named
from .look_in_source import Answer, Listing, is_near

#: The names of the virtual disks of QEMU, VMware, VirtualBox and Hyper-V
DISK_NAMES = ("*.qcow2", "*.qcow", "*.vmdk", "*.vdi", "*.vhdx", "*.vhd")

#: How they begin; a word for each, for ``look_in_source.script()``
DISK_BEGINNINGS = {"qcow": "QFI", "vmdk": "KDMV", "vdi": "<<< ", "vhdx": "vhdxfile",
                   "vhd": "conectix"}


@dataclass(frozen=True)
class VirtualDisk:
    """A large virtual disk in a source."""

    #: From the source
    path: str
    #: Its length in bytes; it can take less on the disk
    size: int


def can_be_disks(listing: Listing) -> list[str]:
    """The files that are large and have the name of a virtual disk, to read how they begin."""
    return [path for path, size in sorted(listing.files.items())
            if size >= LARGE and is_near(posixpath.dirname(path)) and can_be_named(path)
            and any(fnmatch.fnmatchcase(posixpath.basename(path), name) for name in DISK_NAMES)]


def virtual_disks(listing: Listing, answer: Answer) -> list[VirtualDisk]:
    """The large virtual disks, the largest first."""
    found = [VirtualDisk(path, listing.files[path]) for word in DISK_BEGINNINGS
             for path in answer.begins.get(word, [])]
    return sorted(found, key=lambda one: (-one.size, one.path))
