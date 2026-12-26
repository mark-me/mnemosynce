# Mnemosynce

![Mnemosynce Logo](assets/images/banner.png)

**Remember everything.**

**Backups of everything at home, in folders you can simply open.** Mnemosynce runs on your home server. It copies the folders you choose, from the server itself and from the other machines in the house, keeps earlier versions for years, and puts a second copy somewhere else. You set it up and follow it in your browser.

What makes it different from most backup tools:

- **A backup is a folder** with all your files of that day, not a format of its own: you get a file back by copying it, also without Mnemosynce
- **Nothing to install on your other machines**: they need only an SSH server and rsync
- **No account and no cloud service**: both copies are on drives of yours

Another tool may [fit you better](https://mark-me.github.io/mnemosynce/#another-tool), such as when the second copy has to be encrypted.

📖 **[Documentation](https://mark-me.github.io/mnemosynce/)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs-site/docs/images/screens/dashboard-dark.webp">
  <img alt="The dashboard: the runs, the local and the remote store, and the tasks" src="docs-site/docs/images/screens/dashboard-light.webp">
</picture>

## ✨ Features

### 💾 Backing up

- **Snapshots** - Daily, weekly, monthly and yearly, made with `rsync` and hard links: an unchanged file takes no extra space
- **Sources** - Local folders, and other machines over SSH (`user@host:/path`)
- **Databases and apps** - Ready-made dump settings for PostgreSQL, MySQL, MariaDB, SQLite, MongoDB and Redis, and tested recipes for apps such as Nextcloud and Immich
- **Smart retention** - Prunes old snapshots, and shows for each one which rules keep it and until when
- **A second copy** - Syncs every snapshot to a remote store over SSH, with a bandwidth limit when you want one
- **Scheduling** - A schedule for everything, or one per task

### 🛟 Getting it back

- **Simple restores** - Every snapshot is a plain folder: `cp` or `rsync` is all you need
- **In the web UI** - Browse and download, find a file in all snapshots, see what changed between two, and put a file or folder back where it came from
- **Safe to interrupt** - Stop a backup in any step, or restart the server halfway: a folder with a date is always a complete snapshot, and the next run cleans up and goes on
- **Checked** - Every month, or when you ask, a snapshot is read again and compared with the remote copy or the source; damaged files are reported

### 🔔 Keeping an eye on it

- **Dashboard** - Status, live progress and history
- **Email reports** - Through Gmail or any SMTP server: after every run, only when something failed, or as a weekly summary
- **Push notifications** - Through ntfy, Gotify or a webhook, when something needs a look; next to email or instead of it
- **Backups that stopped** - A warning when a task has had no successful backup for longer than its schedule allows
- **Where the space goes** - What each task and snapshot really takes, and a warning before a store is full
- **Health check** - `/health` for Docker, `/health/backups` for tools such as Uptime Kuma

### 🧰 Setting up and maintaining

- **Guided setup** - A wizard for the configuration, the SSH keys and the schedule
- **Easy configuration** - A form with every field explained, or the YAML itself, with every saved version kept
- **Moving to another server** - One encrypted file takes the configuration, the keys and the history along
- **Works offline** - The web UI and its help need no internet
- **Stable** - An update within version 1 keeps your configuration, data and snapshots as they are

## 🔁 Restoring is just copying

Every snapshot is a **plain, browsable directory**. There is no proprietary format and no import command: the web UI can browse a snapshot and put a file back, but you never need it. When you need a file back, you already know how:

```bash
# Restore a single file
cp /mnt/backup/local/Documents/2026-04-19/report.pdf ~/Documents/report.pdf

# Restore an entire snapshot
rsync -az /mnt/backup/local/Documents/2026-04-19/ /home/user/Documents/
```

Unchanged files are stored as hard links across snapshots, so each dated folder looks complete while taking only a fraction of the space. Deleting one snapshot never affects the others.

## 📖 Documentation

Full user and developer documentation - including a [full restore guide](https://mark-me.github.io/mnemosynce/user/restoring/#restoring-from-the-remote-store) - is available at the project's [GitHub Pages site](https://mark-me.github.io/mnemosynce/). The image also carries the user guide of its own version: **Help** in the web UI opens it, at `/help/`. See `docs-site/` for the source, built with [Zensical](https://zensical.org).

## 📥 Quick start

### Docker (recommended)

```bash
docker run -d \
  --name mnemosynce \
  -v ./data:/data \
  -v /mnt/backup:/mnt/backup \
  -p 5000:5000 \
  -e SECRET_KEY=change-me \
  -e ADMIN_PASSWORD=change-me \
  -e GMAIL_ADDRESS=you@gmail.com \
  -e GMAIL_PASSWORD=your-app-password \
  ghcr.io/mark-me/mnemosynce:1
```

Then open [http://your-server:5000](http://your-server:5000) and follow the setup wizard.

> [!NOTE]
> `SECRET_KEY` and `ADMIN_PASSWORD` must be changed from the defaults.
> The container will refuse to start in production if they are left as placeholders.

> [!IMPORTANT]
> `GMAIL_PASSWORD` must be a Gmail **app password**, not your regular Google account password. See the [Gmail app password setup guide](https://mark-me.github.io/mnemosynce/user/gmail-app-password/) for instructions.
> For another mail server, set `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` instead; see [the mail server](https://mark-me.github.io/mnemosynce/user/notifications/#the-mail-server).

> [!TIP]
> Before running your first backup, go to **Settings → Machines** and click **Trust host key** for each remote host. SSH refuses to connect non-interactively to unknown hosts, so this step is required before connection tests or backup runs will succeed.

### Without Docker

With Python, [`uv`](https://docs.astral.sh/uv/) and `rsync` on the server: see [the local install](https://mark-me.github.io/mnemosynce/user/installation/#option-b-local-python-install).

## ⚙️ Configuration

All persistent data lives in the `/data` volume (or `dev-data/` in development):

| Path | Purpose |
| ---- | ------- |
| `backup_config.yml` | Backup task definitions |
| `log.db` | Run history for the dashboard |
| `ssh/` | SSH keypairs, `ssh_config`, and `known_hosts` - all managed via the web UI |

Example `backup_config.yml`:

```yaml
dir_backup_local: /mnt/backup/local
dir_backup_remote: user@backup-host:/mnt/backup/remote

email_sender: you@gmail.com
email_report: you@example.com

tasks:
  - name: Documents
    dir_source: /home/user/Documents
    excludes:
      - "*.tmp"
      - "cache/"

  - name: DesktopHome
    dir_source: user@desktop:/home/user   # remote source over SSH
    excludes:
      - Downloads/*
      - .cache
```

## 🛠️ Development

```bash
uv sync --extra dev
uv run flask --app src/web/app:create_app run --debug   # no login in development mode
uv run pytest -m "not functional"
```

The [developer guide](https://mark-me.github.io/mnemosynce/developer/) has [the setup](https://mark-me.github.io/mnemosynce/developer/setup/), [the repository layout](https://mark-me.github.io/mnemosynce/developer/#repository-layout), how each part works, and [the tests](https://mark-me.github.io/mnemosynce/developer/testing/).

## 💬 Feedback and contributing

- **A bug, or a feature you would like**: open an issue with the [bug or feature form](https://github.com/mark-me/mnemosynce/issues/new/choose).
- **What is planned**: the [roadmap](https://mark-me.github.io/mnemosynce/project/roadmap/), with a design page per feature.
- **A security problem**: report it privately, as [SECURITY.md](SECURITY.md) describes, not in an issue.

## 🙏 Acknowledgements

Mnemosynce is built on great open source work. See [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md) for the full list of libraries and tools that make it possible.

## ⚖️ License

MIT © 2026 Mark Zwart
