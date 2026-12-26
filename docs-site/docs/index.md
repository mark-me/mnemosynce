---
icon: lucide/hard-drive
---

# Mnemosynce { .home-title }

![Mnemosynce: ancient memory meets modern sync](images/banner.png){ .home-banner width="1200" height="300" }

**Backups of everything at home, in folders you can simply open.** Mnemosynce runs on your home server. It copies the folders you choose, from the server itself and from the other machines in the house, keeps earlier versions for years, and puts a second copy somewhere else. You set it up and follow it in your browser.
{ .home-lead }

[Install it :octicons-arrow-right-24:](user/installation.md){ .md-button .md-button--primary }
[See how a backup works](#how-a-backup-works){ .md-button }

![The dashboard: how the backups are now, the local and the remote store, and the last result of each task](images/screens/dashboard-light.webp#only-light){ .screenshot }
![The dashboard: how the backups are now, the local and the remote store, and the last result of each task](images/screens/dashboard-dark.webp#only-dark){ .screenshot }

## Is it for you? {#for-you}

Mnemosynce is made for the person who looks after a server at home:

- :lucide-images: **You have things you cannot lose**: photos, documents, and apps you host yourself, such as Nextcloud or Immich.
- :lucide-monitor-smartphone: **They are on more than one machine**, such as a server, a desktop and a Raspberry Pi, and you want one place that backs them all up.
- :lucide-hard-drive: **You have room for two copies**: a drive in the server, and another machine or a second drive.
- :lucide-coffee: **You want to forget about it**, and hear it when something needs a look.

## What makes it different {#different}

Many backup tools keep your files in a format of their own, and you need the tool to get them back. Mnemosynce keeps files as files.

<div class="grid cards" markdown>

-   :lucide-folder-open: **A backup is a folder**

    ---

    Each day has a folder with all your files in it, as they were. Getting one back is copying it, also when Mnemosynce is gone. In the browser you can look through the days, find a file and put it back.

    [:octicons-arrow-right-24: Restoring](user/restoring.md)

-   :lucide-plug: **Nothing to install on your other machines**

    ---

    Mnemosynce fetches the files itself. A machine needs only an SSH server and rsync, and stays as it was.

    [:octicons-arrow-right-24: Machines and keys](user/ssh-keys.md)

-   :lucide-house: **On your own machines, all of it**

    ---

    There is no account and no cloud service in between. Both copies are on drives of yours, and the web UI works without internet.

    [:octicons-arrow-right-24: Why it is so](project/decisions.md#d4)

-   :lucide-database: **It knows a database is not just a file**

    ---

    A copy of a running database may not work after a restore. Mnemosynce recognises the common ones and proposes how to back them up well.

    [:octicons-arrow-right-24: Databases and apps](user/databases/index.md)

-   :lucide-bell-ring: **It tells you when backups stop**

    ---

    You get an email or a message on your phone when a backup fails, and also when there has been none for too long.

    [:octicons-arrow-right-24: Emails and notifications](user/notifications.md)

-   :lucide-shield-check: **It checks what it kept**

    ---

    Each month it reads the newest snapshots again and compares them with the second copy, so that you find a damaged file before you need it.

    [:octicons-arrow-right-24: Checking a snapshot](user/checking.md)

</div>

### When another tool fits better {#another-tool}

Plain folders have a price, and a tool such as [restic](https://restic.net/) or [BorgBackup](https://www.borgbackup.org/) suits you better when:

- **The second copy is somewhere you do not trust.** Mnemosynce does not encrypt the files it keeps; these two do.
- **You want to back up to cloud storage.** restic can; Mnemosynce needs a machine you reach over SSH, or a drive.
- **You have very large files that change a little each day**, such as the disk of a virtual machine. Mnemosynce keeps the whole file again for each change; these two keep only the parts that changed.

## How a backup works {#how-a-backup-works}

On the schedule you choose, such as every night, each of your tasks goes through the same steps. A task is one folder to back up.

<div class="backup-flow" markdown>

<div class="backup-step" markdown>
:lucide-folder-down:{ .backup-icon }

**Copy**{ .backup-name }

The files that are new or changed go into a folder with today's date: a *snapshot*.
</div>

<div class="backup-step" markdown>
:lucide-calendar-days:{ .backup-icon }

**Tidy up**{ .backup-name }

Old snapshots go. The last 7 days stay, then one per week, per month and per year.
</div>

<div class="backup-step" markdown>
:lucide-hard-drive-upload:{ .backup-icon }

**Second copy**{ .backup-name }

The snapshots go to the other machine or drive, the *remote store*.
</div>

<div class="backup-step" markdown>
:lucide-mail-check:{ .backup-icon }

**Report**{ .backup-name }

When all tasks are done, you hear how it went, every time or only when it failed.
</div>

</div>

How long each snapshot stays is in [the retention policy](user/retention.md), and when it runs in [the schedule](user/scheduling.md).

### Every day complete, without filling the drive {#every-day-complete}

Each folder holds all your files, and only what is new or changed takes space. A file that stayed the same is stored once, and shows in every folder.

<div class="snapshot-days">
  <div class="snapshot-day">
    <p class="snapshot-date">2027-03-01</p>
    <ul>
      <li class="is-stored">beach.jpg <span>new</span></li>
      <li class="is-stored">letter.odt <span>new</span></li>
      <li class="is-stored">taxes.ods <span>new</span></li>
    </ul>
    <p class="snapshot-space">Takes the space of 3 files</p>
  </div>
  <div class="snapshot-day">
    <p class="snapshot-date">2027-03-02</p>
    <ul>
      <li>beach.jpg <span>same</span></li>
      <li>letter.odt <span>same</span></li>
      <li class="is-stored">taxes.ods <span>changed</span></li>
    </ul>
    <p class="snapshot-space">Takes the space of 1 file</p>
  </div>
  <div class="snapshot-day">
    <p class="snapshot-date">2027-03-03</p>
    <ul>
      <li>beach.jpg <span>same</span></li>
      <li class="is-stored">forest.jpg <span>new</span></li>
      <li>letter.odt <span>same</span></li>
      <li>taxes.ods <span>same</span></li>
    </ul>
    <p class="snapshot-space">Takes the space of 1 file</p>
  </div>
</div>

Removing one day never harms another: a file stays as long as one folder still has it. [Where the space goes](user/space.md) shows what each snapshot really takes.

## Where to go from here {#next}

<div class="grid cards" markdown>

-   :lucide-user: **User guide**

    ---

    Install Mnemosynce, let the setup wizard take you to your first backup, and get files back.

    [:octicons-arrow-right-24: Get started](user/index.md)

-   :lucide-code: **Developer guide**

    ---

    How it is built, how to run it from the source, and how to work on it.

    [:octicons-arrow-right-24: Architecture overview](developer/index.md)

</div>
