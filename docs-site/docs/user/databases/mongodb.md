---
icon: lucide/database
---

# MongoDB

**For**: MongoDB in a container from the official image, one database.

**Task**:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    mongodb:
      container: app-mongo
      database: app
```

The [settings](index.md#ready-made-dump-settings) write this command, to adapt, for example for a user of its own:

```yaml
  before_backup: >-
    docker exec app-mongo sh -c 'mongodump --quiet --archive --gzip --db app
    --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD"
    --authenticationDatabase admin'
    > /srv/dumps/app/app.archive.gz.tmp
    && mv /srv/dumps/app/app.archive.gz.tmp /srv/dumps/app/app.archive.gz
```

**Needs**: the SSH user may run `docker`. The credentials come from the container's environment, so they are not in the command. A user of its own for backups, with the `backup` role, is safer than root; put its name and password in the container's environment the same way.

**Restore** into a new container:

```bash
docker exec -i app-mongo sh -c 'mongorestore --archive --gzip --drop
  --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD"
  --authenticationDatabase admin' < /srv/restore/app.archive.gz
```

`--drop` replaces collections that already exist instead of adding to them.

**Check**: the same command with `--dryRun` reads the whole archive without writing anything.

## Notes

- `--archive --gzip` writes one compressed file to standard output: no pipe needed.
- Leave out `database` (or `--db app`) for every database of the server; the dump is then named after the container.
- `mongodump` reads while the database is in use. For a replica set, add `--oplog` for a dump of one moment.

**Tested**: MongoDB 8.3.18, 2026-12-20: backup, and restore into a new container. A wrong password failed the backup. The ready-made settings, 2026-12-21: backup, and restore into a new container.
