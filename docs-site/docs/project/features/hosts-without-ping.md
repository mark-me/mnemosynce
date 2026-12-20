---
icon: lucide/radar
---

# Hosts that do not answer ping

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../changelog.md#v060) | Released in v0.6.0: [#89](https://github.com/mark-me/mnemosynce/pull/89) | [#53](https://github.com/mark-me/mnemosynce/issues/53) | [Known issues: connections](../known-issues.md#connections) |

## Why

Mnemosynce pings a remote host before it tries SSH, in the connection test and before every backup and sync, and gives up when the host does not answer. Some machines do not answer ping while SSH works fine, such as Windows with its default firewall, or a network that drops ICMP. Such a host cannot be backed up at all now.

## What you see

A host that does not answer ping but accepts SSH is backed up like any other. The connection test shows the ping as a warning, *Ping: no answer (SSH may still work)*, then tests SSH, and passes when SSH and the folder are fine.

## Rules

- **SSH decides** whether a host can be reached, in the test, the backup and the sync.
- **The connection test pings first, and a failed ping is a warning**, not a failure: the test goes on with SSH.
- **The backup and the sync try SSH first**, and ping a host only when SSH fails, for the message. A host that drops ping costs them no extra wait.
- **When SSH fails, the message says which case it is**: no answer to ping and no SSH connection, so a host that is off is still recognisable; or the host answers ping but SSH failed, with SSH's own error. The history shows it as the reason the backup or the sync did not run.
- **SSH gets a time limit** for connecting (`ConnectTimeout`, 10 seconds) in the backup and the sync too, as the connection test has already (5 seconds), so a host that is off does not hold the backup until the system's TCP timeout.

## Not included

- A choice of another check than ping, such as a TCP port.

## Done when

- [x] A host that drops ping but accepts SSH passes the connection test and is backed up and synced to
- [x] A host that is off fails with a message that names both ping and SSH
- [x] A host that is off fails within the connect time limit, in the backup and the sync
- [x] The known issue is gone from the [known issues](../known-issues.md) page
