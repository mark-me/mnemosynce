---
icon: lucide/house
---

# Home Assistant

**For**: Home Assistant Container, the Docker image, with its configuration folder (`/config`) mounted from the host and the history in the default SQLite database. Home Assistant OS makes backups of its own, under *Settings → System → Backups*.

**Task**:

```yaml
- name: HomeAssistant
  dir_source: root@server:/srv/homeassistant/
  excludes:
    - /home-assistant_v2.db
    - /home-assistant_v2.db-wal
    - /home-assistant_v2.db-shm
    - /home-assistant.log*
    - /.ha_run.lock
  before_backup: >-
    docker exec homeassistant test -s /config/home-assistant_v2.db
    && docker exec homeassistant python3 -c "import sqlite3;
    sqlite3.connect('/config/home-assistant_v2.db').backup(sqlite3.connect('/config/home-assistant_v2.backup.db.tmp'))"
    && docker exec homeassistant mv /config/home-assistant_v2.backup.db.tmp /config/home-assistant_v2.backup.db
```

The task backs up the whole configuration folder: the YAML files, `.storage` with the integrations, devices and users, and a copy of the history database, made with SQLite's backup inside the container. The image has Python, but no `sqlite3`.

**Needs**: the SSH user may run `docker`, and can read the configuration folder, whose files belong to `root`.

**Restore**: copy the snapshot to the new host as the configuration folder, rename `home-assistant_v2.backup.db` to `home-assistant_v2.db`, and start the container on it.

**Check**: `sqlite3 home-assistant_v2.backup.db "pragma integrity_check"` prints `ok`.

## Notes

- At the first start after a restore, Home Assistant warns that the database was not shut down cleanly, and ends the session that was open at the backup. That is expected: the copy was made while it ran.
- The history database can grow large. When it is not worth keeping, leave the `before_backup` out: the configuration alone gives a working Home Assistant, with an empty history.
- With the recorder on MariaDB or PostgreSQL instead of SQLite, back up that database with [its recipe](index.md#the-recipes) and leave the copy out.

**Tested**: Home Assistant 2026.12.3, 2026-12-20: backup, restore into a new container, and the history there after the restore.
