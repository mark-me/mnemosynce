---
icon: lucide/gauge
---

# A bandwidth limit for the sync

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.10.0](../changelog.md#v0100) | Released in v0.10.0: [#139](https://github.com/mark-me/mnemosynce/pull/139) | [#107](https://github.com/mark-me/mnemosynce/issues/107) | [The bandwidth of the sync](../../user/configuration.md#the-bandwidth-of-the-sync) |

## Why

The sync to a remote store at another address sends everything new over the upload of the internet line. After a large change, such as a folder of photos, that can take hours, and while it runs the line is full: video calls stutter and pages load slowly. A limit leaves room for the rest of the house.

## What you see

```yaml
sync_bandwidth_limit: 5M      # for every task

tasks:
  - name: Photos
    dir_source: /mnt/pool/photos
    sync_bandwidth_limit: 2M  # for this task
```

## Rules

- **rsync's `--bwlimit`** on the sync to the remote store, in bytes per second with rsync's units: `500K`, `5M`, `1.5M`; `KB`, `MB`, `GB` are powers of 1000. Without a limit the sync runs at full speed, as before.
- **A unit is required**: rsync reads a number without one as kibibytes, so `5000000` would be about 5 GB/s, no limit at all. The config refuses it, except `0`.
- **A limit in the task** goes before the one at the top; `0` in a task means no limit for that task.
- **Only the sync**: the backup from the sources is not limited; it usually runs over the local network.
- **The progress view** shows the speed of the sync next to the bytes sent, and the limit, both in the same unit, so the limit can be seen working.
- **The config editor checks** the value, and refuses one rsync would not take, or would misread: no unit, or below rsync's 512 bytes per second. So does the engine, when it reads the configuration.

## Not included

- A limit that depends on the time of day; a sync that runs at night can go without one.
- A limit on the backup from a source.

## Decisions

- **One fixed limit**, with one per task where needed, instead of a limit that changes with the hour.
- **A number needs a unit**, though rsync takes one without: rsync's own unit for it is KiB, which nobody expects of a limit in bytes per second.

## Done when

- [x] `sync_bandwidth_limit` at the top and in a task limits the sync, the task's going first
- [x] Without it, nothing changes
- [x] The progress view shows the speed of the sync
- [x] The config editor refuses a value rsync would not take
- [x] The configuration guide describes it
