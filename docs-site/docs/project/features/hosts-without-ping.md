---
icon: lucide/radar
---

# Hosts that do not answer ping

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../roadmap.md#v060-a-backup-you-can-trust) | Planned | [#53](https://github.com/mark-me/mnemosynce/issues/53) | [Known issues: connections](../known-issues.md#connections) |

## Why

Mnemosynce pings a remote host before it tries SSH, in the connection test and before every backup and sync, and gives up when the host does not answer. Some machines do not answer ping while SSH works fine, such as Windows with its default firewall, or a network that drops ICMP. Such a host cannot be backed up at all now.

## What you see

A host that does not answer ping but accepts SSH is backed up like any other. The connection test shows the ping as a warning, *Ping: no answer (SSH may still work)*, then tests SSH, and passes when SSH and the folder are fine.

## Rules

- **SSH decides** whether a host can be reached, in the test, the backup and the sync.
- **A failed ping is reported, not fatal**: the connection test shows it, and the log of a backup notes it.
- **When SSH fails too**, the message says both: no answer to ping and no SSH connection, so a host that is off is still recognisable.
- **SSH gets a time limit** for connecting (`ConnectTimeout`) in the backup and the sync too, as the connection test has already. Now the ping makes an unreachable host fail fast; without it, SSH must, or a host that is off holds the backup until the system's TCP timeout.

## Not included

- A choice of another check than ping, such as a TCP port.

## Open questions

- Whether to drop the ping altogether, as SSH tells enough, or keep it for the clearer message when a host is off.

## Done when

- [ ] A host that drops ping but accepts SSH passes the connection test and is backed up and synced to
- [ ] A host that is off fails with a message that names both ping and SSH
- [ ] A host that is off fails within the connect time limit, in the backup and the sync
- [ ] The known issue is gone from the [known issues](../known-issues.md) page
