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

### Mnemosynce, or restic or Borg? {#another-tool}

[restic](https://restic.net/) and [BorgBackup](https://www.borgbackup.org/) are good tools that made another choice: they keep your files in a format of their own. That gives them things Mnemosynce cannot do, and takes away others. What matters most to you?

| | Mnemosynce | restic and Borg |
|---|---|---|
| **Getting a file back** | Copy it from a folder, also without Mnemosynce | With the tool, and the password when the backup is encrypted |
| **Your other machines** | It fetches the files over SSH, with rsync | As a rule, the tool runs on each machine |
| **Setting it up and following it** | In the web UI that comes with it | On the command line; projects of others add a web UI, such as [Backrest](https://github.com/garethgeorge/backrest) for restic |
| **A second copy with someone else** | Not encrypted: only where you trust the place | Encrypted: restic always, Borg when you choose it |
| **Cloud storage** | No: a machine you reach over SSH, or a drive | restic can |
| **Large files that change a little each day**, such as the disk of a virtual machine | The whole file again for each change | Only the parts that changed |

- **Choose Mnemosynce** when you want to open your backups without any tool, and both copies stay on machines you trust.
- **Choose restic or Borg** when a copy goes somewhere you do not trust, or when space counts most.

## How a backup works {#how-a-backup-works}

On the schedule you choose, such as every night, Mnemosynce does this for each folder you want to keep:

<figure class="drawing-figure">
<svg class="drawing-parts" width="0" height="0" aria-hidden="true" focusable="false"><defs>
<linearGradient id="d-brand" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3f4bd1"/><stop offset="1" stop-color="#1fb8a6"/></linearGradient>
<marker id="d-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path class="d-head" d="M1 1l8 4-8 4z"/></marker>
<g id="d-laptop"><rect class="d-line" x="26" y="6" width="48" height="33" rx="4"/><path class="d-line" d="M16 45h68l-5 6H21z"/><path class="d-accent" d="M35 17h14M35 24h24"/><text class="d-name" x="50" y="68">Laptop</text><text class="d-path" x="50" y="84">documents</text></g>
<g id="d-server"><rect class="d-line" x="22" y="4" width="56" height="21" rx="4"/><rect class="d-line" x="22" y="30" width="56" height="21" rx="4"/><path class="d-accent" d="M31 14.5h.01M38 14.5h.01M31 40.5h.01M38 40.5h.01M56 14.5h13M56 40.5h13"/><text class="d-name" x="50" y="68">Server itself</text><text class="d-path" x="50" y="84">photos</text></g>
<g id="d-pi"><rect class="d-line" x="22" y="8" width="56" height="42" rx="5"/><rect class="d-line" x="39" y="23" width="18" height="15" rx="2"/><path class="d-accent" d="M30 15h.01M36 15h.01M42 15h.01M48 15h.01M54 15h.01M60 15h.01M71 24v6M71 36v6"/><text class="d-name" x="50" y="68">Raspberry Pi</text><text class="d-path" x="50" y="84">home assistant</text></g>
<g id="d-store"><rect class="d-card d-card-main" x="1" y="1" width="208" height="294" rx="14"/><text class="d-title" x="24" y="30">Your server</text><text class="d-sub" x="24" y="48">the older, the fewer folders</text><g transform="translate(24 71)"><path class="d-folder d-folder-0" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(0 2)"/><text class="d-row" x="44" y="11">One per day</text><text class="d-sub" x="44" y="28">the last 7 days</text></g><g transform="translate(24 126)"><path class="d-folder d-folder-1" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(0 2)"/><text class="d-row" x="44" y="11">One per week</text><text class="d-sub" x="44" y="28">the last month</text></g><g transform="translate(24 181)"><path class="d-folder d-folder-2" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(0 2)"/><text class="d-row" x="44" y="11">One per month</text><text class="d-sub" x="44" y="28">the last year</text></g><g transform="translate(24 236)"><path class="d-folder d-folder-3" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(0 2)"/><text class="d-row" x="44" y="11">One per year</text><text class="d-sub" x="44" y="28">the last 5 years</text></g><circle class="d-badge" cx="186" cy="264" r="12"/><text class="d-number" x="186" y="268.5">2</text></g>
<g id="d-remote"><rect class="d-card" x="1" y="1" width="168" height="176" rx="14"/><text class="d-title" x="20" y="30">Second copy</text><text class="d-sub" x="20" y="48">another machine or drive</text><g transform="translate(38 66) scale(1.5)"><path class="d-folder d-folder-3" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(30 0)"/><path class="d-folder d-folder-1" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(15 5)"/><path class="d-folder d-folder-0" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z" transform="translate(0 10)"/></g><rect class="d-line" x="24" y="130" width="122" height="28" rx="6"/><path class="d-accent" d="M38 144h.01M48 144h.01M96 144h36"/></g>
<g id="d-report"><rect class="d-card" x="1" y="1" width="168" height="78" rx="14"/><rect class="d-line" x="20" y="24" width="44" height="31" rx="4"/><path class="d-line" d="M21 27l21 16 21-16"/><circle class="d-good" cx="64" cy="54" r="10"/><path class="d-tick" d="M59.5 54l3 3.200 6-6.400"/><text class="d-title" x="86" y="37">Report</text><text class="d-sub" x="86" y="55">all went well</text></g>
</defs></svg>
<svg class="drawing drawing-wide" viewBox="0 0 760 310" role="img" aria-label="Files from a laptop, this server and a Raspberry Pi are copied to your server, into a folder for each day. The older, the fewer folders stay: one per day for the last 7 days, one per week for the last month, one per month for the last year and one per year for the last 5 years. The folders are copied to another machine or drive, and you get a report.">
<path class="d-flow" d="M104 38C190 38 170 144 262 144"/><path class="d-flow" d="M104 144C170 144 190 144 262 144"/><path class="d-flow" d="M104 250C190 250 170 144 262 144" /><path class="d-flow" d="M480 110H580"/><path class="d-flow d-message" d="M480 252H580"/>
<use href="#d-laptop" x="0" y="6"/><use href="#d-server" x="0" y="110"/><use href="#d-pi" x="0" y="214"/><use href="#d-store" x="270" y="6"/><use href="#d-remote" x="589" y="6"/><use href="#d-report" x="589" y="212"/>
<circle class="d-badge" cx="206" cy="144" r="12"/><text class="d-number" x="206" y="148.5">1</text><circle class="d-badge" cx="530" cy="110" r="12"/><text class="d-number" x="530" y="114.5">3</text><circle class="d-badge" cx="530" cy="252" r="12"/><text class="d-number" x="530" y="256.5">4</text></svg>
<svg class="drawing drawing-tall" viewBox="0 0 340 796" role="img" aria-label="Files from a laptop, this server and a Raspberry Pi are copied to your server, into a folder for each day. The older, the fewer folders stay: one per day for the last 7 days, one per week for the last month, one per month for the last year and one per year for the last 5 years. The folders are copied to another machine or drive, and you get a report.">
<path class="d-flow" d="M50 98C50 130 170 116 170 154"/><path class="d-flow" d="M170 98V154"/><path class="d-flow" d="M290 98C290 130 170 116 170 154"/><path class="d-flow" d="M130 458C130 480 86 480 86 508"/><path class="d-flow d-message" d="M250 458V696"/>
<use href="#d-laptop" x="0" y="4"/><use href="#d-server" x="120" y="4"/><use href="#d-pi" x="240" y="4"/><use href="#d-store" x="65" y="162"/><use href="#d-remote" x="1" y="516"/><use href="#d-report" x="169" y="706"/>
<circle class="d-badge" cx="170" cy="124" r="12"/><text class="d-number" x="170" y="128.5">1</text><circle class="d-badge" cx="107" cy="481" r="12"/><text class="d-number" x="107" y="485.5">3</text><circle class="d-badge" cx="250" cy="590" r="12"/><text class="d-number" x="250" y="594.5">4</text></svg>
</figure>

1. **Copy.** What is new or changed goes into a folder with today's date: a *snapshot*.
2. **Tidy up.** You rarely know to the day what you need from long ago, so the older, the fewer snapshots stay: one per day for a week, then one per week, per month and per year. See [the retention policy](user/retention.md).
3. **Second copy.** The snapshots go to the *remote store*: another machine, or a second drive.
4. **Report.** You hear how it went, after every run or only when something failed.

### Every day complete, without filling the drive {#every-day-complete}

Each day has a folder with all your files. A file that stays the same is on the drive only once: one bar below, through every folder that has it.

<div class="timeline" role="img" aria-label="A timeline of five days. On Monday three files are stored: beach.jpg, taxes.ods and letter.odt. beach.jpg does not change, is stored once, and is in the folder of all five days. taxes.ods changes on Tuesday and on Thursday, and is stored again each time. forest.jpg is new on Wednesday. letter.odt is deleted by mistake on Thursday, and is still in the folders of Monday to Wednesday. New on the drive: three files on Monday, one on Tuesday, Wednesday and Thursday, and nothing on Friday.">
<span class="t-column" style="grid-column:1"></span><span class="t-day" style="grid-column:1"><svg viewBox="0 0 30 22"><path class="d-folder" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z"/></svg>Mon</span><span class="t-column" style="grid-column:2"></span><span class="t-day" style="grid-column:2"><svg viewBox="0 0 30 22"><path class="d-folder" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z"/></svg>Tue</span><span class="t-column" style="grid-column:3"></span><span class="t-day" style="grid-column:3"><svg viewBox="0 0 30 22"><path class="d-folder" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z"/></svg>Wed</span><span class="t-column" style="grid-column:4"></span><span class="t-day" style="grid-column:4"><svg viewBox="0 0 30 22"><path class="d-folder" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z"/></svg>Thu</span><span class="t-column" style="grid-column:5"></span><span class="t-day" style="grid-column:5"><svg viewBox="0 0 30 22"><path class="d-folder" d="M0 4a3 3 0 0 1 3-3h7l4 4h13a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H3a3 3 0 0 1-3-3z"/></svg>Fri</span>
<span class="t-file" style="grid-area:2/1/auto/-1">beach.jpg</span><span class="t-bar" style="grid-area:3/1/auto/span 5">never changed: stored once</span>
<span class="t-file" style="grid-area:4/1/auto/-1">taxes.ods</span><span class="t-bar" style="grid-area:5/1/auto/span 1">original</span><span class="t-bar" style="grid-area:5/2/auto/span 2">changed</span><span class="t-bar" style="grid-area:5/4/auto/span 2">changed again</span>
<span class="t-file" style="grid-area:6/3/auto/-1">forest.jpg</span><span class="t-bar" style="grid-area:7/3/auto/span 3">new on Wednesday</span>
<span class="t-file" style="grid-area:8/1/auto/-1">letter.odt</span><span class="t-bar" style="grid-area:9/1/auto/span 3">you can still get it back</span><span class="t-bar t-gone" style="grid-area:9/4/auto/span 2">deleted by mistake</span>
<span class="t-label" style="grid-area:10/1/auto/-1">New on the drive</span>
<span class="t-new" style="grid-area:11/1"><b>3</b> files</span><span class="t-new" style="grid-area:11/2"><b>1</b> file</span><span class="t-new" style="grid-area:11/3"><b>1</b> file</span><span class="t-new" style="grid-area:11/4"><b>1</b> file</span><span class="t-new" style="grid-area:11/5"><b>nothing</b> </span>
</div>

Removing one day never harms another: a file stays as long as one folder still has it. [Where the space goes](user/space.md) shows what each day really takes.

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
