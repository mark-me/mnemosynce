---
icon: lucide/history
---

# Changelog

All notable changes to Mnemosynce are documented here. We follow [Semantic Versioning](https://semver.org/) and the spirit of [Keep a Changelog](https://keepachangelog.com/). A release that changes something [that stays stable](../user/updating.md#what-stays-stable) says so first, under **⚠️ Update notes**, with what to do.

## 📦 v1.12.0 {#v1120}

<span class="md-tag">Release</span>

**🗓️** 2026-12-28

The parts kept apart. A small release for the code, without new features: what each part of Mnemosynce may use of the others is now written down and tested, so the next features have a firm place to go. You notice one thing, a list that is now complete. An update asks nothing of you.

### 🩹 Fixed

- After a move to another server, the page that lists what an export does not hold left out `TRUSTED_PROXIES` and `DOCS_URL`, and the page about the copy of the settings `DOCS_URL` ([#467](https://github.com/mark-me/mnemosynce/issues/467))

## 📦 v1.11.0 {#v1110}

<span class="md-tag">Release</span>

**🗓️** 2026-12-27

Ready for the day it goes wrong. What a new server needs can be on the remote store before the old one is gone, and Mnemosynce shows each month that things really come back. An update asks nothing of you: the restore is tried by itself after the monthly check. The copy of the settings starts when you choose a recovery password; until then the dashboard says that there is none, unless you say that you want no copy.

### ✨ Added

- **A copy of the settings on the remote store**: an encrypted copy of the configuration, the SSH keys and the run history, made after each backup and each change of the configuration, for when the server is lost. You choose a recovery password on the page *Move to another server*, which also says what to keep outside the server. The dashboard says when there is no copy or an old one; [the guide](../user/docker.md#a-copy-on-the-remote-store) has the rest ([#344](https://github.com/mark-me/mnemosynce/issues/344))
- **A restore is tried each month**: after the monthly check, Mnemosynce fetches a few files of each task from the remote store and compares them, has SQLite check the databases among the files, and opens the copy of the settings. Nothing is changed. The dashboard says when a restore was last tried and that it works; a failure is emailed at once. **Try a restore now**, on the Snapshots page of a task, does it when you want. `monthly_check: false` switches off the trial as well; [the guide](../user/checking.md#trying-a-restore) says what is tried ([#345](https://github.com/mark-me/mnemosynce/issues/345))

## 📦 v1.10.0 {#v1100}

<span class="md-tag">Release</span>

**🗓️** 2026-12-27

Back from the second copy. The remote store is there for the day the local one is gone, but taking something from it needed a command line. Now you look in it, download from it and put files back where they came from in the web UI, also when the drive of the local store is not mounted. An update asks nothing of you: it uses the login and the key of the sync.

### ✨ Added

- **Look on the remote store**: the snapshots of the second copy and their folders open in the web UI, from the Snapshots page and the space page of a task, also when the drive of the local store is not mounted. A file downloads as it is and a folder as a zip, without needing room on this server. It connects only when you choose it, and says why when it cannot ([#341](https://github.com/mark-me/mnemosynce/issues/341))
- **Restore from the remote store**: a file or folder of the second copy goes back to where it came from in the web UI, also when the local store cannot be used. Everything is fetched to this server first, so when the connection drops nothing at the source has changed, and until then you can stop it. The page says how much room that takes and how much there is ([#342](https://github.com/mark-me/mnemosynce/issues/342))

### 🩹 Fixed

- A folder of a snapshot with a file name that is not UTF-8, such as of an old camera, did not open and did not download; nor did a file with a line break in its name. Finding a file and comparing two snapshots broke off at such a name ([#341](https://github.com/mark-me/mnemosynce/issues/341), [#430](https://github.com/mark-me/mnemosynce/issues/430))

## 📦 v1.9.0 {#v190}

<span class="md-tag">Release</span>

**🗓️** 2026-12-27

Choose what is kept. How long snapshots stay was the same for everything; now you decide it, for all tasks and per task, and you pin the snapshots that matter. Mnemosynce also names the large files that take space again every day. An update asks nothing of you: without a choice of yours, the same snapshots stay as before. If you go back to an older version later, read first what it does with your own numbers and your pins, below.

### ✨ Added

- **Choose what is kept**: how many days, weeks, months and years of snapshots stay, for all tasks on the General page and for one in the task form, under *More settings*, or as `retention` in the configuration. Without it nothing changes. The Snapshots page and *Where the space goes* follow the numbers of the task. A version before this one ignores the setting and keeps by the default numbers: see [the guide](../user/retention.md#your-own-numbers) before you go back ([#336](https://github.com/mark-me/mnemosynce/issues/336))
- **A save that keeps less asks first**: it names, per task, the snapshots that the next backup would remove from both stores, and saves nothing until you confirm it. The YAML editor and putting an earlier version back ask it too ([#337](https://github.com/mark-me/mnemosynce/issues/337))
- **Pin a snapshot**: it stays in both stores until you unpin it, whatever the retention says, with a note if you like. While the snapshot of today is pinned, the task makes no other backup that day. A version before this one does not know pins and removes such a snapshot: see [the guide](../user/retention.md#pin-a-snapshot) before you go back ([#335](https://github.com/mark-me/mnemosynce/issues/335))
- **Large files that keep changing**, such as the disk of a virtual machine, are named in the task form, the setup wizard, on the Tasks page and on the space page of a task, with what their copies take. You choose per file: leave it out, or keep it and not be asked again. The [guide](../user/large-files.md) has what else you can do ([#381](https://github.com/mark-me/mnemosynce/issues/381))
- **Help with translations**: a [guide for translators](../developer/translating.md) for whoever speaks another language, without knowledge of programming, a form to propose one, and `CONTRIBUTING.md`. A language that is not complete shows the rest in English ([#377](https://github.com/mark-me/mnemosynce/issues/377))

### 🩹 Fixed

- A store or an SQLite database in the source, with a `]` or a backslash in its name but no `*`, `?` or `[`, was not left out of the backup ([#381](https://github.com/mark-me/mnemosynce/issues/381))

## 📦 v1.8.0 {#v180}

<span class="md-tag">Release</span>

**🗓️** 2026-12-27

In your language. The emails and notifications can be in Dutch now, as the web UI could already, and one page shows what Mnemosynce is doing and what it did. An update asks nothing of you: what is sent stays in English until you choose another language, and old addresses lead to the new page.

### ✨ Added

- **Language of emails and notifications**, on the General page and in the setup wizard, or `language` in the configuration: English or Dutch. Every email and every notification is in it, from the web UI and from the command line. Without the setting they stay in English ([#356](https://github.com/mark-me/mnemosynce/issues/356), [#357](https://github.com/mark-me/mnemosynce/issues/357), [#358](https://github.com/mark-me/mnemosynce/issues/358))

### 🔄 Changed

- The emails say *1 day* and *1 run* where they said *1 days* and *all 1 runs*, and a typing error in the report is gone ([#357](https://github.com/mark-me/mnemosynce/issues/357), [#358](https://github.com/mark-me/mnemosynce/issues/358))
- One page, **Activity**, takes the place of *Progress* and *History*. What runs now is at the top, with its steps, how far it is and **Stop**, and every run before it below. A run that ends goes into the history without reloading the page. The log is folded: click it to follow the run line by line. The old addresses lead to the new page, with the task you had chosen ([#373](https://github.com/mark-me/mnemosynce/issues/373))

### 🩹 Fixed

- The report after a run shows its table in every mail program that can show HTML, and its logs as attachments. Its parts were in the wrong order, so some programs could show the plain text instead ([#394](https://github.com/mark-me/mnemosynce/issues/394))

## 📦 v1.7.0 {#v170}

<span class="md-tag">Release</span>

**🗓️** 2026-12-27

Calmer settings. What belongs together is on one page, and what you rarely set is out of the way: each machine has one card for its key, its host key and its test, the forms are shorter, and the menu follows what you do. An update asks nothing of you: your settings and keys stay as they are, and old addresses lead to the new pages.

### 🔄 Changed

- **Settings → Machines** takes the place of *SSH Keys* and *Connections*. Each machine has a card with its key, its host key and its test, that says which of them is still missing and lets you do it there; a machine that is ready is one line. **Make a key for it** makes a key for any machine, tied to it, as it did for the remote store. The keys, their hosts and the trusted host keys stay as they are, and the old addresses lead to the new page ([#354](https://github.com/mark-me/mnemosynce/issues/354))
- *Where the space goes* shows one store at a time: you choose the local or the remote store at the top of the page, instead of finding the remote one below the first table. A mark on the choice says when something could not be counted on the remote store, and the dashboard's card of that store links to its figures ([#348](https://github.com/mark-me/mnemosynce/issues/348))
- The setup wizard has one step for the machines, with the same cards as the Machines page, instead of one for the keys and one for the connections. That leaves four steps, or three when nothing is on another machine. A setup that is halfway goes on where it was ([#355](https://github.com/mark-me/mnemosynce/issues/355))
- The menu follows what you do. **History** is in it, and **Schedule** is under *Settings*, with General, Tasks and Machines. The file with all settings is apart there, for advanced users, as **Configuration file (YAML)** instead of *Configuration*, and its page says that the other pages write it for you. **Earlier settings**, to go back to a version from before a change, has its own place too. Every address stays the same ([#372](https://github.com/mark-me/mnemosynce/issues/372))
- The forms for a task and the general settings are shorter. **More settings** holds what you rarely set: the speed limit, when a task is late, the warning before the store is full and the monthly check. It is folded, names what is set in it, and opens by itself when something in it is wrong. The explanations are one short line each, and in the task form the names of the fields are beside them ([#349](https://github.com/mark-me/mnemosynce/issues/349))
- Planning the backups and running them are two modules in the code. You notice it only in the log, where a warning or error about a run names the module `runs` instead of `scheduler` ([#346](https://github.com/mark-me/mnemosynce/issues/346))
- The test email and the test notification are on the **General** page, next to the settings they test, instead of on the Connections page. They also work while the configuration has a mistake ([#353](https://github.com/mark-me/mnemosynce/issues/353))

### 🩹 Fixed

- A check that you stop shows as *Stopped* on the progress view and the dashboard, as a backup does, and the monthly check says how many tasks it checked. It showed as *Failed*. A check that found a fault before you stopped it still does ([#365](https://github.com/mark-me/mnemosynce/issues/365))
- A key that is mounted into the container, such as one from sops-nix, counts as an SSH key in the setup checklist on the dashboard and in the setup wizard. With only such a key, the checklist kept saying that the key was missing ([#367](https://github.com/mark-me/mnemosynce/issues/367))
- **Stop** ends the monthly check at any moment. When it came just between two tasks, the page said that the run had ended, and the check went on with the next task ([#361](https://github.com/mark-me/mnemosynce/issues/361))

## 📦 v1.6.0 {#v160}

<span class="md-tag">Release</span>

**🗓️** 2026-12-26

No database forgotten. A copy of a running database looks like a backup, and may not be one. Mnemosynce now sees that a database or an app is in a source, and proposes what to do. After the update, click **Look for databases** on the Tasks page to look in the tasks you have. An update asks nothing of you: your tasks stay as they are until you change them.

### ✨ Added

- A task can make more than one dump before its backup: `before_backup` takes a list of databases and commands, and the task form has **Add another** and **Remove**. They run one after the other, and the first that fails stops the backup and is named in the history, the report and the log. Two dumps that would get the same file are refused. One command or database works as before; a version before this one refuses a list ([#322](https://github.com/mark-me/mnemosynce/issues/322))
- The task form looks for databases and apps in the source, as a copy of their files while they run may not work after a restore. It names each one, with its container, and **Use this** fills in the dump and what to leave out. Nothing is saved until you save the task ([#325](https://github.com/mark-me/mnemosynce/issues/325))
- The setup wizard does this too: at the Tasks step for a folder on this server, and at the Connections step for one on another machine, once its test has passed, with a link to the task and back ([#326](https://github.com/mark-me/mnemosynce/issues/326))
- **Look for databases**, on the Tasks page, looks in the source of every task you have already, and names per task what it found. It looks only when you click, and can be stopped ([#327](https://github.com/mark-me/mnemosynce/issues/327))

### 🔄 Changed

- The dump settings for `mariadb` also take a container that has its user, password and database as `MYSQL_USER` and so on, as MariaDB's image does. The dump of such a container failed ([#325](https://github.com/mark-me/mnemosynce/issues/325))
- A list that changes in the task form, such as the excludes, keeps the comments at the items you did not change ([#322](https://github.com/mark-me/mnemosynce/issues/322))

### 🩹 Fixed

- The field for a command before the backup, on the task form, has its label for a screen reader; a click on the label chose *A command* instead ([#322](https://github.com/mark-me/mnemosynce/issues/322))

## 📦 v1.5.0 {#v150}

<span class="md-tag">Release</span>

**🗓️** 2026-12-26

Calmer inside and out. The dashboard says at the top how things are now, the Schedule and Snapshots pages have fewer buttons and cards, and each page has one main button. Inside, the code has one place for each thing it does, which brought most of the fixes below to light. How backups are made and kept stays the same, and an update asks nothing of you.

### ✨ Added

- The numbers above the history can start again: **Count again from now**, for all tasks or for one, leaves failures from long ago out of the success rate. No backup is deleted, and **Count every backup** counts them all again ([#307](https://github.com/mark-me/mnemosynce/issues/307))

### 🔄 Changed

- The SSH keys step of the setup wizard says what a key's name can have, and links to how to copy a key to another machine, as the SSH keys page does ([#288](https://github.com/mark-me/mnemosynce/issues/288))
- When reports are emailed, and the day and time of the weekly summary, is set on the General page, next to the email addresses, with one save for all of it. It was on the Schedule page, which now links to it. The choice you made stays, and the configuration file does not change ([#290](https://github.com/mark-me/mnemosynce/issues/290))
- The Schedule page has every task once, in one table: its schedule, whether that is the global one or its own, and its next run. A task that is not scheduled is there too. **Edit** opens the task form at the schedule, and a save there leads back; the card per task is gone. **Run now** is at the top of the page, and cron expressions are explained in the guide, linked next to the field ([#291](https://github.com/mark-me/mnemosynce/issues/291))
- The dashboard says how things are now. One line at the top tells whether every task has a good backup, or which ones need a look, and when the next backup is. The table has the last result of each task, also on a phone, and a recent run that went well takes one line. The number of runs and the success rate, which counted every run since the installation, are at the top of the history, for all tasks or one ([#278](https://github.com/mark-me/mnemosynce/issues/278))
- The snapshots of a task start higher on their page, and each has one menu: check it against the remote store or the source, or download it as a zip. Finding a file is one line, and comparing two snapshots is folded until you open it. On a phone the menu stays in sight ([#279](https://github.com/mark-me/mnemosynce/issues/279))
- A page has at most one filled button: what you most likely came to do. The others are outlined in grey, red is for what removes or replaces something and for stopping a backup, and yellow is for going on after a warning. What the buttons do, their texts and their places stay the same ([#280](https://github.com/mark-me/mnemosynce/issues/280))
- The code has one place for each thing it does, such as reading and saving the configuration, or telling whether a folder is on another machine. You notice it only in the fixes below ([#276](https://github.com/mark-me/mnemosynce/issues/276))

### 🩹 Fixed

- A folder on this server with an `@` and later a `:` in its path, such as `/srv/me@home: photos`, is backed up again as what it is. The backup took it for a folder on another machine, and failed ([#281](https://github.com/mark-me/mnemosynce/issues/281))
- A login whose user has an `@` or a space in it, such as `me@company@pc` or `Jo Doe@pc`, is the same everywhere. The backup took it, while the forms showed a user with a space as a folder on this server, and the host key and the SSH key were looked up for the wrong machine when the user had an `@` ([#285](https://github.com/mark-me/mnemosynce/issues/285))
- The Connections page and the setup wizard check the user and the host before they use them to test a connection, trust a host key, install a key or make a folder. A value that started with a dash could be read as an option of the SSH command; a mistyped one now gets a message that says what is wrong ([#282](https://github.com/mark-me/mnemosynce/issues/282))
- Installing a key on another machine puts it on a line of its own, also when the last line of `~/.ssh/authorized_keys` there has no line end. It became part of the key before it, so the page said the key was added while a login with it was refused. If that happened to you, install the key again ([#293](https://github.com/mark-me/mnemosynce/issues/293))
- A folder on another machine can start with `~`, for the home folder of the login, such as `me@pc:~/photos`. As a source the task failed, and as the remote store the sync did, leaving a folder that is really named `~` in the home folder there; you can remove that one, once you have seen that it holds nothing you need ([#294](https://github.com/mark-me/mnemosynce/issues/294))
- A source or remote store with a dash in front of its user or host, such as `-x@pc:/folder`, is refused with a message that says so, before anything runs; so is a folder on this server that starts with a dash. SSH and rsync could read it as an option, so it never worked. The other tasks go on, and with such a remote store only the sync does not run. A restore and a check refuse it too ([#298](https://github.com/mark-me/mnemosynce/issues/298))
- A configuration file that is not UTF-8, or has a date that does not exist, no longer makes nearly every page of the web UI fail with a server error. The same goes for a file that Mnemosynce may not read, on the pages that show or change it. The wizard and the General page say what is wrong, and nothing is written over a file that cannot be read ([#286](https://github.com/mark-me/mnemosynce/issues/286))
- A configuration that the editor refuses is no longer put in the session cookie of the browser, where nothing used it. It can hold a password, and that cookie is signed, not encrypted ([#287](https://github.com/mark-me/mnemosynce/issues/287))
- When the setup wizard's editor refuses what you save, you stay in the wizard, with what you typed and what is wrong. You got the ordinary Configuration page, and a save from there did not lead back to the wizard ([#304](https://github.com/mark-me/mnemosynce/issues/304))
- The Schedule step of the setup wizard shows the schedule you saved, whether it is on, and its next run. It said that no schedule was set, also right after you saved one ([#311](https://github.com/mark-me/mnemosynce/issues/311))
- The recent runs on the dashboard show the steps after one that failed as skipped, in grey, so the red one is where it went wrong. They were all red, as if each had failed. The steps a run did not reach before it was interrupted are grey too ([#283](https://github.com/mark-me/mnemosynce/issues/283))
- The bar at the top of the setup wizard marks the step you are on, and shows of the others whether they are done. It marked the first step that was not done, also when you were on another ([#318](https://github.com/mark-me/mnemosynce/issues/318))

## 📦 v1.4.0 {#v140}

<span class="md-tag">Release</span>

**🗓️** 2026-12-26

Settings without YAML. A new installation is set up with forms, from the first page to the first backup, and the settings for every task have a page of their own. The YAML editor stays for whoever likes it, and the forms leave the comments in the file alone. An update asks nothing of you.

### ✨ Added

- **A form for the general settings.** The new **General** page under Settings has the local and the remote store, the email addresses, the warning for a store that fills up, the bandwidth limit for every task and the monthly check, so these no longer take YAML. It checks as you type, says what a changed store means for the snapshots before it is saved, keeps the comments in the file, and shows which mail server and notification service are set, with a link to their test. See [the General page](../user/configuration.md#the-general-page) ([#250](https://github.com/mark-me/mnemosynce/issues/250))
- **The setup wizard has forms instead of a file to change.** Its first step asks for the local and the remote store and the email addresses, its second for the tasks: a name, the folder to back up and what to leave out. They write the configuration with a comment per part. Whoever has a configuration already, or prefers to write it, chooses *Write the YAML yourself*. See [first-time setup](../user/setup-wizard.md#step-1-stores-and-email) ([#256](https://github.com/mark-me/mnemosynce/issues/256), [#257](https://github.com/mark-me/mnemosynce/issues/257))

### 🔄 Changed

- The setup can no longer be finished without a task: there would be nothing to back up. A setup that is finished already stays so ([#256](https://github.com/mark-me/mnemosynce/issues/256))

### 🩹 Fixed

- Saving on the Schedule page wrote the whole configuration file again: the comments in it were gone, and saving a schedule put the settings in alphabetical order. A file that was not valid YAML at that moment was left with only the schedule. Only the lines of the schedule or the email settings change now, and a file with a mistake stays as it is, with a message that says on which line it is ([#261](https://github.com/mark-me/mnemosynce/issues/261))
- The task form could lose a comment in the configuration file: the one above the next task, when a task was deleted or its last field was emptied ([#262](https://github.com/mark-me/mnemosynce/issues/262))
- The task form refused a task named `no`, `on` or `1:30`, and asked for quotes that a form has no place for ([#263](https://github.com/mark-me/mnemosynce/issues/263))

## 📦 v1.3.1 {#v131}

<span class="md-tag">Release</span>

**🗓️** 2026-12-26

A hotfix: backups go to the remote store again when the connection to it is slow. Update when your remote store is on another machine. An update asks nothing of you.

### 🩹 Fixed

- When an SSH connection to the remote store took more than half a second, the sync failed with "Cannot send input after starting communication", and nothing went to the remote store. The snapshots in the local store were made as usual. After the update, the next backup sends the snapshots that the remote store misses. This went wrong before the sync since v1.2.3, and while the space on the remote store was counted since v1.1.0 ([#265](https://github.com/mark-me/mnemosynce/issues/265))

## 📦 v1.3.0 {#v130}

<span class="md-tag">Release</span>

**🗓️** 2026-12-25

Backups that say what went wrong, and go on where they can. A mistake or an error in one task no longer stops the others, a failed step gives its reason in the history and the report, and a configuration that cannot be used is told at once.

### ⚠️ Update notes

- A task whose source is a store itself, or the folder of its own snapshots, is refused from now on, and fails with that as its reason. Each of its backups held the ones before it. Set `dir_source` to the folder with your own files. Every other configuration keeps working as it is

### 🩹 Fixed

- A mistake in `backup_config.yml` itself, such as one that made it no valid YAML, stopped every backup, and nobody was told until the backups were late. You now get a notification at once, and an email when the addresses can still be read, once a day at most. It is also checked when Mnemosynce starts. Two tasks of the same name, or a task without a name, no longer stop the other tasks ([#244](https://github.com/mark-me/mnemosynce/issues/244))
- Two installations of Mnemosynce on one machine, without Docker, blocked each other's backup of a task with the same name when they ran at the same time. Each now has a lock per folder of a task in its store ([#226](https://github.com/mark-me/mnemosynce/issues/226))
- With an apostrophe in the name of a task or in the path of the local store, such as `mark's docs`, the retention failed, so old snapshots stayed and nothing went to the remote store ([#235](https://github.com/mark-me/mnemosynce/issues/235))
- Task settings that cannot work were taken. `excludes: tmp`, as one text, left out everything named `t`, `m` or `p`: it now leaves out `tmp`. A store that lies in the source, such as `/srv/backups` in `/srv`, was copied into each new snapshot and grew ever faster: a backup now leaves it out by itself, also when Docker mounts the two under different paths. Refused, with what to do, are a name that is a number or has a slash, an item of `excludes` that is empty or a number, and a source that is the folder where the snapshots go ([#234](https://github.com/mark-me/mnemosynce/issues/234), [#245](https://github.com/mark-me/mnemosynce/issues/245))
- A wrong setting of one task, such as in its `before_backup`, kept every task from running, and nobody was told. Now only that task fails, with what is wrong as its reason ([#234](https://github.com/mark-me/mnemosynce/issues/234))
- An unexpected error in one task ended the whole run: the tasks after it had no backup, and nobody was told. Such a task now fails with the error as its reason, the others run, and the report and the notification tell it as any failed run. Output of a `before_backup` command that is not UTF-8 is no error any more ([#233](https://github.com/mark-me/mnemosynce/issues/233))
- The ready-made SQLite dump succeeded with an empty database when there was none at `file`, such as after a mistake in the path, and left an empty file there. The backup now fails and says that there is no database. Does your own `before_backup` command use `sqlite3`, then add the `test -s` of the [recipe](../user/databases/sqlite.md) ([#232](https://github.com/mark-me/mnemosynce/issues/232))
- A file that disappeared from the source while the backup ran made the whole backup fail, without a snapshot that day. The snapshot is now made without that file, and `backup.log` in the folder of the task names it ([#231](https://github.com/mark-me/mnemosynce/issues/231))
- When a backup or the retention failed, neither the history nor the report by email said why, and the log of the step was not attached. Both now give the reason, such as the file that could not be read, and the report has the log. The same goes for a sync, a `before_backup` command and the counting of the space ([#230](https://github.com/mark-me/mnemosynce/issues/230))
- The history marked a step that ran and failed as *Skipped* when it had a reason, such as a source without files. It is now *Failed*, and so is a restore or a check that failed ([#230](https://github.com/mark-me/mnemosynce/issues/230))

## 📦 v1.2.4 {#v124}

<span class="md-tag">Release</span>

**🗓️** 2026-12-25

A hotfix: a source on a drive that is not mounted no longer replaces a good snapshot by an empty one. Update when one of your sources is on a drive of its own. An update asks nothing of you.

### 🩹 Fixed

- When the source of a task was empty, such as when its drive was not mounted, the backup made an empty snapshot and said that it succeeded. A snapshot made earlier that day was replaced, on the remote store too. Mnemosynce now makes no snapshot of a source without files while the newest snapshot has files: the run fails and says that the drive may not be mounted, and the dashboard warns. Did you empty the source yourself, then one click there accepts it. A task whose newest snapshot is empty already is not noticed: look at that snapshot once. See [a source without files](../user/monitoring.md#source-empty) ([#229](https://github.com/mark-me/mnemosynce/issues/229))
- The dashboard's warning that the drive of a store may not be mounted ran off the screen of a phone when the path was long

## 📦 v1.2.3 {#v123}

<span class="md-tag">Release</span>

**🗓️** 2026-12-25

A hotfix: a backup no longer goes to the system drive when the drive of a store is not mounted. Update when one of your stores is on a drive of its own. An update asks nothing of you.

### 🩹 Fixed

- When the drive of the local or the remote store was not mounted, such as after a restart, the backup went to the system drive, and said that it succeeded. Mnemosynce now leaves a small file, `.mnemosynce-store`, in each store. When it is missing in a store that was used before, nothing is written there: the run fails and says that the drive may not be mounted, and the dashboard warns. Did you replace or empty the store yourself, then one click there accepts it. See [a drive that is not mounted](../user/monitoring.md#drive-not-mounted) ([#223](https://github.com/mark-me/mnemosynce/issues/223))

## 📦 v1.2.2 {#v122}

<span class="md-tag">Release</span>

**🗓️** 2026-12-25

A backup to an empty local store no longer removes the older snapshots from the remote store, and the web UI speaks in plain words. Update before you replace the drive of the local store, and when that drive may not be mounted after a restart. An update asks nothing of you.

### 🩹 Fixed

- When the local store was new or empty, because its drive was replaced or not mounted, the first backup removed every older snapshot of the task from the remote store, which could hold the only copy, and said that it succeeded. The sync now only removes a snapshot that this local store sent itself and that its retention removed. Older snapshots stay on the remote store until you remove them. See [restoring from the remote store](../user/restoring.md#restoring-from-the-remote-store) ([#222](https://github.com/mark-me/mnemosynce/issues/222))

### 🔄 Changed

- The web UI says in plain words what it said in developer's words, in English and in Dutch, with the same words as the user guide. On the Schedule page a task has its *own schedule* or follows the *global schedule*, instead of *override* and *inherits global*; *Revert* in the configuration editor is *Discard changes*; and the messages about connections, keys and the configuration say what to do. Nothing works differently, and the settings in the configuration keep their names

## 📦 v1.2.1 {#v121}

<span class="md-tag">Release</span>

**🗓️** 2026-12-25

A hotfix: a server whose clock is wrong no longer loses snapshots. Update when your server may start with the wrong time, such as one without a clock battery. An update asks nothing of you.

### 🩹 Fixed

- A backup that ran while the server's clock was wrong could remove snapshots that should stay, on the local and the remote store: with a clock that was years off, all of them but the newest. A snapshot dated after today now always stays. When there is more than a year between two of the newest snapshots, the retention removes nothing and the sync does not run, and the run fails and says why. See [when the clock is wrong](../user/retention.md#wrong-clock) ([#217](https://github.com/mark-me/mnemosynce/issues/217))

## 📦 v1.2.0 {#v120}

<span class="md-tag">Release</span>

**🗓️** 2026-12-25

A web UI for everyone in the house: it works with a keyboard alone, with a screen reader and by touch, and it is there in Dutch next to English. An update asks nothing of you. With a browser set to Dutch the web UI is in Dutch from now on; choose English in the menu to keep it as it was.

### ✨ Added

- The web UI works with a keyboard alone, with a screen reader and by touch, on every page, the setup wizard and the login included: a link past the menu, a ring around where you are, a name for every button and field, and a screen reader that hears the steps of a running backup and the result of a test, not every line of the log. What showed only on hover is on the page itself, or also shows with the keyboard and on a tap. See [with a keyboard, a screen reader or a phone](../user/index.md#for-everyone) ([#193](https://github.com/mark-me/mnemosynce/issues/193))
- The web UI in Dutch, next to English: in the language of your browser, or the one you choose in the menu. Every page is translated, the setup wizard and what is said when a setting is wrong included. What was written down in English earlier, such as why a step failed, shows in Dutch too. The documentation, the emails, the notifications and the log stay in English. See [in your language](../user/index.md#language) ([#194](https://github.com/mark-me/mnemosynce/issues/194))

### 🔄 Changed

- Texts, links and outlined buttons have more contrast, in the light and the dark theme ([#193](https://github.com/mark-me/mnemosynce/issues/193))
- The steps of the recent runs on the dashboard have their whole name and a sign for how they went, instead of three letters and a colour; the tables of snapshots say below them what the *Kept* badges mean; and *Back to this version*, in the history of the configuration, is below the change ([#193](https://github.com/mark-me/mnemosynce/issues/193))

### 🩹 Fixed

- The keyboard could not leave the configuration editor: Tab only indents there. Escape and then Tab goes on to the next button ([#193](https://github.com/mark-me/mnemosynce/issues/193))
- Pages wider than the screen of a phone, such as the run history, fit on it ([#193](https://github.com/mark-me/mnemosynce/issues/193))
- **Revert** in the configuration editor discards the unsaved edits; it saved them. **Remove** in the *Schedule* step of the setup wizard removes the schedule; it saved it again ([#205](https://github.com/mark-me/mnemosynce/issues/205))
- A message above a page, such as an error in the configuration, shows what comes from the configuration as text; it was read as HTML ([#194](https://github.com/mark-me/mnemosynce/issues/194))
- A check of a snapshot that rsync could not complete always says why; rarely, it said *no reason given* ([#209](https://github.com/mark-me/mnemosynce/issues/209))

## 📦 v1.1.0 {#v110}

<span class="md-tag">Release</span>

**🗓️** 2026-12-24

Step in while a backup runs, and hear about it when something is wrong: stop a running backup with every snapshot left whole, and get push notifications next to the emails or instead of them. An update asks nothing of you, unless you use the image tag `main`, which is no longer updated: use `1` instead. A task that backs up once a week will take more space, as its weekly snapshots are now kept; see *Fixed*.

### ✨ Added

- A chart on the Snapshots page of a task, which opens with a click: what each snapshot added, in the colour of the retention rule that keeps it. The total for the daily, weekly, monthly and yearly ones shows without opening it. See [the size of the snapshots](../user/restoring.md#the-size-of-the-snapshots) ([#192](https://github.com/mark-me/mnemosynce/issues/192))
- Email through a mail server without a login, such as a relay in the home network: `SMTP_LOGIN=none`, and `SMTP_SECURITY=none` for one without encryption. See [a mail server without a login](../user/notifications.md#a-mail-server-without-a-login) ([#198](https://github.com/mark-me/mnemosynce/issues/198))
- Push notifications through ntfy, Gotify or a webhook when a run failed, backups stopped, a store fills up, a check found a fault or an email could not be sent, next to the emails or instead of them. Off until you set it in the environment, with a test on the Connections page. See [push notifications](../user/notifications.md#push-notifications) ([#191](https://github.com/mark-me/mnemosynce/issues/191))
- Stop a running backup, from the progress view or the card on the dashboard, in any step. Every snapshot in both stores stays whole, the next run goes on as planned, and the history shows the run as *Stopped*, not as failed. See [stopping a backup](../user/monitoring.md#stopping-a-backup) ([#190](https://github.com/mark-me/mnemosynce/issues/190))

### 🔄 Changed

- `email_sender` and `email_report` are optional: leave out both, and Mnemosynce sends no email. The dashboard warns when neither email nor notifications are set ([#191](https://github.com/mark-me/mnemosynce/issues/191))
- A merge to the main branch no longer makes an image, so the tag `main` is no longer updated; it was never a release. Each release also gets the tag of its minor version, such as `1.1`, which follows the fixes of that version only. See [which tag to use](../user/updating.md#which-tag)
- The foot of each page of the help in the web UI says which version it belongs to, after the copyright
- The badges of the retention rules, in the *Kept* column, are in one series of blues: the longer a rule keeps a snapshot, the stronger the colour. The chart of the snapshots uses the same

### 🩹 Fixed

- A task that backs up once a week on another day than Monday, such as with the preset *Weekly Sun 03:00*, now keeps weekly snapshots. The weekly rule kept only the snapshot of a Monday, so each of its snapshots went after a week, except the first of a month. The rule now keeps the first snapshot of each of the last 5 weeks, whatever its day; a daily backup keeps what it did, and in a week without a snapshot on Monday the next one. Such a task will take more space, as it keeps more snapshots. See the [retention policy](../user/retention.md) ([#197](https://github.com/mark-me/mnemosynce/issues/197))
- A second backup on a day whose sync did not run, such as when the remote store was off, is now sent by the next sync. The remote store kept the first backup of that day under the same date
- A sync to a remote store where the login is not root no longer gets stuck on a snapshot with a folder that has no write permission: a second backup on a day, or a sync that was cut short, left a folder there that every later sync failed to remove
- The same on the local store when Mnemosynce runs without Docker by a user who is not root: a second backup on a day, or the retention, failed on such a folder
- A restart while the retention removes an old snapshot no longer leaves half of it under its date, where it looked like a complete one: it loses its date first, and the next backup removes the rest

## 📦 v1.0.0 {#v100}

<span class="md-tag">Release</span>

**🗓️** 2026-12-22

Mnemosynce is stable: from this version on, an update does not break what you have. [Updates and what stays stable](../user/updating.md) lists what stays as it is until a version 2.

### ⚠️ Update notes

- **The image tag `latest`** was the code on the main branch, and is now the newest release. To follow version 1 without ever getting a version that changes what stays stable, use the tag `1`: `ghcr.io/mark-me/mnemosynce:1`. See [which tag to use](../user/updating.md#which-tag).

### ✨ Added

- Screenshots of the web UI in the user guide: the dashboard, the progress view, the history and the space of a task, the Snapshots pages, finding a file, the changes between two snapshots, restoring and checking, the configuration editor, the task form and the configuration's history, the Schedule, SSH Keys and Connections pages, the four steps of the setup wizard, and moving to another server. Each is in a light and a dark version, and the one of the guide's theme is shown, on the site and in the help of the web app. A script makes them from the app with demo data ([#147](https://github.com/mark-me/mnemosynce/issues/147))
- A click on a screenshot in the user guide enlarges it to the size of the window; a click or Escape closes it. With the keyboard: Tab to the screenshot, then Enter
- Updates and what stays stable: a page in the user guide on how to update, which image tag to use, and what an update keeps as it is from 1.0 on: the configuration file, the data folder, the snapshots, the environment variables, `/health` and `/health/backups`, and an export to move to another server; what may change in any version, and what a major version may change and how. A test starts each new version on the data of the release before it, made by that release's own code; see [updates and what stays stable](../user/updating.md) ([#59](https://github.com/mark-me/mnemosynce/issues/59))

### 🔄 Changed

- Image tags: from 1.0.0 on, `1` follows the releases of version 1 and `latest` is the newest release, both built again every Monday for Alpine's security fixes. The code on the main branch is under `main` only. The guides use `1` in their examples, and the update page says [which tag to use](../user/updating.md#which-tag) and [how to go back](../user/updating.md#going-back) to an older version, which is not promised ([#59](https://github.com/mark-me/mnemosynce/issues/59))

### 🩹 Fixed

- A schedule without `enabled` no longer goes unnoticed: the scheduler did not run it, while the warning for a backup that stopped and the monthly check counted it as on, so the task never ran and a few days later the warning came. The configuration editor now refuses a schedule without `enabled: true` or `false`, as [the configuration](../user/configuration.md#schedule) says it needs, and `enabled: "false"` in quotes no longer runs. Everything that reads a schedule reads it the same way
- A restart of Mnemosynce in the first night of a month, such as an update of the container, no longer skips that month's [check of the snapshots](../user/configuration.md#monthly-check): up to 06:00 it is planned again, unless it started already
- The table of environment variables in [the Docker guide](../user/docker.md#environment-variables) names `GMAIL_PASSWORD_FILE`
- The user guide, checked against the app where it differed ([#59](https://github.com/mark-me/mnemosynce/issues/59)):
    - Restoring: a snapshot holds what is in the source, so a file of `/mnt/data` is at `documents/report.pdf` in it, not at its full path; a restore from the remote store runs in the container with Mnemosynce's own SSH settings, `-F /data/ssh/ssh_config`, which hold the store's key wherever it was made
    - The examples back up `/mnt/data` instead of `/data`, which is Mnemosynce's own data folder in Docker
    - The Docker guide lists everything in the data folder
    - Installing without Docker: the repository's address, and `sshpass` among what is needed
    - The setup wizard: the host cards of the connection step with **Copy key**, the names of the presets, and the Settings menu as it is
    - Examples name `laptop`, `nas` and `me` instead of machines of the author's
- The header rows of the tables in the dark theme, such as the upcoming runs, a snapshot's files and the differences of a check, are dark too, instead of light grey
- The examples in the empty fields of the SSH Keys and Connections pages, and of the setup wizard, are `laptop`, `me` and `nas` instead of names of a machine of the author's

## 📦 v0.11.0 {#v0110}

<span class="md-tag">Release</span>

**🗓️** 2026-12-21

### ✨ Added

- Move to another server: **Settings → Move to another server** exports the configuration and its history, the SSH keys with the hosts they are for, the trusted host keys and the run history in one file, always encrypted with a password you choose. The setup wizard of a new server offers to import it, shows what it holds before anything is written, and goes on with the connection tests; on a server with a configuration it asks first and keeps the replaced one in the history. See [moving to another server](../user/docker.md#moving-to-another-server) ([#110](https://github.com/mark-me/mnemosynce/issues/110))
- The remote store's key in the web UI: the SSH Keys page and the setup wizard show the remote store with the key that reaches it, and make a key for it, install it with the store's password once, and test it as the sync logs in, without a shell. A mounted key, such as at `/root/.ssh/id_ed25519_backup`, is shown and keeps working, offered to the store first. A key can be tied to its hosts, with **Offered to** below it or **For** when it is made; see [the remote store's key](../user/ssh-keys.md#the-remote-stores-key) ([#111](https://github.com/mark-me/mnemosynce/issues/111))
- A form to edit tasks: **Settings → Tasks** lists the tasks, and adds, edits and deletes them with a form that explains each field: the source, on this server or another machine, the excludes, a ready-made dump or a command before the backup, the schedule with its next runs, the bandwidth limit and when it is late. It is checked as you type, with the editor's checks and messages, and says when a folder is not there or a host has no trusted key. A save leaves the rest of `backup_config.yml` as it was, comments and all; see [the task form](../user/configuration.md#the-task-form) ([#108](https://github.com/mark-me/mnemosynce/issues/108))
- The history of the configuration: every save, from the editor, the setup wizard or the Schedule page, is kept as a version, and so is an edit of the file outside Mnemosynce, before the next save. **History** on the configuration editor lists them with what each changed; **Back to this version** shows what putting one back changes, and saves it with the same checks as the editor. The versions are plain files in `config_history/` in the data folder; see [the history of the configuration](../user/configuration.md#the-history-of-the-configuration) ([#109](https://github.com/mark-me/mnemosynce/issues/109))
- How long a snapshot is kept: a column **Kept** on the Snapshots page of a task shows the retention rules that keep each snapshot as badges, *Yearly*, *Monthly*, *Weekly*, *Daily*, with the rule in words as a tooltip, and the date until which they keep it. A snapshot no rule keeps any more says it goes at the next backup. The task's page under *Where the space goes* shows the same, for the local and the remote store; see [the retention policy](../user/retention.md) ([#150](https://github.com/mark-me/mnemosynce/issues/150))

### 🩹 Fixed

- A host no longer refuses the login with *Too many authentication failures* because every key was offered to it: a key tied to hosts is offered to those only, and first, and the remote store's key to the store. Keys tied to no host, as every key made before, are still offered to every host. The setup wizard's **Copy key** installs the key for that host instead of always the first one ([#112](https://github.com/mark-me/mnemosynce/issues/112))
- A save in the configuration editor now registers the scheduled backups again: a task renamed or deleted there, or a schedule changed, no longer keeps its old job until a restart. A task whose own schedule is reset on the Schedule page follows the global schedule again instead of not running. The editor also refuses two tasks with the same name and a cron expression that cannot run, which until now failed only when the backup ran

## 📦 v0.10.0 {#v0100}

<span class="md-tag">Release</span>

**🗓️** 2026-12-21

### ✨ Added

- Check a snapshot: **Check** next to a snapshot on the Snapshots page reads every file again and compares its checksum with the remote store's copy, or with the source as it is now, where a damaged file is told apart from one that changed since the backup. Nothing is written. A check runs one at a time with the backups, shows its progress, can be stopped, and goes into the run history with each difference by path. On the first night of each month the newest snapshot of each task is checked against the remote store by itself, unless `monthly_check: false`; a fault is emailed at once. See [checking a snapshot](../user/checking.md) ([#105](https://github.com/mark-me/mnemosynce/issues/105))
- Ready-made dump settings: `before_backup` takes a database and its names instead of a command, such as `postgres: {container: app-db, database: app}`, for PostgreSQL, MySQL, MariaDB, SQLite, MongoDB and Redis. Mnemosynce writes the recipe's dump from them, to the folder of the source; an SQLite database is left out of the backup by itself, with only its copy backed up. The configuration editor checks the names and shows the command that will run; see [ready-made dump settings](../user/databases/index.md#ready-made-dump-settings) ([#106](https://github.com/mark-me/mnemosynce/issues/106))
- A bandwidth limit for the sync to the remote store: `sync_bandwidth_limit: 5M` at the top of the configuration, or in a task, which goes first, keeps an upload from filling the line. The progress view shows the speed of the sync next to the limit; see [the bandwidth of the sync](../user/configuration.md#the-bandwidth-of-the-sync) ([#107](https://github.com/mark-me/mnemosynce/issues/107))

### 🔄 Changed

- The email test and the check before **Run now** say what is wrong with the mail server's settings without passing an exception to the page; a password file that cannot be read is named with the reason, such as *there is no such file* or *Mnemosynce may not read it*
- The user guide reads more easily: its overview shows the three groups as cards with their pages, a button or menu of the web app is named with the icon it has in the app, and what you must not miss, such as a database dump that comes back as a file or a bandwidth limit without a unit, stands in a box of its own
- The help in the web app has the app's light or dark theme, and its toggle changes the app's as well. Without a choice, the help and the site follow the system's
- The menu of the user guide, on the site and in the help of the web app, groups its pages in *Getting started*, *Setting up backups* and *Day to day*. The groups fold open and closed, and the group of the page you are on is open, so the twelve database and app recipes no longer fill the menu

## 📦 v0.9.0 {#v090}

<span class="md-tag">Release</span>

**🗓️** 2026-12-20

### ✨ Added

- Browse a snapshot: **Snapshots** in the navbar, or a task's folder button on the dashboard, lists the snapshots of the local store; walk through the folders of one, and download a file, or a folder or a whole snapshot as a zip archive that is sent while it is written. Read only, and only complete snapshots; a symbolic link is shown, never followed. See [browsing a snapshot in the web UI](../user/restoring.md#browsing-a-snapshot-in-the-web-ui) ([#102](https://github.com/mark-me/mnemosynce/issues/102))
- Find a file in all snapshots of a task: part of its name gives each file found with its versions, the dates of the snapshots that hold the same file, each with a link to its folder and a download. Results appear as the snapshots are searched, and the search can be stopped; see [finding a file](../user/restoring.md#finding-a-file) ([#102](https://github.com/mark-me/mnemosynce/issues/102))
- What changed between two snapshots of a task: the files added, changed and removed, with their number and size, counted per folder largest first, and a folder or path to compare on its own; a change of only rights or owner is marked as such. Each file links to its folder in both snapshots and to its history; see [what changed between two snapshots](../user/restoring.md#what-changed-between-two-snapshots) ([#104](https://github.com/mark-me/mnemosynce/issues/104))
- Restore a file or folder to where it came from: **Restore** in a snapshot puts it back in the task's source, on this machine or over the backup's SSH login, with its rights and times. Replace the current version, or keep it beside the restored one under a new name. The page shows the paths and the size first; a source that is read-only or that the login may not write to gives a clear message and changes nothing. A restore runs one at a time with the backups, shows its progress, and goes into the run history; see [putting a file back where it came from](../user/restoring.md#putting-a-file-back-where-it-came-from) ([#103](https://github.com/mark-me/mnemosynce/issues/103))

## 📦 v0.8.0 {#v080}

<span class="md-tag">Release</span>

**🗓️** 2026-12-20

### ✨ Added

- Where the space goes, on the local store: after each backup, a new step, *space*, counts what the task's snapshots really take on the disk, each file once, as `du` does. The task table shows it in a *Space* column, with what the snapshots would take as full copies on hover; a page per task lists its snapshots with what each added, what deleting it would free, and the retention rules that keep it. The count does not make a task fail; see [where the space goes](../user/space.md) ([#58](https://github.com/mark-me/mnemosynce/issues/58))
- The local store on the dashboard: its free space, what backups and other data take, how fast it fills over the last 30 days, and about when it is full. When that is within `store_warning_days` (two weeks by default), the dashboard warns and Mnemosynce emails, as it does for a backup that stopped; see [the local store](../user/space.md#the-local-store) ([#58](https://github.com/mark-me/mnemosynce/issues/58))
- Where the space goes, on the remote store: after a sync that succeeded, the space step also counts the task's folder on the remote store, over SSH with `df`, `du`, `find` and `ls`, so nothing needs to be installed there. The task's page shows the same figures for it, with what could not be counted and why; the dashboard shows a *Remote store* card with its pace, and warns and emails before it is full, as for the local store; see [the remote store](../user/space.md#the-remote-store) ([#58](https://github.com/mark-me/mnemosynce/issues/58))

### 🔄 Changed

- The help is part of the image: the web app serves the user guide of its own version under `/help/`, without a login and without loading anything from outside, and every help link goes there, so the help describes the version that runs. Without that build, as when running from the source, the links go to the [documentation site](https://mark-me.github.io/mnemosynce/) as before; see [the environment variables](../user/docker.md#environment-variables) ([#128](https://github.com/mark-me/mnemosynce/issues/128))

### 🩹 Fixed

- The configuration guide described the retention rules as 7 days, 4 weeks, 12 months and 5 years. It now says what the retention script keeps: the snapshot of each of the last 7 days, those of the Mondays of this week and the 4 weeks before, and the first of this month and the 12 before and of this year and the 5 before

## 📦 v0.7.1 {#v071}

<span class="md-tag">Release</span>

**🗓️** 2026-12-20

### 🩹 Fixed

- The email test card on **Settings → Connections** and in the setup wizard was still headed *Email (Gmail SMTP)*, said it connected to Gmail and linked to the Gmail guide, also when another mail server was set. It now names the server that is set, such as *smtp.example.com:587 (STARTTLS)*, or says that its settings are not complete, and links to [the mail server](../user/notifications.md#the-mail-server) ([#122](https://github.com/mark-me/mnemosynce/issues/122))

## 📦 v0.7.0 {#v070}

<span class="md-tag">Release</span>

**🗓️** 2026-12-20

### ✨ Added

- Reports go through any mail server with SSL or STARTTLS, set with `SMTP_HOST`, `SMTP_SECURITY`, `SMTP_PORT`, `SMTP_USER` and `SMTP_PASSWORD` (or `SMTP_PASSWORD_FILE`); see [the mail server](../user/notifications.md#the-mail-server). Without `SMTP_HOST` they go through Gmail as before, so an install with only the Gmail settings needs no change. The email test on **Settings → Connections** goes through the server that is set, and names it
- The choice of when reports are emailed: after every run (as before), only when something failed, or in a weekly summary with a report right away when something fails. It is set in the new **Email reports** card on the Schedule page, or as `email_when`, `email_summary_day` and `email_summary_time` in the configuration; see [email reports](../user/notifications.md#email-reports)
- A warning when a backup stopped: a task that has had no successful run for longer than its limit is marked on the dashboard, and emailed about once, every three days while it stays so, and once when it is back. The limit follows the task's schedule, a daily task gets two days, or is set with `stale_after_days`; see [a backup that stopped](../user/monitoring.md#a-backup-that-stopped) ([#56](https://github.com/mark-me/mnemosynce/issues/56))
- A health check: `/health` answers whether Mnemosynce and its scheduler run, and the image sets it as Docker's `HEALTHCHECK`; `/health/backups` also fails when a task has had no successful backup for too long, for a monitoring tool such as Uptime Kuma. Both answer without a login and give only counts; see [health check](../user/monitoring.md#health-check) ([#101](https://github.com/mark-me/mnemosynce/issues/101))

### 🔄 Changed

- **Run now** logs in to the mail server first only when every run is emailed; with the other choices it starts the run, and a report that cannot be sent is noted in the application log. A backup whose report cannot be sent is no longer marked as failed in the progress view: the run is stored as it went, and the log says why the email did not go out
- From the command line, the engine no longer stops before the backup when `GMAIL_PASSWORD_FILE` is not set: it reads the mail server from the environment like the web app, `GMAIL_PASSWORD` included

### 🩹 Fixed

- The days since the last successful run in a report counted a run whose retention or sync had failed as a success. Only a run in which every step succeeded counts now ([#118](https://github.com/mark-me/mnemosynce/issues/118))
- A scheduled run that was skipped because the task's previous run was still going, or still waiting for another task's run, was noted only in the application log. It is now a missed run, on the dashboard and in the next report, with the reason, so a task whose runs take longer than the time between them shows ([#90](https://github.com/mark-me/mnemosynce/issues/90))
- `email_admin` never received the report of a failed run: it was named in the CC header, but the message was only handed to the mail server for `email_report`. It now gets its copy ([#114](https://github.com/mark-me/mnemosynce/issues/114))
- The web UI loaded Bootstrap, its icons and the configuration editor from public CDNs, so on a network without internet it lost its layout, and when only the editor failed to load the configuration could not be edited at all. Mnemosynce now serves these files itself, at the same versions, and the configuration shows as a plain text box that can be edited and saved when the editor does not load
- A cron expression with both a day of the month and a weekday ran only on a day that matched both; it now runs on a day that matches either, as in cron, so `0 4 1 * mon` runs every Monday and on the 1st. A field that starts with `*`, such as `*/2`, still counts as not set, as in cron

## 📦 v0.6.0 {#v060}

<span class="md-tag">Release</span>

**🗓️** 2026-12-20

### ✨ Added

- Tested recipes for backing up databases and apps, in a new section of the user guide, [Databases and apps](../user/databases/index.md): PostgreSQL, MySQL and MariaDB, SQLite, MongoDB and Redis, and Nextcloud, Home Assistant, Immich, Vaultwarden, Paperless-ngx and Forgejo. Each says what to back up, the command that makes the dump, the rights the SSH user needs, how to restore and how to check a dump, and was tested with a backup by Mnemosynce and a restore into a new install. The examples in the configuration guide moved there: the SQLite copy is now written under a temporary name, and the MariaDB dump runs as the app's user instead of root

### 🔄 Changed

- Schedules run in the server's time zone instead of UTC: `TZ` in the container's environment, such as `TZ=Europe/Amsterdam`, or the system's time zone on a host. A backup set for 02:00 now runs at 02:00 on the server's clock, in summer and in winter. Every time in the web UI and the report email is shown in that zone with its abbreviation, such as *02:00 CET*, and the Schedule page names the zone. **A schedule keeps its cron expression, which now means the server's time**: with `TZ=Europe/Amsterdam`, `0 2 * * *` runs at 02:00 instead of 03:00 in winter and 04:00 in summer. Change the hour on the Schedule page to keep a backup at its old moment. Without `TZ` in Docker nothing changes. See [the time zone](../user/scheduling.md#the-time-zone)

### 🩹 Fixed

- The Docker image is published for arm64 again, next to amd64. Version 0.5.0 was published for amd64 only, because Alpine published no arm64 updates for a while; on arm64, update from 0.4.1 straight to this version
- The weekday of a schedule was counted from Monday instead of from Sunday as in cron, so the preset *Weekly Sun 03:00* (`0 3 * * 0`) ran on Monday, and `1-5` from Tuesday to Saturday. A weekday now means what it means in cron: `0` and `7` are Sunday, `1-5` is Monday to Friday, and a step such as `*/2` counts from Sunday. A schedule with a weekday number runs on a different day from this version on; one with names, such as `mon-fri`, is not affected
- A backup that was stopped halfway, by a restart of the server or the container, left today's snapshot half updated under its normal date. A backup is now written to `.in-progress-<date>` and gets its date only when it completed; the next backup removes what a stopped one left. Snapshots made before this version are not repaired; the [restore guide](../user/restoring.md#understanding-the-snapshot-layout) says how to recognise one
- When rsync failed on a second backup on the same day, the snapshot the first backup had completed was removed, and the next sync removed it from the remote store too. The day's snapshot is now replaced only by a backup that completed
- A change to only the permissions or the owner of a file also changed that file in the earlier snapshots, which share it through a hard link. Unchanged files are now linked with rsync's `--link-dest`, and a file whose permissions or owner changed gets a copy of its own
- Retention removed any folder in a task folder that was not a snapshot it kept, also one that was not a dated snapshot at all. It now only looks at dated folders
- A run that was interrupted by a restart of the server left no trace. A run is now written down when it starts; one that was interrupted shows in the history and the recent runs as *Interrupted*, with the step it was on, and the next report email mentions it
- A scheduled run that fell in a time the server was down, or that would have started more than five minutes late, was skipped without a word. It now shows on the dashboard as a warning, with **Run now** to start the tasks of that schedule and **Dismiss**, and the next report email mentions it. Nothing starts on its own after a restart. The first start after this update cannot find missed runs yet
- A remote host had to answer ping before SSH was tried, so a machine that drops ping while SSH works, such as Windows with its default firewall, could not be backed up, be a remote store or pass the connection test. SSH now decides. The connection test shows a ping without an answer as a warning; the backup and the sync ping a host only when SSH fails, so the reason in the history says whether the host is off or refuses SSH. SSH in the backup and the sync now gives up connecting after 10 seconds, so a host that is off no longer holds a backup until the system's network timeout
- A sync that was stopped halfway, by a restart or a lost connection, left the snapshot it was sending incomplete on the remote store under its normal date. The sync now sends a snapshot to `.in-progress-<date>` on the remote store and gives it the date only when it arrived completely; the next sync removes what a stopped one left

### 🔒 Security

- Every form and every request of the web UI that changes something now carries a token of the session, and the web UI refuses one without it, so another web page can no longer make a logged-in browser change the configuration or start a backup. Logging out is now a button instead of a link
- After five failed logins from one address, logins from it are refused for a minute, doubling up to 15 minutes; failed logins are logged. Behind a reverse proxy, set the new `TRUSTED_PROXIES` so each visitor is counted separately; the [nginx example](../user/docker.md#reverse-proxy-nginx) now passes `X-Forwarded-For`

## 📦 v0.5.0 {#v050}

<span class="md-tag">Release</span>

**🗓️** 2026-12-19

### ✨ Added

- The footer of the web UI shows the version that is running. A release links to its release notes; an image built from a branch shows the last release with the commit, such as `0.4.1+dev.3.abcd1234`
- Context help in the web UI. The **Help** item in the navbar and the question mark next to each page's title open the documentation about that page, the home page and the wizard steps included. Question marks next to the cron fields, the per-task schedules, the setup checklist, trusting host keys, copying a public key and the email test open the section about them. `DOCS_URL` points the links at a copy of the documentation hosted elsewhere
- The dashboard shows a backup that is running: the task, its place in a run of all tasks, the step it is in and how far along it is, with about how long is left. In the task table the running task is marked with its step and the tasks after it as waiting, and when the run ends the dashboard says how it went and shows the new runs without a reload. A dot next to **Progress** in the navbar shows on every page that a backup is running
- A task can run a command before its backup, with `before_backup`: for example a database dump, so the backup copies a consistent export instead of the files of a running database, which can be damaged in a restore. For a remote source the command runs on that host over SSH. When it fails or runs too long (`before_backup_timeout`, one hour by default), nothing is copied and the run is reported as failed, with the end of the command's output attached to the report email. The configuration guide has recipes for PostgreSQL, MySQL/MariaDB and SQLite

### 🔄 Changed

- The Docker image is published for amd64 only, while Alpine publishes no updates for arm64: an arm64 image would keep `sqlite-libs` with known HIGH vulnerabilities. On arm64, stay on `0.4.1`; see the [known issues](known-issues.md#docker)

### 🩹 Fixed

- The progress view showed *Completed* after a run in which a task failed: a run goes on after a failed task, and the view only looked at whether the run as a whole stopped with an error. It now shows *Failed* when any task failed

### 🔒 Security

- The security scan checks the whole git history for committed secrets, such as private keys and API tokens, with gitleaks, on every push, pull request and weekly. The history so far has none
- The image fetches Alpine's updates again whenever Alpine published new packages, not once a week. A fix that came out for arm64 later than for amd64 stayed out of the arm64 image until the next week, because the build reused the layer it had cached before, and the scan stopped every build of `main` until then
- The login cookie is no longer sent with a form posted from another site, so another site cannot change the configuration in the name of a logged-in administrator. With `before_backup` the configuration can hold commands, which made this more important

## 📦 v0.4.1 {#v041}

<span class="md-tag">Release</span>

**🗓️** 2026-12-07

### 🩹 Fixed

- The dashboard kept showing *Connection tested* as open after connection tests had passed. The check asks for every remote host in the configuration, the remote store included, with user and host exactly as configured, but the connections page the dashboard links to only had a free-text form and did not say which hosts those were. The connections page now lists the hosts in the configuration, each with whether it passed and buttons to test it and to trust its host key, and the dashboard names the hosts that are still untested. The wizard's connection step shows a host that already passed as passed
- A remote store on another machine now needs the SSH key and a passed connection test when all backup sources are local. The checklist showed both as done without a test, although the sync reaches the store over SSH
- The connection test no longer cuts the path short when a configured directory has `@` and `:` in its name; only a pasted `user@host:` prefix is removed

## 📦 v0.4.0 {#v040}

<span class="md-tag">Release</span>

**🗓️** 2026-12-06

### ✨ Added

- The progress view shows progress bars for the task that is running. The backup step is measured against how long it took in the task's last runs, with about how long is left. The sync step counts the snapshots it sends to the remote store, and shows the files and bytes sent of the current one. A run of all tasks says which task it is on, such as *Task 2 of 4*
- The dashboard shows how long each task usually takes, from its last five successful runs. Hover over it to see the time per step

### 🩹 Fixed

- The step badges on the progress view show the step that is running. They jumped from waiting straight to done or failed, because they looked for log messages the backup never writes. A step that did not run is shown as skipped
- Logging in no longer sends you back into the setup wizard. With a backup source on another machine, every new login lost the passed connection test and the click on **Finish setup**, because both were kept in the browser session, and every page led back to the wizard. Both are now kept in `setup_state.json` in the data folder. Once setup is finished it stays finished; only a missing or invalid configuration brings the wizard back. The connection test now counts per remote host: it is complete when every remote host in the configuration has passed, and a new or changed host is untested until you test it. The configuration editor takes you to the connections page for that, and the dashboard shows the test as pending meanwhile. A passing email test no longer counts as a connection test. An existing install that has run backups counts as set up, so the wizard does not come back after upgrading

## 📦 v0.3.3 {#v033}

<span class="md-tag">Release</span>

**🗓️** 2026-12-06

### 🩹 Fixed

- The sync step sends each snapshot to the remote on its own, with unchanged files hard-linked to the snapshot before it. It used to send all snapshots of a task in one rsync run with `--hard-links`, which had to hold every file of every snapshot in memory: a task with a million files per snapshot failed on a Raspberry Pi with `exceeded --max-alloc`. Snapshots that are already complete on the remote are skipped, and those that retention removed locally are removed on the remote only when the rest of the sync succeeded
- The sync log is written to the task folder, so a failed sync is attached to the report email again instead of `not found, skipping`
- Two runs of the same task can no longer overlap: a run started from the command line while the web app runs that task (or the other way round) stops at once with "Another run of task … is in progress"

## 📦 v0.3.2 {#v032}

<span class="md-tag">Release</span>

**🗓️** 2026-12-06

### 🩹 Fixed

- The backup step connects to a remote source with the SSH keys and trusted host keys managed in the web UI, as the sync step and the connection test already did. It used to fall back to the defaults in `/root/.ssh`, so a remote backup source failed with `Host key verification failed` even though the connection test passed
- The backup and sync steps use the SSH settings from the data folder that is configured (`DATA_ROOT`), not always `/data`, and work when its path contains spaces
- A backup that starts while the SSH settings are being rewritten, for example right after adding a key, reads the complete settings instead of a partly written file

## 📦 v0.3.1 {#v031}

<span class="md-tag">Release</span>

**🗓️** 2026-12-06

### 🩹 Fixed

- After logging in you return to the page you asked for including its query string, such as a later page of the run history. Several tabs waiting for a login each return to their own page

### 🔒 Security

- Updated Werkzeug to 3.1.9, against serving a Windows device name such as `NUL:` as a file, which hangs the request. This only affects servers on Windows, so not the Docker image
- After logging in, or saving a form in the setup wizard, you only return to a page of Mnemosynce. A crafted login link could send you to another site after a successful login
- The connection test pages show messages from remote hosts as text. A remote host could put HTML or script into the page through the output of `ssh-keyscan` or `mkdir`
- The scripts and stylesheets loaded from a CDN (CodeMirror in the configuration editor, Bootstrap Icons) are checked against a known hash, so a changed file is not run
- Failed email and host-key tests no longer show the server's error text in the browser; the details are in the server log
- The login compares the user name and password in constant time

## 📦 v0.3.0 {#v030}

<span class="md-tag">Release</span>

**🗓️** 2026-12-06

### ✨ Added

- Start a single task from the dashboard: every task in the task table has a play button that backs up only that task. Tasks that have not run yet are listed too

### 🔄 Changed

- A config with two tasks of the same name is refused. Such tasks shared one working directory, run history and schedule. Give each task its own name before upgrading

### 🩹 Fixed

- A run of a task that is no longer in the config, for example renamed just before its schedule fired, now counts as failed instead of succeeding without backing anything up
- A backup no longer stops when its progress is open in the web interface. With the progress page open for more than two minutes, Gunicorn killed its only worker, and the running backup with it; the run was not recorded. Gunicorn now uses threads, and the documented command no longer uses two workers, which ran every scheduled backup twice
- A run history (`log.db`) from before skipped steps were recorded gets the `skip_reason` column when it is opened. The migration existed but was never called, and would have called itself forever if it had been; storing a run in such a database failed. Several backups opening such a database at once no longer fail on adding the column twice
- The run history shows a skipped step as skipped, with its reason, instead of as failed
- Backups started from the web interface, scheduled or with **Run now**, failed at once without backing anything up
- Only one backup runs at a time. **Run now** during a running backup, scheduled or manual, now says a backup is already in progress instead of starting a second one; schedules that fire together run one after another. The schedule page shows a scheduled run as running too
- Saving two schedules at the same moment no longer loses one of them
- Many open progress pages no longer leave the rest of the web interface waiting: a page past the fourth retries its live view a few seconds later

## 📦 v0.2.0 {#v020}

<span class="md-tag">Release</span>

**🗓️** 2026-12-04

### ✨ Added

- Each task can have its own schedule. Tasks without one follow the global schedule
- The connection tests check every remote host in the configuration, each with its own status, and all of them have to pass before the setup wizard continues
- The server's SSH key can be installed on a remote host from the web interface, by entering that host's password once
- A remote host's key can be trusted from the web interface. The trusted keys are kept in the data volume and used by every SSH connection, including the sync to the remote store
- A missing backup folder on a remote host can be created from the connections page
- SSH keys mounted at `/root/.ssh`, for example by sops-nix, are used as well
- The run history shows which steps did not run, and why
- Before a manual run, the Gmail connection is checked first, so a wrong app password shows right away instead of after the backup
- The configuration editor warns about local folders that don't exist. The configuration is still saved
- Changing the remote hosts in the configuration asks you to test the connections again
- The test email in the setup wizard is filled in with the recipient from the configuration
- An example `docker-compose.yml`

### 🔄 Changed

- The status email has a new look that matches the web interface
- The status email only attaches the log of this run, compressed, up to 20 MB. A log that is missing or too large is left out instead of stopping the email
- Sending the status email gives up after 30 seconds instead of hanging the run
- SSH connections are kept alive, so a long sync to the remote store is no longer dropped
- The sync to the remote store continues past files it cannot read, and skips symbolic links that point outside the backup
- The backup and retention scripts are more robust, and work on the Alpine-based Docker image
- New logo, icon and banner
- Documentation on setting up a Gmail app password, and acknowledgements for the software Mnemosynce uses
- Updated dependencies, including gunicorn 27, numpy 2.5, python-dateutil 4 and python-json-logger 4

### 🩹 Fixed

- A backup could run twice at the same time
- The dashboard counted a run as successful when steps were skipped, for example because the remote host was unreachable
- Remote hosts were always reported as unreachable
- Folders with spaces in their name on a remote host could not be checked or created
- A source or destination folder without a trailing `/` was copied into a subfolder instead of synced
- Backup folders that did not exist yet were not created, locally and on the remote host
- The run log database was written to the working folder instead of the data volume
- The test email failed when it contained characters outside ASCII
- The retention step failed when there were no old backups to delete
- Logging in to a remote host failed with an SSH key that was added after the server started
- Saving in the configuration editor and in the setup wizard did not always save
- The navigation bar showed on the login page
- The page styling did not load because of a wrong integrity hash for Bootstrap

### 🔒 Security

- Updated Jinja2 to 3.1.6, against a way to escape its sandbox
- The Docker image is rebuilt every week with Alpine's latest security fixes
- The Docker image no longer contains pip, which carried outdated copies of urllib3, msgpack and setuptools with known vulnerabilities
- Every Docker image, for amd64 and arm64, is checked for known vulnerabilities before it is published, and a dangerous one stops the release. The packages and the published image are checked again every week
- A release image is only built from a commit on main, so from reviewed code
- The code is checked with CodeQL, and Dependabot proposes dependency updates every week

[Changes since last version](https://github.com/mark-me/mnemosynce/compare/v0.1.0...v0.2.0)

---

## 📦 v0.1.0 {#v010}

<span class="md-tag">Release</span>

**🗓️** 2026-04-20

The first release: rsync backup tasks from a YAML configuration, a tiered retention policy, a sync to a remote machine and a status email after every run, managed from a web interface with a setup wizard.
