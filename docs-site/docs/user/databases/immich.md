---
icon: lucide/image
---

# Immich

**For**: Immich from its official `docker-compose.yml`, with `UPLOAD_LOCATION` a folder on the host.

Immich dumps its database by itself, every night at 02:00 by default, into `UPLOAD_LOCATION/backups`, and keeps the last 14 (*Administration → Settings → Database Dump Settings*). The task backs up the upload folder with those dumps in it, and needs no `before_backup`.

**Task**:

```yaml
- name: Immich
  dir_source: root@server:/srv/immich/library/
  excludes:
    - /thumbs/
    - /encoded-video/
  schedule:
    cron: "0 4 * * *"
    enabled: true
```

Schedule it after Immich's own dump, so each snapshot holds that night's dump.

**Needs**: the SSH user can read the upload folder, whose files belong to `root`. No Docker rights: the backup only copies files.

**Restore** into a new install, following [Immich's own guide](https://docs.immich.app/administration/backup-and-restore):

1. Copy the snapshot to the new host as `UPLOAD_LOCATION`, with `DB_DATA_LOCATION` an empty folder.
2. Create the containers and start only the database:

    ```bash
    docker compose create
    docker start immich_postgres
    ```

3. When it is ready (`docker exec immich_postgres pg_isready`), restore the newest dump into the `immich` database:

    ```bash
    gunzip --stdout /srv/immich/library/backups/immich-db-backup-<date>.sql.gz \
      | sed "s/SELECT pg_catalog.set_config('search_path', '', false);/SELECT pg_catalog.set_config('search_path', 'public, pg_catalog', true);/g" \
      | docker exec -i immich_postgres psql --dbname=immich --username=postgres --single-transaction --set ON_ERROR_STOP=on
    ```

4. Start everything with `docker compose up -d`, and run the jobs *Generate Thumbnails* and *Transcode Videos* for all assets, under *Administration → Job Queues*.

Immich can also restore a dump from its web UI: on the welcome screen of a new install, with *Restore from backup*.

**Check**: `gunzip -t immich-db-backup-<date>.sql.gz` reads the whole dump.

## Notes

- Thumbnails and transcoded videos are made again by Immich from the originals, so they are left out. They can be a large part of the folder.
- **The dump goes into the `immich` database**, not into `postgres`. Guides for older versions of Immich restore into `postgres`; with a dump of a current version that gives an empty Immich.
- Immich's dump is made at 02:00 and the files are copied later, so photos uploaded in between are in the snapshot, but not in its dump, and not in Immich after a restore from it. The phone that uploaded them still has them.

**Tested**: Immich 4.0.0, 2026-12-20: backup, restore into a new install, a photo that came back the same, and its thumbnail after the job ran.
