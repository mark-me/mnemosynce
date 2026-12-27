---
icon: lucide/layers
---

# Architecture

## Component map

```mermaid
flowchart TD
    subgraph Browser
        UI[Web UI\nBootstrap 5 + SSE]
    end

    subgraph Flask["Flask application (src/web/)"]
        APP[app.py\nfactory]
        AUTH[auth.py]
        GUARD[setup_guard.py]
        STATE[setup_state.py]
        SCHED[scheduler.py\nAPScheduler]
        RUNS[runs.py\none run at a time]
        RS[run_state.py\nRunState singleton]
        ROUTES[Blueprint routes]
    end

    subgraph Engine["Backup engine (src/backup_server/)"]
        MAIN[main.py]
        TASK[backup_task.py]
        CFG[config_file.py]
        DB[database.py\nLogDB]
        EMAIL[email_report.py]
        SH["Shell scripts\nbackup.sh\ndelete_old_backups.sh\nsync_backup_to_remote.sh"]
    end

    subgraph Storage["Persistent storage (/data)"]
        YML[backup_config.yml]
        SQLITE[(log.db)]
        HISTORY[config_history/]
        KEYS[ssh/]
    end

    UI -->|HTTP / SSE| ROUTES
    ROUTES --> AUTH
    ROUTES --> GUARD
    GUARD --> STATE
    STATE -->|reads| YML
    STATE -->|reads| KEYS
    STATE -->|reads/writes| SETUPJSON[setup_state.json]

    SCHED -->|starts| RUNS
    RUNS -->|calls| MAIN
    MAIN --> CFG --> YML
    MAIN --> TASK --> SH
    MAIN --> DB --> SQLITE
    MAIN --> EMAIL

    RUNS -->|pushes lines| RS
    RS -->|SSE stream| UI

    ROUTES -->|reads| SQLITE
    ROUTES -->|writes| YML
    ROUTES -->|keeps versions in| HISTORY
```

## The groups of modules {#groups}

Every module in `src` is in one group, such as *Stores*, *Backup*, *Forms* or *Routes*, and per group it is written down which others it may use. That is in `tests/code_groups.py`, with what each group is for. `tests/test_code_groups.py` reads the imports and keeps to it, on every pull request; an import inside a function counts too.

- **A group only uses groups above it** in that list. So the groups themselves form no circle.
- **The engine uses nothing of the web app**, and a route uses no other route.
- **Modules do not use each other in a circle**, also not inside one group.
- **What does not fit today** is on the lists `EXCEPTIONS` and `CIRCLES`, each with its reason. They only get shorter: the test also fails when one on it is no longer needed.

### Adding a module {#adding-a-module}

Put its name in `tests/code_groups.py`, in the group that says what it is for. When two fit, take the one whose modules change for the same reasons. A module that needs two groups that may not use each other often does two things: split it.

### When the test fails {#when-the-groups-test-fails}

It names the module and the line, what is used there, and why that is not allowed. Then, in this order:

1. **Move what you need.** Something general that happens to be in the other module belongs in a group that both may use.
2. **Turn it around.** Give the module what it needs as an argument, or have the caller do the last step, such as a route that saves and then starts something.
3. **Choose another group**, when the module turns out to be about something else than its group.
4. **Change what a group may use**, or add an exception. Both are choices about the architecture: say why in the pull request.

When it says that an exception fits now, take it off the list.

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
