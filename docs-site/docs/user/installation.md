---
icon: lucide/package
---

# Installation

Mnemosynce is distributed as a Python package and runs inside Docker in production. Pick the path that suits your setup.

## :lucide-container: Option A — Docker (recommended for production)

Docker is the simplest way to run Mnemosynce on a home server. It bundles Python, `rsync`, `ssh`, and the web UI into a single image.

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

Open `http://<your-server>:5000` in a browser. You will land on the [setup wizard](setup-wizard.md).

!!! warning "Change the defaults"
    The container refuses to start in production if `SECRET_KEY` or `ADMIN_PASSWORD` are left as the placeholder strings. Set them to strong, unique values before going live.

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

### Configure environment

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

Keep it at one worker: the scheduler runs inside the worker, so a second one
would run every backup twice. The threads keep the dashboard responsive while
the progress stream of a running backup is open.

---

## :lucide-folder: Data directory

Both install methods use a single persistent directory (`/data` in Docker, `dev-data/` locally) that holds:

| Path | Purpose |
|------|---------|
| `backup_config.yml` | Your backup tasks, and their schedules |
| `config_history/` | Every saved version of the configuration |
| `log.db` | SQLite database of every run |
| `setup_state.json` | That setup was finished, and the hosts that passed a connection test |
| `ssh/` | The SSH keys made in the web UI, the hosts each is for, the trusted host keys, and the SSH config made from them |

[What stays stable](updating.md#what-stays-stable) says which of these an update keeps as they are.

Mount or back up this directory — it is everything Mnemosynce needs to survive a restart.
