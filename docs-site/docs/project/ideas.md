---
icon: lucide/lightbulb
---

# Ideas & Exploration

Things being considered, and not planned in a release yet. Some will happen, some won't, some need more thought before deciding. What is planned is on the [roadmap](roadmap.md), what is built is in the [changelog](changelog.md), and what will not be added follows from [what not to add](roadmap.md#what-not-to-add).

## 🗂️ Restoring

- **Browse a snapshot in the web UI**: pick a task and a date, walk through the folders, and download a file or a folder as an archive. Restoring now means a shell on the server
- **Restore to the source** from the web UI: put a file or folder back where it came from, with a choice to keep the current version beside it
- **What changed**: the files that were added, changed or removed between two snapshots, to see when a file changed or disappeared
- **Find a file** across all snapshots of a task, with the dates it was there

## 💾 Backups

- **Check a snapshot** against the remote store, or against the source, with rsync's checksums: proof that a backup can be read back, not only that it was written
- **Ready-made dump settings** for the databases the [recipes](features/database-recipes.md) cover, such as `before_backup: {postgres: {container: app-db, database: app}}`, instead of a command to adapt
- **Recipes for InfluxDB and Elasticsearch**, next to the [database and app recipes](../user/databases/index.md), when someone asks for them
- **Cancel a running backup** from the progress view
- **A bandwidth limit** for the sync to the remote store (rsync's `--bwlimit`), for an upload that should not fill the line in the evening
- **A remote store per task**, or more than one: a second copy of the most important tasks at another address
- **An encrypted remote store**, for a store at someone else's house. Without a format of its own, so a layer such as gocryptfs on the remote side

## 📬 Being told

- **Push notifications** through ntfy, Gotify or a webhook, next to or instead of email
- **A health check** for Docker's `HEALTHCHECK` and for monitoring tools, that also fails when a task has had no successful backup for too long
- **Metrics** for Prometheus: run times, sizes and results per task

## 🛠️ For the administrator

- **A form to edit tasks**, next to the YAML editor, with the fields explained and checked as you type
- **The history of the configuration**: every saved version kept, with the change and a way back
- **Export and import** of the configuration, the schedule and the SSH keys, to move Mnemosynce to another server
- **A way in for the remote sync key** in the web UI, as the source keys have now

## ♿ Everyone

- **Translations** of the web UI, starting with Dutch
- **Accessibility**: labels for screen readers on the icons and badges, and a check of the colours in both themes

## 🗑️ Considered and dropped

- **Deduplication across tasks or within files**, as restic and Borg do: it needs a format of its own, and snapshots would no longer be plain folders to restore with `cp`
- **An agent on the machines that are backed up**: a remote source needs an SSH server and rsync, which most Linux machines have or get from their package manager; an agent would be one more thing to install, update and secure on each of them

---

**Got thoughts on any of these?** Open an [issue](https://github.com/mark-me/mnemosynce/issues).
