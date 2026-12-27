---
icon: lucide/container
---

# Docker deployment

More about running Mnemosynce in Docker than the [installation guide](installation.md) tells: the settings, a network with Tailscale, a web address with HTTPS, and moving to another server.

## :lucide-package: Image

The image of Mnemosynce is:

```
ghcr.io/mark-me/mnemosynce:1
```

`1` follows the releases of version 1; see [which tag to use](updating.md#which-tag) for the others. It runs on ordinary PCs and servers (amd64) and on ARM machines such as a Raspberry Pi with a 64-bit system (arm64). Only version 0.5.0 was not made for arm64: there, go from 0.4.1 straight to 0.6.0 or later.

Everything Mnemosynce needs is in it, such as `rsync` and `ssh`; you install nothing else on the server.

## :lucide-folder: Volume mount

Everything Mnemosynce has to keep is in one folder, `/data` in the container:

```
/data/
├── backup_config.yml   ← your backup configuration (includes schedule)
├── config_history/     ← every saved version of it
├── log.db              ← the history of every run
├── setup_state.json    ← setup finished, and the hosts that passed a test
├── settings_copy.json  ← the key of the recovery password, and how the last copy went
├── heartbeat           ← the time Mnemosynce last ran, for missed runs
├── config_problem      ← only while the configuration has a mistake: when you were told
└── ssh/                ← the SSH keys, and the machines you trust
    ├── ssh_config      ← SSH settings, written by Mnemosynce
    ├── known_hosts     ← trusted remote host keys
    ├── key_hosts.json  ← the hosts each key is offered to
    └── <keyname>       ← the private keys, each with its public <keyname>.pub
```

Mount your own directory here:

```yaml
volumes:
  - /data/mnemosynce:/data
```

!!! warning "Do not lose this directory"
    All configuration, run history, SSH keys, and trusted host keys live here. Back it up. Let Mnemosynce keep [a copy on the remote store](#a-copy-on-the-remote-store), and to move them to another server, use [an export](#moving-to-another-server). Every saved version of `backup_config.yml` is kept in it too, in `config_history/`: see [the history of the configuration](configuration.md#the-history-of-the-configuration).

## :lucide-variable: Environment variables

These are the settings you give Mnemosynce when it starts: in `docker-compose.yml` under `environment:`, or in the `.env` file it names. After a change, run `docker compose up -d` again.

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes (production) | Protects the logins: any long random text. You never have to type it |
| `ADMIN_USER` | No | Web UI username (default: `admin`) |
| `ADMIN_PASSWORD` | Yes (production) | Web UI password |
| `SMTP_HOST`, `SMTP_SECURITY`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_PASSWORD_FILE`, `SMTP_LOGIN` | For a mail server other than Gmail | The [mail server](notifications.md#the-mail-server) of the reports |
| `GMAIL_PASSWORD`, `GMAIL_PASSWORD_FILE` | For Gmail | Gmail [app password](gmail-app-password.md), or the file that holds it, used when `SMTP_HOST` is not set |
| `GMAIL_ADDRESS` | No | The From address of the email test while there is no configuration yet |
| `NOTIFY_SERVICE`, `NOTIFY_URL`, `NOTIFY_URL_FILE`, `NOTIFY_TOKEN`, `NOTIFY_TOKEN_FILE` | No | [Push notifications](notifications.md#push-notifications) through ntfy, Gotify or a webhook |
| `WEB_URL` | No | The address of this web UI, for the link in a notification |
| `DATA_ROOT` | No | Another place for the data folder (default: `/data`) |
| `APP_ENV` | No | `production` (default in Docker) or `development` |
| `TRUSTED_PROXIES` | No | The number of reverse proxies in front of Mnemosynce that set `X-Forwarded-For` (default: `0`). Set it to `1` behind the [nginx example](#reverse-proxy-nginx), so failed logins are counted per client instead of for everyone at once |
| `TZ` | No | The time zone of the schedules and of every time shown, such as `Europe/Amsterdam` (default: UTC). See [the time zone](scheduling.md#the-time-zone) |
| `DOCS_URL` | No | Where the web UI's help links point, for a copy of the documentation hosted elsewhere. By default they open the user guide of the running version, which the image holds and Mnemosynce serves under `/help/` without a login |

## :lucide-file-code: Standard docker-compose.yml

A complete example, with the web UI on port 5003:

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

Keep the passwords in a file `.env` next to it:

```ini title=".env"
SECRET_KEY=a-long-random-string
ADMIN_USER=admin
ADMIN_PASSWORD=change-me
GMAIL_ADDRESS=your.account@gmail.com
GMAIL_PASSWORD=your-16-char-app-password
```

For a mail server other than Gmail, set the `SMTP_` variables of [the mail server](notifications.md#the-mail-server) instead of `GMAIL_PASSWORD`.

## :lucide-network: Tailscale

If your remote backup sources or destinations are only reachable via [Tailscale](https://tailscale.com), the container has to reach Tailscale addresses (`100.x.x.x`). How depends on whether the server that runs Docker is in your Tailscale network itself.

### The server is in your Tailscale network (recommended) {#host-is-a-tailscale-node-recommended}

Use `network_mode: host`: the container then uses the network of the server, Tailscale included:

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
    With `network_mode: host` the web UI is on port 5000 of the server. Leave `ports:` out, as it does nothing here, and make sure nothing else on the server uses port 5000.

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

### The server is not in your Tailscale network {#host-is-not-a-tailscale-node}

Run Tailscale in a container of its own, and let Mnemosynce use the network of that container:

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
    network_mode: "service:tailscale"   # use the network of the tailscale container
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

`ports:` and `extra_hosts:` go with the `tailscale` service, as the network is that of its container.

### Trusting remote host keys over Tailscale

In both cases, trust the host key of each machine once before the first backup, with **Trust host key** on **Settings → Machines**. See [trusting remote host keys](ssh-keys.md#trusting-remote-host-keys).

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

        # Needed for the live progress on the Activity page
        proxy_buffering    off;
        proxy_cache        off;
        proxy_read_timeout 3600s;
    }
}
```

Set `TRUSTED_PROXIES=1` in your `.env` as well. After five failed logins from one address, Mnemosynce refuses logins from it for a while; without this setting every visitor comes from the proxy's address, so one person mistyping the password locks everyone out. Leave it at `0` when nothing sits in front of Mnemosynce: then the header could be set by anyone.

!!! important "When the Activity page stands still"
    The Activity page stays connected to the server to show what happens. A proxy that holds on to what it gets makes it look frozen. Set `proxy_buffering off`, and `proxy_read_timeout` to at least 60 seconds, as in the example.

## :lucide-heart-pulse: Health check

Docker checks every minute whether Mnemosynce still works, by asking its address [`/health`](monitoring.md#health-check). `docker ps` shows it as *healthy* while the web UI answers and the schedules run, and as *unhealthy* after three failed checks in a row. A backup that is late does not make the container unhealthy; a monitoring tool can watch for that at `/health/backups`.

Both addresses answer without a login, also through a reverse proxy, and only give counts.

## :lucide-refresh-cw: Updating

```bash
docker compose pull
docker compose up -d
```

The data folder stays as it is. Which tag to use, what to read before an update, and what an update keeps as it is: see [updates and what stays stable](updating.md).

## :lucide-key-round: A copy on the remote store {#a-copy-on-the-remote-store}

The remote store has your files, but not what Mnemosynce needs to work with them. When the server is lost, you would set up everything again by hand. So let Mnemosynce keep an encrypted copy of the configuration, the SSH keys and the run history there. Until you do, the dashboard asks for it in one line.

**Do without** takes the line away. You can still choose a copy later.

### Choosing the recovery password

1. Go to **Settings → :lucide-truck: Move to another server**, to **A copy on the remote store**.
2. Give the server a name, by which you recognise its file. In Docker the field is often empty, as a container has no name that says anything.
3. Type a recovery password twice, of at least 10 characters, and choose **Keep a copy**. The first copy goes at once, when a backup went to the remote store before; otherwise it goes with the first backup.

!!! warning "A lost recovery password cannot be found back"
    Mnemosynce does not keep the password, only a key made from it. Write the password down before you go on. While the server is there, you can choose another one: the next copy uses it, and the copies with the old password are replaced.

From then on Mnemosynce makes a new copy after each backup run and after each change of the configuration. It arrives whole or not at all, and the one before it stays too, with `previous` in its name. A copy that fails does not make the backup fail: the [report](notifications.md) says why, and the next run tries it again. When the copy is more than a week older than the last backup, the dashboard says so.

### What to keep outside the server

The page lists what you need on the day the server is gone. Write it down, on paper or in a password manager that does not run on this server:

![A copy on the remote store: the last copy, and what you need when the server is lost](../images/screens/copy-light.webp#only-light){ .screenshot loading=lazy }
![A copy on the remote store: the last copy, and what you need when the server is lost](../images/screens/copy-dark.webp#only-dark){ .screenshot loading=lazy }

- **The machine, the folder and the name of the file.**
- **A way to log in there without this server.** Its SSH key is lost too: the key is in the copy that you want to get. So keep the password of that login, or a key of your own.
- **The recovery password.** **Try the password** tells whether what you wrote down is right.
- **What the copy does not hold**: the environment variables, such as the password of the web UI and of the mail server, and keys that are mounted from outside. The page names the ones this server has. Keep your `docker-compose.yml` and `.env` file as well.

### On the day itself {#using-the-copy}

1. Get the file from the remote store, with the command that the page gave you, such as `scp 'backup@nas:/backups/mnemosynce-attic-4f1c.export' .`.
2. Install Mnemosynce on the new server, and [import the file](#moving-to-another-server) as an export, with the recovery password.
3. Choose a recovery password on the new server. It makes a file of its own; the old one is no longer needed once that is there.

## :lucide-truck: Moving to another server

**Settings → :lucide-truck: Move to another server** moves Mnemosynce to a new machine, without copying the data folder by hand.

![Move to another server: export this server, or import the export of another](../images/screens/transfer-light.webp#only-light){ .screenshot loading=lazy }
![Move to another server: export this server, or import the export of another](../images/screens/transfer-dark.webp#only-dark){ .screenshot loading=lazy }

1. **On the old server, export it.** Choose a password and download the file, `mnemosynce-<date>.export`. It holds the configuration and its history, the SSH keys made in the web UI with the hosts they are for, the trusted host keys, and the run history.
2. **Bring the snapshots along, or leave them.** An export does not hold them: move the disks of the stores, or leave the stores where they are and mount them on the new server at the paths the configuration names. For a new, empty store the dashboard asks whether [its drive is mounted](monitoring.md#drive-not-mounted); there you accept it.
3. **On the new server, import it.** Start the container with its own environment variables, log in, and choose **Import from another server** in the first step of the setup wizard (or under **Settings** later). Give the file and its password: Mnemosynce shows what the export holds before it writes anything, and **Import** puts it in place.
4. **Test the connections.** After the import, Mnemosynce lists what an export cannot hold and what it did not find on this server, and leads to the connection tests: they prove the new server reaches every machine, with the same keys.

!!! warning "The export holds the private keys"
    The file holds the keys to every machine that is backed up, so it is always encrypted with the password you choose. Without the password it is of no use, and a lost password means a new export. Keep the password apart from the file, and delete the file once the move is done.

**What an export does not hold**, so set it on the new server yourself:

- The [environment variables](#environment-variables), such as the login, the mail server, the notifications, `TZ` and `TRUSTED_PROXIES`. The import lists them.
- The mounts of the stores and of the local sources.
- Mounted keys, such as `/root/.ssh/id_ed25519_backup`: they come from outside Mnemosynce. The import names those the old server had.

**On a server that already has a configuration**, the import says so first, and replaces it and the run history. The configuration it replaces stays in [the history of the configuration](configuration.md#the-history-of-the-configuration), together with the versions of the other server. Keys of the same name are replaced; other keys stay, and the trusted host keys of both servers are kept.

**From an older version to a newer one** works. An export from a newer Mnemosynce than the one importing it is refused, with both versions named: update the new server first.
