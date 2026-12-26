---
icon: lucide/database
---

# MySQL and MariaDB

## MariaDB in Docker

**For**: MariaDB in a container from the official image, the database of one app.

**Task**:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    mariadb:
      container: app-db
```

The dump is `app-db.sql`, after the container; `to: app.sql` names it otherwise. The [settings](index.md#ready-made-dump-settings) write this command, to adapt:

```yaml
  before_backup: >-
    docker exec app-db sh -c 'MYSQL_PWD="${MARIADB_PASSWORD:-$MYSQL_PASSWORD}"
    mariadb-dump --single-transaction -u"${MARIADB_USER:-$MYSQL_USER}"
    "${MARIADB_DATABASE:-$MYSQL_DATABASE}"'
    > /srv/dumps/app/app-db.sql.tmp
    && mv /srv/dumps/app/app-db.sql.tmp /srv/dumps/app/app-db.sql
```

**Needs**: the SSH user may run `docker`. The dump runs as the app's own user, with the password from the container's environment (`MARIADB_USER`, `MARIADB_PASSWORD`, `MARIADB_DATABASE`, or the same with `MYSQL_`), so it is not in the command and no root password is needed.

**Restore** into the empty database of a new container with the same environment:

```bash
docker exec -i app-db sh -c 'MYSQL_PWD="$MARIADB_PASSWORD" mariadb -u"$MARIADB_USER" "$MARIADB_DATABASE"' \
  < /srv/restore/app.sql
```

**Check**: the last line of a complete dump starts with `-- Dump completed`: `tail -n 1 app.sql`.

## MySQL in Docker

The same, with MySQL's tools and variables:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    mysql:
      container: app-db
```

The command it writes:

```yaml
  before_backup: >-
    docker exec app-db sh -c 'MYSQL_PWD="$MYSQL_PASSWORD"
    mysqldump --single-transaction --no-tablespaces -u"$MYSQL_USER" "$MYSQL_DATABASE"'
    > /srv/dumps/app/app-db.sql.tmp
    && mv /srv/dumps/app/app-db.sql.tmp /srv/dumps/app/app-db.sql
```

Restore with `mysql` instead of `mariadb`. Without `--no-tablespaces`, MySQL 8 refuses the dump to a user without the `PROCESS` privilege, prints an error, and still exits with 0, so the failure would go unnoticed.

## On the host

**For**: MySQL or MariaDB installed on the host.

**Task**:

```yaml
- name: AppDatabase
  dir_source: user@server:/srv/dumps/app/
  before_backup:
    mariadb:          # or mysql, for mysqldump
      database: app
```

The command it writes:

```yaml
  before_backup: >-
    mariadb-dump -h 127.0.0.1 --single-transaction --no-tablespaces app
    > /srv/dumps/app/app.sql.tmp
    && mv /srv/dumps/app/app.sql.tmp /srv/dumps/app/app.sql
```

**Needs**: the client tools on the host. The user and password in `~/.my.cnf` of the SSH user, mode `600`:

```ini
[client]
user = app
password = <password>
```

**Restore**: `mariadb -h 127.0.0.1 app < /srv/restore/app.sql`. For MySQL, use `mysqldump` and `mysql`.

## Notes

- `--single-transaction` gives a consistent dump of InnoDB tables without locking them. Tables of the older MyISAM engine are not covered by it.
- The dump is plain SQL and compresses well, but compressing it needs a pipe, with `pipefail`; see [the rules](index.md#the-rules-every-recipe-follows).

**Tested**: MariaDB 11.8.10 in Docker and on the host with `~/.my.cnf`, MySQL 8.4.13 in Docker, 2026-12-20: backup, and restore into a new container. The ready-made settings, 2026-12-21: MariaDB and MySQL in Docker, restored into a new container, and on the host with `~/.my.cnf`.
