---
icon: lucide/bug
---

# Known Issues

Problems found in Mnemosynce that are not fixed yet. Each one will be fixed or, where a choice is needed first, decided; the [roadmap](roadmap.md) says in which release, for those that are planned. A fixed issue leaves this page; the fix goes into the [changelog](changelog.md).

## 🧭 How to read this page {#how-to-read}

- **Risk** is how likely the problem is to bite, and how bad it is when it does: **High**, **Medium** or **Low**.
- **Impact** says who notices it, and what they see.
- **Decision** marks an issue where the fix depends on a choice the owner of the project makes first. Some of these may turn out to be meant as they are.
- **More** links to the page that explains the part of Mnemosynce involved, and to the issue on GitHub. The issues are in the [Mnemosynce project](https://github.com/users/mark-me/projects/2), each as a sub-issue of the feature that fixes it.

## 💾 Backups and snapshots {#backups}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| A check of a snapshot can lose what rsync said on its error output, when rsync ends before all of it was read. | Low | A check that did not complete can, rarely, say *no reason given* instead of rsync's error. Whether a check passed is not affected. | [Checking a snapshot](../user/restoring.md#checking-a-snapshot), [#209](https://github.com/mark-me/mnemosynce/issues/209) |

## ⏰ Scheduling {#scheduling}

None at the moment.

## 🔌 Connections and setup {#connections}

None at the moment.

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

None at the moment.

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
| The tests that stop a backup work out today in the time zone of the machine and run in UTC, so they fail while those are different days. | Low | None for a running Mnemosynce, nor for the checks on GitHub. In the Netherlands the tests fail in the first hour after midnight, in summer the first two. | [Testing](../developer/testing.md), [#212](https://github.com/mark-me/mnemosynce/issues/212) |
