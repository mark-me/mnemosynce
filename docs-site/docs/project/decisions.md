---
icon: lucide/scale
---

# Decisions

The choices that shape Mnemosynce, and why. Each says what it rules out: a change that does one of those things clashes with the decision. Such a change is not made quietly. Either it is dropped, or the decision is reconsidered first, here, with the reason it changed.

Mnemosynce orchestrates rsync for one home server, and stays that small. The decisions below keep it so.

### D1 · Snapshots stay plain folders {#d1}

**Decided:** A snapshot is a dated folder of plain files. Unchanged files are kept once, through hard links.

**Why:** A file is restored with `cp` from a dated folder, without Mnemosynce, its database or a special tool.

**Rules out:** an archive format of its own, a chunk store or a deduplication engine, as restic or Borg have.

### D2 · Nothing of its own on the machines that are backed up {#d2}

**Decided:** A remote source needs an SSH server and rsync, and nothing more.

**Why:** A machine is added with an SSH key, and stays as it was: there is nothing to install, update or secure on it, and nothing of Mnemosynce that can break it.

**Rules out:** an agent, a service or an open port besides SSH on a machine that is backed up.

### D3 · One administrator, no accounts {#d3}

**Decided:** The web UI is for the person who runs the server.

**Why:** The server holds the SSH keys to every machine and a copy of all their data. Whoever logs in can reach all of it, so one person does; Mnemosynce doesn't run a user system.

**Rules out:** user accounts, roles, or a multi-user service.

### D4 · No cloud service in between {#d4}

**Decided:** The remote store is a machine you reach over SSH.

**Why:** The backups stay on machines you own. No provider holds your data or can close your account, and a restore needs only SSH and `cp` ([D1](#d1)).

**Rules out:** an account with a storage provider as the remote store.
