---
icon: lucide/key
---

# SSH keys

Mnemosynce logs in to other machines over SSH with a key instead of a password. A key has two halves: the public one goes to the other machine, the private one stays on the backup server. There are two kinds of keys, for two purposes.

## :lucide-key: Two key roles

| Key | Used for | Where it lives |
|-----|----------|---------------|
| **Source key** | Fetching the files of the machines you back up, such as your desktop | Made in the web UI, stored in `/data/ssh/` |
| **The remote store's key** | Copying the snapshots to the remote store | Made in the web UI as `remote-store` in `/data/ssh/`, or mounted, such as at `/root/.ssh/id_ed25519_backup` |

You make, install and test both in the web UI, without typing commands.

---

## :lucide-monitor-smartphone: The Machines page

**:lucide-settings: Settings → :lucide-monitor-smartphone: Machines** has a card for each other machine in your configuration: the remote store, and each machine a task copies from. It shows the three things a machine needs, in the order you do them:

1. **The key**, which this server logs in with instead of a password.
2. **The host key**, by which this server recognises the machine.
3. **The test**, for each login: that it works, and that the folder is there.

![The Machines page: the remote store is ready, and the laptop has a key but no trusted host key and no test yet](../images/screens/machines-light.webp#only-light){ .screenshot loading=lazy }
![The Machines page: the remote store is ready, and the laptop has a key but no trusted host key and no test yet](../images/screens/machines-dark.webp#only-dark){ .screenshot loading=lazy }

A machine that is ready is one line; click it for its details. One that is not is open, and says what is missing. Opening the page contacts no machine: a test shows its last result until you click **Test**.

A folder on this server, such as a mounted drive, is reached without SSH: it needs no key and has no card.

During the first setup, the steps **SSH Keys** and **Connections** of the [setup wizard](setup-wizard.md) do the same.

### Generating a key

Click **Make a key for it** on the card of the machine. The key gets the name of the machine, such as `laptop`, and is offered to that machine only. The private key is saved as `/data/ssh/<name>`, where only Mnemosynce can read it.

For a machine that is not in your configuration yet, fill in its name below **Another machine**, and click **Make a key for it** there. It gets a card too, so you can make it ready before you add its task.

For a key with a name of your own, for several machines or for every one, open **Make a key with a name of your own** at the bottom of the page. The name can have letters, numbers, hyphens and underscores.

### Copying the public key to a remote host

Trust the [host key](#trusting-remote-host-keys) first. Then fill in the password of the login on the card, and click **Install the key**: it puts the public key in `~/.ssh/authorized_keys` on that machine. The password is used once, and is not kept.

Does the machine not let you in with a password? Copy the public key on the card, and add it there yourself:

```bash
# On the remote machine (e.g. your desktop)
echo "ssh-ed25519 AAAA...rest-of-key..." >> ~/.ssh/authorized_keys
```

### Testing the key

Click **Test** on the card. It logs in as a backup does, and looks at the folder; when the folder is not there, **Make the folder** makes it. The dashboard counts a machine as tested once the test of each of its logins has passed.

To test a login that is not in your configuration, fill it in below **Another machine** and click **Run test**.

---

## :lucide-server: The remote store's key

The remote store has a card like any other machine. Its key is called `remote-store`, and is tied to the store's host.

When the store moves to another machine, its card says that the key is not offered to the new host, with a button to offer it there; install it on the new store and test it.

### A mounted key

A key mounted into the container at `/root/.ssh/id_ed25519_backup`, `/root/.ssh/id_ed25519` or `/root/.ssh/id_rsa`, such as one that sops-nix writes at boot, is shown on the store's card as **Mounted**. It is offered to the store first, and to every other host too, so it also shows on the card of a machine that has no other key. It is set up outside Mnemosynce, so the page neither replaces nor deletes it, and makes no other key for the store while one is there.

## :lucide-network: Which hosts a key is offered to

The backups, the sync and the connection tests log in with the SSH settings in `/data/ssh/ssh_config`, which Mnemosynce writes at startup and whenever a key is made, deleted or tied to hosts. Each key is offered to the hosts it is for:

- **A key tied to hosts** is offered to those hosts only, and first.
- **A key tied to no host** is offered to every host, after the keys of that host. Every key made before this setting existed is such a key, so it works as before.
- **The remote store's key** is tied to the store's host.

**Offered to**, below each key on the Machines page, sets its hosts: the names or addresses as the configuration has them after `user@` (such as `desktop` or `192.168.1.20`), separated by spaces; empty for every host. **For**, when you make a key with a name of your own, sets them at once.

!!! tip "Tie keys to their hosts when you have many"
    An SSH server refuses a login after a number of keys it does not accept, six by default (`MaxAuthTries`): it answers *Too many authentication failures*. Tied to its host, a key is not tried on the others, so that limit is not reached.

**Install the key**, and **Copy key** in the setup wizard, install the key that is tied to that host, or else one for every host: the one with the name of the host, or the first. They name the key they install.

## :lucide-shield-check: Trusting remote host keys

Every machine has a *host key*, by which others recognise it. Mnemosynce only connects to a machine whose host key you have trusted, so your files never go to another machine that answers under the same name. Do this once for each machine: click **Trust host key** on its card on the Machines page, or fill in its name below **Another machine** and click it there.

Mnemosynce fetches the host key and keeps it in the data folder, in `ssh/known_hosts`, also after a restart or an update.

!!! tip "Do this before testing connections"
    Neither the connection test nor a backup can connect to a machine whose host key is not trusted yet.

---

## :lucide-trash-2: Deleting a key

On the **Machines** page, click **Delete** next to the key: on the card of its machine, or below **Other keys** when no machine uses it. Both halves of the key are removed. A task that needs the key to reach its machine fails until you make and install a new one.

!!! warning
    A deleted key cannot be brought back.
