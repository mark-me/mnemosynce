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

## ⏰ Scheduling {#scheduling}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Saving on the Schedule page writes the whole configuration file again: the comments in it are gone, and saving a schedule puts the settings in alphabetical order. A file that is not valid YAML at that moment is left with only the schedule. | Medium | Who keeps notes in the file loses them. Losing the rest takes a page that was already open while the file was changed outside Mnemosynce. The [history of the configuration](../user/configuration.md#the-history-of-the-configuration) keeps the file as it was. | [#261](https://github.com/mark-me/mnemosynce/issues/261) |

## 🔌 Connections and setup {#connections}

None at the moment.

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The task form can lose a comment on a line of its own: the one above the next task, when a task is deleted or its last field is taken out. | Low | Who keeps notes in the file loses that one. The history of the configuration keeps the file as it was. | [#262](https://github.com/mark-me/mnemosynce/issues/262) |
| The task form refuses a task named `no`, `on` or `1:30`, and says to put the name in quotes, which does not help in a form. | Low | The task needs another name, or the editor. | [#263](https://github.com/mark-me/mnemosynce/issues/263) |

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
