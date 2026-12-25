---
icon: lucide/key
---

# SSH keys

Mnemosynce uses SSH keys for two distinct purposes. Understanding which key does what will save you time when setting things up.

## :lucide-key: Two key roles

| Key | Used for | Where it lives |
|-----|----------|---------------|
| **Source key** | Pulling data from remote source machines (e.g. your desktop) | Made in the web UI, stored in `/data/ssh/` |
| **The remote store's key** | Pushing the local backup to the remote store | Made in the web UI as `remote-store` in `/data/ssh/`, or mounted, such as at `/root/.ssh/id_ed25519_backup` |

Both are made, installed and tested in the web UI, without a shell.

---

## :lucide-monitor-smartphone: Source keys — managed in the web UI

Go to **:lucide-settings: Settings → :lucide-key: SSH Keys** (or the **SSH Keys** step of the setup wizard).

![The SSH Keys page: the remote store's key, making a key, and the keys with their hosts](../images/screens/ssh-keys-light.webp#only-light){ .screenshot loading=lazy }
![The SSH Keys page: the remote store's key, making a key, and the keys with their hosts](../images/screens/ssh-keys-dark.webp#only-dark){ .screenshot loading=lazy }

### Generating a key

1. Enter a name — letters, numbers, hyphens, and underscores only (e.g. `laptop`).
2. Optionally add a comment (e.g. `backup-server/laptop`).
3. Click **Generate**.

The private key is saved to `/data/ssh/<name>` with mode `600`. The public key is shown immediately.

### Copying the public key to a remote host

After generating, copy the public key string displayed on screen and paste it into `~/.ssh/authorized_keys` on the remote machine:

```bash
# On the remote machine (e.g. your desktop)
echo "ssh-ed25519 AAAA...rest-of-key..." >> ~/.ssh/authorized_keys
```

Or use `ssh-copy-id` from the backup server if you still have password access:

```bash
ssh-copy-id -i /data/ssh/laptop.pub me@laptop
```

### Testing the key

After copying the public key, go to **Settings → Connections** and run an SSH test with the same `user@host` pair. A successful test confirms the key is trusted.

---

## :lucide-server: The remote store's key

**Settings → :lucide-key: SSH Keys**, and the **SSH Keys** step of the setup wizard, show the remote store in a section of its own: the address the sync logs in to, the key that reaches it, and buttons to set it up.

1. **:lucide-shield-check: Trust host key** of the store, so SSH knows it is the right machine.
2. **:lucide-key: Make a key for it**: Mnemosynce makes the key `remote-store` in `/data/ssh/`, offered to the store's host only.
3. **Install it** with the password of the store's login, once: it puts the public key in the store's `~/.ssh/authorized_keys`. The password is not kept.
4. **:lucide-play: Test**: the sync's own test, a login with its SSH settings and a look at the store's folder.

A store that is a folder on this server, such as a mounted drive, is copied to without SSH: the section says it needs no key.

When the store moves to another machine, the section says the key is not offered to the new host, with a button to offer it there; install it on the new store and test it.

### A mounted key

A key mounted into the container at `/root/.ssh/id_ed25519_backup`, `/root/.ssh/id_ed25519` or `/root/.ssh/id_rsa`, such as one that sops-nix writes at boot, is shown in the section as **Mounted**. It is offered to the store first, and to every other host as before. It is set up outside Mnemosynce, so the section neither replaces nor deletes it, and offers no key of its own while one is there.

## :lucide-network: Which hosts a key is offered to

The backups, the sync and the connection tests log in with the SSH settings in `/data/ssh/ssh_config`, which Mnemosynce writes at startup and whenever a key is made, deleted or tied to hosts. Each key is offered to the hosts it is for:

- **A key tied to hosts** is offered to those hosts only, and first.
- **A key tied to no host** is offered to every host, after the keys of that host. Every key made before this setting existed is such a key, so it works as before.
- **The remote store's key** is tied to the store's host.

**Offered to**, below each key on the SSH Keys page, sets its hosts: the names or addresses as the configuration has them after `user@` (such as `desktop` or `192.168.1.20`), separated by spaces; empty for every host. **For**, when you make a key, sets them at once.

!!! tip "Tie keys to their hosts when you have many"
    An SSH server refuses a login after a number of keys it does not accept, six by default (`MaxAuthTries`): it answers *Too many authentication failures*. Tied to its host, a key is not tried on the others, so that limit is not reached.

The setup wizard's **Copy key** installs the key tied to that host, or else the first key for every host, and names it.

## :lucide-shield-check: Trusting remote host keys

Before an SSH connection can succeed non-interactively (during a backup run or a connection test), the remote host's public key must be present in `known_hosts`. Use the **Trust host key** panel on **Settings → Connections**:

![The Connections page: the hosts in the configuration, tested, and trusting a host key](../images/screens/connections-light.webp#only-light){ .screenshot loading=lazy }
![The Connections page: the hosts in the configuration, tested, and trusting a host key](../images/screens/connections-dark.webp#only-dark){ .screenshot loading=lazy }

1. Enter the hostname (e.g. `nas` or `laptop`).
2. Click **Trust host key**.

The application runs `ssh-keyscan` against that host and appends the result to `/data/ssh/known_hosts`. This file is inside the persistent data volume so it survives container restarts.

!!! tip "Do this before testing connections"
    Run **Trust host key** for every remote host before using the SSH connection test or triggering a backup run. SSH will refuse to connect to any host not in `known_hosts` when running non-interactively.

---

## :lucide-trash-2: Deleting a key

On the **SSH Keys** page, click **Delete** next to any key. Both the private and public key files are removed. If a backup task references that key's host, the backup step will fail until a new key is generated and installed.

!!! warning
    Deleting a key is irreversible. If you delete a key that is in active use, the corresponding backup task will fail at its next run.
