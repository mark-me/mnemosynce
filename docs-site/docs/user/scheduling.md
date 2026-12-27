---
icon: lucide/history
---

# Scheduling

Backups run by themselves on a schedule, and you can start one yourself at any time. All tasks follow one schedule, unless you give a task its own.

## :lucide-calendar-clock: Global schedule {#global-default-schedule}

Go to **Settings → :lucide-calendar-clock: Schedule** (or the Schedule step of the setup wizard) and fill in **Global schedule**. It is for every task without a schedule of its own.

![The Schedule page: the global schedule, and every task with its schedule and next run](../images/screens/schedule-light.webp#only-light){ .screenshot loading=lazy }
![The Schedule page: the global schedule, and every task with its schedule and next run](../images/screens/schedule-dark.webp#only-dark){ .screenshot loading=lazy }

Pick one of the ready-made schedules, or type your own as a [cron expression](#cron-expression-reference), five fields that say when:

| Preset | Expression | Description |
|--------|-----------|-------------|
| Daily 04:00 | `0 4 * * *` | Every night at 04:00 |
| Daily 22:00 | `0 22 * * *` | Every evening at 22:00 |
| Weekly Sun 03:00 | `0 3 * * 0` | Sunday nights |
| Monthly 1st | `0 4 1 * *` | First day of each month, at 04:00 |

Tick **Make backups by this schedule** and click **:lucide-save: Save**. The table with the tasks then shows the next run of each.

!!! note "Times are in the server's time zone"
    A schedule runs at the time it says on the server's clock, in summer and in winter. The Schedule page names the time zone. See [the time zone](#the-time-zone).

## :lucide-list-checks: A schedule for one task {#per-task-schedule-overrides}

The table on the Schedule page has every task, with its schedule, whether that is the **global schedule** or its **own schedule**, and its next run. A task that runs only when you start it is **Not scheduled**.

To change the schedule of a task, click **:lucide-pencil: Edit** in its row. The [task form](configuration.md#the-task-form) opens at the schedule, with three choices:

- **The global schedule**: the task runs with the others.
- **A schedule of its own**: type a cron expression. The next runs show below it.
- **Not scheduled**: the task runs only when you start it.

Click **:lucide-save: Save**, and you are back on the Schedule page.

!!! example "Example — different times for different tasks"
    A server backup runs at 04:00 while a desktop backup runs at 22:00 (when the desktop is most likely to be on):

    ```yaml
    schedule:
      cron: "0 4 * * *"
      enabled: true

    tasks:
      - name: Container_Data
        dir_source: /mnt/data
        # no schedule of its own: runs at 04:00

      - name: Desktop_Home
        dir_source: me@laptop:/home/me
        schedule:
          cron: "0 22 * * *"
          enabled: true
    ```

    You can set this directly in `backup_config.yml` or in the task form — both have the same effect.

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

- **In Docker**, the time zone is the variable `TZ` in `docker-compose.yml`, such as `TZ=Europe/Amsterdam`; see the [Docker guide](docker.md#environment-variables). Without `TZ` it is UTC.
- **Installed on the host**, it is `TZ` when that is set, and otherwise the system's time zone.

The date of a snapshot folder is the date in the same time zone.

On the two nights a year that the clock moves, a schedule between 02:00 and 03:00 (in Europe; the hour differs elsewhere) runs differently:

- **When summer time starts**, that hour does not exist: a backup at 02:30 runs once, at 03:30.
- **When summer time ends**, that hour comes twice: a backup at 02:30 runs twice, an hour apart. The second backup replaces the snapshot of the first, as any second backup on a day does.

A schedule outside that hour is not affected.

!!! note "Updating from 0.5 or earlier"
    Before 0.6.0, schedules ran in UTC. A schedule keeps its cron expression, which now means the server's time: with `TZ=Europe/Amsterdam`, `0 2 * * *` runs at 02:00 instead of 03:00 in winter and 04:00 in summer. To keep a backup at the moment it ran, change the hour on the Schedule page. Without `TZ` nothing changes.

## :lucide-play: Triggering a manual run

Click **:lucide-play: Run now** at the top of the Schedule page or the Activity page. All tasks start right away, and you go to the Activity page to watch them. You can close the page; the backup goes on.

To run a single task, click the play button next to it in the task table on the [Dashboard](monitoring.md#starting-one-task).

When every run is emailed (`email_when: every_run`, the default, with the addresses filled in), **Run now** first logs in to the [mail server](notifications.md#the-mail-server), and starts nothing when that fails, with the reason. With the other choices it starts the run anyway: most such runs send nothing, and a report that cannot be sent is noted in the application log.

!!! info
    Only one backup runs at a time. **Run now** while a backup is running, scheduled or manual, tells you a backup is already in progress and starts nothing. When a schedule is due while other tasks are being backed up, it waits for them and then runs. When it is due while the task's own previous run is still going, or still waiting, it is skipped: a task has one run at a time. The skipped run is a [missed run](monitoring.md#runs-that-did-not-happen), on the dashboard and in the next report, so a schedule whose runs take longer than the time between them shows.

## :lucide-circle-pause: Disabling a schedule

Untick **Make backups by this schedule** and save, to switch off the global schedule. For one task, choose **Not scheduled** in its [form](#per-task-schedule-overrides). The cron expression is kept, so you can switch the schedule on again later.

Click **Remove** to delete the global schedule entirely. Tasks with a schedule of their own keep running by it.

## :lucide-mail: Email reports

When reports are emailed is set on [the General page](configuration.md#the-general-page), with the email addresses: after every run, only when something failed, or in a weekly summary on a day and time of your choice. The choices are described under [email reports](notifications.md#email-reports).

## :lucide-save: After a restart {#schedule-persistence}

Schedules are part of the configuration, in `backup_config.yml`, so a restart of the server or of Docker does not lose them. A change counts as soon as you save it, on the Schedule page, in the task form or in the configuration editor.

A scheduled run that fell in the time the server was down is not run when the server is back: the dashboard warns of it, with a button to run it right away. See [Runs that did not happen](monitoring.md#runs-that-did-not-happen).
