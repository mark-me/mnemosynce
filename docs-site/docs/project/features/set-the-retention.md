---
icon: lucide/sliders-horizontal
---

# A retention policy you can set

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.9.0](../roadmap.md#v190) | In progress | [#334](https://github.com/mark-me/mnemosynce/issues/334) | [Retention policy](../../user/retention.md), [How long a snapshot is kept](retention-in-snapshots.md), [Pin a snapshot](pin-a-snapshot.md) |

## Why

Mnemosynce keeps the snapshots of 7 days, 5 weeks, 13 months and 6 years, for every task, and that cannot be changed. For photos that is less than you may want, and for a folder with large files that change every day it can fill the drive. The only way out now is to buy a larger drive or to leave the task out.

## What you see

`retention` in the configuration, for all tasks and for one:

```yaml
retention:
  daily: 7
  weekly: 5
  monthly: 13
  yearly: 6

tasks:
  - name: Downloads
    dir_source: /srv/downloads
    retention:
      monthly: 2
      yearly: 0
```

- **The General page** has the four numbers, for every task, under [*More settings*](shorter-forms.md).
- **The task form** has them for one task, in the same place. An empty field follows the General page, and shows the number that then counts.
- **Before you keep less**, the page names per task the snapshots that the next backup would remove, and asks you to confirm it.
- **The Snapshots page and *Where the space goes*** show the rules that keep a snapshot and until when, by the policy of that task.

## Rules

### The numbers

- **Without `retention` nothing changes**: the numbers above are the defaults, and what is kept today.
- **They count periods, this one included**: `weekly: 5` keeps the first snapshot of this week and of each of the 4 weeks before. A day, week, month or year without a backup counts too, as now.
- **A task takes what it does not set from the policy for all tasks**, number by number, and what is not set there from the defaults.
- **0 switches a rule off**, but `daily` is at least 1: the snapshot a backup just made always stays.
- **Something else than a whole number is refused**, as is a name that is not one of the four.

### Keeping less, or more

- **The page shows what would go before it saves**: per task how many snapshots and their dates, counted as of today. It says that they go from the remote store too. Nothing is saved until you confirm it.
- **A save that removes nothing asks nothing.**
- **The configuration editor and putting an older version back** say the same before they save.
- **Nothing is removed at the save itself.** The next backup of the task does it, so until then you can go back.
- **Keeping more does not bring back what was removed**: it counts from the snapshots there are.

### The engine

- **The rules are in one place.** They are now in the script that removes and again in the code that shows them. One of the two gets them from the other, so a page cannot say something else than what happens.
- **The remote store follows the local one**, as now: what the retention removes here is removed there by the next sync.
- **A clock that is far ahead is still noticed**, with every policy. The check looks for a gap of more than a year between the 7 newest snapshots now. With few daily ones, such a gap can be right.
- **An older version ignores `retention`** and keeps by the fixed numbers, so it removes what you chose to keep longer. The guide says so, for whoever goes back.

## Not included

- A policy of its own for the remote store, such as keeping more there. The sync sends what the local store has, and would have to work in another way.
- Keeping by size or by free space.
- Snapshots by the hour: there is one per day.

## Done when

- [ ] A configuration without `retention` keeps exactly the same snapshots as before, on every day of several years, in a test
- [ ] The policy for all tasks and that of a task decide what is removed, here and on the remote store
- [ ] The rules are in one place, and every page that shows them follows the policy of the task
- [ ] A clock that is far ahead is noticed with every policy, and a policy with few snapshots gives no false alarm
- [ ] The General page and the task form set it, and name what would be removed before a save, with a keyboard and a screen reader too
- [ ] The configuration editor and putting a version back name it as well
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
