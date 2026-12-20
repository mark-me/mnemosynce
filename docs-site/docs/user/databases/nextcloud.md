---
icon: lucide/cloud
---

# Nextcloud

**For**: Nextcloud from the official Docker image, with PostgreSQL in a container of its own, and the Nextcloud folder (`/var/www/html`) mounted from the host. With MySQL or MariaDB, swap the dump for the one in the [MySQL and MariaDB recipe](mysql-mariadb.md).

Nextcloud's data is the folder, which holds the files, the configuration and the apps, and the database, which holds what Nextcloud knows about the files, the shares and the users. The task backs up both, from one folder on the host:

```
/srv/nextcloud/
├── html/      ← mounted as /var/www/html
└── dumps/     ← the database dump
```

**Task**:

```yaml
- name: Nextcloud
  dir_source: root@server:/srv/nextcloud/
  excludes:
    - /html/data/appdata_*/preview/
    - /html/data/nextcloud.log
  before_backup: /srv/nextcloud-dump.sh
```

The dump is made with Nextcloud in maintenance mode, by a script on the host:

```sh title="/srv/nextcloud-dump.sh"
#!/bin/sh
# Dump Nextcloud's database in maintenance mode. A maintenance mode that was
# already on stays on; one this script turned on is turned off, also on failure.
set -e
occ() { docker exec -u www-data nextcloud php occ "$@"; }
was_on=$(occ config:system:get maintenance || true)
if [ "$was_on" != "true" ]; then
    occ maintenance:mode --on
    trap 'occ maintenance:mode --off' EXIT
fi
docker exec nextcloud-db pg_dump -U nextcloud -Fc nextcloud > /srv/nextcloud/dumps/nextcloud.dump.tmp
mv /srv/nextcloud/dumps/nextcloud.dump.tmp /srv/nextcloud/dumps/nextcloud.dump
```

Make it executable with `chmod +x`.

**Needs**: the SSH user may run `docker`, and can read the Nextcloud folder, whose files belong to `www-data` (user 33): `root`, or an ACL as in [the rights of the SSH user](index.md#the-rights-of-the-ssh-user).

**Restore** into a new install:

1. Copy `html/` from the snapshot to the new host as `/srv/nextcloud/html`, keeping the owners (`cp -a` or `rsync -a` as root).
2. Start an empty PostgreSQL container with the same name as before (`dbhost` in `html/config/config.php`), and create the database user Nextcloud made at its install, with the password from `config.php`:

    ```bash
    grep -E "dbuser|dbpassword" /srv/nextcloud/html/config/config.php
    docker exec nextcloud-db psql -U nextcloud -d postgres \
      -c "DROP DATABASE nextcloud" \
      -c "CREATE ROLE oc_admin LOGIN PASSWORD '<dbpassword>'" \
      -c "CREATE DATABASE nextcloud OWNER oc_admin"
    docker exec -i nextcloud-db pg_restore -U nextcloud -d nextcloud --no-owner --role=oc_admin \
      < /srv/restore/dumps/nextcloud.dump
    ```

3. Start the Nextcloud container on the restored folder, and tell the apps on phones and computers that the data changed, then let Nextcloud compare its database with the files:

    ```bash
    docker exec -u www-data nextcloud php occ maintenance:data-fingerprint
    docker exec -u www-data nextcloud php occ files:scan --all
    ```

**Check**: `pg_restore --list nextcloud.dump`, as in the [PostgreSQL recipe](postgresql.md).

## Notes

- **Maintenance mode is on only during the dump**, a few seconds to minutes, not during the copy of the files. Files that change between the dump and the copy differ from what the database says; `occ files:scan --all` after a restore puts that right.
- **The database user is not `POSTGRES_USER`**: Nextcloud makes a user of its own at install, named `oc_<admin>`, and connects with that. A restore without it gives a Nextcloud that cannot log in to its database.
- Previews are left out: Nextcloud makes them again when they are needed. They can be most of the data folder.
- The Redis container of a Nextcloud install holds only a cache and file locks, and needs no backup.

**Tested**: Nextcloud 35.0.4 with PostgreSQL 17, 2026-12-20: backup, restore into a new install, and a file that came back through WebDAV. A failing dump failed the backup and turned maintenance mode off; a maintenance mode that was already on stayed on.
