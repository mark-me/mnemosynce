# Mnemosynce

![Mnemosynce Logo](assets/images/banner.png)

**Remember everything.**

A beautiful, reliable backup orchestrator for Linux home servers. Mnemosynce (Mnemosyne + Sync) creates dated snapshots with `rsync`, enforces smart retention policies, syncs to remote storage, and keeps you informed via email - all managed through a clean web dashboard.

📖 **[Documentation](https://mark-me.github.io/mnemosynce/)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs-site/docs/images/screens/dashboard-dark.webp">
  <img alt="The dashboard: the runs, the local and the remote store, and the tasks" src="docs-site/docs/images/screens/dashboard-light.webp">
</picture>

## ✨ Features

- **Snapshot backups** - Efficient daily/weekly/monthly/yearly snapshots using `rsync` + hard links
- **Simple restores** - Every snapshot is a plain directory; restore a single file or everything with `cp` or `rsync` - no special tool needed
- **Getting files back** - Browse a snapshot in the web UI and download a file or a folder, find a file in all snapshots with its versions, see what changed between two snapshots, and restore a file or folder to where it came from
- **Checking a snapshot** - Reads every file of a snapshot again and compares its checksum with the remote store's copy or the source, by hand and every month by itself, with an email when a file is damaged
- **Safe to interrupt** - Stop a backup in any step, or restart the server halfway: a folder with a date is always a complete snapshot, on both stores, and the next run cleans up and goes on
- **Smart retention** - Automatically prunes old backups according to your policy, and shows for each snapshot which rules keep it and until when
- **Remote sync** - Securely mirrors everything to a secondary location over SSH, with a bandwidth limit when you want one
- **Web dashboard** - Real-time status, history, configuration editor, and progress monitoring
- **Easy configuration** - A form to add, edit and delete tasks with every field explained, next to the YAML editor, and every saved version of the configuration kept, with its change and a way back
- **Guided setup** - First-time wizard walks you through configuration, SSH keys, and scheduling, and makes, installs and tests the keys for the sources and the remote store
- **Moving to another server** - One encrypted file takes the configuration, the keys and the history along to a new server
- **Scheduled runs** - Built-in APScheduler with flexible cron-style timing
- **Email reports** - Through Gmail or any SMTP server: after every run, only when something failed, or as a weekly summary, with log attachments on failures
- **Push notifications** - Through ntfy, Gotify or a webhook, next to email or instead of it, when something needs a look
- **Stopped-backup warning** - Warns on the dashboard, by email and with a notification when a task has had no successful backup for longer than its schedule allows
- **Health check** - `/health` for Docker, `/health/backups` for monitoring tools such as Uptime Kuma
- **Where the space goes** - Per task and per snapshot, the space the backups really take, and for the local and the remote store how fast they fill, with a warning before one is full
- **Works offline** - The web UI serves its own styles and scripts, and the user guide of its own version as its help, so it needs no internet
- **Multi-source** - Supports local paths and remote SSH sources (`user@host:/path`)
- **Stable** - From 1.0 on, an update keeps the configuration, the data folder, the snapshots and the environment variables as they are, until a version 2; the image tag `1` follows version 1
- **Databases and apps** - Ready-made dump settings for PostgreSQL, MySQL, MariaDB, SQLite, MongoDB and Redis, and tested recipes for apps such as Nextcloud and Immich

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
> For another mail server, set `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` instead; see [the mail server](https://mark-me.github.io/mnemosynce/user/configuration/#the-mail-server).

> [!TIP]
> Before running your first backup, go to **Settings → Connections** and use the **Trust host key** panel for each remote host. SSH refuses to connect non-interactively to unknown hosts, so this step is required before connection tests or backup runs will succeed.

### Manual installation

```bash
git clone https://github.com/mark-me/mnemosynce.git
cd mnemosynce
uv sync
cp .env.example .env   # fill in your values
```

Start the development server:

```bash
uv run flask --app src/web/app:create_app run --host 0.0.0.0 --port 5000
```

Or use Gunicorn for production:

```bash
uv run gunicorn \
  --bind 0.0.0.0:5000 \
  --workers 1 \
  --worker-class gthread \
  --threads 8 \
  --timeout 120 \
  "web.app:create_app()"
```

Keep it at one worker: the scheduler runs inside the worker, so a second one
would run every backup twice. The threads keep the dashboard responsive while
the progress stream of a running backup is open.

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

Install dev dependencies:

```bash
uv sync --extra dev
```

Start the dev server (login is bypassed in development mode):

```bash
uv run flask --app src/web/app:create_app run --debug
```

Run the test suite:

```bash
uv run pytest -m "not functional"          # fast, no Docker needed
uv run pytest -m functional                # whole tasks over SSH, against a server in a container
uv run pytest --cov=src --cov-report=term-missing -m "not functional"
```

## 🗂️ Project structure

```text
mnemosynce/
├── src/
│   ├── backup_server/         # Core backup engine - no Flask dependency
│   │   ├── backup_task.py     # Orchestrates one task: backup → retention → sync → space
│   │   ├── config_file.py     # Reads and validates backup_config.yml
│   │   ├── database.py        # SQLite run log
│   │   ├── email_report.py    # Composes and sends the HTML status email
│   │   ├── mail_server.py     # Gmail or any SMTP server, from the environment
│   │   ├── notify.py          # Push notifications through ntfy, Gotify or a webhook
│   │   ├── weekly_summary.py  # Composes the weekly summary email
│   │   ├── stale_warning.py   # Composes the email when backups stopped
│   │   ├── space.py           # Counts where the space goes, locally and over SSH
│   │   ├── store_warning.py   # Composes the email when a store fills up
│   │   ├── restore.py         # Puts a file or folder of a snapshot back in its source
│   │   ├── check.py           # Checks a snapshot against the remote store or the source
│   │   ├── check_report.py    # Composes the email of a check that found a fault
│   │   ├── dumps.py           # Writes the dump command from a database and its names
│   │   ├── stop.py            # Stops a run that is going, from the web UI
│   │   ├── main.py            # CLI entry point
│   │   ├── backup.sh          # rsync snapshot script
│   │   ├── delete_old_backups.sh    # Retention policy script
│   │   └── sync_backup_to_remote.sh # Remote sync script
│   ├── config/
│   │   ├── config.py          # Flask config classes (Dev / Test / Production)
│   │   └── key_hosts.py       # Which hosts each SSH key is offered to
│   └── web/
│       ├── app.py             # Flask application factory
│       ├── scheduler.py       # APScheduler singleton + live log bridging
│       ├── setup_state.py     # The setup checks, and setup_state.json
│       ├── missed_runs.py     # Heartbeat, interrupted and missed runs
│       ├── stale.py           # Which tasks are late, and the warning
│       ├── tell.py            # Sends a warning by email and as a notification
│       ├── health.py          # /health and /health/backups
│       ├── store.py           # The stores' pace, and the warning before one is full
│       ├── docs.py            # The help links, and the help under /help/
│       ├── snapshot_browser.py # Browse, download and find in the snapshots
│       ├── snapshot_compare.py # What changed between two snapshots
│       ├── monthly_check.py   # Plans the monthly check of the snapshots
│       ├── task_form.py       # Adds, edits and deletes a task, keeping the file's comments
│       ├── config_history.py  # Every saved version of the configuration
│       ├── transfer.py        # Export and import, to move to another server
│       └── routes/            # One blueprint per feature area
├── docs-site/                 # Zensical documentation source
│   ├── zensical.toml
│   ├── build_help.py          # The user guide alone, as the help in the image
│   ├── screenshots.py         # The screenshots of the web UI in the user guide
│   └── docs/
│       ├── user/              # User guide
│       └── developer/         # Developer guide
├── tests/                     # pytest suite; the functional tests run over SSH in Docker
├── docker/Dockerfile
└── pyproject.toml
```

## 💬 Feedback and contributing

- **A bug, or a feature you would like**: open an issue with the [bug or feature form](https://github.com/mark-me/mnemosynce/issues/new/choose).
- **What is planned**: the [roadmap](https://mark-me.github.io/mnemosynce/project/roadmap/), with a design page per feature.
- **A security problem**: report it privately, as [SECURITY.md](SECURITY.md) describes, not in an issue.

## 🙏 Acknowledgements

Mnemosynce is built on great open source work. See [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md) for the full list of libraries and tools that make it possible.

## ⚖️ License

MIT © 2026 Mark Zwart
