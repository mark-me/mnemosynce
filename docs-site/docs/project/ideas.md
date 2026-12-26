---
icon: lucide/lightbulb
---

# Ideas & Exploration

Things being considered, and not planned in a release yet. Some will happen, some won't, some need more thought before deciding. What is planned is on the [roadmap](roadmap.md), what is built is in the [changelog](changelog.md), and what will not be added follows from [what not to add](roadmap.md#what-not-to-add).

## 💾 Backups {#backups}

- **Recognise a database or app in a source**, and propose its [recipe](../user/databases/index.md): when the task form or the setup wizard finds a folder of Nextcloud, Immich, Home Assistant or Vaultwarden, a PostgreSQL or MySQL data folder or an SQLite file in a source, it offers to add the dump or the command before the backup that the recipe gives. For a remote source over the SSH connection the task already uses, without anything installed there. After 1.0
- **Recipes for InfluxDB and Elasticsearch**, next to the [database and app recipes](../user/databases/index.md), when someone asks for them
- **Pin a snapshot**, so the retention leaves it until you let it go, such as the one from just before a large upgrade; on the remote store as well
- **A retention policy you can set**: how many daily, weekly, monthly and yearly snapshots are kept, for all tasks or per task
- **An encrypted remote store**, for a store at someone else's house. Without a format of its own, so a layer such as gocryptfs on the remote side. Restoring from it then takes more than `cp`, so [D1](decisions.md#d1) is looked at first. It goes with more than one remote store, below
- **More than one remote store**, and a choice of stores per task: a copy at home and one at another address, or a task that stays on the server. It has a [design](features/more-remote-stores.md) with its use cases, and waits for someone who needs one of them

## 🛟 Restoring {#restoring}

Where [version 2](roadmap.md#v200) is heading.

- **Browse and restore from the remote store** in the web UI, as from the local store now. When the local store is lost, that takes `rsync` on the command line today
- **Recover the whole server from the remote store**: a new installation recognises the store, and takes over the tasks, the settings and the snapshots. For that the store needs a copy of the configuration. It can hold passwords, such as in a command before the backup, and the SSH keys give access to every machine, so what goes there, and how it is protected, is looked at first
- **Put a database or an app back step by step**, as the opposite of its [recipe](../user/databases/index.md)
- **A trial restore**: put something back in a place of its own now and then, and tell whether it worked. It goes further than the [check of a snapshot](../user/checking.md), which compares the files

## 📬 Being told

- **Metrics** for Prometheus: run times, sizes and results per task
- **Emails and push notifications in your language**, with a setting for it in the configuration, after [the web UI in your language](features/translations.md)

## 🧘 The web UI and the code {#web-ui-and-code}

What is left of the review for [v1.5.0](changelog.md#v150):

- **One page for the machines**, instead of Connections and SSH keys: per machine its key, whether its host key is trusted, and its test
- **The space page with one table**, and a choice between the local and the remote store, instead of the same table twice
- **Shorter forms** for a task and the general settings: what you rarely set folded, and shorter hints
- **Splitting `scheduler.py`** into planning and running. It holds the locks and the stopping of a run, so it needs the most care

## 🗑️ Considered and dropped

- **Deduplication across tasks or within files**, as restic and Borg do: it needs a format of its own, and snapshots would no longer be plain folders to restore with `cp`
- **An agent on the machines that are backed up**: a remote source needs an SSH server and rsync, which most Linux machines have or get from their package manager; an agent would be one more thing to install, update and secure on each of them

---

**Got thoughts on any of these?** Open an [issue](https://github.com/mark-me/mnemosynce/issues).
