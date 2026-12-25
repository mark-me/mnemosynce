---
icon: lucide/database
---

# SQLite

**For**: an app that keeps its data in an SQLite file, on the host or in a folder mounted into its container.

**Task**:

```yaml
- name: App
  dir_source: user@server:/srv/app/
  before_backup:
    sqlite:
      file: /srv/app/app.db
```

The task backs up the app's whole folder, with the database's own files left out and its copy in `dumps/` included. With the [settings](index.md#ready-made-dump-settings), the database file and its `-wal` and `-shm` files are left out by themselves; they write a command that uses `sqlite3`, or Python where `sqlite3` is missing. Written by hand:

```yaml
- name: App
  dir_source: user@server:/srv/app/
  excludes:
    - /app.db
    - /app.db-wal
    - /app.db-shm
  before_backup: >-
    test -s /srv/app/app.db
    && sqlite3 /srv/app/app.db ".backup '/srv/app/dumps/app.db.tmp'"
    && mv /srv/app/dumps/app.db.tmp /srv/app/dumps/app.db
```

**Needs**: `sqlite3` or Python on the host, and write access to the database's folder: SQLite needs it for its lock, also to read. Without `sqlite3`, Python does the same:

```yaml
  before_backup: >-
    test -s /srv/app/app.db
    && python3 -c "import sqlite3;
    sqlite3.connect('/srv/app/app.db').backup(sqlite3.connect('/srv/app/dumps/app.db.tmp'))"
    && mv /srv/app/dumps/app.db.tmp /srv/app/dumps/app.db
```

When the folder is only reachable inside the app's container, run either command there with `docker exec`, as the [Home Assistant recipe](home-assistant.md) does.

**Restore**: stop the app, put `dumps/app.db` back as `app.db`, remove any `app.db-wal` and `app.db-shm` left next to it, and start the app.

**Check**: `sqlite3 app.db "pragma integrity_check"` prints `ok`.

## Notes

- `.backup` makes a consistent copy while the database is in use, also while it is being written to.
- **The excludes start with `/`**. Without it, `app.db` also matches `dumps/app.db`, and the copy would be left out of the backup too.
- **`test -s` makes the backup fail when the database is not there**, such as after a mistake in the path or when the app moved it. Without it, SQLite makes a new, empty database at that path and copies that, and the backup succeeds without your data. The settings do this by themselves, and the run history then says that there is no database.
- A plain copy of the file with `cp` is not a backup you can rely on, for the same reason as rsync: it can catch the database halfway through a write, and it misses what is still in the `-wal` file.

**Tested**: SQLite 3.46.1, 2026-12-20: backup while the database was being written to, and the copy passed `integrity_check`; the Python variant as well. The ready-made settings, 2026-12-21: with `sqlite3` and with Python, and a backup whose snapshot held the copy and not the database.
