---
icon: lucide/user
---

# User guide

This guide covers everything you need to get Mnemosynce running and keeping your data safe — from installation through day-to-day monitoring.

## :lucide-clipboard-check: What you will need

- :lucide-server: A Linux server that will run Mnemosynce (the *backup server*)
- :lucide-monitor-smartphone: One or more machines whose data you want to back up (can include the backup server itself)
- :lucide-hard-drive-upload: A destination for the remote copy — another machine that Mnemosynce can log in to over SSH, or a second drive in the server
- :lucide-mail: A mail server for the email reports: that of your email provider, or a Gmail account with an [app password](gmail-app-password.md); or [ntfy, Gotify or another service](notifications.md#push-notifications) for messages on your phone instead

## :lucide-book-open: The guide

<div class="grid cards" markdown>

-   :lucide-rocket: **Getting started**

    ---

    Install Mnemosynce, in Docker or on its own, and let the setup wizard take you through the first configuration.

    - [:lucide-package: Installation](installation.md)
    - [:lucide-container: Docker](docker.md)
    - [:lucide-mail: Gmail app password](gmail-app-password.md)
    - [:lucide-wand: First-time setup](setup-wizard.md)

-   :lucide-settings: **Setting up backups**

    ---

    What to back up and where to, a database or app with its dump, the keys to reach other machines, when it runs, how long snapshots are kept, and how you hear about it.

    - [:lucide-file-code: Configuration](configuration.md)
    - [:lucide-chef-hat: Databases and apps](databases/index.md)
    - [:lucide-file-stack: Large files that keep changing](large-files.md)
    - [:lucide-key: SSH keys](ssh-keys.md)
    - [:lucide-calendar-clock: Scheduling](scheduling.md)
    - [:lucide-calendar-days: Retention policy](retention.md)
    - [:lucide-bell: Emails and notifications](notifications.md)

-   :lucide-calendar-check: **Day to day**

    ---

    Follow the runs and the space, get files back from a snapshot, or check that it can be read, and update Mnemosynce.

    - [:lucide-activity: Monitoring](monitoring.md)
    - [:lucide-hard-drive: Where the space goes](space.md)
    - [:lucide-archive-restore: Snapshots and restoring](restoring.md)
    - [:lucide-shield-check: Checking a snapshot](checking.md)
    - [:lucide-badge-check: Updates and what stays stable](updating.md)

</div>

## :lucide-accessibility: With a keyboard, a screen reader or a phone {#for-everyone}

Everything in the web UI works without a mouse:

- **Tab** and **Shift+Tab** go through the page, with a ring around where you are; the first Tab offers a link past the menu. **Enter** opens a link or presses a button.
- **A word with a dotted line** has an explanation: point at it, go to it with Tab, or tap it. **Escape** closes it.
- **In the configuration editor** Tab indents. Press **Escape** and then **Tab** to leave it. The [task form](configuration.md#the-task-form) is the other way to edit a task, and the easier one with a screen reader.
- **A screen reader** hears each step of a running backup and how it ended, not every line of the log.

## :lucide-languages: In your language {#language}

The web UI is in English and Dutch. It starts in the language of your browser. Choose another one in the menu, next to **Help**; the login page has the choice too. Each browser keeps its own, so someone else in the house can restore a file in Dutch while you work in English.

What Mnemosynce sends has [a language of its own](notifications.md#language), as it is sent without a browser. This guide and the log are in English only. The fields of the configuration file, and what rsync and SSH say, are the same in every language.

## :lucide-footprints: Steps at a glance

1. [Install](installation.md) Mnemosynce on your backup server
2. Go through the [first-time setup](setup-wizard.md) in the web UI: where the backups go, what to back up, [SSH keys](ssh-keys.md) and connection tests for your other machines, and [the schedule](scheduling.md)
3. Start your first backup, and watch it in the [dashboard and on the Activity page](monitoring.md)
4. Add the [recipe](databases/index.md) for each database or app, and change the [other settings](configuration.md) you want different
5. Know how to [restore files](restoring.md) when you need them
6. [Update](updating.md) without losing what you have
