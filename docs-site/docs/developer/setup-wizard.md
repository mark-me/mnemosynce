---
icon: lucide/wand
---

# Setup wizard internals

The setup wizard is implemented across three modules that together answer one question on every request: *has this user finished setting up the application?*

## Module responsibilities

| Module | Responsibility |
|--------|---------------|
| `setup_state.py` | Derives readiness from disk and `setup_state.json`; exposes `get_setup_status()` and `is_setup_complete()` |
| `setup_guard.py` | `setup_complete_required` decorator — redirects to `/setup/` when incomplete |
| `routes/setup_wizard.py` | Flask blueprint — four step pages with the saves of the first two, and `POST /setup/complete` |

---

## `setup_state.py`

### The four checks

Each check is evaluated freshly on every call to `get_setup_status()`, which reads `backup_config.yml` once and derives every check from that one read, so a config saved meanwhile cannot mix old and new answers. Check 2 also reads the key folder; check 3 compares the config with the stored setup state (see [Stored state](#stored-state)).

#### 1. `config`

`_check_config(app)` returns `True` when:

- `CONFIG_PATH` exists, and
- it parses as valid YAML, and
- the required keys are present: `dir_backup_local`, `dir_backup_remote`, `tasks`, and `email_sender` with `email_report` when one of them is filled in.

The same structural check is used by the config editor route before saving — the web UI and the setup state are always in agreement.

Two steps of the wizard look further into a valid config: `stores` is `True` when both stores are filled in, and `tasks` when `_tasks_valid(parsed)` finds a task list that can run. They decide which step comes next; `complete` below does not use them, so removing the last task of a finished setup does not bring the wizard back.

#### 2. `ssh_key`

`_check_ssh_key(app)` returns `True` when at least one `*.pub` file in `SSH_KEY_DIR` has a matching private key file alongside it, or a key is mounted into the container (`key_hosts.mounted_keys()`), as that one is offered to every host too.

**Auto-satisfied** when `has_remote_sources` is `False` (the store and all task sources are local paths).

#### 3. `connection`

`_untested_hosts(state, parsed)` returns, sorted, the remote hosts in the config that are not in the stored `tested_hosts`; the check passes when it is empty. The remote hosts come from `remote_locations(parsed)`: the `user@host` of `dir_backup_remote` and of every remote `dir_source`, in config order, with the first path seen per host. The status returns the list as `untested_hosts`, and the dashboard's readiness strip names them.

`connection_targets(app)` gives the same locations, each with `tested`. `machines(app)` in `web/machines.py` puts them together per host, with the key and the host key. The wizard's Machines step and the Machines page show them with the same cards (`_machines.html`, `machines.js`), each login with a test button for its user, host and path, so the test counts for exactly the host the check asks for.

`connections.test_ssh` calls `mark_connection_tested("user@host")` after a successful test, and returns `tested`: whether the host counts as tested afterwards, by this test or an earlier one. The Machines page sets its badge from that, so a failing test does not show a host as failed that the dashboard counts as tested. It keeps only hosts that are in the config at that moment, so a test that ends after the config changed does not count for the new hosts. Nothing has to be cleared when the remote hosts change: a new host is simply not in `tested_hosts`, even if the server stops right after the config is saved. A successful email test does not count; it tests Gmail, not a remote host.

**Auto-satisfied** when `has_remote_sources` is `False`.

#### 4. `schedule`

`_check_schedule(parsed)` returns `True` when at least one task runs by a schedule in `backup_config.yml`, its own or the global one, as the scheduler reads them: `backup_server.config_file.task_cron()`.

### `has_remote_sources`

`_has_remote_hosts(parsed)` returns `True` when the config has a remote location: a `dir_backup_remote` or a `dir_source` in `user@host:/path` form. A remote store with only local sources counts too, since the sync reaches it over SSH. This drives the skip logic for the Machines step.

### Completion logic

```python
all_checks_pass = config_ok and ssh_ok and connection_ok and schedule_ok
complete = config_ok and (all_checks_pass or finished_before)
```

`finished_before` is the stored `complete` flag. It is set in three ways:

- **Automatic** — the first time all four checks pass, `get_setup_status()` stores it.
- **Explicit** — the user clicked **Finish setup** or **Finish setup anyway**, which calls `mark_setup_complete()`. Without a task that can run it is refused.
- **Upgrade** — there is no `setup_state.json` at all, the config is valid with a task list that can run (a non-empty list, each task with a name and a source, no name twice) and `log.db` holds at least one run. The absence of the file is checked again under the update's lock, so a state another request wrote meanwhile is left alone. A run history that cannot be read is logged and counts as none. Installs from before the state file kept it in the session; backups in the run history show that setup was done there, so the wizard does not come back once after the upgrade. Once the file exists this rule no longer applies.

A setup without a task is never finished in these ways: the schedule check needs a task too. When `backup_config.yml` is lost after a finished setup, the first step writes one without a task and calls `mark_setup_unfinished()`, so the wizard goes on with the tasks.

Once set, setup stays complete while the config is valid. A check that fails later (an untested connection after the remote hosts changed, a disabled schedule) shows on the dashboard's readiness strip instead of locking the user into the wizard. Saving changed remote hosts redirects to the wizard's Machines step during setup and to the Machines page after it.

### Stored state

`setup_state.json`, next to `backup_config.yml` in the data folder, holds the two facts that cannot be derived from disk: `{"complete": true, "tested_hosts": ["user@host"]}`. An update reads it, changes it and writes a temporary file that is renamed into place, under an exclusive `flock` on `.setup_state.lock` next to it, so concurrent updates from threads or processes all land. A missing or unreadable file counts as not finished.

A write that fails raises `OSError`: **Finish setup** then stays in the wizard with an error, and the SSH test adds a failed "Save result" step to its result. Storing the automatic completion is retried on the next request.

It used to live in the Flask session. Logging in clears the session, so with a remote source every new login lost the connection test and sent the user back into the wizard.

---

## `setup_guard.py`

```python
@setup_complete_required
def my_view():
    ...
```

The decorator calls `is_setup_complete(app)` and redirects to `url_for("setup.index")` if it returns `False`. It is applied **after** `@login_required` in the decorator stack, so the evaluation order is:

```
request → @login_required → @setup_complete_required → view function
```

Unauthenticated users hit the login wall before the setup check — they never see the wizard URL directly.

### Which routes are gated

| Route | Gated |
|-------|-------|
| `dashboard.index`, `dashboard.history` | Yes |
| `activity.*` | Yes |
| `progress.index`, `progress.state_json`, `progress.stream` | Yes |
| `schedule.index`, `schedule.run_now`, `schedule.status` | Yes |
| `schedule.save`, `schedule.remove` | **No** — wizard step 4 uses these |
| `config_editor.*`, `connections.*`, `machines.*`, `ssh_keys.*` | **No** — used during wizard |
| `setup.*` | **No** — would cause a redirect loop |

---

## `routes/setup_wizard.py`

### Blueprint

Registered at `/setup`. All routes require `@login_required` but are explicitly excluded from `setup_complete_required`.

### Step routing

`/setup/` (index) reads `get_setup_status()`, builds the list of visible steps via `_visible_steps(has_remote)`, finds the first incomplete one, and redirects there. If setup is already complete it redirects to the dashboard.

Step 3 (`/setup/machines`) redirects itself to `/setup/schedule` when `has_remote_sources` is `False` — it never renders. It is done when both the `ssh_key` and the `connection` check pass, which the status gives as `machines`. Those two stay apart, as the dashboard names them. `/setup/ssh-keys` and `/setup/connections`, the two steps it took the place of, redirect to it.

The step shows the cards of the machines in the configuration, without another machine or the keys that no machine uses: those are on the Machines page. `wizard_machines.js` adds what only the wizard has: the tests of the email and the notifications, **Next** as the main action once every card says *Ready*, and the look for databases after a test that passed.

### The stores and email

`/setup/stores` is the form of the General page with only the stores and the email addresses: both pages include `_stores_email_fields.html` and `_form_checks.html`, and use `general._read()`, `_written()` and `_notes()`. What differs:

- `settings_form.apply_setup()` writes only `SETUP_FIELDS`, so the other settings stay as they are. A file without settings gets a comment per part, and one without tasks gets `tasks: []`.
- What is not filled in yet is said by a save, not by the check while typing (`_missing()`).
- Another store is confirmed only after a setup that was finished before: until then there are no snapshots to lose sight of.
- It goes on to `/setup/`, so to the first step that is not done, also when the hosts changed (`_write(test_next=False)`).

When the config is not valid YAML, or not a mapping, `/setup/stores` redirects to the editor at `/setup/config`, with the line of the mistake.

### The tasks

`/setup/tasks` shows the form of the first task while there is none, and the list of tasks after that; `/setup/tasks/new` and `/setup/tasks/<name>/edit` are the form for the others. It is the first card of the task form (`_task_fields.html`), and saves through `tasks._written()` with `task_form.apply_setup()`: that writes only the name, the source and the excludes, so another field that a task has stays as it is.

The form needs stores and a valid config. `_not_for_the_task_form()` redirects to the stores when they are missing, and to the editor when `config_save.file_errors()` finds a mistake.

Neither form of the wizard has the note about a host without a trusted key: the Machines step is there for that.

### The editor

`/setup/config` is the YAML editor in the wizard, for **Write the YAML yourself** and for a config that the forms cannot use. Without a file it shows the example of the editor; with a file without tasks it adds an example of a task to the text, which is saved only when the user saves.

### The file it leaves

`settings_form._NEW` is what a new configuration starts from: each part with a comment above it. `schedule:` is there without a value, which means no schedule, so that the schedule step writes it under its own comment.

### `?next=` parameter

Except for the stores and the tasks, wizard step templates post forms to the **existing** route handlers for config, SSH keys, and schedule, not to new wizard-specific endpoints. Each form action includes `?next=<wizard-step-endpoint>`, the endpoint name rather than a URL:

```html
<form method="post"
      action="{{ url_for('config_editor.save') }}?next=setup.step_config">
```

The underlying route handlers (`config_editor.save`, `machines.make`, `ssh_keys.hosts`, `ssh_keys.delete`, `schedule.save`, `schedule.remove`) honour this parameter through `web.redirects.next_url`:

```python
return redirect(next_url("config_editor.editor"))  # the default when next is absent or not allowed
```

`next_url` only accepts endpoints listed in `_NEXT_ENDPOINTS` in `web/redirects.py` and builds the URL with `url_for`, so a request cannot redirect to another site. A new wizard step that posts to one of these handlers must be added to that list; any other value falls back to the default page.

This avoids duplicating the save/validate logic in the wizard and keeps the standalone pages fully functional at the same time.

### Finish endpoint

`POST /setup/complete` calls `mark_setup_complete()` and redirects to the dashboard, or to `/setup/` when there is no task. It is the target of the **Finish setup** and **Finish setup anyway** buttons on the Schedule step.

### Stepper state

Each step template extends `wizard_base.html`, which renders the horizontal stepper bar. The stepper receives:

| Variable | Type | Source |
|----------|------|--------|
| `wizard_steps` | `list[dict]` | `_visible_steps(has_remote_sources)`, each with `done`, from the setup status, and `here`, whether the page belongs to it |
| `setup_status` | `dict` | `get_setup_status(app)` |

The step on the page renders with a blue outlined bubble, whatever is done; the other steps with a green one when they are done, else grey. A step that is done has a check, also the one on the page. The configuration editor belongs to Tasks once the stores are set, else to Stores and email.

---

## Adding a new setup step

1. Add an entry to `WIZARD_STEPS` in `routes/setup_wizard.py` with a unique `id`, `label`, `icon`, and `route`.
2. Add the corresponding check to `setup_state.py` — a filesystem or session check that returns a `bool`.
3. Include the new `id` in the `complete` calculation in `get_setup_status()`.
4. Create the route function and template (extending `wizard_base.html`, filling `{% block wizard_content %}`).
5. If the step can be skipped under certain conditions, add the skip logic inside the route function (redirect to the next step's URL).
6. Add tests in `tests/test_setup_wizard.py` covering the new check and the HTTP behaviour.
