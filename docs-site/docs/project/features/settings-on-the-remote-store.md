---
icon: lucide/key-round
---

# The settings on the remote store

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.11.0](../roadmap.md#v1110) | In progress | [#344](https://github.com/mark-me/mnemosynce/issues/344) | [Move to another server](move-server.md), [Try a restore](try-a-restore.md), [Restoring files](../../user/restoring.md) |

## Why

The remote store has your files, and not what Mnemosynce needs to work with them: the configuration, the SSH keys and the run history. When the server is lost, you set up everything again by hand, unless you made an export in time. Nobody makes one every week.

[Version 2](../roadmap.md#v200) recovers a whole server from the remote store. It can only do that where such a copy is there already, so the copy comes first.

## What you see

On the page to move to another server, a part **A copy on the remote store**:

- **Choose a recovery password**, twice. From then on a copy goes to the remote store by itself.
- **When the last copy was made**, where it is, and **Copy now**.
- **Try the password** tells whether the one you type opens the copy.
- **What you need on that day**: the address of the remote store, the login, the name of the file, and the password. To write down, away from this server.
- **While there is no copy**, the dashboard says so in one line, with a link. You can choose to do without, and then it stays away.

## Rules

### The copy

- **It is the file that an export makes**, with the same contents: the configuration and its history, the SSH keys made in the web UI, the trusted host keys and the run history. You import it on a new server as you do an export.
- **It is always encrypted** with the recovery password, as it holds the keys to every machine. Without a password there is no copy.
- **It is made after each backup run and after a change of the configuration.** When the remote store cannot be reached then, the next run makes it.
- **It arrives whole or not at all**: it is sent under another name first. The copy before it stays too, for when the newest one turns out to be damaged.
- **It stands next to the folders of the tasks**, under a name that says what it is and which server made it. Two servers with the same remote store do not overwrite each other's.
- **A copy that fails does not make the run fail**, as the backups are there. It is in the report, and the dashboard says it when the newest copy is more than a week older than the last backup.

### The password

- **Mnemosynce does not keep the password.** It keeps the key that was made from it, in the data folder, readable by itself only. With that key it encrypts each new copy, and you do not type the password again.
- **A lost password cannot be found back**, and the page says so before you choose it. While the server is there you can choose a new one: the next copy uses it, and the older copies are replaced.
- **It is not one of the settings.** It is not in the configuration, in its history or in an export.
- **It has the same shortest length** as the password of an export.

## Not included

- What an export does not hold either: the environment variables, such as the password of the web UI and of the mail server, and keys that are mounted from outside. The page names the ones this server has, so you can keep them somewhere yourself.
- Recovering a server from the copy in one go. That is [version 2](../roadmap.md#v200); until then you get the file with `scp` or `cp`, and import it.
- Copies in another place than the remote store.

## Done when

- [ ] A copy reaches the remote store after a run and after a change of the configuration, over SSH and in a folder on this server
- [ ] The import opens it with the password as it opens an export, on a new installation, and the backups go on
- [ ] The password is in no file, log, answer of the web UI or export, with a test
- [ ] A connection that drops leaves the copy before it, and two servers keep their own
- [ ] The dashboard says when there is no copy or an old one, and can be told to be silent about having none
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with what to keep outside the server, and the web UI has it in Dutch
