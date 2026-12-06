---
icon: lucide/activity
---

# Monitoring

Mnemosynce gives you two live views and a full history log to keep tabs on your backups.

## Dashboard

**Navigation → Dashboard**

The dashboard is the default home after setup. It shows:

- **Summary cards** — total runs, successful runs, failed runs, time of last run
- **Per-task table** — every task in your configuration with its run counts, success rate progress bar, last run timestamp, how long a run usually takes (the middle value of its last five successful runs; hover for each step), a start button and a history button. A task that has not run yet shows *Not run yet*
- **Recent runs** — the five most recent task runs with step-level badges (bak / ret / syn)

### Starting one task

Click the play button next to a task to back up only that task, right away. You are taken to the Progress view to watch it. The buttons are disabled while a backup is running: only one backup runs at a time. The email report covers just that task.

If the task list in `backup_config.yml` cannot be read (a YAML error, `tasks` not being a list, a task without a name or two tasks with the same name), the dashboard says so above the table and offers no start buttons until the config is fixed.

### Readiness strip

When any of the four setup checks are still incomplete (config, SSH key, connection tested, schedule), a warning strip appears at the top of the dashboard with badge indicators and a direct link back to the relevant setup step. When the connection check is open, the strip names the remote hosts that have not passed a test yet; the **Test connections** page lists every host in the configuration with a button to test it.

### Full history

Click **Full history** (top right of the dashboard) or the clock icon next to any task to see a paginated, filterable log of every run. Expand any row to see step-by-step timing and source/destination paths.

---

## Progress view

**Navigation → Progress**

The progress view shows a **live terminal feed** of the current or most recent backup run using Server-Sent Events (SSE). The page updates automatically without any polling delay.

### Status indicators

| Badge | Meaning |
|-------|---------|
| :material-circle: `Running` (pulsing blue) | A backup is in progress |
| :material-check-circle: `Completed` (green) | Last run finished successfully |
| :material-close-circle: `Failed` (red) | Last run encountered an error |
| :material-circle-outline: `No run yet` (grey) | No backup has been run |

Step badges (**backup**, **retention**, **sync**) show the state of each individual step in the same colour scheme. A step that did not run because an earlier one failed is shown greyed out as skipped.

### Progress bars

Above the log, a card shows how far the task that is running has got. A run of all tasks says which task it is on, for example *Task 2 of 4: photos*.

- **Backup** — the time the backup step has been running, against how long it took in the task's last five successful runs (the middle value, so one unusually slow run does not count much). It shows about how long is left, or once the usual time has passed *taking longer than usual*, with how long it has been running and how long it usually takes. A task that has never finished a backup has no estimate yet: the bar is striped and only shows how long it has been running.
- **Sync** — the snapshots sent to the remote store, out of the snapshots this run has to send. That number is known before the first one goes: snapshots that are already complete on the remote are not counted, while after a failed sync or a new destination the run has more to send. Below the bar, a counter shows the files and bytes sent so far for the snapshot being sent. A snapshot that fails to send is counted apart, and turns the bar orange.

The retention step has no bar; it only removes old snapshots and is usually done in seconds.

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

## Email reports

After every scheduled or manual run, Mnemosynce sends an HTML email to `email_report` summarising:

- Which tasks ran and whether they succeeded
- Elapsed time per task and per step
- Days since last successful run per task
- Attached log files for any failed steps

If `email_admin` is set to a different address from `email_report`, that address is CC'd on failure-only emails.
