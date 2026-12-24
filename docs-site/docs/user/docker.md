---
icon: lucide/container
---

# Docker deployment

This page covers production Docker deployment in more detail than the [installation guide](installation.md).

## :lucide-package: Image

The official image is built from `docker/Dockerfile` and published to the GitHub Container Registry:

```
ghcr.io/mark-me/mnemosynce:1
```

`1` follows the releases of version 1; see [which tag to use](updating.md#which-tag) for the others. It is published for amd64 and arm64. Version 0.5.0 is the exception: it was published for amd64 only, because Alpine published no arm64 updates for a while, and an arm64 image would have kept packages with known vulnerabilities. On arm64, go from 0.4.1 straight to 0.6.0 or later.

The image is based on `ghcr.io/astral-sh/uv:python3.13-alpine` and includes:

- Python 3.13 (via uv)
- `rsync` — used by `backup.sh` and `sync_backup_to_remote.sh`
- `openssh-client` — `ssh`, `ssh-keygen`, `ssh-keyscan` for key management and remote checks
- `sshpass` — used by the Connections page to install public keys on remote hosts
- `bash` — the shell scripts require bash, not sh

## :lucide-folder: Volume mount

The single volume `/data` holds all persistent state:

```
/data/
├── backup_config.yml   ← your backup configuration (includes schedule)
├── config_history/     ← every saved version of it
├── log.db              ← SQLite run history
├── setup_state.json    ← setup finished, and the hosts that passed a test
├── heartbeat           ← the time Mnemosynce last ran, for missed runs
└── ssh/                ← generated SSH keypairs and known_hosts
    ├── ssh_config      ← auto-generated SSH client config
    ├── known_hosts     ← trusted remote host keys
    ├── key_hosts.json  ← the hosts each key is offered to
    └── <keyname>       ← private keys (mode 600), with <keyname>.pub
```

Mount your own directory here:

```yaml
volumes:
  - /data/mnemosynce:/data
```

!!! warning "Do not lose this directory"
    All configuration, run history, SSH keys, and trusted host keys live here. Back it up. To move them to another server, use [an export](#moving-to-another-server). Every saved version of `backup_config.yml` is kept in it too, in `config_history/`: see [the history of the configuration](configuration.md#the-history-of-the-configuration).

## :lucide-variable: Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes (production) | Flask session secret — use a long random string |
| `ADMIN_USER` | No | Web UI username (default: `admin`) |
| `ADMIN_PASSWORD` | Yes (production) | Web UI password |
| `SMTP_HOST`, `SMTP_SECURITY`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_PASSWORD_FILE`, `SMTP_LOGIN` | For a mail server other than Gmail | The [mail server](configuration.md#the-mail-server) of the reports |
| `GMAIL_PASSWORD`, `GMAIL_PASSWORD_FILE` | For Gmail | Gmail [app password](gmail-app-password.md), or the file that holds it, used when `SMTP_HOST` is not set |
| `GMAIL_ADDRESS` | No | The From address of the email test while there is no configuration yet |
| `NOTIFY_SERVICE`, `NOTIFY_URL`, `NOTIFY_URL_FILE`, `NOTIFY_TOKEN`, `NOTIFY_TOKEN_FILE` | No | [Push notifications](configuration.md#push-notifications) through ntfy, Gotify or a webhook |
| `WEB_URL` | No | The address of this web UI, for the link in a notification |
| `DATA_ROOT` | No | Override the data directory (default: `/data`) |
| `APP_ENV` | No | `production` (default in Docker) or `development` |
| `TRUSTED_PROXIES` | No | The number of reverse proxies in front of Mnemosynce that set `X-Forwarded-For` (default: `0`). Set it to `1` behind the [nginx example](#reverse-proxy-nginx), so failed logins are counted per client instead of for everyone at once |
| `TZ` | No | The time zone of the schedules and of every time shown, such as `Europe/Amsterdam` (default: UTC). See [the time zone](scheduling.md#the-time-zone) |
| `DOCS_URL` | No | Where the web UI's help links point, for a copy of the documentation hosted elsewhere. By default they open the user guide of the running version, which the image holds and Mnemosynce serves under `/help/` without a login |

## :lucide-file-code: Standard docker-compose.yml

A minimal production setup exposing the web UI directly on port 5003:

```yaml
services:
  mnemosynce:
    image: ghcr.io/mark-me/mnemosynce:1
    container_name: mnemosynce
    restart: unless-stopped
    ports:
      - "5003:5000"
    volumes:
      - /data/mnemosynce:/data
      - /mnt/backup:/mnt/backup
    env_file:
      - .env
    environment:
      - APP_ENV=production
      - TZ=Europe/Amsterdam
```

Store secrets in `.env` alongside the compose file:

```ini title=".env"
SECRET_KEY=a-long-random-string
ADMIN_USER=admin
ADMIN_PASSWORD=change-me
GMAIL_ADDRESS=your.account@gmail.com
GMAIL_PASSWORD=your-16-char-app-password
```

For a mail server other than Gmail, set the `SMTP_` variables of [the mail server](configuration.md#the-mail-server) instead of `GMAIL_PASSWORD`.

## :lucide-network: Tailscale

If your remote backup sources or destinations are only reachable via [Tailscale](https://tailscale.com), the container must be able to route to Tailscale IP addresses (`100.x.x.x`). The simplest approach depends on whether the Docker host is itself a Tailscale node.

### Host is a Tailscale node (recommended)

When the machine running Docker is already enrolled in your Tailscale network, use `network_mode: host` so the container shares the host's network namespace and inherits its Tailscale routes:

```yaml
services:
  mnemosynce:
    image: ghcr.io/mark-me/mnemosynce:1
    container_name: mnemosynce
    restart: unless-stopped
    network_mode: host          # shares host network — Tailscale IPs reachable
    volumes:
      - /data/mnemosynce:/data
      - /mnt/backup:/mnt/backup
    env_file:
      - .env
    environment:
      - APP_ENV=production
      - TZ=Europe/Amsterdam
```

!!! note "Ports with network_mode: host"
    With `network_mode: host` the container binds directly to the host's port 5000. Remove any `ports:` mapping — it is ignored and unnecessary. Make sure nothing else on the host uses port 5000.

!!! note "TSDProxy with network_mode: host"
    If you expose Mnemosynce via [TSDProxy](https://github.com/almeidapaulopt/tsdproxy), set `tsdproxy.hostname` to the host's LAN IP so TSDProxy can reach the app. The `tsdproxy.container_port` label still works:

    ```yaml
    labels:
      tsdproxy.enable: "true"
      tsdproxy.name: "mnemosynce"
      tsdproxy.container_port: "5000"
      tsdproxy.hostname: "192.168.1.10"
      tsdproxy.scheme: "http"
      tsdproxy.autodetect: "false"
    ```

### Host is not a Tailscale node

Run a Tailscale sidecar container and share its network namespace:

```yaml
services:
  tailscale:
    image: tailscale/tailscale:latest
    container_name: tailscale
    environment:
      - TS_AUTHKEY=tskey-auth-xxxx
      - TS_STATE_DIR=/var/lib/tailscale
    volumes:
      - /var/lib/tailscale:/var/lib/tailscale
      - /dev/net/tun:/dev/net/tun
    cap_add:
      - NET_ADMIN
      - SYS_MODULE
    restart: unless-stopped
    extra_hosts:
      - "nas:100.64.0.2"
      - "laptop:100.64.0.3"
    ports:
      - "5003:5000"

  mnemosynce:
    image: ghcr.io/mark-me/mnemosynce:1
    container_name: mnemosynce
    restart: unless-stopped
    network_mode: "service:tailscale"   # share Tailscale's network namespace
    depends_on:
      - tailscale
    volumes:
      - /data/mnemosynce:/data
      - /mnt/backup:/mnt/backup
    env_file:
      - .env
    environment:
      - APP_ENV=production
      - TZ=Europe/Amsterdam
```

Move `ports:` and `extra_hosts:` to the `tailscale` service since it owns the network namespace.

### Trusting remote host keys over Tailscale

Regardless of which Tailscale approach you use, SSH connections to remote hosts require their host keys to be in `known_hosts` before a backup can sync. Do this once per host from the **Settings → Connections** page using the **Trust host key** panel — enter the hostname and click the button. The key is written to `/data/ssh/known_hosts` inside the persistent volume and survives container restarts.

## :lucide-globe: Reverse proxy (nginx)

To expose Mnemosynce over HTTPS behind nginx:

```nginx
server {
    listen 443 ssl;
    server_name backup.example.com;

    ssl_certificate     /etc/ssl/certs/backup.example.com.crt;
    ssl_certificate_key /etc/ssl/private/backup.example.com.key;

    location / {
        proxy_pass         http://localhost:5000;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;

        # Required for Server-Sent Events (live progress view)
        proxy_buffering    off;
        proxy_cache        off;
        proxy_read_timeout 3600s;
    }
}
```

Set `TRUSTED_PROXIES=1` in the container's environment as well. After five failed logins from one address, Mnemosynce refuses logins from it for a while; without this setting every visitor comes from the proxy's address, so one person mistyping the password locks everyone out. Leave it at `0` when nothing sits in front of Mnemosynce: then the header could be set by anyone.

!!! important "SSE and proxy buffering"
    The live progress view uses Server-Sent Events. If your proxy buffers responses, the terminal feed will appear frozen. Set `proxy_buffering off` and `proxy_read_timeout` to at least 60 seconds.

## :lucide-heart-pulse: Health check

The image sets a Docker `HEALTHCHECK`: every minute it asks [`/health`](monitoring.md#health-check) inside the container, so `docker ps` shows Mnemosynce as *healthy* while the web app answers and its scheduler runs, and as *unhealthy* after three failed checks in a row. A backup that is late does not make the container unhealthy; a monitoring tool can watch for that at `/health/backups`.

Both addresses answer without a login, also through a reverse proxy, and only give counts.

## :lucide-refresh-cw: Updating

```bash
docker compose pull
docker compose up -d
```

The `/data` volume is preserved across image updates. Which tag to use, what to read before an update, and what an update keeps as it is: see [updates and what stays stable](updating.md).

## :lucide-truck: Moving to another server

**Settings → :lucide-truck: Move to another server** moves Mnemosynce to a new machine, without copying the data folder by hand.

![Move to another server: export this server, or import the export of another](../images/screens/transfer-light.webp#only-light){ .screenshot loading=lazy }
![Move to another server: export this server, or import the export of another](../images/screens/transfer-dark.webp#only-dark){ .screenshot loading=lazy }

1. **On the old server, export it.** Choose a password and download the file, `mnemosynce-<date>.export`. It holds the configuration and its history, the SSH keys made in the web UI with the hosts they are for, the trusted host keys, and the run history.
2. **Bring the snapshots along, or leave them.** An export does not hold them: move the disks of the stores, or leave the stores where they are and mount them on the new server at the paths the configuration names.
3. **On the new server, import it.** Start the container with its own environment variables, log in, and choose **Import from another server** in the first step of the setup wizard (or under **Settings** later). Give the file and its password: Mnemosynce shows what the export holds before it writes anything, and **Import** puts it in place.
4. **Test the connections.** After the import, Mnemosynce lists what an export cannot hold and what it did not find on this server, and leads to the connection tests: they prove the new server reaches every machine, with the same keys.

!!! warning "The export holds the private keys"
    The file holds the keys to every machine that is backed up, so it is always encrypted with the password you choose, with scrypt and AES-256-GCM. Without the password it is of no use, and a lost password means a new export. Keep the password apart from the file, and delete the file once the move is done.

**What an export does not hold**, so set it on the new server yourself:

- The environment variables: the login (`ADMIN_USER`, `ADMIN_PASSWORD`), the mail server (`SMTP_*` or `GMAIL_PASSWORD`), `SECRET_KEY` and `TZ`.
- The mounts of the stores and of the local sources.
- Mounted keys, such as `/root/.ssh/id_ed25519_backup`: they come from outside Mnemosynce. The import names those the old server had.

**On a server that already has a configuration**, the import says so first, and replaces it and the run history. The configuration it replaces stays in [the history of the configuration](configuration.md#the-history-of-the-configuration), together with the versions of the other server. Keys of the same name are replaced; other keys stay, and the trusted host keys of both servers are kept.

**From an older version to a newer one** works. An export from a newer Mnemosynce than the one importing it is refused, with both versions named: update the new server first.
