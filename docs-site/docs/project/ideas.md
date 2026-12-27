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
- <span id="share-unchanged-parts"></span>**Only the changed parts of a large file**, such as the disk of a virtual machine, on a file system where files can share their parts (*reflinks*), such as Btrfs, or XFS when it is made with them. A snapshot stays a plain folder, so it fits [D1](decisions.md#d1). The new snapshot starts with a reflink of the version before, and rsync writes only what changed into it. To look at first:
    - It must never write into a file that an earlier snapshot shares through a hard link, as that would change the earlier snapshot too
    - The remote store needs such a file system as well, and the sync has to work the same way there, as rsync does not pass on what files share
    - Where the space goes counts whole files, and would show more than is used
    - On another file system, such as ext4, everything stays as it is now

    It is meant for [version 2](roadmap.md#v200), and waits until [finding these files](features/large-changing-files.md) shows how much they take. Sharing the parts afterwards, with a tool such as duperemove, may be enough, and is tried first

## 🛟 Restoring {#restoring}

Bringing back the whole server is where [version 2](roadmap.md#v200) is heading. What goes further than that:

- **Put a database or an app back step by step**, as the opposite of its [recipe](../user/databases/index.md). It is different for each app, so it is a subject of its own
- **A trial that loads a database dump**, of PostgreSQL or MariaDB for example, into an empty database, and tells whether it worked. For SQLite, [trying a restore](features/try-a-restore.md#databases) opens the database itself. The others need a server of the right version, and starting one from Mnemosynce would take access to Docker, so that is looked at first
- <span id="recovery-plan"></span>**A recovery plan for someone else in the house**: a page to print, made from the settings, that says where the backups are and how to get the photos back when you are not there. It can be short, as a snapshot is a [plain folder](decisions.md#d1): connect the drive, open the folder, copy. It is meant for [version 2](roadmap.md#v200). To look at first:
    - It must make sense to someone who has never seen Mnemosynce, and work without it
    - It says where the passwords are kept, and never holds one itself
    - A printed page gets old, so it carries its date, and Mnemosynce says when a change of the settings makes a new one needed

## 📬 Being told {#being-told}

- **Metrics** for Prometheus: run times, sizes and results per task
- <span id="unusual-changes"></span>**An alarm when a backup changes in an unusual way**, such as *12,400 of your 48,000 photos are gone since yesterday*. A backup of a folder that was emptied by mistake succeeds like any other, and by the time someone notices, the daily snapshots from before are gone. It is meant for [version 2](roadmap.md#v200). To look at first:
    - It tells you by email and with a notification, and the old snapshots of that task are not removed until you say that the change is right
    - A false alarm is the largest risk, such as after tidying up the photos yourself. So it starts with files that disappeared in large numbers; files that all changed at once, as ransomware does, can come later
    - While the old snapshots stay, the store fills up faster, so the warning for a full store has to say why

## 🗑️ Considered and dropped

- **A deduplication engine**, across tasks or within files, as restic and Borg have: it needs a format of its own, and snapshots would no longer be plain folders to restore with `cp`
- **An agent on the machines that are backed up**: a remote source needs an SSH server and rsync, which most Linux machines have or get from their package manager; an agent would be one more thing to install, update and secure on each of them

---

**Got thoughts on any of these?** Open an [issue](https://github.com/mark-me/mnemosynce/issues).
