---
icon: lucide/calendar-days
---

# Retention policy

Old snapshots are removed by themselves, so the disk does not fill up. After each backup, Mnemosynce keeps a snapshot when one of these rules says so, and removes the others. The rules are the same for every task, and cannot be changed:

| Rule | Keeps |
|------|-------|
| Daily | The snapshot of each of the last 7 days, today included |
| Weekly | The first snapshot of this week and of each of the 4 weeks before; a week starts on Monday |
| Monthly | The first snapshot of this month and of each of the 12 months before |
| Yearly | The first snapshot of this year and of each of the 5 years before |

## :lucide-calendar-check: Until when a snapshot is kept

The **Kept** column on the [Snapshots page](restoring.md#browsing-a-snapshot-in-the-web-ui) of a task, and on its page under [Where the space goes](space.md), shows per snapshot the rules that keep it, as badges, and the last day they do: *until 2027-12-31*. The first backup after that day removes it. Below the table is what each badge means. The date follows from the rules, as of today:

| Rule | Kept until |
|------|------------|
| Daily | 6 days after the snapshot |
| Weekly | The Sunday 4 weeks after the week it was made in |
| Monthly | The last day of the same month a year later |
| Yearly | 31 December, 5 years later |

A snapshot with more than one rule, such as the first snapshot of a year, which is also the first of its month, is kept until the latest of them. *Goes at the next backup* means no rule keeps it any more: the next backup removes it.

## :lucide-clock-alert: When the server's clock is wrong {#wrong-clock}

The rules count from the day the backup runs, so they need a clock that is right. A server without a clock battery can start with an old date, until it fetches the time from the network. Mnemosynce guards your snapshots against that:

- **The clock is behind**: a snapshot dated after today always stays.
- **The clock is far ahead**: when there is more than a year between two of the 7 newest snapshots, no old snapshots are removed and nothing is sent to the remote store. The run fails, and the [history](monitoring.md#full-history) says between which dates the gap is. Check the clock, and remove the folder of the snapshot with the wrong date from the local store. When both dates are right, as after a pause of more than a year, wait: it ends by itself once there are 7 snapshots after the gap.

A clock that is less than a year ahead is not noticed. The first snapshots of the months and years then stay, but daily and weekly ones can go too early. `timedatectl` shows whether the clock of your server is synchronized.
