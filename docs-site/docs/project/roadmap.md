---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### 🔔 v1.1.0 · Stepping in and being told {#v110}

- ✅ Stop a running backup, from the progress view or the dashboard, with every snapshot left whole · [Design](features/stop-backup.md) · [#190](https://github.com/mark-me/mnemosynce/issues/190)
- ✅ Push notifications through ntfy, Gotify or a webhook, next to email or instead of it · [Design](features/push-notifications.md) · [#191](https://github.com/mark-me/mnemosynce/issues/191)
- ✅ A chart on the Snapshots page: what each snapshot added, and how much goes to the daily, weekly, monthly and yearly ones · [Design](features/snapshot-chart.md) · [#192](https://github.com/mark-me/mnemosynce/issues/192)
- ✅ Email through a mail server without a password, such as a relay in the home network · [Design](features/mail-without-password.md) · [#198](https://github.com/mark-me/mnemosynce/issues/198)
- ✅ The weekly retention keeps the first snapshot of each week, so a weekly backup on another day than Monday has weekly snapshots too · [#197](https://github.com/mark-me/mnemosynce/issues/197)

### ♿ v1.2.0 · For everyone {#v120}

- A web UI that works with a keyboard and a screen reader, with enough contrast in both themes · [Design](features/accessibility.md) · [#193](https://github.com/mark-me/mnemosynce/issues/193)
- The web UI in your language, starting with Dutch · [Design](features/translations.md) · [#194](https://github.com/mark-me/mnemosynce/issues/194)

### 🗄️ v1.3.0 · A second copy {#v130}

- More than one remote store, and a choice of stores per task · [Design](features/more-remote-stores.md) · [#195](https://github.com/mark-me/mnemosynce/issues/195)

### 📌 Not planned yet {#not-planned}

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
