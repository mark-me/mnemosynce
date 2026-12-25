---
icon: lucide/package
---

# Installation

There are two ways to run Mnemosynce: with Docker, which suits almost everyone, or directly on the server.

## :lucide-container: Option A — Docker (recommended)

Docker is the simplest way to run Mnemosynce on a home server. Everything Mnemosynce needs is in one image.

### Prerequisites

- Docker and Docker Compose installed on your backup server
- Port 5000 available (or change the mapping below)

### docker-compose.yml

Create a `docker-compose.yml` wherever you want to manage the service:

```yaml
services:
  mnemosynce:
    image: ghcr.io/mark-me/mnemosynce:1
    restart: unless-stopped
    ports:
      - "5000:5000"
    volumes:
      - /mnt/backup:/mnt/backup       # your backup storage
      - ./data:/data                  # config, database, SSH keys
    environment:
      SECRET_KEY: "change-me-to-a-random-string"
      ADMIN_USER: "admin"
      ADMIN_PASSWORD: "change-me"
      GMAIL_ADDRESS: "your.account@gmail.com"
      GMAIL_PASSWORD: "your-16-char-app-password"
```

These send the reports through Gmail; for another mail server, see [the mail server](notifications.md#the-mail-server).

Start it:

```bash
docker compose up -d
```

Open `http://<your-server>:5000` in a browser. You start in the [setup wizard](setup-wizard.md).

!!! warning "Change the defaults"
    Mnemosynce does not start while `SECRET_KEY` or `ADMIN_PASSWORD` still have the example value. Give both a long value of your own. `SECRET_KEY` protects the logins; you never have to type it.

---

## :lucide-terminal: Option B — Local Python install

Use this for development or if you prefer not to use Docker.

### Prerequisites

- Python 3.12 or newer
- [`uv`](https://docs.astral.sh/uv/) package manager
- `rsync` and `openssh-client` available on the system, and `sshpass` to install a key on a host with its password

```bash
# Install uv if you don't have it
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Clone and install

```bash
git clone https://github.com/mark-me/mnemosynce.git
cd mnemosynce
uv sync
```

### Fill in the settings {#configure-environment}

Copy the example file and fill in your values:

```bash
cp .env.example .env
```

```ini title=".env"
APP_ENV=development        # use "production" on a real server
SECRET_KEY=change-me
ADMIN_USER=admin
ADMIN_PASSWORD=change-me
GMAIL_ADDRESS=your.account@gmail.com
GMAIL_PASSWORD=your-app-password
```

### Start the web server

```bash
uv run flask --app src/web/app:create_app run --host 0.0.0.0 --port 5000
```

For production use Gunicorn instead:

```bash
uv run gunicorn \
  --bind 0.0.0.0:5000 \
  --workers 1 \
  --worker-class gthread \
  --threads 8 \
  --timeout 120 \
  "web.app:create_app()"
```

Keep `--workers` at 1: with a second one, every backup would run twice.

---

## :lucide-folder: Data directory

Mnemosynce keeps everything it needs in one folder, `/data` in Docker and `dev-data/` without it:

| Path | Purpose |
|------|---------|
| `backup_config.yml` | Your backup tasks, and their schedules |
| `config_history/` | Every saved version of the configuration |
| `log.db` | The history of every run |
| `setup_state.json` | That setup was finished, and the hosts that passed a connection test |
| `ssh/` | The SSH keys made in the web UI, the hosts each is for, the trusted host keys, and the SSH config made from them |

[What stays stable](updating.md#what-stays-stable) says which of these an update keeps as they are.

Do not lose this folder, and include it in a backup. In Docker, keep it on the server itself, as `./data:/data` does in the example above; otherwise it is gone when the container is replaced.
