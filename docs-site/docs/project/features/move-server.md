---
icon: lucide/truck
---

# Move to another server

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.11.0](../changelog.md#v0110) | Released in v0.11.0: [#158](https://github.com/mark-me/mnemosynce/pull/158) | [#110](https://github.com/mark-me/mnemosynce/issues/110) | [Docker](../../user/docker.md#volume-mount), [SSH keys](../../user/ssh-keys.md) |

## Why

A new server, a reinstall, a move from one disk to another: Mnemosynce's state is in its data folder, but which parts matter, and how to take them along without losing the keys' rights, is left to the administrator. One file to take out and to put in makes a move a step of the setup.

## What you see

- **Export**, under *Settings*: a password to choose, and one file to download, `mnemosynce-<date>.export`.
- **Import**, as the first choice of the setup wizard on a new server (*Start fresh* or *Import from another server*), and under *Settings*: the file and its password. Before anything is written it shows what is in the file: the tasks, the keys, the host keys, and how much history.
- **After the import**, the connection tests, as after the setup wizard, and a list of what the file could not hold: the environment variables, such as the admin and mail passwords, and the mounts of the stores and sources.

## Rules

- **The file holds** the configuration with its schedule, the SSH keys of the web UI and the trusted host keys, the run history and the [history of the configuration](config-history.md).
- **Not the snapshots**: they move with their disks, or stay where they are and the new server mounts them at the paths the configuration names. The import checks those paths, as the setup wizard does.
- **Always encrypted** with the password chosen at the export, as it holds the private keys to every machine that is backed up. Without the password the file is of no use; a lost password means a new export.
- **Not the mounted keys**, such as one at `/root/.ssh/id_ed25519_backup`: they come from outside Mnemosynce, and the list after the import names them.
- **An import replaces**: on a server that already has a configuration it says so first, and the configuration it replaces is kept in the configuration's history. The keys keep their names and rights; a key of the same name is replaced.
- **From an older version** of Mnemosynce an export can be imported in a newer one; the other way round is refused, with the versions named.

## Not included

- Moving the snapshots.
- Merging two servers into one.
- A scheduled export: a backup of the data folder does that.

## Decisions

- **Always encrypted with a password**: the file cannot be made without one.
- **The history goes along**: run history and configuration history, so the new server goes on where the old one stopped.

## Done when

- [x] An export holds the configuration, the keys and host keys, and both histories, encrypted with a password
- [x] An import on a new server, from the setup wizard, gives a working Mnemosynce after the connection tests
- [x] An import on a server with a configuration asks first and keeps the replaced one in its history
- [x] A wrong password, a damaged file and a file from a newer version are refused with a clear message
- [x] The Docker guide describes a move with it
