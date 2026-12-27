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

None at the moment.

## ⏰ Scheduling {#scheduling}

None at the moment.

## 🔌 Connections and setup {#connections}

None at the moment.

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The pages that say what an export of the settings does not hold leave out some environment variables: `DOCS_URL`, and on the page for exporting and importing also `TRUSTED_PROXIES`. | Low | Who moves to a new server is not told to set them again. No backup is affected. | [Environment variables](../user/docker.md), [#467](https://github.com/mark-me/mnemosynce/issues/467) |

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
| The upgrade test does not cover all that a release leaves behind: trials of a restore and the copy of the settings, both since v1.11.0, and pinned snapshots, since v1.9.0. | Low | None for a running Mnemosynce. An update that loses one of these would not be noticed by this test. | [The upgrade test](../developer/testing.md#the-upgrade-test), [#471](https://github.com/mark-me/mnemosynce/issues/471) |
