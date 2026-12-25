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
| A backup to a new or empty local store, such as when its drive is not mounted or was replaced, removes the older snapshots from the remote store. | High | The remote store keeps only the newest snapshot, and the run says it succeeded. With the old local drive back, the next sync sends the snapshots again; when that drive is lost, they are gone. Until it is fixed, copy the task folders back from the remote store before the first backup on a new local drive. | [Restoring files](../user/restoring.md), [#222](https://github.com/mark-me/mnemosynce/issues/222) |
| A drive that is not mounted goes unnoticed, when a store is a folder on it. | Medium | The backup goes to the system drive and the run says it succeeded, so the second copy can be on the same drive as the system, which can fill up. **Decision:** how Mnemosynce knows that the drive is there. | [The configuration](../user/configuration.md), [#223](https://github.com/mark-me/mnemosynce/issues/223) |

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
