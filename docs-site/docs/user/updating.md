---
icon: lucide/badge-check
---

# Updates and what stays stable

A backup tool is set up once and then left to run for years. From version 1.0 on, an update does not break what you have: what is on this page stays as it is, and changes only in a new major version, such as 2.0, and then with a way over.

## Updating

With Docker Compose:

```bash
docker compose pull
docker compose up -d
```

The data folder (`/data` in the container) keeps everything across the update; see [the volume mount](docker.md#volume-mount). Mnemosynce brings its run history up to date itself when it starts.

**Which tag to use**: a version, such as `ghcr.io/mark-me/mnemosynce:1.0.0`, gives you that release, and you update by changing the number. `latest` follows the newest code on the main branch, before it is released: use it only to try what comes next.

**Before you update**, read the [changelog](https://mark-me.github.io/mnemosynce/project/changelog/) from your version to the new one. A release that changes something on this page says so under **Update notes**, with what to do.

## What stays stable {#what-stays-stable}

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

Per task a folder in the local store and on the remote store, named after the task, with a folder per snapshot named after its date, such as `photos/2027-03-01/`, of plain files. Files that did not change are hard links to the snapshot before. You restore a file with `cp`, without Mnemosynce; see [restoring files](restoring.md). This is [decision D1](https://mark-me.github.io/mnemosynce/project/decisions/#d1).

### Docker

- The [environment variables](docker.md#environment-variables), their meaning and their defaults.
- The data folder at `/data`, and the web UI on port `5000` in the container.

### Addresses for other tools

- The login page, at `/login`.
- [`/health` and `/health/backups`](monitoring.md#health-check): when they answer `200` or `503`, and the fields of their JSON answer. New fields may come.

### Moving to another server

An export made by [Move to another server](docker.md#moving-to-another-server) imports into the same version and every newer one of the same major version.

## What may change in any version

These are not on the list, so a version may change them without a new major version:

- The look of the web UI, its pages and their addresses, apart from those above.
- The JSON of the progress view (`/progress/state`) and of the other pages' scripts: it serves the web UI.
- The format of the log, and the layout of the emails.
- The files Mnemosynce keeps next to the snapshots for its own use, such as its logs and the list of snapshots sent to the remote store.
- The Python code: Mnemosynce is an application, not a library.

## What a major version may change

A major version may change what is on the list above, and then:

- the changelog says under **Update notes** what changed and what to do;
- Mnemosynce brings over what it can itself, such as the run history;
- what it cannot bring over, such as a field of the configuration that is gone, it names when it starts, instead of running with it.

## Before 1.0

Until 1.0, a release may still change what is on this page; the changelog says so. Since 0.11.0, a test starts every new version on the data of the release before it, made by that release's own code: it checks that the configuration still passes, the schedule still runs, setup is still finished, the run history and the keys are still there, every page opens, and every task still runs on top of the old snapshots.
