---
icon: lucide/database
---

# Data model

`log.db` is the SQLite database with what Mnemosynce did: the backup runs, restores, checks and missed runs, the space the snapshots take, and which warnings went out. This page says what each table holds and how the tables hang together. The columns, with comments, are in `LogDB._create_tables()` in `src/backup_server/database.py`; the methods that read and write them are described under [`LogDB`](backup-engine.md#logdb-databasepy).

What the tasks are and when they run is not in the database but in `backup_config.yml` ([the configuration](../user/configuration.md)).

## How the tables hang together

```mermaid
erDiagram
    direction LR
    TASK["task in backup_config.yml"] {
        text name
    }
    task_run {
        text id_task
        real dt_task_start
        text id_step
    }
    run_open {
        text id_task PK
        real dt_task_start PK
    }
    notice {
        integer id PK
        text id_task
        text kind
    }
    stale {
        text id_task PK
    }
    space_count {
        text id_task PK
        real dt_counted PK
    }
    snapshot_space {
        text id_task PK
        text snapshot PK
    }
    remote_space_count {
        text id_task PK
        real dt_counted PK
    }
    changing_file {
        text id_task PK
        text path PK
    }
    remote_snapshot_space {
        text id_task PK
        text snapshot PK
    }
    restore_run {
        integer id PK
        text id_task
        text snapshot
    }
    check_run {
        integer id PK
        text id_task
        text snapshot
    }
    trial_run {
        integer id PK
        text id_task
    }
    store_warning_state {
        text store PK
    }
    store_marker {
        text store PK
    }
    count_from {
        text id_task PK
    }
    empty_source {
        text id_task PK
    }
    summary {
        integer id PK
    }

    TASK ||..o{ task_run : "ran"
    TASK ||..o{ run_open : "is running"
    TASK ||..o{ notice : "was interrupted or missed"
    TASK ||..o| stale : "is watched"
    TASK ||..o| count_from : "is counted from"
    TASK ||..o{ space_count : "takes, locally"
    TASK ||..o{ remote_space_count : "takes, remotely"
    TASK ||..o{ restore_run : "was restored"
    TASK ||..o{ check_run : "was checked"
    TASK ||..o{ trial_run : "was tried"
    space_count ||..o{ snapshot_space : "last count, per snapshot"
    space_count ||..o{ changing_file : "last count, per file"
    remote_space_count ||..o{ remote_snapshot_space : "last count, per snapshot"
```

The lines are dotted because the database does not enforce them: there is no table of tasks and there are no foreign keys. `store_warning_state`, `store_marker` and `summary` belong to no task.

- **`id_task` is the task's name** in `backup_config.yml`. A task that is renamed starts with an empty history; the rows under its old name stay.
- **`snapshot` is the name of the snapshot's folder** in the task's folder on the store. A row can name a snapshot that retention has deleted since.

## The tables

**Keeps** says whether a table grows with each event (*history*) or holds only how things are now (*current*). Nothing deletes rows of history.

| Table | One row is | Key | Keeps |
|-------|------------|-----|-------|
| `task_run` | One step of one run of a task | None; a run is `id_task` + `dt_task_start` | History |
| `run_open` | A run that has not ended, with the steps it finished | `id_task` + `dt_task_start` | Current: gone when the run is stored in `task_run` |
| `notice` | A run that was interrupted, or a scheduled run that was missed | `id` | History |
| `stale` | A task, in the warning for backups that stopped | `id_task` | Current |
| `space_count` | One count of the space a task takes on the local store | `id_task` + `dt_counted` | History |
| `snapshot_space` | One snapshot of a task, as last counted | `id_task` + `snapshot` | Current: each count replaces the task's rows |
| `remote_space_count` | As `space_count`, for the remote store | `id_task` + `dt_counted` | History |
| `changing_file` | A [large file that keeps changing](backup-engine.md#large-files) of a task, as last counted: what it takes, in how many of the snapshots `compared` it `changed`, and what its `copies` take together | `id_task` + `path` | Current: each count replaces the task's rows |
| `remote_snapshot_space` | As `snapshot_space`, for the remote store | `id_task` + `snapshot` | Current: each count replaces the task's rows |
| `store_warning_state` | A store (`local` or `remote`), in the warning that it fills up | `store` | Current |
| `store_marker` | A store by its path: whether it had its marker, whether it was accepted without, and since when it is refused (see [the backup engine](backup-engine.md#whether-a-store-is-the-one-used-before-store_markerpy)) | `store` | Current |
| `empty_source` | A task whose source has no files while its newest snapshot has: the source, whether it was accepted so, and since when no backup is made of it (see [the backup engine](backup-engine.md#a-source-without-files)) | `id_task` | Current |
| `count_from` | From when the history counts the runs: of a task, or of all tasks with an empty name; `0` counts every run. No row: every run (see [the dashboard's data](web-app.md#dashboard-data-dashboard_datapy)) | `id_task` | Current |
| `restore_run` | One restore to the source | `id` | History |
| `check_run` | One check of a snapshot against the remote store or the source | `id` | History |
| `trial_run` | One trial of a restore, of a task or, with an empty name, of the copy of the settings (see [the backup engine](backup-engine.md#trial)) | `id` | History |
| `summary` | When the last weekly summary was sent | `id`, always 1 | Current |

### `task_run`

The steps of a run are rows of their own, so what belongs to the whole run (`dt_task_start`, `dt_task_end`, `success_task`, `interrupted`, `stopped`) is the same in each of them. To count runs, group by `id_task` and `dt_task_start`.

| Column | Type | Description |
|--------|------|-------------|
| `id_task` | TEXT | Task name |
| `dt_task_start` | REAL | Start of the run |
| `dt_task_end` | REAL | End of the run; `NULL` when it was interrupted |
| `success_task` | INTEGER | 1 if the backup, retention and sync all succeeded; the space step does not count |
| `id_step` | TEXT | `backup`, `retention`, `sync` or `space` |
| `dt_step_start` | REAL | Start of the step |
| `dt_step_end` | REAL | End of the step |
| `success_step` | INTEGER | 1 if this step succeeded |
| `dir_from` | TEXT | Source path |
| `dir_to` | TEXT | Destination path |
| `time_elapsed` | TEXT | `HH:MM:SS` string |
| `skip_reason` | TEXT | Why a step did not run, or did not finish |
| `interrupted` | INTEGER | 1 for every row of a run that was interrupted |
| `stopped` | INTEGER | 1 for every row of a run that a person [stopped](backup-engine.md#stopping-a-run-stoppy): `success_task` is 0, but it did not fail |

## Conventions

- **Times** (`dt_…`) are Unix timestamps in seconds, so they do not depend on a time zone.
- **Yes or no** is an INTEGER, 1 or 0.
- **Lists are JSON** in a TEXT column: `run_open.steps`, `remote_space_count.errors` `check_run.differences` and, in an object, `trial_run.result`.
- **Going or interrupted**: a restore or check without `dt_end` is going while `success` is `NULL`, and was interrupted when `success` is 0.
- **Space** is in bytes. In the tables of the remote store, `NULL` is a figure that could not be counted.

## Changing the schema

`LogDB` creates what is missing each time it opens the database: a new table only needs a `CREATE TABLE IF NOT EXISTS` in `_create_tables()`. That does not change a table that exists already, so a new column of `task_run` also goes in `_ADDED_COLUMNS`, from which `_migrate()` adds it to an older database. `_migrate()` handles `task_run` only.

The run history [stays stable](../user/updating.md#what-stays-stable) across updates; `test_upgrade.py` opens the data of earlier releases to check it.

A new table also gets a row and a place in the diagram on this page, and a new column of `task_run` a row in its table: `test_docs.py` fails without them.
