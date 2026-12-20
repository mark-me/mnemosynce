---
icon: lucide/git-branch
---

# Forgejo and Gitea

**For**: Forgejo from its Docker image, with SQLite. Gitea has the same `dump` command; use `gitea` instead of `forgejo`.

`forgejo dump` writes one archive with the repositories, the data folder, the configuration and the database as SQL. The task backs up the archive.

**Task**:

```yaml
- name: Forgejo
  dir_source: user@server:/srv/dumps/forgejo/
  before_backup: >-
    docker exec -u git forgejo forgejo dump --quiet --type tar.gz --file -
    > /srv/dumps/forgejo/forgejo.tar.gz.tmp
    && mv /srv/dumps/forgejo/forgejo.tar.gz.tmp /srv/dumps/forgejo/forgejo.tar.gz
```

**Needs**: the SSH user may run `docker`.

**Restore** into a new install, with `/srv/forgejo` the empty folder that becomes `/data`:

1. Unpack the dump, and put its parts where the image keeps them:

    ```bash
    mkdir /srv/restore/forgejo && tar -xzf /srv/restore/forgejo.tar.gz -C /srv/restore/forgejo
    mkdir -p /srv/forgejo/gitea/conf /srv/forgejo/git/repositories /srv/forgejo/git/.ssh
    cp /srv/restore/forgejo/app.ini /srv/forgejo/gitea/conf/app.ini
    cp -a /srv/restore/forgejo/data/. /srv/forgejo/gitea/
    cp -a /srv/restore/forgejo/repos/. /srv/forgejo/git/repositories/
    ```

2. Make the database from the SQL in the dump, not from the database files in `data/`, which were copied while Forgejo ran. Use the image's own `sqlite3`, which knows the SQL the dump uses:

    ```bash
    rm /srv/forgejo/gitea/gitea.db*
    docker run --rm -v /srv/forgejo:/data -v /srv/restore/forgejo:/sql:ro --entrypoint sqlite3 \
      codeberg.org/forgejo/forgejo:15 /data/gitea/gitea.db ".read /sql/forgejo-db.sql"
    chown -R 1000:1000 /srv/forgejo
    ```

    The `chown` gives the folder to the user of `USER_UID` and `USER_GID` in the container's settings, 1000 by default.

3. Start the container on `/srv/forgejo`, and let Forgejo write the hooks of the repositories again, so pushes work:

    ```bash
    docker exec -u git forgejo forgejo admin regenerate hooks
    ```

**Check**: `tar -tzf forgejo.tar.gz` lists the archive; it holds `forgejo-db.sql`.

## Notes

- **Create `git/.ssh` before the first start.** The image gives its folders to the git user only when `/data/git` is not that user's yet; otherwise it makes `.ssh` as root, and Forgejo stops at start with *permission denied* on `authorized_keys`.
- A dump holds every repository in full, so it takes its full size in every snapshot. For many or large repositories, back up the data folder instead, with the database dumped by its own recipe.
- With PostgreSQL or MySQL, the dump holds SQL for that database: restore it with that database's tools instead of `sqlite3`.

**Tested**: Forgejo 15.0.14, 2026-12-20: backup, restore into a new container, a clone with the repository's content, and a push.
