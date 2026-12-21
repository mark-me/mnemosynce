---
icon: lucide/database
---

# PostgreSQL

## In Docker

**For**: PostgreSQL in a container, one database.

**Task**:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    postgres:
      container: app-db
      database: app
```

`user` sets the database user when it is not named after the database. The [settings](index.md#ready-made-dump-settings) write this command, to adapt where you need another option:

```yaml
  before_backup: >-
    docker exec app-db pg_dump -U app -Fc app > /srv/dumps/app/app.dump.tmp
    && mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump
```

**Needs**: the SSH user may run `docker`. `pg_dump` runs inside the container as the database's user over the local socket, which the official image trusts, so no password is needed.

**Restore** into an empty database of a new container (the official image creates it from `POSTGRES_DB`):

```bash
docker exec -i app-db pg_restore -U app -d app --no-owner < /srv/restore/app.dump
```

**Check**: `docker exec -i app-db pg_restore --list < app.dump` lists the dump's contents; a damaged or cut-off dump gives an error.

## On the host

**For**: PostgreSQL installed on the host, one database.

**Task**:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    postgres:
      database: app
```

The command it writes:

```yaml
  before_backup: >-
    pg_dump -h localhost -U app -Fc app > /srv/dumps/app/app.dump.tmp
    && mv /srv/dumps/app/app.dump.tmp /srv/dumps/app/app.dump
```

**Needs**: `pg_dump` on the host, of the server's major version or newer. The password in `~/.pgpass` of the SSH user, mode `600`, one line `localhost:5432:*:app:<password>`.

**Restore**: `pg_restore -h localhost -U app -d app --no-owner /srv/restore/app.dump`.

**Check**: `pg_restore --list app.dump`.

## Notes

- `-Fc` is PostgreSQL's own compressed format: no pipe needed, and `pg_restore` can restore a single table from it.
- `pg_dump` gives a consistent dump while the database is in use, without locking out writers.
- **Every database of the server** at once: `pg_dumpall -U app > all.sql.tmp && mv all.sql.tmp all.sql`, plain SQL, restored with `psql -U app -d postgres -f all.sql` into an empty server. The errors that the roles already exist are harmless.
- A restore with `--no-owner` gives every object to the user that restores. When an app connects as a user of its own, create that user first and restore with `--role=<user>`, as the [Nextcloud recipe](nextcloud.md) does.

**Tested**: PostgreSQL 17.12, 2026-12-20: in Docker and on the host with `~/.pgpass`, and `pg_dumpall` into an empty server. A failing dump failed the backup and kept the last good dump. The ready-made settings, 2026-12-21: in Docker, restored into a new container, and on the host; a failing dump kept the last good one.
