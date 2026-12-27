---
icon: lucide/layers
---

# Architecture

## Component map

```mermaid
flowchart TD
    UI["Web UI in the browser<br>Bootstrap 5 + SSE"]
    WEB["Web app<br>Flask + APScheduler"]
    ENGINE["Backup engine"]
    SH["Shell scripts<br>backup, retention, sync"]
    DATA[("Storage<br>/data")]

    UI -->|"HTTP / SSE"| WEB
    WEB -->|calls| ENGINE
    ENGINE -->|runs| SH
    WEB --> DATA
    ENGINE --> DATA
```

| In `/data` | The web app (`src/web`) | The engine (`src/backup_server`) |
| ---------- | ----------------------- | -------------------------------- |
| `backup_config.yml` | reads and writes | reads |
| `log.db` | reads | reads and writes |
| `config_history/` | keeps versions of the configuration | reads, for an export |
| `setup_state.json` | reads and writes | – |
| `ssh/` | reads and writes | reads |

What the web app and the engine are made of is in [the groups of modules](#groups).

## The groups of modules {#groups}

Every module in `src` is in one group, such as *Stores*, *Backup*, *Forms* or *Routes*, and per group it is written down which others it may use. That is in `tests/code_groups.py`. `tests/test_code_groups.py` reads the imports and keeps to it, on every pull request; an import inside a function counts too.

- **A group only uses groups above it** in that list. So the groups themselves form no circle.
- **The engine uses nothing of the web app**, and a route uses no other route.
- **Modules do not use each other in a circle**, also not inside one group.
- **What does not fit today** is on the lists `EXCEPTIONS` and `CIRCLES`, each with its reason. They only get shorter: the test also fails when one on it is no longer needed.

The diagram and the tables below are made from the code. When the test says that they are out of date: `uv run python -m tests.code_diagram`.

<!-- Made by tests/code_diagram.py: do not change by hand -->

```mermaid
flowchart TD
    subgraph WEB["The web app"]
        G12["Routes"]
        G11["Run and schedule"]
        G10["Show"]
        G9["Forms"]
        G8["Web base"]
    end
    subgraph ENGINE["The engine"]
        G7["Backup"]
        G6["Restore and check"]
        G5["Messages"]
        G4["Recognise"]
        G3["Settings"]
        G2["Stores"]
        G1["Machines"]
        G0["Base"]
    end
    G12 --> G11
    G11 --> G10
    G11 --> G7
    G10 --> G9
    G9 --> G8
    G9 --> G6
    G8 --> G0
    G7 --> G6
    G7 --> G5
    G6 --> G4
    G5 --> G3
    G4 --> G3
    G3 --> G2
    G3 --> G1
    G1 --> G0
```

An arrow says that a group uses another. One that the other arrows lead to already is left out, so the table has what each group may use.

| Group | What it is for | May use | Modules |
| ----- | -------------- | ------- | ------- |
| **Routes** | Reading a request and giving the answer. No route uses another | the whole engine, Web base, Forms, Show, Run and schedule | `app`, `routes`, `routes.activity`, `routes.config_editor`, `routes.connections`, `routes.dashboard`, `routes.general`, `routes.machines`, `routes.main`, `routes.progress`, `routes.remote_snapshots`, `routes.schedule`, `routes.settings_copy`, `routes.setup_wizard`, `routes.snapshots`, `routes.ssh_keys`, `routes.tasks`, `routes.transfer`, `routes.trials` |
| **Run and schedule** | Starting work, by hand or by the clock, and telling how it went | the whole engine, Web base, Forms, Show | `checks`, `health`, `mail`, `missed_runs`, `monthly_check`, `restore_start`, `run_kinds`, `run_state`, `runs`, `scheduler`, `settings_copy`, `stale`, `store`, `tell`, `trials`, `weekly_summary` |
| **Show** | Working out what a page shows | the whole engine, Web base, Forms | `dashboard_data`, `dashboard_now`, `found_in_source`, `large_in_source`, `remote_browser`, `snapshot_browser`, `snapshot_chart`, `snapshot_compare`, `snapshot_folder`, `snapshot_stores` |
| **Forms** | Reading and saving what a person fills in | the whole engine, Web base | `config_file`, `config_forms`, `config_history`, `config_save`, `config_text`, `keeping_less`, `machines`, `more_settings`, `retention_form`, `settings_form`, `setup_guard`, `setup_state`, `ssh_keys`, `task_form`, `transfer` |
| **Web base** | What every page needs: the language, the login, the clock, the help | Base | `web`, `auth`, `clock`, `csrf`, `docs`, `i18n`, `login_limit`, `messages`, `redirects`, `translations.update`, `vendor`, `version`, `zip_archive` |
| **Backup** | Making a backup, from the first step to the report | Base, Machines, Stores, Settings, Messages, Restore and check | `backup_task`, `main` |
| **Restore and check** | Getting something back, and looking whether that works | Base, Machines, Stores, Settings, Recognise | `check`, `export_file`, `remote_download`, `remote_restore`, `remote_snapshots`, `restore`, `settings_copy`, `settings_trial`, `sqlite_trial`, `trial`, `trial_run` |
| **Messages** | The emails and notifications | Base, Stores, Settings | `check_report`, `config_problem`, `email_message`, `email_report`, `mail_server`, `notify`, `run_warning`, `stale_warning`, `store_warning`, `trial_report`, `weekly_summary` |
| **Recognise** | What is in a source: databases, apps and large files | Base, Machines, Stores, Settings | `large_file_choices`, `look`, `look_in_source`, `proposals`, `recognise`, `virtual_disks` |
| **Settings** | What the configuration says | Base, Machines, Stores | `config_file`, `dumps`, `locations` |
| **Stores** | What is kept: the run history, the snapshots and what is known of them | Base, Machines | `database`, `large_files`, `pins`, `retention`, `snapshot_entries`, `space`, `store_marker`, `trial_log` |
| **Machines** | Reaching another machine and running a script there | Base | `remote`, `shell` |
| **Base** | What every part needs: the language, the texts, stopping, the settings of the app itself | – | `backup_server`, `language`, `logging_config`, `messages`, `stop`, `config`, `config.config`, `config.files`, `config.key_hosts`, `config.version` |

### What does not fit today {#what-does-not-fit}

| Modules | Use | Why it is so |
| ------- | --- | ------------ |
| `backup_server.large_file_choices`, `backup_server.look_in_source`, `backup_server.look`, `backup_server.remote_download`, `backup_server.remote_snapshots`, `backup_server.restore`, `backup_server.settings_copy`, `backup_server.shell`, `backup_server.trial` | `backup_server.backup_task` | Something general that happens to be in `backup_task.py`; it moves out with #463 |
| `backup_server.check_report` | `backup_server.check` | The email names the kinds of difference that a check finds, which are in `check.py` |
| `backup_server.trial_report` | `backup_server.sqlite_trial` | The email tells which databases failed, by a constant of the trial |
| `web.messages` | `backup_server.trial_report` | What a trial tried has one name in the emails and on the pages |
| `web.config_save` | `web.scheduler` | Saving the configuration registers the jobs again |
| `web.config_save` | `web.settings_copy` | Saving the configuration sends a new copy of the settings |
| `web.keeping_less` | `web.snapshot_browser` | A save that keeps less names the snapshots that would go |
| `web.routes.general`, `web.routes.setup_wizard` | `web.routes.connections` | The card for the notifications is on the General page and in the wizard |
| `web.routes.config_editor` | `web.routes.setup_wizard` | Both show a configuration that cannot be used in the same way |

- In a circle: `web.missed_runs`, `web.monthly_check`, `web.scheduler`, `web.stale`

<!-- End of what tests/code_diagram.py makes -->

### Adding a module {#adding-a-module}

Put its name in `tests/code_groups.py`, in the group that says what it is for. When two fit, take the one whose modules change for the same reasons. A module that needs two groups that may not use each other often does two things: split it.

### When the test fails {#when-the-groups-test-fails}

It names the module and the line, what is used there, and why that is not allowed. Then, in this order:

1. **Move what you need.** Something general that happens to be in the other module belongs in a group that both may use.
2. **Turn it around.** Give the module what it needs as an argument, or have the caller do the last step, such as a route that saves and then starts something.
3. **Choose another group**, when the module turns out to be about something else than its group.
4. **Change what a group may use**, or add an exception. Both are choices about the architecture: say why in the pull request.

When it says that an exception fits now, take it off the list. After a change of the groups, [make the diagram again](#groups).

## Request lifecycle

A typical page request goes through four layers:

1. **`@login_required`** — redirects to `/login` if the session has no `logged_in` flag (production only; bypassed in development).
2. **`@setup_complete_required`** — redirects to `/setup/` if `is_setup_complete()` returns False. Applied to all operational routes (dashboard, progress, schedule run/status).
3. **Route handler** — fetches data, renders template.
4. **Context processor** (`inject_setup_status`) — injects `setup_status` and `setup_complete` into every template so `base.html` can render the correct navbar without per-route logic.

## Threading model

Everything runs in one process: the Flask development server, or in production one Gunicorn worker with the `gthread` worker class (`--workers 1 --worker-class gthread --threads 8`). A second worker process would start a second scheduler and run every backup twice. Threads matter because the SSE handler stays open for a whole run: with Gunicorn's default sync worker it occupied the only worker, blocked every other request and, after `--timeout`, got the worker killed along with the running backup. Two threads can be active simultaneously:

| Thread | Writer | Reader |
|--------|--------|--------|
| Backup runner (APScheduler or manual) | `RunState.add_line()`, `RunState.step_*()` | — |
| Flask SSE handler (`/progress/stream`) | — | `RunState.lines_from()`, `RunState.snapshot()` |

`RunState` uses a `threading.Lock` on every mutation and read. The lock is held only for the duration of a list slice or attribute set — never across I/O — so contention is negligible.

Request threads run side by side, so the shared state has three more guards:

- **One backup at a time.** `runs._run_lock` is held for the whole run, whoever started it. `POST /schedule/run-now` (all tasks, or the one named in its optional `task` field, which the dashboard's start buttons send) takes it without waiting before it starts the backup thread, and answers "already in progress" when it is taken. A scheduled job waits for it, so tasks whose schedules fire together run one after another. `/schedule/status` reports it as `running`.
- **Schedule edits.** `save_schedule` and `remove_schedule` hold `scheduler._config_lock` across reading `backup_config.yml`, writing it and re-registering the jobs, so two saves at once both land.
- **Progress streams.** Each open `/progress/stream` holds a request thread for the whole run. At most `progress.MAX_STREAMS` (4 of the 8 threads) are open at once; past that the stream answers 503 with `Retry-After` and the page reconnects a few seconds later. The other threads stay free for the dashboard and controls.

## Data flow: a scheduled backup run

```mermaid
sequenceDiagram
    participant APSched as APScheduler
    participant Runs as runs.py
    participant RS as RunState
    participant Engine as backup_server.main
    participant DB as log.db
    participant SSE as /progress/stream
    participant Browser

    APSched->>Runs: trigger run_backup(app, task)
    Runs->>RS: state.start(task_name, estimates, progress_file)
    Runs->>Engine: main(config, password, progress_file)
    Engine->>DB: LogDB.open_run(status), as the run and each step start and end
    loop per log record
        Engine-->>Runs: _StateHandler.emit(record)
        Runs->>RS: state.add_line(msg)
        Runs->>RS: state.task_started / step_running / step_done / step_skipped
    end
    Engine->>DB: LogDB.add_task_run(status)
    Engine-->>Runs: return
    Runs->>RS: state.finish(success)

    loop SSE poll (300 ms)
        SSE->>RS: lines_from(seq)
        RS-->>SSE: new lines + seq
        SSE-->>Browser: event: line / state
    end
```
