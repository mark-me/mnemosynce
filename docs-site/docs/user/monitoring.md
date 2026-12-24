---
icon: lucide/activity
---

# Monitoring

Mnemosynce gives you two live views and a full history log to keep tabs on your backups.

## :lucide-gauge: Dashboard

**Navigation → :lucide-gauge: Dashboard**

![The dashboard: the runs, the local and the remote store, and the tasks](../images/screens/dashboard-light.webp#only-light){ .screenshot loading=lazy }
![The dashboard: the runs, the local and the remote store, and the tasks](../images/screens/dashboard-dark.webp#only-dark){ .screenshot loading=lazy }

The dashboard is the default home after setup. It shows:

- **A running backup** — while a backup runs, a card at the top (see below)
- **Nobody is told** — a warning when neither email nor notifications are set (see [How you hear that something is wrong](#how-you-hear-that-something-is-wrong))
- **Missed runs** — a warning for each scheduled backup that did not run (see [Runs that did not happen](#runs-that-did-not-happen))
- **Summary cards** — total runs, with how many of them you [stopped](#stopping-a-backup), successful runs, failed runs, time of last run
- **Local and remote store** — for each, its free space, what backups and other data take, and how fast it fills (see [the local store](#the-local-store) and [the remote store](#the-remote-store))
- **Per-task table** — every task in your configuration with its run counts, success rate progress bar, last run timestamp, how long a run usually takes (the middle value of its last five successful runs; its hint shows each step), the space its snapshots take (see [Where the space goes](#where-the-space-goes)), a start button and a history button. A task that has not run yet shows *Not run yet*
- **Recent runs** — the five most recent task runs with a badge per step, which says whether it went well

### A running backup

While a backup runs, whether scheduled or started by hand, a card at the top of the dashboard shows:

- the task it is on, and in a run of all tasks its place, such as *home · task 2 of 3*, with the time the run started
- the steps of that task: done, running, still to come, or skipped
- how far the current step is: the backup against how long it usually takes, with about how long is left; the sync in snapshots sent, such as *snapshot 2 of 3*. Removing old snapshots has no measure, so its bar only shows that it is busy

In the task table the task that runs is marked *Running* with its step, and the tasks after it in the run *Waiting*. **Details** opens the Progress view with the log, and **:lucide-square: Stop** [stops the run](#stopping-a-backup).

When the run ends, the card says how it went, *Backup finished*, *Backup stopped* or *Backup failed* with the tasks that failed, and the summary, the task table and the recent runs show the new runs without reloading the page. Close the card with ×.

A [restore](restoring.md#putting-a-file-back-where-it-came-from) shows in the same card, as *Restore running*, with the files it has done of how many, and a [check of a snapshot](restoring.md#checking-a-snapshot) as *Check running*, with the files it has read.

On every page, a green dot next to **:lucide-activity: Progress** in the navbar shows that a backup, a restore or a check is running. The page checks every two seconds while a backup runs, and every fifteen seconds otherwise, so a scheduled run shows up within a quarter of a minute; it does not check while its tab is in the background.

### Stopping a backup

**:lucide-square: Stop**, on the card of the running backup, or **Stop the backup** on the [Progress view](#progress-view), ends a run that was started by mistake or that is in the way. It asks first, and says what happens to the task that is running and which tasks do not run. It then shows *Stopping…* until the step it is on has ended.

Stop ends the whole run: the task that is running and the tasks after it. Tasks that finished before it stay as they were. The snapshots you have stay whole, whenever you stop: [when a backup is cut short](#when-a-backup-is-cut-short) says what happens in each step.

In the history and the recent runs, the run is marked *Stopped*, with the step it was on. It counts neither as successful nor as failed, and is left out of the success rate. Nothing is reported, by email or notification, as you know; only when a task before it in the same run failed, that is reported as usual. The warning when [a backup stopped](#a-backup-that-stopped) does not see it as a success, so it still comes when no other run follows.

The schedule does not change. A task with a schedule of its own that was waiting for this run is another run, and starts once this one has stopped.

!!! note "A command before the backup"
    A [command before the backup](configuration.md#databases-and-other-data-that-changes-while-it-is-copied) on this server is ended. One on a remote source may go on there until it is done, as only the SSH connection to it is ended.

A backup started from the command line is stopped there, and a restore cannot be stopped: it could leave a folder half replaced.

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
| **What you hear** | Nothing, unless a task before it in the run failed | It is in the next [report or notification](#how-you-hear-that-something-is-wrong) |

After both, the next run starts on schedule; nothing is caught up by itself. Its sync sends only the snapshots that are not complete on the remote store yet. The one that was on its way starts again.

!!! note "A power cut"
    When the power fails, the disk may lose what was written in the last moments, also of a snapshot that had just been completed. [Check the newest snapshot](restoring.md#checking-a-snapshot) when that happened right after a backup.

### Starting one task

Click the play button next to a task to back up only that task, right away. You are taken to the Progress view to watch it. The buttons are disabled while a backup is running: only one backup runs at a time. The email report covers just that task.

If the task list in `backup_config.yml` cannot be read (a YAML error, `tasks` not being a list, a task without a name or two tasks with the same name), the dashboard says so above the table and offers no start buttons until the config is fixed.

### Runs that did not happen

A backup can fail to happen in two ways without failing itself:

- **An interrupted run.** When the server or the container restarts during a backup, the run stops halfway. When Mnemosynce starts again, the run is in the history and the recent runs as *Interrupted*, with the step it was on marked *Interrupted* and the steps after it *Not run*. Your snapshots stay whole; see [when a backup is cut short](#when-a-backup-is-cut-short).
- **A missed run.** When the server was down at the time a schedule should have started a backup, the backup would have started more than five minutes late, or the task's previous run was still going or still waiting for another task's run to finish, the dashboard shows a warning: *The backup of 2026-12-19 04:00 CET did not run: the server was not running.*, with the tasks of that schedule. **:lucide-play: Run now** starts those tasks, as the start button of a task does; **Dismiss** removes the warning. It also goes when those tasks ran again.

Nothing starts on its own after a restart: a backup at an unexpected moment, during the day, can be worse than a warning. The next [email report](#email-reports) mentions each interrupted and missed run once.

Mnemosynce knows how long it was down from a time it writes to `heartbeat` in the data folder every minute. The first start after updating to 0.6.0 has no such time yet, and finds no missed runs.

### A backup that stopped

A backup can also stop without anything failing: a schedule switched off by mistake, a task that fails night after night, or a sync that keeps failing while the local backup works. Each task with a schedule has a limit in days. When the task has had no successful run for longer than its limit, Mnemosynce warns.

- **The limit** is `stale_after_days` in the [task](configuration.md#task-fields). Without it, the limit follows from the task's schedule, or the global schedule: the longest time between two of its runs, plus a day. That gives 2 days for a daily backup and 8 for a weekly one. A schedule that is switched off keeps its limit, so a schedule switched off by mistake is noticed; a task without any schedule has no limit and no warning.
- **A successful run** is a run in which every step succeeded. When the backup succeeded but the sync did not, the warning says *No copy on the remote store for 3 days*; otherwise *No backup for 3 days*. A task that has never succeeded counts from its first run, or, when it never ran, from when Mnemosynce first watched it.
- **On the dashboard**, a red warning above the summary names the tasks over their limit, and in the task table such a task has a red badge with the same text. Its hint says what the limit is.
- **By email**, to `email_report` and, when it is set and different, `email_admin`, and with a [notification](#how-you-hear-that-something-is-wrong) when that is set: once when a task goes over its limit, again every three days while it stays over, and once when it is back. This is separate from the [email reports](#email-reports) and does not depend on `email_when`. Mnemosynce checks every hour; a warning that got through neither way is tried again at the next check. The web app does the checking, so it needs the web app to run, as it does in Docker.

### Readiness strip

When any of the four setup checks are still incomplete (config, SSH key, connection tested, schedule), a warning strip appears at the top of the dashboard with badge indicators and a direct link back to the relevant setup step. When the connection check is open, the strip names the remote hosts that have not passed a test yet; the **:lucide-wifi: Test connections** page lists every host in the configuration with a button to test it.

### Full history

Click **:lucide-history: Full history** (top right of the dashboard) or the clock icon next to any task to see a paginated, filterable log of every run. Expand any row to see step-by-step timing and source/destination paths. A run that was [interrupted](#runs-that-did-not-happen) is marked *Interrupted*, and one that was [stopped](#stopping-a-backup) *Stopped*.

![The run history of all tasks, a restore among the backups](../images/screens/history-light.webp#only-light){ .screenshot loading=lazy }
![The run history of all tasks, a restore among the backups](../images/screens/history-dark.webp#only-dark){ .screenshot loading=lazy }

A [restore](restoring.md#putting-a-file-back-where-it-came-from) is in the history too, marked *Restore*, with one step: from which snapshot and path, to where, and what it did or why it failed. A restore does not count as a run of the task: not in its success rate, not for the [warning when backups stopped](#a-backup-that-stopped), and not in the reports.

A [check of a snapshot](restoring.md#checking-a-snapshot) is in the history as well, marked *Check*, or *Monthly check* for the one that runs by itself: which snapshot against what, the files and bytes read, and what it found, with a link to each difference by path. It does not count as a run of the task either.

---

## :lucide-activity: Progress view

**Navigation → :lucide-activity: Progress**

![The progress view during a backup: the second of four tasks at its sync, with the log](../images/screens/progress-light.webp#only-light){ .screenshot loading=lazy }
![The progress view during a backup: the second of four tasks at its sync, with the log](../images/screens/progress-dark.webp#only-dark){ .screenshot loading=lazy }

The progress view shows a **live terminal feed** of the current or most recent backup run using Server-Sent Events (SSE). The page updates automatically without any polling delay.

### Status indicators

| Badge | Meaning |
|-------|---------|
| :material-circle: `Running` (pulsing blue) | A backup is in progress |
| :material-check-circle: `Completed` (green) | Last run finished successfully, every task in it |
| :material-close-circle: `Failed` (red) | Last run encountered an error, or a task in it failed |
| :material-stop-circle: `Stopped` (grey) | You [stopped](#stopping-a-backup) the last run |
| :material-circle-outline: `No run yet` (grey) | No backup has been run |

Step badges (**backup**, **retention**, **sync**, **space**) show the state of each individual step in the same colour scheme. A step that did not run because an earlier one failed is shown greyed out as skipped.

### Progress bars

Above the log, a card shows how far the task that is running has got. A run of all tasks says which task it is on, for example *Task 2 of 4: photos*.

- **Backup** — the time the backup step has been running, against how long it took in the task's last five successful runs (the middle value, so one unusually slow run does not count much). It shows about how long is left, or once the usual time has passed *taking longer than usual*, with how long it has been running and how long it usually takes. A task that has never finished a backup has no estimate yet: the bar is striped and only shows how long it has been running.
- **Sync** — the snapshots sent to the remote store, out of the snapshots this run has to send. That number is known before the first one goes: snapshots that are already complete on the remote are not counted, while after a failed sync or a new destination the run has more to send. Below the bar, a counter shows the files and bytes sent so far for the snapshot being sent, and the speed, with the [limit](configuration.md#the-bandwidth-of-the-sync) when one is set: *1.0 MB/s (limit 1.0 MB/s)*. A snapshot that fails to send is counted apart, and turns the bar orange.

- **Restore** — for a [restore](restoring.md#putting-a-file-back-where-it-came-from), instead of the two bars above: the files and bytes it has done, of all it puts back, and below the bar the path it is at. Files that are the same already count as done.
- **Check** — for a [check of a snapshot](restoring.md#checking-a-snapshot): the files and bytes of the snapshot read, of all it holds, which it counts first. The monthly check says which task it is on. **:lucide-square: Stop the check**, above the bar, ends it, and the tasks after it in a monthly check.

**:lucide-square: Stop the backup**, above the bars, [stops the run](#stopping-a-backup).

The retention step has no bar; it only removes old snapshots and is usually done in seconds. Neither has the space step, which [counts the space](#where-the-space-goes) after the sync.

### Log output

The terminal panel streams log lines colour-coded by level:

| Colour | Level |
|--------|-------|
| White | Info |
| Yellow | Warning |
| Red | Error |
| Grey | Debug |

Use the autoscroll toggle (↓) to pause scrolling when inspecting earlier output. Click the trash icon to clear the display (does not delete the underlying logs).

---

## :lucide-hard-drive: Where the space goes

Snapshots share every unchanged file through hard links: a folder of thirty snapshots looks like thirty full copies, while a file that did not change is on the disk once. Adding up the sizes of the snapshot folders, as a file manager does, gives a number many times too large. Mnemosynce counts the real space instead.

![The space of a task: per snapshot what it added, what deleting it would free, and until when it is kept](../images/screens/space-light.webp#only-light){ .screenshot loading=lazy }
![The space of a task: per snapshot what it added, what deleting it would free, and until when it is kept](../images/screens/space-dark.webp#only-dark){ .screenshot loading=lazy }

After each backup, a step of its own, **space**, counts the task's folder on the local store, each file on the disk once. It runs after the sync, so the backup itself takes no longer than before; for a large task the counting can take a while, as it reads every file's details. When the backup did not complete, there is no new snapshot and the step is skipped. A count that fails does not make the task fail, and is not a failure the [email reports](#email-reports) mention; the step's log says why.

**In the task table** of the dashboard, the *Space* column shows what the task takes on the disk; its hint says what its snapshots would take as full copies. Click it for the task's page.

**On the task's page**:

- **On the disk**: what the task's folder takes, each file counted once. This is what `du -s` over the folder says.
- **As full copies**: what the snapshots would take if each were a full copy, and below it what the hard links save.
- **Local store**: the free space of the file system the store is on, which other data may share.
- Per snapshot, newest first:

| Column | What it means |
|--------|---------------|
| **Added** | The files that were new or changed since the snapshot before: the space that backup took. Counted oldest first, so a file is counted for the first snapshot that holds it |
| **Freed when deleted** | The files no other snapshot holds. A file that is also linked from elsewhere, such as from another task's folder, would stay on the disk, so it is not counted |
| **Kept** | The [retention](configuration.md#retention-policy) rules that keep it, *Yearly*, *Monthly*, *Weekly*, *Daily*, and the last day they do. *Goes at the next backup* means no rule keeps it any more |

The figures are those of the last count, after the task's last backup; the page says when that was. Below them, the same figures for [the remote store](#the-remote-store).

### The local store

Each count also writes down the size and free space of the file system the local store is on. After a move to another disk, the pace starts over. The **Local store** card on the dashboard shows:

- the free space, and the size of the file system;
- a bar with what the backups take, the tasks in the configuration together, and what other data on the same file system takes;
- how fast it fills: a straight line through the free space of the counts of the last 30 days, so the space retention frees now and then is taken into account, and at that pace about when it is full. Until the counts cover two days, the card says there is not enough history yet; when the free space does not go down, that it is not filling up.

The other data counts too: it fills the same disk, and a store that is full makes backups fail, whatever filled it.

When the store would be full within `store_warning_days` (two weeks by default; see [the configuration](configuration.md#top-level-fields)), the dashboard shows a red warning, and Mnemosynce emails `email_report` and, when it is set and different, `email_admin`, and sends a [notification](#how-you-hear-that-something-is-wrong) when that is set: once when the warning begins, every three days while it lasts, and once when the store has room again. It checks every hour, as for [a backup that stopped](#a-backup-that-stopped), and needs the web app to run.

### The remote store

After a sync that succeeded, the space step also counts the task's folder on the remote store: over SSH, with the tools that are on the remote server (`df`, `du`, `find` and `ls`, which every Linux and BusyBox system has), or directly when `dir_backup_remote` is a local path. When the sync did not succeed there is nothing new to count, and the task's page keeps the figures of the last count.

**On the task's page**, under *On the remote store*, the same figures as for the local store: what the task takes, as full copies, the free space, and per snapshot what it added, what deleting it would free, and how long the retention keeps it (the sync mirrors the local snapshots, so the same rules apply). A file that is linked twice within one snapshot, which only happens when the source has hard links of its own, is not counted as freed on the remote store.

**What it could not count** is listed in a yellow box above them, with the reason, such as a remote server that could not be reached, or a tool that is missing there; a dash marks each figure that is missing. This never makes the step or the task fail, and is not in the [email reports](#email-reports).

**On the dashboard**, a **Remote store** card next to the local one, with its free space, what the backups and other data take, its pace, and about when it is full, worked out as for [the local store](#the-local-store), from the counts of the remote store. When the last count of a task missed a figure, the card names the task, with a link to its page. The warning and its emails work as for the local store, with the same `store_warning_days`, on their own: the subject says *Remote backup store*.

---

## :lucide-bell: How you hear that something is wrong

By email, with a [push notification](configuration.md#push-notifications) through ntfy, Gotify or a webhook, or both:

| When | Email | Notification |
|------|-------|--------------|
| A run failed, or an earlier one was interrupted or missed | The [report](#email-reports), with the details and the logs | The task and the step that failed |
| [A backup stopped](#a-backup-that-stopped) | Yes | Yes |
| [A store fills up](#the-local-store) | Yes | Yes |
| [A check of a snapshot](restoring.md#checking-a-snapshot) found a fault, or the monthly check could not be done | Yes | Yes |
| An email could not be sent | | Yes |
| A run went well, or the week is over | As [`email_when`](#email-reports) says | No |

- **A notification always means that something needs a look**, or that a warning is over. `email_when` does not change it.
- **They do not wait for each other.** When the email cannot be sent, the notification says so; when the notification cannot be sent, the application log says why. Neither changes the result of the backup.
- **A warning is repeated every three days**, both ways, and ended once. It counts as told when the email or the notification got through; when neither did, Mnemosynce tries again an hour later.

With neither set, the dashboard warns that you will not hear when a backup fails. It also warns when the settings of the notifications are not right.

---

## :lucide-mail: Email reports

Mnemosynce emails its reports to `email_report`, through the [mail server](configuration.md#the-mail-server) that is set. When, is a choice, in the **Email reports** card of the Schedule page or as `email_when` in the [configuration](configuration.md#top-level-fields):

| Choice | `email_when` | What is emailed |
|--------|--------------|-----------------|
| After every run | `every_run` (the default) | A report after each run, also when all went well |
| Only when something failed | `failures` | A report after a run in which a task or a step failed, and after a run that follows a run that was interrupted or missed |
| A weekly summary | `weekly` | A summary once a week, plus a report right away when something failed, as with `failures` |

A report after a run summarises:

- Which tasks ran and whether they succeeded
- Elapsed time per task and per step
- Days since last successful run per task
- Attached log files for any failed steps
- Earlier runs that did not complete: runs that were [interrupted, and scheduled runs that were missed](#runs-that-did-not-happen) since the last report. The subject then says how many, such as *Back-up succeeded · 1 earlier run did not complete*
- The [checks of snapshots](restoring.md#checking-a-snapshot) that ended since the last report or summary, each with what it found. A check that found a fault was emailed at once as well.

If `email_admin` is set to a different address from `email_report`, that address gets a copy (CC) of every report of a run in which something failed. The weekly summary goes to `email_report` only.

### The weekly summary

The summary goes out on `email_summary_day` at `email_summary_time` in the server's time zone, by default on Monday at 08:00, and covers the runs since the summary before:

- Every run that failed, was interrupted or was missed, first, each with its time and what went wrong. A run you stopped is not among them; the number of runs says how many were stopped.
- Per task: the number of runs, how many succeeded, and the last successful backup. A task that did not run that week is listed with 0 runs.
- Every [check of a snapshot](restoring.md#checking-a-snapshot) of that week, with what it found, also those in a report after a run.

The subject says whether all went well, such as *Weekly back-up summary · all 14 runs succeeded* or *Weekly back-up summary · 2 problems*.

!!! note "The web app sends the summary"

    The summary needs Mnemosynce's web app to run, as it does in Docker. Without the web app, no summary goes out.

When the server is down at that moment, or the mail server does not answer, the summary goes out once it can; a summary that failed is tried again an hour later. With [notifications](#how-you-hear-that-something-is-wrong) set, one says that it could not be sent. The first summary after choosing `weekly` covers the time from that choice.

---

## :lucide-heart-pulse: Health check

The warnings above need Mnemosynce itself to run. For when it does not, the container hangs or the server is down, something else has to watch it. Two addresses answer without a login, for Docker and for a monitoring tool such as [Uptime Kuma](https://github.com/louislam/uptime-kuma):

| Address | `200` when | For |
|---------|------------|-----|
| `/health` | The web app answers and its scheduler runs | Docker's health check, which the image sets: `docker ps` shows the container as *healthy* or *unhealthy* |
| `/health/backups` | The same, the setup is finished, and no task has gone without a successful backup for longer than its limit, as in [A backup that stopped](#a-backup-that-stopped) | A monitoring tool, which then warns through its own channels |

When not, they answer `503`. Both give a short JSON answer, such as `{"status": "ok", "tasks": 3, "late": 0}` or `{"status": "unhealthy", "reason": "1 of 3 tasks has had no successful backup for too long", "tasks": 3, "late": 1}`. The answer names no task, host or path: whoever can reach the address only learns the counts.

A running backup does not make Mnemosynce unhealthy, however long it takes. A late backup does not fail `/health`: restarting Mnemosynce would not fix it.

### An example: Uptime Kuma

Add a monitor of the type **HTTP(s)**, with as URL the address of Mnemosynce followed by `/health/backups`, such as `http://homeserver:5003/health/backups`, and a heartbeat interval of a few minutes. Uptime Kuma counts a `503` as down, and warns through the notifications set for it. The answer is quick and does not touch SSH or the snapshots, so asking every minute is fine too.
