"""Names and paths with characters that a shell, rsync or xargs reads as its own: the whole run
works, the second one with a snapshot to remove, too."""
import shutil
import sqlite3
from datetime import date, timedelta

import pytest
import yaml

from backup_server import main as engine
from backup_server.stop import StopSignal
from config.config import TestConfig

needs_rsync = pytest.mark.skipif(shutil.which("rsync") is None, reason="rsync is not installed")


@needs_rsync
@pytest.mark.parametrize("odd", [
    "mark's docs", 'the "old" disk', "a\\b", "$HOME `id` & co", "photos [1]*?", "-n é"])
@pytest.mark.parametrize("where", ["task", "stores"])
def test_a_run_with_odd_names(tmp_path, monkeypatch, odd, where):
    """In one of the two at a time: xargs takes two apostrophes in a path as a pair."""
    name, folder = (odd, "plain") if where == "task" else ("plain", odd)
    cfg = TestConfig()
    cfg.DATA_ROOT, cfg.DB_PATH = tmp_path, tmp_path / "log.db"
    cfg.SSH_CONFIG_PATH = tmp_path / "ssh_config"
    monkeypatch.setattr(engine, "get_config", lambda: cfg)
    monkeypatch.setattr(engine, "notify", lambda *_args: True)
    monkeypatch.chdir(tmp_path)
    source, local, remote = (tmp_path / place / folder for place in ("source", "local", "remote"))
    source.mkdir(parents=True)
    (source / odd).write_text("mine")
    config = tmp_path / "backup_config.yml"
    config.write_text(yaml.dump({
        "dir_backup_local": str(local), "dir_backup_remote": str(remote),
        "tasks": [{"name": name, "dir_source": str(source)}]}))

    def run():
        engine.main(str(config), mail_settings={}, stop=StopSignal())
        with sqlite3.connect(cfg.DB_PATH) as db:
            failed = db.execute(
                "SELECT id_step, skip_reason FROM task_run WHERE NOT success_step").fetchall()
        assert failed == []

    run()
    today = date.today()
    # Two of one month, too long ago for the weeks: the retention keeps the first
    month = (today - timedelta(days=150)).replace(day=1)
    kept, removed = month.isoformat(), month.replace(day=2).isoformat()
    for day in (kept, removed):
        shutil.copytree(local / name / today.isoformat(), local / name / day)
    # On the remote store, as sent before the retention removed it
    shutil.copytree(remote / name / today.isoformat(), remote / name / removed)
    with (local / name / "synced_remote.lst").open("a") as synced:
        synced.write(f"{removed}\n")
    run()
    for store in (local, remote):
        days = {p.name for p in (store / name).iterdir() if p.is_dir()}
        assert days == {kept, today.isoformat()}, store
        assert (store / name / kept / odd).read_text() == "mine"
