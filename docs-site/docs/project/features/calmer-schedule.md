---
icon: lucide/calendar-clock
---

# A calmer Schedule page

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.5.0](../changelog.md#v150) | Released in v1.5.0: [#310](https://github.com/mark-me/mnemosynce/pull/310), [#312](https://github.com/mark-me/mnemosynce/pull/312), [#313](https://github.com/mark-me/mnemosynce/pull/313) | [#277](https://github.com/mark-me/mnemosynce/issues/277) | [Scheduling](../../user/scheduling.md), [A form to edit tasks](task-form.md), [A form for the general settings](settings-form.md) |

## Why

The Schedule page is about five things at once: the global schedule, the next runs, a form for each task, when reports are emailed, and how a cron expression works. With four tasks it has fourteen buttons, and on a phone it is several screens long. Each task is there twice, and its schedule can be set in the task form as well.

## What you see

- **The global schedule** at the top, as now: the cron expression, the ready-made schedules, on or off, and remove.
- **One table with every task**: its schedule, whether that is the global one, its own or none, its next run, and a link that opens the schedule in the task form.
- **Run now**, for all tasks, as a button at the top of the page.
- **Email reports are on the General page**, with the email addresses: when to email, and the day and time of the weekly summary.
- **Cron expressions are explained in the guide**, one click from the field.

### Where everything goes {#where-everything-goes}

| What you can do now | Where it is afterwards |
| ------------------- | ---------------------- |
| Set, switch off or remove the global schedule | The same place |
| Pick a ready-made schedule | The same place |
| See when each task runs next | The table with every task |
| Give a task its own schedule | The task form, from the link in the table |
| Switch off a task's schedule | The task form: *Not scheduled* |
| Let a task follow the global schedule again | The task form: *The global schedule* |
| Start all tasks | The button at the top |
| See that a backup is running | At the button, as now |
| Choose when reports are emailed | The General page, under email |
| Read how a cron expression works | The guide, and crontab.guru, both linked at the field |
| See the time zone | The top of the page, and next to the time of the weekly summary |

## Rules

- **Nothing changes in the file**: the same fields in `backup_config.yml`, with the same values.
- **A task whose own schedule is switched off keeps its cron expression**, and gets it back when it is switched on again.
- **After a save in the task form** that was opened from the Schedule page, you are back on the Schedule page.
- **When to email can be chosen while email is off.** It counts once email is on, and the page says so.
- **On the General page there is one save** for everything, email reports included.
- **An old link to the email reports** on the Schedule page still helps: the page says where they went, for this release.
- **The setup wizard keeps its own schedule step**, for the global schedule.

## Not included

- Choosing days and times without a cron expression.
- Another way to schedule than cron.

## Done when

- [x] Everything in the table above can be done in its new place, with a test for each
- [x] A task is on the page once
- [x] Saving the email reports on the General page keeps the comments, order and unknown fields of the file
- [x] The page fits a phone without a table that scrolls sideways
- [x] The guides and screenshots of scheduling, the General page and email reports are updated, in the app and in Dutch
