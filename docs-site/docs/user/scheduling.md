---
icon: lucide/history
---

# Scheduling

Backups can run on a fixed schedule using standard cron expressions, or be triggered manually from the web UI at any time. Each task can run on the global default schedule or on its own independent schedule.

## :lucide-history: Global default schedule

Go to **:lucide-history: Schedule** in the navigation bar (or the Schedule step of the setup wizard) and set a cron expression under **Global default schedule**. This applies to every task that does not have its own override.

![The Schedule page: the global schedule, the upcoming runs, and the tasks' own schedules](../images/screens/schedule-light.webp#only-light){ .screenshot loading=lazy }
![The Schedule page: the global schedule, the upcoming runs, and the tasks' own schedules](../images/screens/schedule-dark.webp#only-dark){ .screenshot loading=lazy }

Enter a five-field cron expression or pick a preset:

| Preset | Expression | Description |
|--------|-----------|-------------|
| Daily 04:00 | `0 4 * * *` | Every night at 04:00 |
| Daily 22:00 | `0 22 * * *` | Every evening at 22:00 |
| Weekly Sun 03:00 | `0 3 * * 0` | Sunday nights |
| Monthly 1st | `0 4 1 * *` | First day of each month, at 04:00 |

Check **Enable automatic scheduling** and click **:lucide-save: Save**. The upcoming runs table updates immediately to show the next scheduled time for each task.

!!! note "Times are in the server's time zone"
    A schedule runs at the time it says on the server's clock, in summer and in winter. The Schedule page names the time zone. See [the time zone](#the-time-zone).

## :lucide-list-checks: Per-task schedule overrides

Below the global schedule, the **Per-task overrides** section shows a card for each task. Tasks that inherit the global schedule are labelled **inherits global**. To give a task its own schedule:

1. Enter a cron expression in that task's card.
2. Check **Enable for this task**.
3. Click **:lucide-save: Save override**.

The task card is then labelled **override** and its row in the upcoming runs table shows the task-specific cron.

To revert a task back to the global schedule, click **Reset** on its card. The [task form](configuration.md#the-task-form) sets the same: the global schedule, one of its own, or none.

!!! example "Example — different times for different tasks"
    A server backup runs at 04:00 while a desktop backup runs at 22:00 (when the desktop is most likely to be on):

    ```yaml
    schedule:
      cron: "0 4 * * *"
      enabled: true

    tasks:
      - name: Container_Data
        dir_source: /mnt/data
        # no override — inherits 04:00

      - name: Desktop_Home
        dir_source: me@laptop:/home/me
        schedule:
          cron: "0 22 * * *"
          enabled: true
    ```

    You can set this directly in `backup_config.yml` or through the Schedule page — both have the same effect.

## :lucide-asterisk: Cron expression reference

```
┌───────── minute  (0–59)
│ ┌─────── hour    (0–23)
│ │ ┌───── day     (1–31)
│ │ │ ┌─── month   (1–12)
│ │ │ │ ┌─ weekday (0–7, Sun=0 or 7)
│ │ │ │ │
0 4 * * *
```

Special characters: `*` any, `,` list, `-` range, `/` step. Weekdays can also be written as names: `sun`, `mon` … `sat`, so `mon-fri` is the same as `1-5`.

When both the day and the weekday are set, a day matches when either matches, as in cron: `0 4 1 * mon` runs every Monday and on the 1st. A field that starts with `*`, such as `*/2`, counts as not set, so `0 4 */2 * mon` runs only on a Monday with an odd date.

Use [crontab.guru](https://crontab.guru) to check an expression before saving.

## :lucide-clock: The time zone

Schedules run in the server's time zone, and every time in the web UI and the report email is shown in it, with the zone's abbreviation, such as *02:00 CET*. The Schedule page names the zone.

- **In Docker**, the time zone is `TZ` in the container's environment, such as `TZ=Europe/Amsterdam`; see the [Docker guide](docker.md#environment-variables). Without `TZ` it is UTC.
- **Installed on the host**, it is `TZ` when that is set, and otherwise the system's time zone.

The date of a snapshot folder is the date in the same time zone.

On the two nights a year that the clock moves, a schedule between 02:00 and 03:00 (in Europe; the hour differs elsewhere) runs differently:

- **When summer time starts**, that hour does not exist: a backup at 02:30 runs once, at 03:30.
- **When summer time ends**, that hour comes twice: a backup at 02:30 runs twice, an hour apart. The second backup replaces the snapshot of the first, as any second backup on a day does.

A schedule outside that hour is not affected.

!!! note "Updating from 0.5 or earlier"
    Before 0.6.0, schedules ran in UTC. A schedule keeps its cron expression, which now means the server's time: with `TZ=Europe/Amsterdam`, `0 2 * * *` runs at 02:00 instead of 03:00 in winter and 04:00 in summer. To keep a backup at the moment it ran, change the hour on the Schedule page. Without `TZ` nothing changes.

## :lucide-play: Triggering a manual run

Click **:lucide-play: Run now** on the Schedule page or the Progress page. All tasks run immediately in a background thread and you are redirected to the Progress view to watch them live.

To run a single task, click the play button next to it in the task table on the [Dashboard](monitoring.md#starting-one-task).

When every run is emailed (`email_when: every_run`, the default, with the addresses filled in), **Run now** first logs in to the [mail server](notifications.md#the-mail-server), and starts nothing when that fails, with the reason. With the other choices it starts the run anyway: most such runs send nothing, and a report that cannot be sent is noted in the application log.

!!! info
    Only one backup runs at a time. **Run now** while a backup is running, scheduled or manual, tells you a backup is already in progress and starts nothing. A schedule that fires while a backup of other tasks is running waits for it to finish and then runs. A schedule that fires while the task's own previous run is still going, or still waiting, is skipped: a task has one run at a time. The skipped run is a [missed run](monitoring.md#runs-that-did-not-happen), on the dashboard and in the next report, so a schedule whose runs take longer than the time between them shows.

## :lucide-circle-pause: Disabling a schedule

Uncheck **Enable automatic scheduling** (or **Enable for this task** for an override) and click **Save**. The cron expression is preserved so you can re-enable it without retyping it.

Click **Remove** to delete the global schedule entirely, or **Reset** on a task card to remove its override and revert to the global schedule.

## :lucide-mail: Email reports

The **Email reports** card on the Schedule page sets when reports are emailed: after every run, only when something failed, or in a weekly summary on a day and time of your choice. The choices are described under [email reports](notifications.md#email-reports).

## :lucide-save: Schedule persistence

Schedules are stored directly in `backup_config.yml` under the top-level `schedule` key (global) and under each task's `schedule` key (override). They are reloaded automatically when the server starts, and after every save of the configuration, from the Schedule page, the task form or the YAML editor. Restarting Docker does not lose the schedule.

A scheduled run that fell in the time the server was down is not run when the server is back: the dashboard warns of it, with a button to run it right away. See [Runs that did not happen](monitoring.md#runs-that-did-not-happen).
