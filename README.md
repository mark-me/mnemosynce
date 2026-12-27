# Mnemosynce

![Mnemosynce Logo](assets/images/banner.png)

**Backups of everything at home, in folders you can simply open.** Mnemosynce runs on your home server. It copies the folders you choose, from the server itself and from the other machines in the house, keeps earlier versions for years, and puts a second copy somewhere else. You set it up and follow it in your browser.

📖 **[Documentation](https://mark-me.github.io/mnemosynce/)** · 📥 **[Quick start](#-quick-start)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/images/how-a-backup-works-dark.svg">
  <img alt="Files from a laptop, the server itself and a Raspberry Pi go to your server, into a folder for each day; the older, the fewer folders stay. From there the folders go to a second copy on another machine or drive, and you get a report." src="assets/images/how-a-backup-works-light.svg">
</picture>

1. **Copy.** What is new or changed goes into a folder with today's date. An unchanged file takes no extra space.
2. **Tidy up.** The older, the fewer folders stay: one per day for a week, then one per week, per month and per year.
3. **Second copy.** The folders go to another machine, or a second drive.
4. **Report.** You hear how it went, after every run or only when something failed.

## 🏠 Is it for you?

Mnemosynce is made for the person who looks after a server at home:

- **You have things you cannot lose**: photos, documents, and apps you host yourself, such as Nextcloud or Immich.
- **They are on more than one machine**, and you want one place that backs them all up.
- **You have room for two copies**: a drive in the server, and another machine or a second drive.
- **You want to forget about it**, and hear it when something needs a look.

## ✨ What makes it different

- **A backup is a folder.** Each day has a folder with all your files in it, not a format of its own.
- **The other machines stay as they are.** Mnemosynce fetches the files over SSH, with rsync. Nothing of its own runs there.
- **All of it is on your own machines.** There is no account and no cloud service in between.
- **It knows a database is not just a file.** It recognises the common ones, and proposes how to back them up well.
- **It tells you when backups stop**, by email or with a message on your phone.
- **It checks what it kept.** Each month it reads the newest backups again and compares them with the second copy.

It does not encrypt the files it keeps, and does not back up to cloud storage. [Mnemosynce, or restic or Borg?](https://mark-me.github.io/mnemosynce/#another-tool) compares them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs-site/docs/images/screens/dashboard-dark.webp">
  <img alt="The dashboard: how the backups are now, the local and the remote store, and the tasks" src="docs-site/docs/images/screens/dashboard-light.webp">
</picture>

## 🔁 Restoring is just copying

In the browser you look through the days, find a file, see what changed, and put it back where it came from. But you never need Mnemosynce for it:

```bash
cp /mnt/backup/local/Documents/2026-04-19/report.pdf ~/Documents/
```

## 📥 Quick start

With Docker, on a PC, a server or a 64-bit Raspberry Pi:

```bash
docker run -d \
  --name mnemosynce \
  --restart unless-stopped \
  -p 5000:5000 \
  -v ./data:/data \
  -v /mnt/backup:/mnt/backup \
  -v /srv/photos:/srv/photos \
  -e SECRET_KEY=a-long-random-text \
  -e ADMIN_PASSWORD=a-password-of-your-own \
  ghcr.io/mark-me/mnemosynce:1
```

- `./data` is where Mnemosynce keeps its settings and history, and `/mnt/backup` is the drive for the backups.
- `/srv/photos` is an example: give each folder of this server that you want to back up a line like it. Folders on other machines need none.

Then open `http://your-server:5000` and log in as `admin`. The setup wizard takes you to your first backup, without a file to edit.

The guide has [a Docker Compose file and all settings](https://mark-me.github.io/mnemosynce/user/docker/), [the mail server for the reports](https://mark-me.github.io/mnemosynce/user/notifications/#the-mail-server), and [an installation without Docker](https://mark-me.github.io/mnemosynce/user/installation/#option-b-local-python-install).

An update within version 1 keeps your settings, history and backups as they are.

## 💬 Questions, ideas and contributing

- **A bug, or a feature you would like**: open an issue with the [bug or feature form](https://github.com/mark-me/mnemosynce/issues/new/choose).
- **What is planned**: the [roadmap](https://mark-me.github.io/mnemosynce/project/roadmap/), with a design page per feature.
- **A language you speak**: help to translate Mnemosynce, for which you do not need to know how to program. The [guide for translators](https://mark-me.github.io/mnemosynce/developer/translating/) says how.
- **Working on the code**: [CONTRIBUTING.md](CONTRIBUTING.md) says how to start, and the [developer guide](https://mark-me.github.io/mnemosynce/developer/) has the setup, how each part works, and the tests.
- **A security problem**: report it privately, as [SECURITY.md](SECURITY.md) describes, not in an issue.

Mnemosynce is built on great open source work: see the [acknowledgements](ACKNOWLEDGEMENTS.md).

## ⚖️ License

MIT © 2026 Mark Zwart
