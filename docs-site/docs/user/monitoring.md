---
icon: lucide/activity
---

# Monitoring

The dashboard says how your backups are, and the Activity page what runs now and what ran before. What it tells you by itself is on the page about [emails and notifications](notifications.md).

## :lucide-gauge: Dashboard

**Navigation → :lucide-gauge: Dashboard**

![The dashboard: how the backups are now, the local and the remote store, and the last result of each task](../images/screens/dashboard-light.webp#only-light){ .screenshot loading=lazy }
![The dashboard: how the backups are now, the local and the remote store, and the last result of each task](../images/screens/dashboard-dark.webp#only-dark){ .screenshot loading=lazy }

The dashboard is the default home after setup. It shows:

- **How things are now** — one line at the top: whether every task has a good backup, or which ones need a look, and when the next backup is (see [how things are now](#how-things-are-now))
- **A running backup** — while a backup runs, a card at the top (see below)
- **Nobody is told** — a warning when neither email nor notifications are set (see [How you hear that something is wrong](notifications.md#how-you-hear-that-something-is-wrong))
- **Missed runs** — a warning for each scheduled backup that did not run (see [Runs that did not happen](#runs-that-did-not-happen))
- **A store that is not the one used before** — a warning when the drive of a store may not be mounted (see [A drive that is not mounted](#drive-not-mounted))
- **A source without files** — a warning when the drive of a task's source may not be mounted (see [A source without files](#source-empty))
- **Local and remote store** — for each, its free space, what backups and other data take, and how fast it fills (see [the local store](space.md#the-local-store) and [the remote store](space.md#the-remote-store))
- **A trial of a restore that failed** — a warning with what did not go well (see [Trying a restore](checking.md#trying-a-restore)); when all went well, below the tasks is when it was last tried
- **Per-task table** — every task in your configuration with the result of its last backup and when that was, how long a run usually takes (the middle value of its last five successful runs; its hint shows each step), the space its snapshots take (see [Where the space goes](space.md)), and buttons to start it and to open its snapshots and its history. A task that has not run yet shows *Not run yet*. A task that is only in the history, as you removed or renamed it, is at the end
- **Recent runs** — the five most recent task runs, one line each. When a run did not go well, a badge per step says where: the red one is where it went wrong, and a step that did not run because of it is grey

How many runs there were, and how many of them succeeded, is at the top of the [history](#full-history).

### How things are now {#how-things-are-now}

The line at the top is about the last backup of each task in your configuration, not about the runs before it:

- **All is well** when the last backup of every task succeeded, its sync included, and there is no warning about a task, a source or a store.
- **A task needs a look** when its last backup failed or was interrupted, or when there is a warning about it: it is [late](#a-backup-that-stopped), a [run was missed](#runs-that-did-not-happen), or its [source has no files](#source-empty). The line names the tasks; what to do is in the warning, or in the history of the task.
- **A store needs a look** when it fills up, or is [not the one used before](#drive-not-mounted).
- **A task without a backup yet** is named, and is no fault: its first backup is still to come.
- **A backup you [stopped](#stopping-a-backup)** does not count: the one before it does. The table shows both.
- **While a backup runs**, the line says how things were before it.

### A running backup

While a backup runs, whether scheduled or started by hand, a card at the top of the dashboard shows:

- the task it is on, and in a run of all tasks its place, such as *home · task 2 of 3*, with the time the run started
- the steps of that task: done, running, still to come, or skipped
- how far the current step is: the backup against how long it usually takes, with about how long is left; the sync in snapshots sent, such as *snapshot 2 of 3*. Removing old snapshots has no measure, so its bar only shows that it is busy

In the task table the task that runs is marked *Running* with its step, and the tasks after it in the run *Waiting*. **Details** opens the [Activity page](#activity) with the log, and **:lucide-square: Stop** [stops the run](#stopping-a-backup).

When the run ends, the card says how it went, *Backup finished*, *Backup stopped* or *Backup failed* with the tasks that failed, and the line at the top, the task table and the recent runs show how it went without reloading the page. Close the card with ×.

A [restore](restoring.md#putting-a-file-back-where-it-came-from) shows in the same card, as *Restore running*, with the files it has done of how many, and a [check of a snapshot](checking.md) as *Check running*, with the files it has read. A [trial of a restore](checking.md#trying-a-restore) shows as *Trial running*.

On every page, a green dot next to **:lucide-activity: Activity** in the menu shows that something is running. The page checks every two seconds while a backup runs, and every fifteen seconds otherwise, so a scheduled run shows up within a quarter of a minute; it does not check while its tab is in the background.

### Stopping a backup

**:lucide-square: Stop**, on the card of the running backup, or **Stop the backup** on the [Activity page](#progress-view), ends a run that was started by mistake or that is in the way. It asks first, and says what happens to the task that is running and which tasks do not run. It then shows *Stopping…* until the step it is on has ended.

Stop ends the whole run: the task that is running and the tasks after it. Tasks that finished before it stay as they were. The snapshots you have stay whole, whenever you stop: [when a backup is cut short](#when-a-backup-is-cut-short) says what happens in each step.

In the history and the recent runs, the run is marked *Stopped*, with the step it was on. It counts neither as successful nor as failed, and is left out of the success rate. Nothing is reported, by email or notification, as you know; only when a task before it in the same run failed, that is reported as usual. The warning when [a backup stopped](#a-backup-that-stopped) does not see it as a success, so it still comes when no other run follows.

The schedule does not change. A task with a schedule of its own that was waiting for this run is another run, and starts once this one has stopped.

!!! note "A command before the backup"
    A [command before the backup](configuration.md#databases-and-other-data-that-changes-while-it-is-copied) on this server is ended. One on a remote source may go on there until it is done, as only the SSH connection to it is ended.

A backup started from the command line is stopped there, and a restore cannot be stopped once it puts files back: it could leave a folder half replaced. One [from the remote store](restoring.md#putting-back-from-the-remote-store) can be stopped while it fetches.

### When a backup is cut short

Your snapshots survive a backup that does not finish, whether you [stopped it](#stopping-a-backup) or the server or the container restarted halfway. A backup is written to a folder of its own, and gets its date only once it is complete. So **a folder with a date is a complete snapshot**, on the local and on the remote store, and there is nothing to repair: the next run removes what was left, and goes on from there.

| | You click Stop | The server or container restarts |
|---|---|---|
| **During the backup** | The unfinished snapshot is removed at once | What is left of it has no date; the next backup removes it |
| **During the retention** | The step finishes first | The old snapshot it was removing has lost its date; the next backup removes the rest |
| **During the sync** | The transfer ends. The new snapshot stays in the local store | The same |
| **During the space count** | Only the counting ends; the backup was complete, and its run is stored as such | The same |
| **Tasks after it in the run** | Do not run | Do not run |
| **In the history** | *Stopped* | *Interrupted*, once Mnemosynce runs again |
| **What you hear** | Nothing, unless a task before it in the run failed | It is in the next [report or notification](notifications.md#how-you-hear-that-something-is-wrong) |

After both, the next run starts on schedule; nothing is caught up by itself. Its sync sends only the snapshots that are not complete on the remote store yet. The one that was on its way starts again.

!!! note "A power cut"
    When the power fails, the disk may lose what was written in the last moments, also of a snapshot that had just been completed. [Check the newest snapshot](checking.md) when that happened right after a backup.

### Starting one task

Click the play button next to a task to back up only that task, right away. You are taken to the Activity page to watch it. The buttons are disabled while a backup is running: only one backup runs at a time. The email report covers just that task.

When there is a mistake in `backup_config.yml` that keeps the tasks from being read, such as two tasks with the same name, the dashboard says so above the table. The start buttons are back once it is fixed.

### Runs that did not happen

A backup can fail to happen in two ways without failing itself:

- **An interrupted run.** When the server or the container restarts during a backup, the run stops halfway. When Mnemosynce starts again, the run is in the history and the recent runs as *Interrupted*, with the step it was on marked *Interrupted* and the steps after it *Not run*. Your snapshots stay whole; see [when a backup is cut short](#when-a-backup-is-cut-short).
- **A missed run.** When the server was down at the time a schedule should have started a backup, the backup would have started more than five minutes late, or the task's previous run was still going or still waiting for another task's run to finish, the dashboard shows a warning: *The backup of 2026-12-19 04:00 CET did not run: the server was not running.*, with the tasks of that schedule. **:lucide-play: Run now** starts those tasks, as the start button of a task does; **Dismiss** removes the warning. It also goes when those tasks ran again.

Nothing starts on its own after a restart: a backup at an unexpected moment, during the day, can be worse than a warning. The next [email report](notifications.md#email-reports) mentions each interrupted and missed run once.

### A backup that stopped

A backup can also stop without anything failing: a schedule switched off by mistake, a task that fails night after night, or a sync that keeps failing while the local backup works. Each task with a schedule has a limit in days. When the task has had no successful run for longer than its limit, Mnemosynce warns.

- **The limit** is `stale_after_days` in the [task](configuration.md#task-fields). Without it, the limit follows from the task's schedule, or the global schedule: the longest time between two of its runs, plus a day. That gives 2 days for a daily backup and 8 for a weekly one. A schedule that is switched off keeps its limit, so a schedule switched off by mistake is noticed; a task without any schedule has no limit and no warning.
- **A successful run** is a run in which every step succeeded. When the backup succeeded but the sync did not, the warning says *No copy on the remote store for 3 days*; otherwise *No backup for 3 days*. A task that has never succeeded counts from its first run, or, when it never ran, from when Mnemosynce first watched it.
- **On the dashboard**, a red warning above the summary names the tasks over their limit, and in the task table such a task has a red badge with the same text. Its hint says what the limit is.
- **By email**, to `email_report` and, when it is set and different, `email_admin`, and with a [notification](notifications.md#how-you-hear-that-something-is-wrong) when that is set: once when a task goes over its limit, again every three days while it stays over, and once when it is back. This is separate from the [email reports](notifications.md#email-reports) and does not depend on `email_when`. Mnemosynce checks every hour; a warning that got through neither way is tried again at the next check. The web app does the checking, so it needs the web app to run, as it does in Docker.

### A drive that is not mounted {#drive-not-mounted}

When a store is on a drive of its own, and that drive is not mounted, such as after a restart, its folder is empty. A backup would then go to the system drive. Mnemosynce notices, and writes nothing there.

It knows a store by a small file, `.mnemosynce-store`, which the first backup leaves in the folder of the local store and in that of the remote store. Leave that file where it is. When it is missing in a store that was used before:

- **For the local store**, the run fails before anything is backed up.
- **For the remote store**, the backup is made in the local store as usual, and the sync fails.
- **You hear it** as you do of [any failed run](notifications.md#how-you-hear-that-something-is-wrong), and the dashboard shows a red warning with the folder.

![The warning on the dashboard that the drive of the local store may not be mounted](../images/screens/store-refused-light.webp#only-light){ .screenshot loading=lazy }
![The warning on the dashboard that the drive of the local store may not be mounted](../images/screens/store-refused-dark.webp#only-dark){ .screenshot loading=lazy }

What to do:

1. **Is the drive not mounted?** Mount it. When Mnemosynce runs in Docker and the drive is in this server, restart the container after that: `docker restart mnemosynce`. A container that started before the drive was mounted keeps seeing the empty folder.
2. **Run the backup again.** The warning goes when it finds the file.

**Did you replace the drive or empty the store yourself?** Click **Use the local store as it is**, or **Use the remote store as it is**, in the warning. The next backup starts anew there, and leaves a new file. Only do this when you are sure that the drive is mounted: `findmnt --target /mnt/backup/local` names the drive that a folder is on.

A store you used before version 1.2.3 gets its file at the first backup after the update, when it holds snapshots. When it holds none while the history says that backups went there, you get the same warning.

### A source without files {#source-empty}

The drive of a source can be missing too: its folder is then empty. A backup of that would replace the good snapshot of the day by an empty one. When a source has no files, while the newest snapshot has, Mnemosynce makes no snapshot of it:

- **The run fails**, and the snapshots stay as they are, in the local store and on the remote store. No old snapshots are removed either.
- **You hear it** as you do of [any failed run](notifications.md#how-you-hear-that-something-is-wrong), and the dashboard shows a red warning with the task and the folder.

![The warning on the dashboard that the drive of a task's source may not be mounted](../images/screens/source-empty-light.webp#only-light){ .screenshot loading=lazy }
![The warning on the dashboard that the drive of a task's source may not be mounted](../images/screens/source-empty-dark.webp#only-dark){ .screenshot loading=lazy }

What to do:

1. **Is the drive not mounted?** Mount it, on the machine of the source. When Mnemosynce runs in Docker and the source is on this server, restart the container after that: `docker restart mnemosynce`.
2. **Run the backup again.** The warning goes when the backup succeeds.

**Did you empty the source yourself?** Click **Back up … without files** in the warning. The next backup makes an empty snapshot, in place of one made earlier that day; the snapshots of the days before stay, for as long as the retention keeps them.

Mnemosynce only notices a source without any file:

- **Folders do not count as files**, as they can be the mount points of drives. Neither does the dump from [dump settings](databases/index.md#ready-made-dump-settings), which is made in the source just before the backup.
- **A source on several drives** still has files when one of them is not mounted. Give each drive a task of its own to have that noticed.
- **A `before_backup` command of your own** that writes a file in the source makes it a source with files, also when its drive is not mounted. Let the command fail then: start it with `mountpoint -q /mnt/photos &&`, with the folder where the drive is mounted.

### When setup is not complete {#readiness-strip}

When the configuration, the SSH key, the connection test or the schedule is not in order, a bar at the top of the dashboard says which, with a link to the page to fix it. For the connection test, it names the machines that have not passed yet; the [Machines page](ssh-keys.md#the-machines-page) says for each what is still to do.

## :lucide-activity: Activity {#activity}

**Navigation → :lucide-activity: Activity**

What Mnemosynce is doing, and what it has done: the run that is going is at the top, and every run before it below.

![The Activity page during a backup: the second of four tasks at its sync, with the history below it](../images/screens/activity-light.webp#only-light){ .screenshot loading=lazy }
![The Activity page during a backup: the second of four tasks at its sync, with the history below it](../images/screens/activity-dark.webp#only-dark){ .screenshot loading=lazy }

The page keeps itself up to date. A run that ends shows how it went at the top, and goes into the history without reloading the page. When nothing runs, the top is one line: *Nothing is running*, with how the last run went since Mnemosynce started. **:lucide-play: Run now** starts all tasks.

### What runs now {#progress-view}

| Badge | Meaning |
|-------|---------|
| :material-circle: `Running` (pulsing blue) | A backup is in progress |
| :material-check-circle: `Completed` (green) | Last run finished successfully, every task in it |
| :material-close-circle: `Failed` (red) | Last run encountered an error, or a task in it failed |
| :material-stop-circle: `Stopped` (grey) | You [stopped](#stopping-a-backup) the last run |

Step badges (**backup**, **retention**, **sync**, **space**) show the state of each individual step in the same colour scheme. A step that did not run because an earlier one failed is shown greyed out as skipped.

#### How far it is {#progress-bars}

A card shows how far the task that is running has got. A run of all tasks says which task it is on, for example *Task 2 of 4: photos*.

- **Backup** — the time the backup step has been running, against how long it took in the task's last five successful runs (the middle value, so one unusually slow run does not count much). It shows about how long is left, or once the usual time has passed *taking longer than usual*, with how long it has been running and how long it usually takes. A task that has never finished a backup has no estimate yet: the bar is striped and only shows how long it has been running.
- **Sync** — the snapshots sent to the remote store, out of the snapshots this run has to send. That number is known before the first one goes: snapshots that are already complete on the remote are not counted, while after a failed sync or a new destination the run has more to send. Below the bar, a counter shows the files and bytes sent so far for the snapshot being sent, and the speed, with the [limit](configuration.md#the-bandwidth-of-the-sync) when one is set: *1.0 MB/s (limit 1.0 MB/s)*. A snapshot that fails to send is counted apart, and turns the bar orange.

- **Restore** — for a [restore](restoring.md#putting-a-file-back-where-it-came-from), instead of the two bars above: the files and bytes it has done, of all it puts back, and below the bar the path it is at. Files that are the same already count as done. One [from the remote store](restoring.md#putting-back-from-the-remote-store) fetches first, with a bar of its own, and **:lucide-square: Stop the restore** ends it until then.
- **Check** — for a [check of a snapshot](checking.md): the files and bytes of the snapshot read, of all it holds, which it counts first. The monthly check says which task it is on. **:lucide-square: Stop the check**, above the bar, ends it, and the tasks after it in a monthly check.
- **Trial** — for a [trial of a restore](checking.md#trying-a-restore): only that it is fetching and comparing, and which task it is on, as it is usually done in a minute or so. **:lucide-square: Stop the trial** ends it.

**:lucide-square: Stop the backup**, above the bars, [stops the run](#stopping-a-backup).

The retention step has no bar; it only removes old snapshots and is usually done in seconds. Neither has the space step, which [counts the space](space.md) after the sync.

#### The log {#log-output}

**Log**, below the bars, is folded, with the number of lines next to it. Click it to follow the run line by line, or to read back the last run while nothing runs. The log is kept until the next run starts, or Mnemosynce itself does.

The panel shows the lines of the log, with a colour for how serious each is:

| Colour | Level |
|--------|-------|
| White | Info |
| Yellow | Warning |
| Red | Error |
| Grey | Debug |

The panel scrolls along with the newest line. Click ↓ to stop that while you read back. The bin empties the panel; the log itself is kept.

### The history {#full-history}

Below what runs now is every run, which you can filter by task. **Full history**, at the top right of the dashboard, and the clock icon next to a task there lead to it too. Above the runs is how many backups there were, of all tasks or of the one you chose: successful, failed and [stopped](#stopping-a-backup), and the success rate, without the ones that were stopped. Click a run to see its steps: how long each took, and from where to where it copied. Below a step that failed is why: the error as rsync or SSH gave it. A run that was [interrupted](#runs-that-did-not-happen) is marked *Interrupted*, and one that was [stopped](#stopping-a-backup) *Stopped*. When the snapshot of the day is [pinned](retention.md#pinned-today), the backup step says *Skipped*, with that reason, and the run still counts as successful.

![The run history of all tasks, a restore among the backups](../images/screens/history-light.webp#only-light){ .screenshot loading=lazy }
![The run history of all tasks, a restore among the backups](../images/screens/history-dark.webp#only-dark){ .screenshot loading=lazy }

A [restore](restoring.md#putting-a-file-back-where-it-came-from) is in the history too, marked *Restore*, with one step: from which snapshot and path, and whether of the remote store, to where, and what it did or why it failed. A restore does not count as a run of the task: not in its success rate, not for the [warning when backups stopped](#a-backup-that-stopped), and not in the reports.

A [check of a snapshot](checking.md) is in the history as well, marked *Check*, or *Monthly check* for the one that runs by itself: which snapshot against what, the files and bytes read, and what it found, with a link to each difference by path. It does not count as a run of the task either. Nor does a [trial of a restore](checking.md#trying-a-restore), marked *Trial* or *Monthly trial*, with a link to the files and databases that came back.

#### Counting from a moment you choose {#counting-from-a-moment}

Failures from long ago, whose cause is gone, stay in the numbers above the history. Click **Count again from now** to start them over. It is for what you look at: all tasks, or the one you chose. For all tasks, it takes the place of what you chose for one.

- **Only the numbers change**: a backup counts when it started after that moment. Above the history is since when it counts.
- **No backup is deleted.** They all stay in the history, with their steps and logs.
- **Nothing else changes**: not the [line at the top of the dashboard](#how-things-are-now), the warnings, how long a backup usually takes, or the weekly summary.

**Count every backup** counts all of them again.

## :lucide-heart-pulse: Health check

The [emails and notifications](notifications.md) need Mnemosynce itself to run. For when it does not, the container hangs or the server is down, something else has to watch it. Two addresses answer without a login, for Docker and for a monitoring tool such as [Uptime Kuma](https://github.com/louislam/uptime-kuma):

| Address | `200` when | For |
|---------|------------|-----|
| `/health` | The web UI answers and the schedules run | Docker's health check, which the image sets: `docker ps` shows the container as *healthy* or *unhealthy* |
| `/health/backups` | The same, the setup is finished, and no task has gone without a successful backup for longer than its limit, as in [A backup that stopped](#a-backup-that-stopped) | A monitoring tool, which then warns through its own channels |

When not, they answer `503`. Both also give a short text for the tool to read, such as `{"status": "ok", "tasks": 3, "late": 0}` or `{"status": "unhealthy", "reason": "1 of 3 tasks has had no successful backup for too long", "tasks": 3, "late": 1}`. The answer names no task, host or path: whoever can reach the address only learns the counts.

A running backup does not make Mnemosynce unhealthy, however long it takes. A late backup does not fail `/health`: restarting Mnemosynce would not fix it.

### An example: Uptime Kuma

Add a monitor of the type **HTTP(s)**, with as URL the address of Mnemosynce followed by `/health/backups`, such as `http://homeserver:5003/health/backups`, and a heartbeat interval of a few minutes. Uptime Kuma counts a `503` as down, and warns through the notifications set for it. The answer is quick and does not touch SSH or the snapshots, so asking every minute is fine too.

## :lucide-corner-down-right: On a page of its own {#moved}

- [Where the space goes](space.md){ #where-the-space-goes }, with [the local store](space.md#the-local-store){ #the-local-store } and [the remote store](space.md#the-remote-store){ #the-remote-store }
- [How you hear that something is wrong](notifications.md#how-you-hear-that-something-is-wrong){ #how-you-hear-that-something-is-wrong }, the [email reports](notifications.md#email-reports){ #email-reports } and [the weekly summary](notifications.md#the-weekly-summary){ #the-weekly-summary }
