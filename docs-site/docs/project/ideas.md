---
icon: lucide/lightbulb
---

# Ideas & Exploration

Things being considered, and not planned in a release yet. Some will happen, some won't, some need more thought before deciding. What is planned is on the [roadmap](roadmap.md), what is built is in the [changelog](changelog.md), and what will not be added follows from [what not to add](roadmap.md#what-not-to-add).

## 💾 Backups {#backups}

- **Recipes for InfluxDB and Elasticsearch**, next to the [database and app recipes](../user/databases/index.md), when someone asks for them
- **A retention policy of its own for the remote store**, such as keeping more there than on this server. The sync sends what the local store has, so it would have to work in another way
- **An encrypted remote store**, for a store at someone else's house. Without a format of its own, so a layer such as gocryptfs on the remote side. Restoring from it then takes more than `cp`, so [D1](decisions.md#d1) is looked at first. It goes with more than one remote store, below
- **More than one remote store**, and a choice of stores per task: a copy at home and one at another address, or a task that stays on the server. It has a [design](features/more-remote-stores.md) with its use cases, and waits for someone who needs one of them

## 🛟 Restoring {#restoring}

Where [version 2](roadmap.md#v200) is heading.

- **Recover the whole server from the remote store**: a new installation recognises the store, and takes over the tasks, the settings and the snapshots. It uses the encrypted copy that [v1.11.0](roadmap.md#v1110) puts there
- **Every snapshot back on a new local drive**, with one click, when only the drive is lost. It is a part of recovering the server; the [guide](../user/restoring.md) has the command for now
- **Put a database or an app back step by step**, as the opposite of its [recipe](../user/databases/index.md)
- **A trial that goes further than files**: load a database dump into an empty database, and tell whether it worked

## 📬 Being told {#being-told}

- **Metrics** for Prometheus: run times, sizes and results per task

## 🗑️ Considered and dropped

- **Deduplication across tasks or within files**, as restic and Borg do: it needs a format of its own, and snapshots would no longer be plain folders to restore with `cp`
- **An agent on the machines that are backed up**: a remote source needs an SSH server and rsync, which most Linux machines have or get from their package manager; an agent would be one more thing to install, update and secure on each of them

---

**Got thoughts on any of these?** Open an [issue](https://github.com/mark-me/mnemosynce/issues).
