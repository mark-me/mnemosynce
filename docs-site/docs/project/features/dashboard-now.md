---
icon: lucide/gauge
---

# A dashboard that says how things are now

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.5.0](../changelog.md#v150) | Released in v1.5.0: [#314](https://github.com/mark-me/mnemosynce/pull/314), [#315](https://github.com/mark-me/mnemosynce/pull/315), [#316](https://github.com/mark-me/mnemosynce/pull/316) | [#278](https://github.com/mark-me/mnemosynce/issues/278) | [Monitoring](../../user/monitoring.md#dashboard), [A running backup on the dashboard](running-backup.md) |

## Why

You open the dashboard to see whether your backups are in order. The largest figures on it count every run since the installation, so a failure from months ago is still there in red, and nothing says whether things are right today. The task table counts as well: whether the last backup of a task succeeded takes reading the list below it. There, every run shows all its steps, also when all went well.

## What you see

- **One line at the top** with the state now, such as *All 4 tasks have a good backup. Next: photos, tonight at 03:00.* When something is wrong it says how many tasks need a look, and names them.
- **The warnings** right below it, as now, each with what to do.
- **Per task, the last result**: succeeded, failed, stopped or interrupted, and when; then how long it usually takes, the space, and the buttons to start it and to open its snapshots and history.
- **Recent runs**, one line each. The steps show only for a run in which something went wrong, with the step where it happened.
- **The stores**, as now.

### Where everything goes {#where-everything-goes}

| What you can do now | Where it is afterwards |
| ------------------- | ---------------------- |
| See the setup checklist, a running backup and the warnings, and act on them | The same place |
| See the number of runs, successful, failed and stopped | The history, at the top, for all tasks or one |
| See the success rate of a task | The history of that task, at the top, over all runs or [from a moment you choose](#counting-from-a-moment) |
| See the last run | Per task, in the table |
| See how full the stores are | The same place |
| See the usual duration and the space of a task | The same place |
| Start a task, open its snapshots or its history | The same place |
| See the steps of a recent run | On the dashboard when something went wrong; otherwise in the history |

## Rules

- **All is well** when the last finished backup of every task succeeded and no warning about a task, a store or a source is open.
- **A task that never ran** is named as such, and is not a fault: its first backup is still to come.
- **A run you stopped** is not a failure: the last run before it that finished counts, and the table shows that it was stopped.
- **A restore or a check** does not count as a backup.
- **A failed sync** counts as something wrong, as the second copy is missing.
- **While a backup runs**, the line says how things were before it, and the card shows the run.
- **Without a schedule that is on**, the line says that no backup is planned.
- **A step that was skipped** because an earlier one failed shows as skipped, not as failed.
- **The state is told in words**, not by colour alone, and is also there on a phone.

### Counting from a moment you choose {#counting-from-a-moment}

Failures from long ago, such as those by a fault in Mnemosynce that is fixed, would stay in the success rate for good. **Count again from now**, above the history, starts it over ([#307](https://github.com/mark-me/mnemosynce/issues/307)):

- **It is for the tasks you look at**: all of them, or one. For all tasks it takes the place of what was chosen for a task on its own.
- **It asks first**, and the history then says since when it counts, with a button to count everything again.
- **Only the counts change**: the number of runs, successful, failed and stopped, and the success rate. A run counts when it started after that moment.
- **No run is deleted.** Every run stays in the history, with its steps and logs.
- **Nothing else looks at that moment**: the line at the top of the dashboard, the warnings, the last good backup, the usual duration and the weekly summary stay as they are.

## Not included

- Deleting runs from the history: the warnings about late backups and the usual duration need them too, and it could not be undone.
- Choosing what the dashboard shows.
- Charts of the runs over time.

## Done when

- [x] The first line is right for each case under Rules, with a test for each
- [x] Everything in the table above can be found in its new place, with a test for each
- [x] The last result of each task shows on a phone
- [x] A run that went well takes one line
- [x] The runs can be counted from a moment you choose, and all of them again, without deleting any
- [x] The monitoring guide and its screenshots are updated, in the app and in Dutch
