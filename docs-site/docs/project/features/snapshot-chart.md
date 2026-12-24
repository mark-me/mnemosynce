---
icon: lucide/chart-bar
---

# The size of the snapshots in a chart

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.1.0](../changelog.md#v110) | Released in v1.1.0: [#200](https://github.com/mark-me/mnemosynce/pull/200) | [#192](https://github.com/mark-me/mnemosynce/issues/192) | [Where the space goes](storage-insight.md), [How long a snapshot is kept](retention-in-snapshots.md), [Retention policy](../../user/configuration.md#retention-policy) |

## Why

The Snapshots page of a task says what each snapshot added and which rule keeps it, as a column of numbers and a column of badges. Which snapshots are the large ones, and whether the space goes to the daily, the weekly or the monthly ones, takes reading and adding up.

## What you see

Above the list of a task's snapshots, a line with the total per rule, such as *Daily 1.5 GB · Weekly 2.1 GB · Monthly 4.8 GB · Yearly 180 GB*, which is also the legend. It opens a chart with one horizontal bar per snapshot, newest first:

- **The length** is what the snapshot added: new or changed since the snapshot before it.
- **The colour** is the rule that keeps it: yearly, monthly, weekly or daily, as in the badges of the *Kept* column.
- **On hover or focus**: the date, what it added, its size as a full copy, what deleting it would free, and until when it is kept.
- **One line of explanation**: a weekly or monthly bar is often longer because it covers the changes of more days.

## Rules

- **From the figures that are counted already**, after the last backup, as in the *Added* column. Opening the page counts nothing.
- **Each snapshot counts for one rule**, the heaviest that keeps it, so the totals add up to what all snapshots added.
- **The oldest snapshot is the base**: everything in it is new, so its bar would make the others vanish. When it is far longer than the rest it is cut off, with a visible break and its size next to it.
- **The total of a rule is not what dropping that rule would free**: later snapshots share its files. The text does not suggest it.
- **A snapshot no rule keeps** has a colour of its own, *goes at the next backup*.
- **A snapshot that is not counted yet** has no bar, and says so.
- **Not by colour alone**: the rule is in the text of each bar too, and the list below stays, with the same figures.
- **Nothing from outside**: drawn by the page itself, as the web UI works [without internet](offline-web-ui.md).

## Not included

- The remote store. Its figures are on the task's page under *Where the space goes*.
- The space over time; the chart shows the snapshots there are now.
- Setting the retention from the chart; the policy stays fixed.

## Decisions

- **The chart is closed until it is opened**, and the browser remembers it: open, it is a screen high, and would push the list down. The totals show either way.
- **The oldest bar is cut off only when it is more than three times as long as the next one.** Where the differences are small, every bar keeps its proportions.
- **The colours are one series of blues**, stronger the longer a rule keeps a snapshot, as the rules have an order. The badges of the *Kept* column have the same colours, on the task's page under *Where the space goes* too.

## Done when

- [x] The Snapshots page of a task shows a bar per snapshot, in the colour of its rule
- [x] The bars agree with the *Added* column, and the totals per rule add up to all of them
- [x] The smaller bars can be told apart next to a large oldest snapshot
- [x] It reads well in the light and the dark theme, on a phone, and with a screen reader
- [x] The restoring guide describes it, with a screenshot
