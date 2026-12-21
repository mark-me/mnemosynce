---
icon: lucide/database
---

# Redis

Many apps use Redis only as a cache or a queue that they fill again by themselves, such as Nextcloud, Immich and Paperless-ngx. Such a Redis needs no backup. Back it up when an app keeps data there that it cannot make again.

**For**: Redis in a container from the official image.

**Task**:

```yaml
- name: Redis
  dir_source: user@server:/srv/dumps/redis/
  before_backup:
    redis:
      container: app-redis
```

The [settings](index.md#ready-made-dump-settings) write this command:

```yaml
  before_backup: >-
    docker exec app-redis sh -c 'redis-cli --rdb /tmp/dump.rdb > /dev/null
    && cat /tmp/dump.rdb && rm /tmp/dump.rdb'
    > /srv/dumps/redis/dump.rdb.tmp
    && mv /srv/dumps/redis/dump.rdb.tmp /srv/dumps/redis/dump.rdb
```

**Needs**: the SSH user may run `docker`. With a password on Redis, set it in the container's environment as `REDISCLI_AUTH`, so it is not in the command.

**Restore**: put `dump.rdb` in the data folder of a new, stopped container (`/data` in the official image) and start it.

**Check**: `redis-check-rdb dump.rdb` (in the container) reads the whole file. It also passes a file with extra bytes at the end, which Redis refuses; see the notes.

## Notes

- **Not `redis-cli --rdb -`.** Writing the dump straight to standard output adds a marker after it, which gives a file that Redis refuses to load, while `redis-check-rdb` calls it fine. The recipe writes the dump to a file in the container and copies that.
- When the append-only file is on (`appendonly yes`), Redis loads that at start instead of `dump.rdb`. For a restore from `dump.rdb`, start the new container with the append-only file off, then turn it on with `CONFIG SET appendonly yes`.

**Tested**: Redis 8.12.2, 2026-12-20: backup, and restore into a new container. The ready-made settings, 2026-12-21: the same.
