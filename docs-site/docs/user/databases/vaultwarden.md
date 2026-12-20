---
icon: lucide/key-round
---

# Vaultwarden

**For**: Vaultwarden from its Docker image, with SQLite, and its data folder (`/data`) mounted from the host.

**Task**:

```yaml
- name: Vaultwarden
  dir_source: root@server:/srv/vaultwarden/
  excludes:
    - /db.sqlite3
    - /db.sqlite3-wal
    - /db.sqlite3-shm
    - /db_*.sqlite3
    - /icon_cache/
    - /tmp/
  before_backup: >-
    docker exec vaultwarden sh -c '/vaultwarden backup > /dev/null
    && cd /data && f=$(ls -t db_*.sqlite3 | head -n 1) && mv "$f" backup.sqlite3'
```

`/vaultwarden backup` makes a consistent copy of the database next to it, named after the time; the command renames the newest to `backup.sqlite3`. The task backs up the rest of the data folder too: `rsa_key*`, which signs the logins, `attachments/`, `sends/` and `config.json`.

**Needs**: the SSH user may run `docker`, and can read the data folder, whose files belong to `root`.

**Restore**: copy the snapshot to the new host as the data folder, rename `backup.sqlite3` to `db.sqlite3`, and start the container on it.

**Check**: `sqlite3 backup.sqlite3 "pragma integrity_check"` prints `ok`.

## Notes

- **Keep `rsa_key*` with the database.** Without it the restored vault works, but everyone has to log in again.
- The backup holds the vault encrypted, as Vaultwarden keeps it: no one can read the passwords from it without a user's master password. The attachments and `config.json`, with the admin token, are worth protecting all the same.
- The icon cache is made again by Vaultwarden.

**Tested**: Vaultwarden 1.37.5, 2026-12-20: backup, restore into a new container, the user there after the restore, and the same `rsa_key`.
