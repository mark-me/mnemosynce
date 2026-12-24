---
icon: lucide/key-round
---

# The remote store's key in the web UI

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.11.0](../changelog.md#v0110) | Released in v0.11.0: [#157](https://github.com/mark-me/mnemosynce/pull/157) | [#111](https://github.com/mark-me/mnemosynce/issues/111) | [SSH keys](../../user/ssh-keys.md), [Known issues: connections](../known-issues.md#connections) |

## Why

The keys for the sources are made, installed and tested in the web UI. The key for the remote store has no place there: the guide has it made in a shell with `ssh-keygen` and `ssh-copy-id`, and mounted into the container. The setup wizard tests the remote store, but cannot help when it fails because it has no key. Of all the steps of the setup, this is the one that needs a shell.

## What you see

- **The remote store**, on the SSH keys page and in the setup wizard's keys step, as a place of its own next to the source keys: the store's address, the key that reaches it, and whether the connection works.
- **Make a key for it**, *Install it* with the store's password once, as for a source, and *Test*.
- **A mounted key**, such as one at `/root/.ssh/id_ed25519_backup`, is shown as the key that reaches the store, marked as mounted: it keeps working, and cannot be deleted or replaced here.
- **A local store** (a path, not `user@host:`) needs no key, and the section says so.

## Rules

- **A key made here** is a key in the data folder like the source keys, so a backup of the data folder and an [export](move-server.md) take it along.
- **Each key is for its hosts**: the key of the remote store is offered to the store's host, the key of a source to that source's host, and a key not tied to a host to every host, as all keys are now. This also fixes the [known issue](../known-issues.md#connections) of a host that refuses a login after too many keys.
- **A mounted key keeps going first** for the store when it is there, so an install that mounts one, as with sops-nix, works as before.
- **The test** is the sync's own: log in to the store with the sync's SSH settings, and check the folder, as a run does.

## Not included

- Moving a mounted key into the data folder.
- [More than one remote store](more-remote-stores.md); a feature of its own.

## Done when

- [x] A key for the remote store can be made, installed and tested from the web UI and the setup wizard
- [x] A mounted key is shown and keeps working
- [x] Each host is offered the key that belongs to it, and a key not tied to a host to every host
- [x] The SSH keys guide describes the remote store's key without a shell
