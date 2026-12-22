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

### D5 · The help comes with the version {#d5}

**Decided:** The image holds the user guide of its own version, and the web app serves it as its help, without a login and without loading anything from outside.

**Why:** The help then describes the fields, pages and rules of the version that runs, not those of the latest code, and works on a network without internet, as the rest of the web UI does.

**Rules out:** help links that depend on the published site for a running copy, and pages in the user guide that load scripts, fonts or diagrams from another site.

**Checked by:** `tests/test_help_in_the_app.py`, and the help's build, which fails when a page would load something from outside.

### D6 · Images for releases and the test branch; `latest` is the newest release {#d6}

**Decided:** The Docker image is published for a release tag, for the `test` branch, and in the weekly rebuild of the newest release; not for a merge to `main`. A release `v1.2.3` gets the tags `1.2.3`, and while it is the newest of each, `1.2`, `1` and `latest`; the `test` branch gets `test`. Every pull request that changes more than documentation builds and scans the image without publishing it.

**Why:** An update should keep what people have working ([updates and what stays stable](../user/updating.md)), and code on `main` has not been through a release. Testing happens on `test`, so an image of `main` added nothing but a tag that could be taken for a release.

**Rules out:** `latest`, `1` or `1.2` pointing to anything but a release; publishing an image of `main`.

**Checked by:** `.github/workflows/docker-image.yml`.
