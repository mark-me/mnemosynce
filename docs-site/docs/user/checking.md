---
icon: lucide/shield-check
---

# Checking a snapshot

A run that succeeded says a backup was written, not that it can be read back. A disk can lose a bit years later, and a file can be damaged on the way to the remote store. A check reads every file of a snapshot again and compares it with another copy, so you find a damaged file before you need it.

![The result of a monthly check that found a file that differs on the remote store](../images/screens/check-light.webp#only-light){ .screenshot loading=lazy }
![The result of a monthly check that found a file that differs on the remote store](../images/screens/check-dark.webp#only-dark){ .screenshot loading=lazy }

## :lucide-play: Starting a check

On the **Snapshots** page of a task, the menu **:lucide-ellipsis:** of a snapshot offers two checks:

- **Check against the remote store**: the snapshot here against the same snapshot on the remote store, file by file. Only a snapshot that was sent to the remote store completely can be checked this way; for one that was not, the choice is greyed out and says so.
- **Check against the source**: the snapshot against the source as it is now, leaving out the task's current `excludes`.

While a backup, a restore or another check runs, both are greyed out, and the menu says why.

Each side reads its own files and works out a short code for each, a *checksum*. Only those codes travel over the network, not your files. When the codes differ, the content does too, also when the size and the time are the same. A check changes nothing: not in the snapshot, the remote store or the source. It compares names, content and where a link points, not who owns a file or when it was changed.

!!! tip "A file the check found"

    Nothing is repaired: the check names each file. Put a good copy back by [restoring](restoring.md#putting-a-file-back-where-it-came-from) it, from a snapshot that checked well or from the source, and check the disk the damaged copy was on.

## :lucide-list: What a check finds

By kind:

| Kind | Against | Means | A fault |
| ---- | ------- | ----- | ------- |
| **Missing** | remote store | in the snapshot, not on the remote store | yes |
| **Extra** | remote store | on the remote store, not in the snapshot | yes |
| **Different** | remote store | on both, with another content | yes |
| **Damaged** | source | the same size and time as in the source, another content: one of the two copies is damaged | yes |
| **Changed** | source | changed in the source since the backup | no |
| **Added** | source | made in the source since the backup | no |
| **Removed** | source | removed from the source since the backup | no |

Against the source, a file that changed after the backup differs, as it should; only a file whose content differs while its size and time do not is a fault. A file the check cannot read counts as different: it does not pass.

- **It runs as a run.** The check shows in the dashboard's card and on the [Activity page](monitoring.md#progress-view), with the files read of how many. It does not start while a backup, a restore or another check runs, and a scheduled backup waits until it has finished. A backup of the task started from the command line holds it off too.
- **It reads everything**, so a check of a large task takes as long as reading it from disk. **:lucide-square: Stop the check** on the Activity page ends it; nothing has to be undone. It then shows as *Stopped*, or as *Failed* when it had already found a fault.
- **The result** goes into the [run history](monitoring.md#full-history), marked *Check*, with the files and bytes read. The *Checked* column of the Snapshots page shows the last check of each snapshot; click it for the result, with each difference by path. At most 1,000 differences are listed, faults first, all of them counted.

## :lucide-calendar-clock: The monthly check

On the first night of each month, Mnemosynce checks the newest snapshot of each task that was sent to the remote store, against the remote store. It starts at the first whole hour from 01:00 to 05:00 at which no backup is scheduled, and when a backup runs all the same, it waits for it. A task with no snapshot on the remote store yet gets its newest snapshot checked, which then says it was not sent.

To switch it off, set `monthly_check: false` in the [configuration](configuration.md#monthly-check).

## :lucide-mail: Emails

A check that finds a fault is emailed at once, to `email_report`, with `email_admin` in copy, listing the first 50 differences, and gives a [notification](notifications.md#how-you-hear-that-something-is-wrong) when that is set. So is a monthly check that could not be done, such as when the remote store could not be reached. Every check, emailed or not, is also listed in the next [report after a run](notifications.md#email-reports), and with `email_when: weekly` in the [weekly summary](notifications.md#the-weekly-summary). A check you stopped is not emailed.
