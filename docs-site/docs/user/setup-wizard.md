---
icon: lucide/wand
---

# First-time setup

When you open Mnemosynce for the first time — or whenever the setup checks are incomplete — you are guided through a four-step wizard before reaching the dashboard. You cannot skip to the monitoring views until setup is finished (or you click **Finish setup anyway**).

## :lucide-footprints: The four steps

**1 · Configuration** → **2 · SSH Keys** → **3 · Connections** → **4 · Schedule** → the dashboard

!!! info "A local-only setup skips steps 2 and 3"
    If every backup source and the remote store (`dir_backup_remote`) in your configuration are folders on the server itself (without `user@host:` in front), the SSH Keys and Connections steps are skipped automatically — you go straight from Configuration to Schedule. A remote store on another machine needs both steps, even when all sources are local.

---

### Step 1 — Configuration

Moving from another server? Choose **:lucide-truck: Import from another server** at the top of this step: the export of the old server brings its configuration, keys and history, and the wizard goes on with the connection tests. See [moving to another server](docker.md#moving-to-another-server).

![Step 1 of the setup wizard: the configuration](../images/screens/wizard-config-light.webp#only-light){ .screenshot loading=lazy }
![Step 1 of the setup wizard: the configuration](../images/screens/wizard-config-dark.webp#only-dark){ .screenshot loading=lazy }

Otherwise, write down what to back up and where to, in the text box. It starts with an example to change. The format is YAML: a name, a colon and a value on each line, where the spaces at the start of a line matter. [Configuration](configuration.md) explains every field.

Click **:lucide-save: Save configuration** to check the file and save it. The **Next** button appears once the file is saved without mistakes.

---

### Step 2 — SSH Keys

Mnemosynce logs in to your other machines with a key instead of a password. A key has two halves: the public one goes to the other machine, the private one stays here. Make a key for each machine you want to back up or copy to. After making one:

![Step 2 of the setup wizard: the SSH keys](../images/screens/wizard-ssh-keys-light.webp#only-light){ .screenshot loading=lazy }
![Step 2 of the setup wizard: the SSH keys](../images/screens/wizard-ssh-keys-dark.webp#only-dark){ .screenshot loading=lazy }

1. Copy the public key displayed on screen.
2. On the other machine, add it as a new line to the file `~/.ssh/authorized_keys`. The next step of the wizard can also do this for you, with **Copy key**.

You can generate as many keys as you need. The private keys never leave the server.

---

### Step 3 — Connections

Test that the server can reach its sources and send email.

![Step 3 of the setup wizard: one host tested, one still to test](../images/screens/wizard-connections-light.webp#only-light){ .screenshot loading=lazy }
![Step 3 of the setup wizard: one host tested, one still to test](../images/screens/wizard-connections-dark.webp#only-dark){ .screenshot loading=lazy }

| Test | What it checks |
|------|---------------|
| SSH | Whether the machine answers, whether Mnemosynce can log in, and, when you give a folder, whether it is there. Logging in is what counts: a machine that does not answer the first question (ping), such as Windows with its default firewall, gets a warning there and still passes |
| Email | Whether the [mail server](notifications.md#the-mail-server) can be reached and takes the login, and whether it accepts a test message |

The mail server and its password are not set in the wizard but where you start Mnemosynce, such as in `docker-compose.yml` or `.env`. For Gmail the password is a 16-character **app password**, not your regular Google account password; see the [Gmail app password](gmail-app-password.md) guide.

Before you test a machine, tell Mnemosynce that it is the right one: enter its name in the **Trust host key** panel and click **Trust host key**. Mnemosynce remembers how to recognise the machine, and refuses to connect when another one answers under that name. Without this, neither the test nor a backup can connect.

Each remote host in the configuration has a card of its own, with its login and folder filled in: **Run test** tests it, and **Copy key** installs its key there with the password of that login, used once and not kept; see [which hosts a key is offered to](ssh-keys.md#which-hosts-a-key-is-offered-to).

Then test every machine. When all of them pass, the step is done and you can click **Next**. The email test checks the mail server and does not count for this step, nor does the test of the [notifications](notifications.md#push-notifications), which is there when they are set; without addresses in the configuration there is no email test. If you cannot get a test to pass, click **Skip for now** and fix it later from **Settings → Connections**.

---

### Step 4 — Schedule

Choose when backups run by themselves. This is the **global default schedule**, for all tasks. Click one of the ready-made schedules, or type your own as a [cron expression](scheduling.md#cron-expression-reference): five fields that say when. Times are in the server's [time zone](scheduling.md#the-time-zone), which the step names. A task can get a schedule of its own later, on the Schedule page.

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

Setup is finished in one of two ways:

- **By itself** — once the configuration is saved, there is an SSH key, the connections are tested and the schedule is on. The wizard then shows a *"Go to dashboard"* button.
- **By hand** — click **Finish setup anyway** on the Schedule step, also when not everything is done yet.

Mnemosynce remembers that setup is finished, and which remote hosts passed their connection test, in `setup_state.json` in the data folder. Logging in again, from any browser, or restarting the server takes you to the dashboard, not back into the wizard. Only a missing or invalid `backup_config.yml` brings the wizard back.

A check that fails after setup, for example a schedule you switched off, shows in a bar at the top of the dashboard. When you add or change a remote host in the configuration, the editor takes you to **:lucide-wifi: Connections** to test it; until every one has passed, the bar says that the connection test is still to do.

---

## :lucide-arrow-right: After setup

Once setup is complete, the menu at the top changes:

- **Before setup** — the menu shows the four steps of the wizard, with the ones that are not done yet in yellow.
- **After setup** — the menu shows Dashboard, Progress, Snapshots and Schedule, and **Settings** with Tasks, Configuration, SSH Keys, Connections and Move to another server.

When you open Mnemosynce, you start on the dashboard, or in the wizard while setup is not finished.
