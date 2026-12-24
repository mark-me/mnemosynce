---
icon: lucide/wand
---

# First-time setup

When you open Mnemosynce for the first time — or whenever the setup checks are incomplete — you are guided through a four-step wizard before reaching the dashboard. You cannot skip to the monitoring views until setup is finished (or you click **Finish setup anyway**).

## :lucide-footprints: The four steps

**1 · Configuration** → **2 · SSH Keys** → **3 · Connections** → **4 · Schedule** → the dashboard

!!! info "A local-only setup skips steps 2 and 3"
    If every backup source and the remote store (`dir_backup_remote`) in your configuration are local paths (no `user@host:` syntax), the SSH Keys and Connections steps are skipped automatically — you go straight from Configuration to Schedule. A remote store on another machine needs both steps, even when all sources are local.

---

### Step 1 — Configuration

Moving from another server? Choose **:lucide-truck: Import from another server** at the top of this step: the export of the old server brings its configuration, keys and history, and the wizard goes on with the connection tests. See [moving to another server](docker.md#moving-to-another-server).

![Step 1 of the setup wizard: the configuration](../images/screens/wizard-config-light.webp#only-light){ .screenshot loading=lazy }
![Step 1 of the setup wizard: the configuration](../images/screens/wizard-config-dark.webp#only-dark){ .screenshot loading=lazy }

Otherwise, write your backup configuration in YAML. A template is pre-loaded to get you started. See the [Configuration reference](configuration.md) for every available field.

Click **:lucide-save: Save configuration** to validate and persist the file. The **Next** button appears once the file is saved and valid.

---

### Step 2 — SSH Keys

Generate an ed25519 keypair for each remote host you need to access. After generating a key:

![Step 2 of the setup wizard: the SSH keys](../images/screens/wizard-ssh-keys-light.webp#only-light){ .screenshot loading=lazy }
![Step 2 of the setup wizard: the SSH keys](../images/screens/wizard-ssh-keys-dark.webp#only-dark){ .screenshot loading=lazy }

1. Copy the public key displayed on screen.
2. Paste it into `~/.ssh/authorized_keys` on the remote host.

You can generate as many keys as you need. The private keys never leave the server.

---

### Step 3 — Connections

Test that the server can reach its sources and send email.

![Step 3 of the setup wizard: one host tested, one still to test](../images/screens/wizard-connections-light.webp#only-light){ .screenshot loading=lazy }
![Step 3 of the setup wizard: one host tested, one still to test](../images/screens/wizard-connections-dark.webp#only-dark){ .screenshot loading=lazy }

| Test | What it checks |
|------|---------------|
| SSH | Ping → SSH login → (optionally) directory existence. SSH decides: a host that does not answer ping, such as Windows with its default firewall, shows the ping as a warning and passes when SSH works |
| Email | Encrypted connection to the [mail server](configuration.md#the-mail-server) → login → test message sent |

The mail server and its password are set in the environment, not in the wizard. For Gmail the password is a 16-character **app password**, not your regular Google account password; see the [Gmail app password](gmail-app-password.md) guide.

Before running an SSH test, use the **Trust host key** panel to add each remote host to `known_hosts`. SSH refuses to connect non-interactively to unknown hosts, so this step is required before the connection test (or any backup run) can succeed. Enter the hostname and click **Trust host key** — the application runs `ssh-keyscan` and saves the result to `/data/ssh/known_hosts` automatically.

Each remote host in the configuration has a card of its own, with its login and folder filled in: **Run test** tests it, and **Copy key** installs its key there with the password of that login, used once and not kept; see [which hosts a key is offered to](ssh-keys.md#which-hosts-a-key-is-offered-to).

Once you have trusted the host keys, test every remote host. When all of them pass, the step is marked complete and the **Next** button activates. The email test checks the mail server and does not count for this step, nor does the test of the [notifications](configuration.md#push-notifications), which is there when they are set; without addresses in the configuration there is no email test. If you cannot get a test to pass, click **Skip for now** and fix it later from **Settings → Connections**.

---

### Step 4 — Schedule

Set a cron expression to run backups automatically. This sets the **global default schedule** that applies to all tasks. Use the quick-preset buttons or type your own expression. Times are in the server's [time zone](scheduling.md#the-time-zone), which the step names. Per-task schedule overrides can be configured from the full Schedule page after setup is complete.

![Step 4 of the setup wizard: the schedule](../images/screens/wizard-schedule-light.webp#only-light){ .screenshot loading=lazy }
![Step 4 of the setup wizard: the schedule](../images/screens/wizard-schedule-dark.webp#only-dark){ .screenshot loading=lazy }

| Preset | Expression | Runs |
|--------|-----------|------|
| Daily 02:00 | `0 2 * * *` | Every night at 02:00 |
| Weekly Sun 03:00 | `0 3 * * 0` | Sunday nights at 03:00 |
| Monthly 1st 04:00 | `0 4 1 * *` | First of each month at 04:00 |
| Every 6 h | `0 */6 * * *` | Four times a day |

Enable the **Enable automatic scheduling** checkbox and click **:lucide-save: Save schedule**.

---

## :lucide-circle-check: Finishing setup

Setup completes via either path — whichever comes first:

- **Automatic** — all four checks pass (config saved, SSH key present, connection tested, schedule enabled). The wizard detects this and shows a *"Go to dashboard"* button.
- **Manual** — click **Finish setup anyway** on the Schedule step at any time. This lets you through even if some checks are still pending.

Mnemosynce remembers that setup is finished, and which remote hosts passed their connection test, in `setup_state.json` in the data folder. Logging in again, from any browser, or restarting the server takes you to the dashboard, not back into the wizard. Only a missing or invalid `backup_config.yml` brings the wizard back.

A check that fails after setup, for example a schedule you switched off, shows on the dashboard's readiness strip. When you add or change a remote host in the configuration, the editor takes you to **:lucide-wifi: Connections** to test it; until every remote host has passed, the strip shows the connection test as pending.

---

## :lucide-arrow-right: After setup

Once setup is complete, the navigation changes:

- **Before setup** — navbar shows the four wizard steps with amber indicators on incomplete ones.
- **After setup** — navbar shows Dashboard, Progress, Snapshots, Schedule, and a **Settings** dropdown (Tasks, Configuration, SSH Keys, Connections, Move to another server).

The home route (`/`) leads to the Dashboard, or to the wizard while setup is not finished.
