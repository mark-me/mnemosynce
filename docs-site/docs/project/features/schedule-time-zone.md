---
icon: lucide/globe-2
---

# The time zone of schedules

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../roadmap.md#v060-a-backup-you-can-trust) | Planned: a decision first | [#54](https://github.com/mark-me/mnemosynce/issues/54) | [Known issues: scheduling](../known-issues.md#scheduling) |

## Why

Cron expressions are in UTC. A backup set for 02:00 runs at 03:00 or 04:00 in the Netherlands, and moves by an hour when summer time starts or ends. The schedule page says UTC with each time, but it is easy to get wrong, and the times in the history and the progress view are UTC too.

## What you see

This is a decision first. The two options:

| | UTC, as now | The server's time zone |
| - | ----------- | ---------------------- |
| A backup at 02:00 | at 02:00 UTC, 03:00 or 04:00 local | at 02:00 local, all year |
| Summer time | the local time moves by an hour | the time stays; on the night the clock moves, 02:30 happens twice or not at all |
| Several servers | all run at the same moment | each by its own clock |
| Setting | none | `TZ` for the container, which many installs set already |

The proposal is **the server's time zone**: it is what people mean when they write 02:00, and the times on every page can then be local too.

## Rules

If the server's time zone is chosen:

- **The time zone comes from `TZ`**, or UTC when it is not set, so an install without `TZ` keeps working as before.
- **The schedule page names the time zone** with each time, as it names UTC now.
- **Existing schedules** keep their cron expression; after the update they mean local time. The changelog and the update notes say so, with how to convert.
- **Times on the pages** (history, progress view, dashboard) are shown in the same time zone.

## Not included

- A time zone per task.

## Open questions

- The decision itself.
- Whether to convert existing cron expressions on the first start after the update, or leave that to the user.

## Done when

- [ ] The decision is made and written down here
- [ ] Schedules run in the chosen time zone, and every page names it
- [ ] The known issue is gone from the [known issues](../known-issues.md) page, or kept there as a decision
