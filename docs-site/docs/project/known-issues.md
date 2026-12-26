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
| A folder on this server with an `@` in its path and a `:` later on, such as `/srv/me@home: photos`, is taken for a folder on another machine by the backup. The forms see it as a local folder. | Low | The backup of such a folder fails, as there is no machine of that name. Few folders are named like that. Until it is fixed, give the folder another name. | [Backup engine](../developer/backup-engine.md), [#281](https://github.com/mark-me/mnemosynce/issues/281) |

## ⏰ Scheduling {#scheduling}

None at the moment.

## 🔌 Connections and setup {#connections}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| The Connections page does not check the user and host it gets before it uses them for SSH: in testing a connection, trusting a host key, installing a key and making a folder. A value that starts with a dash can be read as an option of the SSH command. | Low | Only someone who is logged in can do this, and they can already set commands that run on the server. A mistyped value gives an unclear message. | [Web application](../developer/web-app.md), [#282](https://github.com/mark-me/mnemosynce/issues/282) |
| Installing a key puts it on the same line as the key before it when `~/.ssh/authorized_keys` on the other machine has no line end after its last line. | Low | The page says the key was added, and logging in with it is refused; the connection test shows that. The other keys keep working. Until it is fixed, put the key on a line of its own there. | [SSH keys](../user/ssh-keys.md#copying-the-public-key-to-a-remote-host), [#293](https://github.com/mark-me/mnemosynce/issues/293) |
| The connection test does not find a folder that starts with `~`, such as `me@pc:~/photos`, while its backup works. **Make the folder** in the setup wizard then makes a folder that is really named `~`. | Low | A test that fails, or passes on the wrong folder. The backups are right. Until it is fixed, write the full path. | [Source paths](../user/configuration.md#source-path-formats), [#294](https://github.com/mark-me/mnemosynce/issues/294) |

## 📧 Email reports {#email}

None at the moment.

## 🌐 Web UI {#web-ui}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| When a backup fails, the recent runs on the dashboard show the steps after it, which were skipped, as failed too. | Low | It looks as if more went wrong than did. The history shows them as *Skipped*. | [Monitoring](../user/monitoring.md#dashboard), [#283](https://github.com/mark-me/mnemosynce/issues/283) |

## 🐳 Docker image {#docker}

None at the moment.

## 🧰 Developing Mnemosynce {#development}

| Issue | Risk | Impact | More |
| ----- | ---- | ------ | ---- |
| Pillow, the package the script for the user guide's screenshots uses, can crash on a crafted image in its `ImageMath` part ([CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)). There is no Pillow release with a fix yet. | Low | None for a running Mnemosynce: Pillow is not in the Docker image, and the script does not use `ImageMath`. | [#180](https://github.com/mark-me/mnemosynce/issues/180) |
