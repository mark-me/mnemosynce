"""The SSH client config the app writes for every SSH connection."""

import os
import stat

from config.config import TestConfig


def _config(tmp_path):
    cfg = TestConfig()
    cfg.SSH_KEY_DIR = tmp_path
    return cfg


def test_ssh_config_written_whole_and_tidy(tmp_path):
    cfg = _config(tmp_path)
    (tmp_path / "id_test").write_text("key")
    (tmp_path / "id_test.pub").write_text("pub")
    cfg._write_ssh_config()

    text = (tmp_path / "ssh_config").read_text()
    assert text.startswith("Host *\n")
    assert f"IdentityFile {tmp_path / 'id_test'}" in text
    # No temporary files left behind, and not writable by others (ssh refuses that).
    assert sorted(p.name for p in tmp_path.iterdir()) == ["id_test", "id_test.pub", "ssh_config"]
    mode = stat.S_IMODE(os.stat(tmp_path / "ssh_config").st_mode)
    assert not mode & (stat.S_IWGRP | stat.S_IWOTH)


def test_ssh_config_replaced_by_rename(tmp_path, monkeypatch):
    """The new config replaces the old one in one rename, so a reader never sees
    a half-written file."""
    cfg = _config(tmp_path)
    (tmp_path / "ssh_config").write_text("old")
    calls = []
    real_replace = os.replace

    def recording_replace(src, dst):
        calls.append((os.path.dirname(src), str(dst)))
        assert (tmp_path / "ssh_config").read_text() == "old"  # untouched until the rename
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", recording_replace)
    cfg._write_ssh_config()
    assert calls == [(str(tmp_path), str(tmp_path / "ssh_config"))]
    assert (tmp_path / "ssh_config").read_text().startswith("Host *\n")
