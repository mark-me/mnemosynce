---
icon: lucide/calendar-clock
---

# How long a snapshot is kept

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.11.0](../changelog.md#v0110) | Released in v0.11.0: [#153](https://github.com/mark-me/mnemosynce/pull/153) | [#150](https://github.com/mark-me/mnemosynce/issues/150) | [Retention policy](../../user/configuration.md#retention-policy), [Browse a snapshot](snapshot-browser.md), [Where the space goes](storage-insight.md) |

## Why

The retention policy keeps daily, weekly, monthly and yearly snapshots, and removes the others after each backup. Which rule keeps a snapshot, and for how long, now shows only on a task's page under *Where the space goes*, as the names of the rules. On the Snapshots page, where a snapshot is picked to browse, check or restore from, nothing says whether it is one that stays for years or one that goes next week.

## What you see

On the Snapshots page of a task, a column **Kept** with, per snapshot:

- **A badge per rule that keeps it**: `Yearly`, `Monthly`, `Weekly`, `Daily`, each in a colour of its own, heaviest first. A snapshot can have more than one, such as the first Monday of a month. A tooltip says the rule in words, such as *The first snapshot of December 2026: kept for 13 months*.
- **Until when**: *until 2027-12-31*, the last day a rule still keeps it. The first backup after that day removes it.
- **`Goes at the next backup`**, for a snapshot no rule keeps any more, such as the oldest daily one after midnight, until the next backup runs.
- **A help link** in the column's heading, to the retention policy in the configuration guide.

The same badges and date replace the names of the rules in the *Kept by* column of the task's page under *Where the space goes*, for the local and for the remote store.

## Rules

- **From the rules the retention applies**: `kept_by()` in `space.py`, which a test holds to `delete_old_backups.sh`. Nothing is worked out a second time in the page.
- **The date follows from the rules**: the last day of the latest rule that keeps it.
    - Daily: 6 days after the snapshot.
    - Weekly, a Monday's snapshot: 34 days after it, the Sunday of the fifth week.
    - Monthly, the first snapshot of a month: the last day of the month 12 months later.
    - Yearly, the first snapshot of a year: 31 December, 5 years later.
- **Read only**: the column says what the retention will do; it changes nothing, and keeps no snapshot longer.
- **As of today, in the server's time zone**, the day the retention runs on.

## Not included

- Setting the retention policy, per task or at all: it stays fixed; see the [ideas](../ideas.md#backups). When it can be set some day, this column follows the setting.
- Keeping a snapshot longer by hand, such as a pin; see the [ideas](../ideas.md#backups).

## Done when

- [x] The Snapshots page of a task shows per snapshot the rules that keep it, as badges with the rule in words, and the date until which it is kept
- [x] A snapshot no rule keeps says it goes at the next backup
- [x] The date agrees with `kept_by()` on every day up to it, in a test
- [x] The task's page under *Where the space goes* shows the same, for the local and the remote store
- [x] The restoring guide and the configuration guide's retention policy describe it
