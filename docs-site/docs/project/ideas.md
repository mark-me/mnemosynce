---
icon: lucide/lightbulb
---

# Ideas & Exploration

Things being considered, and not planned in a release yet. Some will happen, some won't, some need more thought before deciding. What is planned is on the [roadmap](roadmap.md), what is built is in the [changelog](changelog.md), and what will not be added follows from [what not to add](roadmap.md#what-not-to-add).

## 💾 Backups

- **Recognise a database or app in a source**, and propose its [recipe](../user/databases/index.md): when the task form or the setup wizard finds a folder of Nextcloud, Immich, Home Assistant or Vaultwarden, a PostgreSQL or MySQL data folder or an SQLite file in a source, it offers to add the dump or the command before the backup that the recipe gives. For a remote source over the SSH connection the task already uses, without anything installed there. After 1.0
- **Recipes for InfluxDB and Elasticsearch**, next to the [database and app recipes](../user/databases/index.md), when someone asks for them
- **Cancel a running backup** from the progress view
- **A remote store per task**, or more than one: a second copy of the most important tasks at another address
- **An encrypted remote store**, for a store at someone else's house. Without a format of its own, so a layer such as gocryptfs on the remote side

## 📬 Being told

- **Push notifications** through ntfy, Gotify or a webhook, next to or instead of email
- **Metrics** for Prometheus: run times, sizes and results per task

## ♿ Everyone

- **Translations** of the web UI, starting with Dutch
- **Accessibility**: labels for screen readers on the icons and badges, and a check of the colours in both themes

## 🗑️ Considered and dropped

- **Deduplication across tasks or within files**, as restic and Borg do: it needs a format of its own, and snapshots would no longer be plain folders to restore with `cp`
- **An agent on the machines that are backed up**: a remote source needs an SSH server and rsync, which most Linux machines have or get from their package manager; an agent would be one more thing to install, update and secure on each of them

---

**Got thoughts on any of these?** Open an [issue](https://github.com/mark-me/mnemosynce/issues).
