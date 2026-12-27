---
icon: lucide/badge-check
---

# Updates and what stays stable

A backup tool is set up once and then left to run for years. From version 1.0 on, an update does not break what you have: what is on this page stays as it is, and changes only in a new major version, such as 2.0, and then with a way over.

## :lucide-refresh-cw: Updating

With Docker Compose:

```bash
docker compose pull
docker compose up -d
```

The data folder (`/data` in the container) keeps everything across the update; see [the volume mount](docker.md#volume-mount). Mnemosynce brings its run history up to date itself when it starts.

### Which tag to use {#which-tag}

| Tag | What you get |
|-----|--------------|
| `1` | The newest 1.x release. An update never breaks what you have, so you can leave it to a tool such as Watchtower. **The one to use.** |
| `1.10` | The newest 1.10.x release: fixes only, no new features. |
| `1.10.0` | Exactly that release. You update by changing the number. |
| `latest` | The newest release, also of a next major version: an update to 2.0 may then ask something of you, see [what a major version may change](#what-a-major-version-may-change). |

There is no image of the main branch: code that is not released yet is not published.

`1`, `1.10` and `latest` are built again every Monday, so they get the security fixes of Alpine Linux, which the image is based on, between releases. A version such as `1.10.0` stays the image it was released as.

**Before you update**, read the [changelog](https://mark-me.github.io/mnemosynce/project/changelog/) from your version to the new one. A release that changes something on this page says so under **Update notes**, with what to do.

## :lucide-badge-check: What stays stable {#what-stays-stable}

From 1.0 on, these change only in a new major version.

### The configuration file

`backup_config.yml`: every field in [the configuration guide](configuration.md), what it means, and its default. A configuration that is valid in one version is valid in the next. A new version may add a field, always optional, with a default that keeps things as they were.

### The data folder

Where Mnemosynce keeps its state, in the folder of `DATA_ROOT`:

| Path | What it holds |
|------|---------------|
| `backup_config.yml` | The configuration |
| `config_history/` | Every saved version of it; see [the history of the configuration](configuration.md#the-history-of-the-configuration) |
| `log.db` | The run history: backups, restores, checks and missed runs |
| `setup_state.json` | That setup was finished, and the hosts that passed a connection test |
| `ssh/` | The SSH keys made in the web UI, `key_hosts.json` with the hosts each key is for, the trusted host keys in `known_hosts`, and `ssh_config`, which Mnemosynce writes from them |

The run history opens in the next version with all its runs: where its layout changes, Mnemosynce brings it over when it starts.

### The snapshots

Per task a folder in the local store and on the remote store, named after the task, with a folder per snapshot named after its date, such as `photos/2027-03-01/`, of plain files. Files that did not change are hard links to the snapshot before. Next to the task folders is the file `.mnemosynce-store`, by which Mnemosynce knows [that the drive is mounted](monitoring.md#drive-not-mounted). You restore a file with `cp`, without Mnemosynce; see [restoring files](restoring.md). This is [decision D1](https://mark-me.github.io/mnemosynce/project/decisions/#d1).

### Docker

- The [environment variables](docker.md#environment-variables), their meaning and their defaults.
- The data folder at `/data`, and the web UI on port `5000` in the container.

### Addresses for other tools

- The login page, at `/login`.
- [`/health` and `/health/backups`](monitoring.md#health-check): when they answer `200` or `503`, and the fields of their JSON answer. New fields may come.

### Moving to another server

An export made by [Move to another server](docker.md#moving-to-another-server) imports into the same version and every newer one of the same major version.

## :lucide-shuffle: What may change in any version

These are not on the list, so a version may change them without a new major version:

- The look of the web UI, its pages and their addresses, apart from those above.
- What the pages of the web UI exchange with the server behind the scenes, such as `/progress/state`.
- The format of the log, and the layout of the emails.
- The files Mnemosynce keeps next to the snapshots for its own use, such as its logs and the list of snapshots sent to the remote store.
- The Python code: Mnemosynce is an application, not a library.

## :lucide-triangle-alert: What a major version may change

A major version may change what is on the list above, and then:

- the changelog says under **Update notes** what changed and what to do;
- Mnemosynce brings over what it can itself, such as the run history;
- what it cannot bring over, such as a field of the configuration that is gone, it names when it starts, instead of running with it.

## :lucide-undo-2: Going back to an older version {#going-back}

Going back is not promised. An older version does not know the fields a newer one added to the configuration, and may refuse it; the run history may hold what it does not know either.

To go back after all, import an export made with that older version: before an update, make one with [Move to another server](docker.md#moving-to-another-server) in the version you run. Start the older version on an empty data folder, and import the export in its setup wizard. The runs since that export are not in its history; the snapshots in the stores are untouched.

## :lucide-archive: Before 1.0

Before 1.0, a release could still change what is on this page; the changelog says so for each. Before 1.0.0, `latest` was the newest build of the main branch. Since 0.11.0, a test starts every new version on the data of the release before it, made by that release's own code: it checks that the configuration still passes, the schedule still runs, setup is still finished, the run history and the keys are still there, every page opens, and every task still runs on top of the old snapshots.
