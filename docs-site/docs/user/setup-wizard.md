---
icon: lucide/wand
---

# First-time setup

When you open Mnemosynce for the first time — or whenever the setup checks are incomplete — you are guided through a five-step wizard before reaching the dashboard. You cannot skip to the monitoring views until setup is finished (or you click **Finish setup anyway**, once there is a task to back up).

## :lucide-footprints: The five steps

**1 · Stores and email** → **2 · Tasks** → **3 · SSH Keys** → **4 · Connections** → **5 · Schedule** → the dashboard

!!! info "A local-only setup skips steps 3 and 4"
    If every backup source and the remote store are folders on the server itself, the SSH Keys and Connections steps are skipped automatically — you go straight from Tasks to Schedule. A remote store on another machine needs both steps, even when all sources are local.

---

What you save in a step is kept: when you leave the wizard and come back, it goes on at the first step that is not done. Until there is a task, no backup runs and nobody gets a warning.

---

### Step 1 — Stores and email

Moving from another server? Choose **:lucide-truck: Import from another server** at the top of this step: the export of the old server brings its configuration, keys and history, and the wizard goes on with the connection tests. See [moving to another server](docker.md#moving-to-another-server).

![Step 1 of the setup wizard: the form for the stores and email](../images/screens/wizard-stores-light.webp#only-light){ .screenshot loading=lazy }
![Step 1 of the setup wizard: the form for the stores and email](../images/screens/wizard-stores-dark.webp#only-dark){ .screenshot loading=lazy }

Otherwise, fill in the form:

- **Local store**: the folder on this server where the snapshots are kept, best on a drive of its own. In Docker, it is the path in the container.
- **Remote store**: where the second copy of the snapshots goes. Choose **A folder on another machine** for one that is reached over SSH, and give its login and name, such as `backup@nas`, and the folder there.
- **Email**: who the reports and warnings are from, and who gets them. Switch it off to go without; see [without email](notifications.md#without-email).

**:lucide-save: Save and go on** checks the form, saves it and goes to the next step. The other settings have a default; you find them later on [the General page](configuration.md#the-general-page), with these.

You have a configuration already, or rather write it? See [write the YAML yourself](#write-the-yaml-yourself).

---

### Step 2 — Tasks

A task backs up one folder. Fill in the first one:

![Step 2 of the setup wizard: the form for the first task](../images/screens/wizard-task-light.webp#only-light){ .screenshot loading=lazy }
![Step 2 of the setup wizard: the form for the first task](../images/screens/wizard-task-dark.webp#only-dark){ .screenshot loading=lazy }

- **Name**: names the task everywhere, such as `photos`. Its folder in the stores gets this name too.
- **Source**: the folder to back up, on this server or on another machine. In Docker, a folder of this server is the path in the container.
- **Leave out**: what the backup skips, one pattern per line, such as `*.tmp` or `cache/`. You can leave it empty.

When a folder on this server has a database or an app in it, the form names it below the source, as a copy of its files while it runs may not work after a restore. **Use this** fills in what to do, which you can still change; see [Let Mnemosynce find them](databases/index.md#found-in-the-source). A folder on another machine is looked in at [step 4](#step-4-connections), once Mnemosynce can log in there.

**:lucide-save: Save task** shows the tasks so far. **Add another task** gives the form again, **Edit** changes one, and **Next** goes on.

![Step 2 of the setup wizard: the tasks so far, to add another or go on](../images/screens/wizard-tasks-light.webp#only-light){ .screenshot loading=lazy }
![Step 2 of the setup wizard: the tasks so far, to add another or go on](../images/screens/wizard-tasks-dark.webp#only-dark){ .screenshot loading=lazy }

When the backups run is asked in the last step. The other settings of a task, and a [database dump](databases/index.md) that was not proposed, wait in [the task form](configuration.md#the-task-form) on the Tasks page.

#### Write the YAML yourself

**:lucide-file-code: Write the YAML yourself**, on the first two steps, opens an editor with the configuration file instead of the forms: with a whole example to change, or with what you saved so far. Paste a configuration you have already, or write one; [Configuration](configuration.md) explains every field.

![The editor of the setup wizard, with an example of a task](../images/screens/wizard-config-light.webp#only-light){ .screenshot loading=lazy }
![The editor of the setup wizard, with an example of a task](../images/screens/wizard-config-dark.webp#only-dark){ .screenshot loading=lazy }

**:lucide-save: Save configuration** checks the file and saves it. When something is not right yet, it says what, and what you typed stays in the editor. The **Next** button appears once there is a task, saved without mistakes. What you write here shows in the forms too.

When the forms cannot use the file, the wizard opens this editor by itself, with what is wrong and on which line.

---

### Step 3 — SSH Keys

Mnemosynce logs in to your other machines with a key instead of a password. A key has two halves: the public one goes to the other machine, the private one stays here. Make a key for each machine you want to back up or copy to. After making one:

![Step 3 of the setup wizard: the SSH keys](../images/screens/wizard-ssh-keys-light.webp#only-light){ .screenshot loading=lazy }
![Step 3 of the setup wizard: the SSH keys](../images/screens/wizard-ssh-keys-dark.webp#only-dark){ .screenshot loading=lazy }

1. Copy the public key displayed on screen.
2. On the other machine, add it as a new line to the file `~/.ssh/authorized_keys`. The next step of the wizard can also do this for you, with **Copy key**.

You can generate as many keys as you need. The private keys never leave the server.

---

### Step 4 — Connections

Test that the server can reach its sources and send email.

![Step 4 of the setup wizard: one host tested, one still to test](../images/screens/wizard-connections-light.webp#only-light){ .screenshot loading=lazy }
![Step 4 of the setup wizard: one host tested, one still to test](../images/screens/wizard-connections-dark.webp#only-dark){ .screenshot loading=lazy }

| Test | What it checks |
|------|---------------|
| SSH | Whether the machine answers, whether Mnemosynce can log in, and, when you give a folder, whether it is there. Logging in is what counts: a machine that does not answer the first question (ping), such as Windows with its default firewall, gets a warning there and still passes |
| Email | Whether the [mail server](notifications.md#the-mail-server) can be reached and takes the login, and whether it accepts a test message |

The mail server and its password are not set in the wizard but where you start Mnemosynce, such as in `docker-compose.yml` or `.env`. For Gmail the password is a 16-character **app password**, not your regular Google account password; see the [Gmail app password](gmail-app-password.md) guide.

Before you test a machine, tell Mnemosynce that it is the right one: enter its name in the **Trust host key** panel and click **Trust host key**. Mnemosynce remembers how to recognise the machine, and refuses to connect when another one answers under that name. Without this, neither the test nor a backup can connect.

Each remote host in the configuration has a card of its own, with its login and folder filled in: **Run test** tests it, and **Copy key** installs its key there with the password of that login, used once and not kept; see [which hosts a key is offered to](ssh-keys.md#which-hosts-a-key-is-offered-to).

Then test every machine. When all of them pass, the step is done and you can click **Next**. The email test checks the mail server and does not count for this step, nor does the test of the [notifications](notifications.md#push-notifications), which is there when they are set; without addresses in the configuration there is no email test. If you cannot get a test to pass, click **Skip for now** and fix it later from **Settings → Connections**.

#### Databases on another machine {#databases-on-another-machine}

Once the test of a machine has passed, Mnemosynce looks in the sources of the tasks there. Its card names the databases and apps it finds:

![The card of a machine that passed its test, with two databases in the source of a task](../images/screens/wizard-found-light.webp#only-light){ .screenshot loading=lazy }
![The card of a machine that passed its test, with two databases in the source of a task](../images/screens/wizard-found-dark.webp#only-dark){ .screenshot loading=lazy }

**See what to do in the task** opens the form of the task, where **Use this** fills in the dump and what to leave out. **Save task** brings you back to this step. You do not have to wait for the look, and you can do this later too: the [task form](configuration.md#the-task-form) looks again each time you open it.

---

### Step 5 — Schedule

Choose when backups run by themselves. This is the **global schedule**, for all tasks. Click one of the ready-made schedules, or type your own as a [cron expression](scheduling.md#cron-expression-reference): five fields that say when. Times are in the server's [time zone](scheduling.md#the-time-zone), which the step names. A task can get a schedule of its own later, in the [task form](configuration.md#the-task-form).

![Step 5 of the setup wizard: the schedule](../images/screens/wizard-schedule-light.webp#only-light){ .screenshot loading=lazy }
![Step 5 of the setup wizard: the schedule](../images/screens/wizard-schedule-dark.webp#only-dark){ .screenshot loading=lazy }

| Preset | Expression | Runs |
|--------|-----------|------|
| Daily 02:00 | `0 2 * * *` | Every night at 02:00 |
| Weekly Sun 03:00 | `0 3 * * 0` | Sunday nights at 03:00 |
| Monthly 1st 04:00 | `0 4 1 * *` | First of each month at 04:00 |
| Every 6 h | `0 */6 * * *` | Four times a day |

Tick **Make backups by this schedule** and click **:lucide-save: Save schedule**.

---

## :lucide-circle-check: Finishing setup

Setup is finished in one of two ways:

- **By itself** — once the configuration is saved, there is an SSH key, the connections are tested and the schedule is on. The wizard then shows a *"Go to dashboard"* button.
- **By hand** — click **Finish setup anyway** on the Schedule step, also when not everything is done yet. There has to be a task: without one there is nothing to back up.

Mnemosynce remembers that setup is finished, and which remote hosts passed their connection test, in `setup_state.json` in the data folder. Logging in again, from any browser, or restarting the server takes you to the dashboard, not back into the wizard. Only a missing or invalid `backup_config.yml` brings the wizard back.

A check that fails after setup, for example a schedule you switched off, shows in a bar at the top of the dashboard. When you add or change a remote host in the configuration, the editor takes you to **:lucide-wifi: Connections** to test it; until every one has passed, the bar says that the connection test is still to do.

---

## :lucide-play: The first backup {#the-first-backup}

You do not have to wait for the schedule. On the dashboard, click **:lucide-play:** next to a task, or **Run now** on the **Progress** or **Schedule** page for all of them. The [Progress page](monitoring.md) shows what happens. The first backup copies everything, so it takes the longest; the ones after it copy only what changed.

When it is done, open **Snapshots** and look for a file you know. Is a source a database or an app? Look at [what to do with it](databases/index.md) first: copying the files of a running database is not enough.

---

## :lucide-arrow-right: After setup

Once setup is complete, the menu at the top changes:

- **Before setup** — the menu shows the five steps of the wizard, with the ones that are not done yet in yellow.
- **After setup** — the menu shows Dashboard, Progress, Snapshots and Schedule, and **Settings** with General, Tasks, Configuration, SSH Keys, Connections and Move to another server.

When you open Mnemosynce, you start on the dashboard, or in the wizard while setup is not finished.
