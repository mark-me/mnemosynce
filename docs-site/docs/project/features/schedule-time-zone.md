---
icon: lucide/globe-2
---

# The time zone of schedules

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.6.0](../changelog.md#v060) | Released in v0.6.0: [#94](https://github.com/mark-me/mnemosynce/pull/94) | [#54](https://github.com/mark-me/mnemosynce/issues/54) | [Known issues: scheduling](../known-issues.md#scheduling) |

## Why

Cron expressions are in UTC. A backup set for 02:00 runs at 03:00 or 04:00 in the Netherlands, and moves by an hour when summer time starts or ends. The schedule page says UTC with each time, but it is easy to get wrong, and the times in the history and the progress view are UTC too.

## What you see

Schedules run in the server's time zone, and every page names it: the Schedule page and the setup wizard say which zone the times are in, and every time in the web UI and the report email carries the zone's abbreviation, such as *02:00 CET*. The [scheduling guide](../../user/scheduling.md#the-time-zone) explains it.

The two options that were weighed:

| | UTC, as now | The server's time zone |
| - | ----------- | ---------------------- |
| A backup at 02:00 | at 02:00 UTC, 03:00 or 04:00 local | at 02:00 local, all year |
| Summer time | the local time moves by an hour | the time stays; on the nights the clock moves, 02:30 runs twice, or once an hour later |
| Several servers | all run at the same moment | each by its own clock |
| Setting | none | `TZ` for the container, which many installs set already |

**Decided: the server's time zone.** It is what people mean when they write 02:00, and the times on every page are then local too. The date of a snapshot folder and the times in the report email already followed the server's clock, so the web UI and the schedules now agree with them.

## Rules

- **The time zone comes from `TZ`**, otherwise from the system (`/etc/localtime`), otherwise UTC. The Docker image has no `/etc/localtime`, so a container without `TZ` keeps working as before. An installation on the host follows the host's clock, as `date` in the backup scripts already did.
- **The schedule page names the time zone** with each time, as it names UTC now.
- **Existing schedules** keep their cron expression; after the update they mean local time. They are not converted: a conversion from UTC is right for only half the year. The changelog and the scheduling guide say so, with how to change the hour.
- **The nights the clock moves**: a time in the hour that summer time skips runs once, an hour later; a time in the hour that comes twice when it ends runs twice, and the second backup replaces the day's snapshot of the first.
- **Times on the pages** (history, progress view, dashboard) are shown in the same time zone.

## Not included

- A time zone per task.

## Decisions

- **The server's time zone**, not UTC.
- **Existing cron expressions are kept**, not converted on the first start, and the change is announced in the changelog and the scheduling guide.

## Done when

- [x] The decision is made and written down here
- [x] Schedules run in the chosen time zone, and every page names it
- [x] The known issue is gone from the [known issues](../known-issues.md) page, or kept there as a decision
