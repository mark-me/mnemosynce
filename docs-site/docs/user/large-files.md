---
icon: lucide/file-stack
---

# Large files that keep changing

A snapshot keeps a file that did not change once, and a file that changed again as a whole. The disk of a virtual machine of 60 GB changes a little every day, so it takes 60 GB more every day, on both stores. Mnemosynce finds such files, says what they cost, and asks what you want.

## :lucide-search: Where you see them {#where-you-see-them}

The [task form](configuration.md#the-task-form) names them below the source, next to [the databases and apps](databases/index.md#found-in-the-source):

![A large file that is kept again and again, below the source of a task, with Leave it out and Keep it](../images/screens/task-large-light.webp#only-light){ .screenshot loading=lazy }
![A large file that is kept again and again, below the source of a task, with Leave it out and Keep it](../images/screens/task-large-dark.webp#only-dark){ .screenshot loading=lazy }

The [setup wizard](setup-wizard.md) names them too, and so does [**Look for databases and large files**](databases/index.md#look-in-every-task) on the Tasks page.

- **From the snapshots**, once a task has at least 3: a file of 1 GB or more that changed in at least half of the last 7, and at least twice. Mnemosynce notes these files after each backup, while it counts [the space](space.md), so the form knows them also when the machine of the source is off.
- **From the source**, when there are fewer snapshots: a virtual disk of 1 GB or more, such as `.qcow2`, `.vmdk`, `.vdi` or `.vhdx`. It has not seen the file change yet, so it says *probably*.
- **Not named** is a large file that stays the same, such as a film, a file with another name each day, what the task leaves out, and the dump that it makes.

### On the space page {#on-the-space-page}

The [space page](space.md) of a task names the files that its snapshots keep again and again, the most expensive first:

![Two large files on the space page, with their size, how often they changed, what all copies take and what you chose](../images/screens/space-large-light.webp#only-light){ .screenshot loading=lazy }
![Two large files on the space page, with their size, how often they changed, what all copies take and what you chose](../images/screens/space-large-dark.webp#only-dark){ .screenshot loading=lazy }

- **All copies** is what the file takes in all snapshots together on the local store. The remote store has the same snapshots, so it takes as much there.
- **Your choice** says *Not decided yet*, and **Decide in the task** then opens the task form. A file that you keep is still named, as it still takes the space: *You keep it*. A dash means there is nothing to choose, for example because the task leaves the file out by now or it belongs to a database.
- The figures are of the last backup. A file that you left out is gone from the list after the next one.

## :lucide-mouse-pointer-click: What you can choose {#keep-it}

- **Leave it out** adds that one file to **Leave out**. There is then no backup of it. Snapshots that have it keep it until [the retention](retention.md) removes them.
- **Keep it** leaves the file in the backup and does not ask again. It adds the file to **Large files to keep**; take the line out to be asked again.
- **Do nothing**, and the file stays in the backup. The question comes back the next time.

Nothing changes until you save the task. In the [configuration](configuration.md#task-fields), the files to keep are `keep_large_files`:

```yaml
- name: Machines
  dir_source: /srv/machines
  keep_large_files:
    - vm/windows.qcow2
```

It changes nothing in the backup, which has every file that is not left out.

## :lucide-signpost: What else you can do {#what-you-can-do}

### A task of its own that keeps a few days

Leave the file out of the large task, and back up its folder with a task that keeps [only a few snapshots](retention.md#your-own-numbers). You then have a recent copy, and it takes a few times the size of the file instead of dozens:

```yaml
- name: Server
  dir_source: /srv
  excludes:
    - /vm/

- name: Virtual machines
  dir_source: /srv/vm
  retention:
    daily: 3
    weekly: 0
    monthly: 0
    yearly: 0
```

### A backup from inside a virtual machine

A copy of the disk of a machine that is running may not work after a restore, as with [a database](databases/index.md). Back up the files in it instead: add the virtual machine as [a machine of its own](ssh-keys.md), with a task for the folders that matter. A file in it that did not change then takes no space again. Shut the virtual machine down before the backup when you do need its whole disk.
