---
icon: lucide/package-search
---

# Apps without a backup

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.12.0](../roadmap.md#v1120) | Planned | [#453](https://github.com/mark-me/mnemosynce/issues/453) | [Recognise a database or an app](recognise-databases.md), [One page for the machines](one-page-for-the-machines.md), [D2](../decisions.md#d2) |

## Why

Every warning of Mnemosynce is about a task you made. An app you started last month and made no task for gives no warning at all. You find out on the day you need it back.

## What you see

On the Tasks page, and as one line on the dashboard when there is something new:

> **2 apps on `server` are in no backup.**
>
> **paperless** keeps files in `/srv/paperless/data` and `/srv/paperless/media`
> **Make a task** · **Needs no backup**
>
> **grafana** keeps files in the Docker volume `grafana-data`
> **Make a task** · **Needs no backup**

- **Make a task** opens the task form with the machine and the folder filled in. Nothing is saved until you save it.
- **Needs no backup** takes the app off the list. You find it back under *Needs no backup*, where you can undo it.
- **Look again** looks at once.

## Rules

### Where it looks

- **On the machines you have already**, those of the tasks, with the login of the task. It looks nowhere else in the network.
- **It asks Docker** which containers there are and which folders and volumes of the machine they use. It reads names, images and folders, and never the passwords in their settings, as [recognising a database](recognise-databases.md) does.
- **Only where the login may use Docker.** For the other machines it says that it cannot see the apps there, once, with what that right means: it is as much as root on that machine. It never asks for the right to be given.
- **This server too needs a login**, `user@host`, as Mnemosynce runs in a container of its own, without Docker.
- **It only reads** and installs nothing there ([D2](../decisions.md#d2)).

### What is in a backup

- **A folder counts as backed up** when it is in the source of a task that is on, and the task does not leave it out. A folder that is there in part is named as such.
- **A database whose dump a task makes** counts as backed up, also when its own files are left out.
- **What is no data of the app is not named**: a socket, a single file such as `/etc/localtime`, folders of the system such as `/proc`, and a folder the container may only read.
- **The container of Mnemosynce itself** is not named, nor are its stores.

### When it looks

- **Once a week by itself**, when no backup runs, and with **Look again**. It can be switched off.
- **Something new is told once**, by email or with a notification, whichever is set. The line on the dashboard stays until every app has a task or needs none.
- **An app that was removed** goes from the list by itself. One you said needs no backup is named again when it uses another folder.
- **A machine that is off** is no failure. The page says when it was last looked at.

## Not included

- Apps that do not run in Docker, and folders that belong to no app.
- Podman, or Docker on a machine without SSH.
- Making the tasks by itself: which files matter is yours to say.
- Access of Mnemosynce to the Docker of this server through its socket.

## Open questions

- How a folder of this server that is mounted into Mnemosynce under another path is known to be the same folder as the one Docker names.
- What to propose for a Docker volume, whose folder most logins may not read.

## Done when

- [ ] An app on a machine with a login that may use Docker is found, with its folders and volumes, tested with real containers
- [ ] A folder that is in a task, one that is left out, one that is there in part and a database with a dump are each told apart, with a test for each
- [ ] Nothing is changed on the machine, and no password is read, with a test
- [ ] A machine without the right to use Docker, and one that is off, are named with what that means, and are no failure
- [ ] **Make a task** fills in the form, and **Needs no backup** is kept and can be undone
- [ ] Something new is told once, and the weekly look can be switched off
- [ ] It works with the keyboard, a screen reader and on a phone
- [ ] The guide describes it, with screenshots, and the web UI has it in Dutch
