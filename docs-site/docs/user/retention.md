---
icon: lucide/calendar-days
---

# Retention policy

Old snapshots are removed by themselves, so the disk does not fill up. After each backup, Mnemosynce keeps a snapshot when one of these rules says so, or when you [pinned](#pin-a-snapshot) it, and removes the others. Unless you set [numbers of your own](#your-own-numbers), these are the rules, for every task:

| Rule | Keeps |
|------|-------|
| Daily | The snapshot of each of the last 7 days, today included |
| Weekly | The first snapshot of this week and of each of the 4 weeks before; a week starts on Monday |
| Monthly | The first snapshot of this month and of each of the 12 months before |
| Yearly | The first snapshot of this year and of each of the 5 years before |

## :lucide-sliders-horizontal: Your own numbers {#your-own-numbers}

How many days, weeks, months and years count, you set under **What is kept**, in *More settings*:

- on [the General page](configuration.md#the-general-page), for all tasks;
- in [the task form](configuration.md#the-task-form), for one task.

An empty field shows the number that counts. In the [configuration](configuration.md) it is `retention`:

```yaml
retention:          # for every task
  monthly: 24

tasks:
  - name: Downloads
    dir_source: /srv/downloads
    retention:      # for this task
      monthly: 2
      yearly: 0
```

| Setting | Keeps | Default |
|---------|-------|---------|
| `daily` | The snapshots of this many days, today included; at least 1 | `7` |
| `weekly` | The first snapshot of each of this many weeks, this one included | `5` |
| `monthly` | The first snapshot of each of this many months, this one included | `13` |
| `yearly` | The first snapshot of each of this many years, this one included | `6` |

- **Set only what you want to change.** A task takes a number it does not set from the one for all tasks, and else the default. *Downloads* above keeps 7 days, 5 weeks and 2 months.
- **`0` switches a rule off.** `daily` is at least 1, so the snapshot a backup just made always stays.
- **A period without a backup counts too**: `daily: 7` is the last 7 days, not the last 7 snapshots.
- **Something else than a whole number is refused**, when you save and when a backup starts.

### Before you keep less {#keeping-less}

A save that keeps less first names, per task, the snapshots that the next backup removes. Nothing is saved until you click **Save and keep less**. The General page, the task form, the YAML editor and putting [an earlier version](configuration.md#the-history-of-the-configuration) back all ask it. A save that removes nothing does not ask.

![The question before a save that keeps less, with the snapshots that would go per task](../images/screens/keep-less-light.webp#only-light){ .screenshot loading=lazy }
![The question before a save that keeps less, with the snapshots that would go per task](../images/screens/keep-less-dark.webp#only-dark){ .screenshot loading=lazy }

The save itself removes nothing either. The next backup of the task does, from the local store and then from the remote store. Until it runs, you can put the old numbers back. After it, higher numbers bring nothing back: they count from the snapshots there are.

!!! warning "Going back to a version before v1.9.0"

    An older version ignores `retention` and keeps by the default numbers. Its first backup removes what you chose to keep longer, from both stores. Switch the schedule off before you go back, if you want to keep those snapshots.

## :lucide-pin: Pin a snapshot {#pin-a-snapshot}

A snapshot that matters more than its date says, such as the one from just before a large upgrade, you can pin. It then stays in both stores until you unpin it, whatever the rules say.

On the [Snapshots page](restoring.md#browsing-a-snapshot-in-the-web-ui) of a task, choose **:lucide-pin: Pin** in the menu of the snapshot, **:lucide-ellipsis:**. A note can go with it, such as *before the upgrade*. The list shows it next to the snapshot, with a badge *Pinned*.

![Pinning a snapshot, with a note, and what unpinning it would mean](../images/screens/pin-light.webp#only-light){ .screenshot loading=lazy }
![Pinning a snapshot, with a note, and what unpinning it would mean](../images/screens/pin-dark.webp#only-dark){ .screenshot loading=lazy }

**Unpin, or change the note**, in the same menu, opens the page again. It says until when the rules keep the snapshot once it is unpinned, or that the next backup removes it.

- **The other snapshots stay as they would without the pin.** A pinned one counts for the rules as any other.
- **It keeps its space.** What removing it would free is under [Where the space goes](space.md).
- **While a backup of the task runs** you cannot pin or unpin. Try again when it is done.

### The snapshot of today {#pinned-today}

A second backup on a day normally replaces the snapshot of that day. While that snapshot is pinned, the task makes no other backup that day, by the schedule or by hand, and its command before the backup does not run. That is not a failure: the history and the email report say why there was no backup. The old snapshots are still cleaned up and the sync still runs. The next day the backups go on as usual.

### Where the pins are kept

In `pins.json` in the task's folder on the local store. The next backup brings it to the remote store. A new, empty local store does not remove the pins that are there.

When the file cannot be read, no snapshot is removed and the run fails, with the reason in the [history](monitoring.md#full-history). Correct the file, or remove it to go on without pins.

!!! warning "Going back to a version before v1.9.0"

    An older version does not know pins: its first backup removes a pinned snapshot that no rule keeps, from both stores. Copy the snapshot somewhere else first.

## :lucide-calendar-check: Until when a snapshot is kept

The **Kept** column on the [Snapshots page](restoring.md#browsing-a-snapshot-in-the-web-ui) of a task, and on its page under [Where the space goes](space.md), shows per snapshot the rules that keep it, as badges, and the last day they do: *until 2027-12-31*. The first backup after that day removes it. Below the table is what each badge means. Both follow the numbers of that task. With the default numbers the date is:

| Rule | Kept until |
|------|------------|
| Daily | 6 days after the snapshot |
| Weekly | The Sunday 4 weeks after the week it was made in |
| Monthly | The last day of the same month a year later |
| Yearly | 31 December, 5 years later |

A snapshot with more than one rule, such as the first snapshot of a year, which is also the first of its month, is kept until the latest of them. *Goes at the next backup* means no rule keeps it any more: the next backup removes it. A [pinned](#pin-a-snapshot) snapshot shows *Pinned* and its note instead, as it has no last day.

## :lucide-clock-alert: When the server's clock is wrong {#wrong-clock}

The rules count from the day the backup runs, so they need a clock that is right. A server without a clock battery can start with an old date, until it fetches the time from the network. Mnemosynce guards your snapshots against that:

- **The clock is behind**: a snapshot dated after today always stays.
- **The clock is far ahead**: when there is more than a year between two of the 7 newest snapshots, and the last backup did not leave them so, no old snapshots are removed and nothing is sent to the remote store. The run fails, and the [history](monitoring.md#full-history) says between which dates the gap is. Check the clock, and remove the folder of the snapshot with the wrong date from the local store. When both dates are right, as after a pause of more than a year, wait: it ends by itself once there are 7 snapshots after the gap.

A clock that is less than a year ahead is not noticed. The first snapshots of the months and years then stay, but daily and weekly ones can go too early. `timedatectl` shows whether the clock of your server is synchronized.
