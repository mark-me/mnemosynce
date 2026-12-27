---
icon: lucide/globe
---

# Web application

The Flask application lives in `src/web/`. It is created by `create_app()` in `app.py` using the application factory pattern.

## Application factory — `app.py`

`create_app(config=None)` registers all blueprints, attaches a context processor, and starts the scheduler.

### Context processor

`inject_setup_status()` runs on every request and injects two variables into every template:

| Variable | Type | Description |
|----------|------|-------------|
| `setup_status` | `dict` | Full output of `get_setup_status(app)` |
| `setup_complete` | `bool` | Convenience alias for `setup_status["complete"]` |

`base.html` uses `setup_complete` to choose between the wizard navbar and the operations navbar without any per-route logic.

### Help links — `docs.py`

`docs_url(page, anchor=None)` is a template global that gives the URL of a documentation page: in the help this app serves under `/help/` when it is built, otherwise on the published documentation (`DEFAULT_DOCS_URL`); `DOCS_URL`, when set, overrides both. `page` is the source path below `docs-site/docs` without `.md`, such as `user/scheduling`; `anchor` is a heading's id, such as `cron-expression-reference`.

A page names its documentation at the top of its template, and `base.html` points the navbar's **Help** item there:

```jinja
{% import "web/_help.html" as help %}
{% set help_page = "user/scheduling" %}
{% set help_anchor = "per-task-schedule-overrides" %}   {# optional #}
```

`help.page_help(help_page, help_anchor | default(none))` puts the same link next to the page title, and `help.help_link(page, anchor, title)` puts a question mark next to a field or card. `tests/test_help_links.py` checks that every page and section the templates link to exists in `docs-site/docs`, so renaming a page or a heading the UI links to fails the tests.

The help ([D5](../project/decisions.md#d5)) is the user guide alone, built by `docs-site/build_help.py`: it copies `docs/user`, `docs/images`, `docs/stylesheets` and `docs/javascripts`, writes a configuration from `zensical.toml` with the user guide's navigation, without tabs, so the sidebar folds the guide's groups as on the site, and without the theme's fonts, builds it, puts in each page a script that gives it the web app's light or dark theme (`follow_the_app()`), and fails when a page would load a script, stylesheet or font from another site or holds a diagram, for which the theme fetches mermaid from unpkg. That script runs before the theme reads its colours: it stores the palette of the app's `bs-theme` in `localStorage`, which the help shares as it is served from the same origin, as the help's own, or without one the system's; a click on the help's toggle stores `bs-theme` back. The build fails when a page lacks the theme's script it goes after. The Dockerfile's `help` stage runs it, strictly, and the image keeps only the pages, in `/app/help`, which is `HELP_DIR`'s default. The blueprint in `docs.py` serves them without a login: `/help/` sends you to `/help/user/`, a page's address to its `index.html`, and `send_from_directory` refuses a path outside the folder. To try it from the source, run `uv run --extra docs python build_help.py` in `docs-site`; it builds into `help/` at the root of the repository, which git ignores.

### Screenshots in the user guide — `docs-site/screenshots.py`

The user guide shows the screens it describes, in a light and a dark version: `![…](../images/screens/<name>-light.webp#only-light){ .screenshot loading=lazy }` and the same line with `dark`, one after the other. The theme hides the one that does not match its colours; `stylesheets/screenshots.css` gives them a thin border, and `javascripts/zoom.js` enlarges one to the size of the window when it is clicked, or has focus and gets Enter, in a `<dialog>` that a click or Escape closes; the help holds both. The script listens on the document and marks the screenshots again on each page of the theme's instant navigation (`document$`). The screenshots are WebP files in `docs/images/screens/`, committed, so the docs and image builds need no browser.

`docs-site/screenshots.py` makes them, by hand, when a screen changes and before each release:

```bash
uv run --extra screenshots playwright install chromium   # once
uv run --extra screenshots python docs-site/screenshots.py
```

- **Demo data only.** It runs itself again in a mount namespace of its own (`unshare --user --map-root-user --mount`) with an empty tmpfs on `/srv`, so the demo has the paths a reader would have: the data folder in `/srv/mnemosynce`, the local store in `/srv/backups`, sources such as `/srv/documents`. Nothing on the machine is touched. It writes a configuration with its history through `write_config`, keys made from a fixed seed tied to `laptop.example` and `nas.example` with their host keys, sources, a year of snapshots as the retention rules keep them with hard links between them, and a run history through `LogDB`: runs with their steps and space counts, two failures, a missed run, a restore and a monthly check that found a fault.
- **The clock stands still** at `NOW`, a Monday evening in `Europe/Amsterdam`: in the app with `time_machine.travel()`, whose zone becomes the process's, and in the browser with Playwright's `page.clock`. The running backup on the Activity page is made by calling `run_state.state` at moments before `NOW`.
- **The app** is the real one, `create_app()` with `APP_ENV` `production` and a login, served by Werkzeug in a thread; `scheduler.refresh_jobs()` registers the jobs for the next runs. A `Screen` names the page, and optionally what to do there (`prepare`), what to wait for (`wait`), and a `setup` that puts the app in the state the screen shows and returns what undoes it: the running backup, or setup not finished for the wizard's steps.
- **Each screen in both themes**: Chromium (Playwright) at 1100 × 760 with `color_scheme` light or dark, which the app follows without a stored choice; transitions and animations off. A page that does not answer `200`, or logs a script error, fails the run.
- **Kept when unchanged.** Chromium draws text a shade differently from run to run, so a new screenshot replaces the file only when more than `SAME_PIXELS` pixels differ clearly; a run on the same app changes no file.
- **Small enough for the image**: WebP at quality 80; together at most `MAX_TOTAL`, 3 MB, or the run fails. `--only <name>` makes one screen again.
- **For the accessibility test too**: `--serve` starts the demo app only, and takes the state to be in, by the name of a screen, from its input.

`tests/test_screenshots.py` checks, without a browser, that every screenshot the guide shows is there in its theme, each light one followed by its dark one, that every file is shown and made by the script, and the size limit.

### Libraries — `vendor.py` and `static/vendor`

Bootstrap, Bootstrap Icons and CodeMirror are served by Mnemosynce itself, so the web UI works on a network without internet, and no other site can change what runs in its pages. The published files are committed under `static/vendor/<library>/<version>/`, at the same paths as in the published package, so the addresses inside a stylesheet, such as the icon fonts, work unchanged. `static/vendor/libraries.json` lists each library with its version, where it is published, and each file with its SHA-384 checksum.

`vendor(library, path)` is a template global that gives a file's address at the listed version, and refuses a file that is not listed:

```jinja
<link href="{{ vendor('bootstrap', 'dist/css/bootstrap.min.css') }}" rel="stylesheet">
```

To update a library, change its version and source in `libraries.json`, run `python3 .github/scripts/vendor_libraries.py fetch`, which downloads every file and prints the checksum of each file that differs, and put those checksums in `libraries.json` after looking at the change. `vendor_libraries.py check` checks the committed files against their checksums; the tests and the security scan run it, and the scan's `npm audit` reads the versions from `libraries.json`.

Below the editor, **Commands before the backup** shows the command written from the [dump settings](backup-engine.md#dump-settings) of each database that has valid ones, with its number when the task has a list, from `_dump_commands()` on the YAML shown: saved, or posted with errors.

Every page reads `backup_config.yml` through `web/config_file.py`. `read_file(app)` gives a `ConfigFile`: its `text`, its `settings`, and `error` with `problem` (in the language of the page) and `line` when it cannot be used. `read_config(app)` gives the settings alone. A file that is missing or empty has no settings; neither has one that is not YAML, is not made of settings, has a value that cannot be read (a date that does not exist), is not UTF-8 or may not be read. So a mistake in the file never stops a page: setup counts as not complete, and the wizard and the General page say what is wrong. Nothing is written while `readable` is false, as a save would replace a text that nobody has seen. `parse(text)` does the same for a text that is not the file, such as what is typed in the editor. The engine reads the file for itself, in `backup_server/config_file.py`.

Every write of `backup_config.yml` goes through `config_history.write_config(path, text, source)`: the editor's save (`source` `editor`, or `setup` with `?next=setup.…`), the task form (`task_form`), the General page (`settings_form`), a version put back (`restore`) and the global schedule, by `scheduler.save_schedule()` and `remove_schedule()` (`schedule`). After a save through `config_save.save_config()`, `scheduler.refresh_jobs()` registers the backup jobs again from the file, so a task added, renamed or deleted, or a schedule changed in the editor, runs as the file now says. Under one lock it first keeps a file that differs from the newest version (`outside`, or `found` when none is kept yet), then writes the file atomically and keeps it as a version, unless it is the same as the newest. A version is a plain file in `config_history/` next to the configuration, named `YYYYMMDD-HHMMSS-ffffff-<source>.yml` in UTC, so the names sort in order; a name is made later than the newest when the clock went back. `/config/history/` lists them with `change()`, a `difflib` diff as lines; `/config/history/<id>` shows what putting a version back changes and runs `config_errors()` on it; its `restore` POST saves it through the same `save_config()` as the editor, and `open` shows it in the editor without writing.

The configuration editor, `static/js/config_editor.js`, starts CodeMirror over the text box that holds the configuration, and hides the text box only once the editor is there: when CodeMirror does not load or run, the text box stays and can be edited and saved.

Every page that changes the configuration checks and saves it with `web/config_save.py`. `config_errors(text)` gives what is wrong with a text, `why_not_saved(text)` adds a file that cannot be read, and `missing_folders(settings)` gives the warnings that do not stop a save. `save_config(text, source, …)` writes a text that passed and says where to go next: to the connection tests when the configuration names other machines than before. What a form does around that is in `web/config_forms.py`, for its own page and for the setup wizard: `written_settings()` and `written_task()` give the configuration as it would be written with its errors, `settings_notes()` and `missing_source()` what the form says about it, and `to_confirm()` what to ask first.

A save asks first when it has another store, or makes the next backup remove snapshots. `web/keeping_less.py` compares the configuration there is with the one to be written: `removed()` gives, per task, the snapshots in its folder that the new policy does not keep and the old one does. Of a task that is not in the configuration now, every snapshot that no rule keeps counts, as no backup removes those yet. `to_confirm()` returns that with a `token`, which stands for exactly these stores and snapshots. The form gives it back as `confirmed`, so a change after the question is asked again, and so is a save on another day when more would go. `_confirm_save.html` has the question, for the General page, the task form, both editors and the page of a version.

The keys, their hosts and the host keys that are trusted, for the Machines page and the wizard, are in `web/ssh_keys.py`; `web/machines.py` puts them together per machine. A page never uses a function of another page that starts with an underscore; `tests/test_config_saves.py` checks that.

The task form (`routes/tasks.py`, `/tasks`) edits one task at a time. `web/task_form.py` turns the form's text into the task's fields (`task_values()`) and back (`form_values()`), and writes a task into the file or takes one out (`apply()`, `delete()`) with `config_text.set_settings()`, `add_task()` and `delete_task()`: only the lines of what changed are written, so comments, order, quoting, indentation and fields the form does not know stay as they were. A text that PyYAML would read as something else, such as a task named `no`, gets quotes. The result goes through `config_errors()` and `save_config()`, so the form and the editor refuse and save alike. `/tasks/check` runs the same on every change, a moment after the last key (`static/js/checked_form.js`, which every form with `data-check-url` uses), and adds notes the editor does not give: a local folder that is not there, a host without a trusted key (`ssh-keygen -F` on `known_hosts`), a rename, and the next runs of the schedule.

What runs before the backup is a block of fields for each command or database, from the macro in `_before_block.html`. The names of the first end in nothing, those of the others in `_2`, `_3` and so on; `before_blocks()` gives these ends in order, and a number may be missing. `static/js/before_blocks.js` adds a block, a copy of the one in the page's `<template>`, and removes one. One block is written as a value, more as a list. A list in the file that has one item stays a list.

`static/js/look_in_source.js` shows the databases, apps and [large files](backup-engine.md#large-files) in the source. It posts the form to `/tasks/look` when the page opens, when a field of the source changed, and with *Look again*; `web/found_in_source.py` runs [the look](backup-engine.md#look) and gives the texts. Each thing found has its `actions`, the buttons, with what they fill in: lines to leave out or to keep that are not there yet, and what runs before the backup, for which the form gets an `add-before` event and `before_blocks.js` fills in a block. The texts of the large files are in `web/large_in_source.py`, which also gives the space page its list (`on_the_disk()`). What the snapshots tell of those comes first, from `/tasks/known`, as it takes no look in the source. A new source ends the request that is still waiting for the one before.

The setup wizard uses the same script and the same texts, through routes of its own in `routes/setup_wizard.py`. They answer `null` when there is nothing to say, so that a setup without a database looks the same, and for a machine whose connection test has not passed. `/setup/tasks/look` takes the form of the Tasks step. That form has the section for what runs before the backup too, hidden until there is something in it. At the Machines step `wizard_machines.js` asks `/setup/tasks/<name>/look` for each task on a machine that passed its test, one after the other, and links to the form with `?next=setup.step_machines`.

*Look for databases and large files* on the Tasks page does the same with `/tasks/<name>/look`, for every task (`static/js/tasks_look.js`). `static/js/found_in_tasks.js` has what these two pages share: `lookInTasks()` asks per task until it is stopped, and `foundInTask()` shows a result. *Stop* ends the request; a look that is going on the server ends by itself, within its time limit.

The form for the general settings has its part behind the page, `web/settings_form.py`: `form_values()` and `settings_values()` turn the settings that concern every task into form fields and back, and `apply()` writes them. `routes/general.py` (`/general`) has the page: it goes through the same checks and save as the task form, and `/general/check` checks what is typed. It adds one check of its own, email that is on without an address. The macro in `_location_fields.html` has the fields of a folder on this server or another machine, for the remote store and the source of a task. The page is not behind `setup_complete_required`, which needs a valid configuration, but opens once setup was finished (`setup_state.was_finished()`), so it can say that the file is not valid YAML; its link to the editor, `/config/?line=N`, puts the cursor at that line. `apply()` writes with `config_text.set_settings()`, as the Schedule page does through `scheduler._change_config()`: for settings at the top level of the file or in a task, it changes only the lines of what changed, at the places PyYAML's `compose()` gives. ruamel.yaml's round trip keeps a comment with the setting before it and drops both together, so it is used only for a file that cannot be changed line by line, such as one with its settings between braces. A setting left empty is taken out, a new one goes after the nearest one before it in the given order, a value with settings of its own, such as a schedule, changes only those, a list only the items that differ, and what is written is read again and compared: when it is not what it should be, a `ValueError` is raised and nothing is written. A file that is not valid YAML raises PyYAML's own error, from which `config_file.problem_text()` says the line. `web/config_text.py` also has what the two forms share: a number, and a folder on this server or on another machine, as form fields.

*More settings* is the folded part of both forms (`_more.html`), for a field that is rarely set. `web/more_settings.py` names its fields and what it says while it is closed (`of_task()`, `of_settings()`): each value that is not the standard one, so a new field in it goes there too. `is_wrong()` checks the form again without those fields; an error that is then gone is about one of them, and the part opens. The checks as you type give both as `more`, for `checked_form.js`. The four numbers of `retention` are fields in both forms: `web/retention_form.py` turns them into the setting and back, and `_retention_fields.html` has them. `folded.js` opens a folded card for a link to something in it. A hint is one line in both languages, which `tests/test_shorter_forms.py` measures.

**The same page in the setup wizard.** Five pages exist on their own and as a step of the wizard, with the same HTML. What they share is in a template whose name starts with an underscore, and each version has only what differs around it:

| Template | Has | Used by |
| -------- | --- | ------- |
| `_stores_email_fields.html` | The stores and the email addresses | `general.html`, `wizard_stores.html` |
| `_task_fields.html` | The name, the source and what to leave out | `task_form.html`, `wizard_task_form.html` |
| `_before_fields.html` | What runs before the backup | `task_form.html`, `wizard_task_form.html` |
| `_machines.html` | The card of each machine: its key, its host key and its tests | `machines.html`, `wizard_machines.html` |
| `_keys.html` | A key to copy, tie and delete, and the form for a new one | `_machines.html`, `machines.html` |
| `_connection_tests.html` | The card of a test that is not of a machine in the configuration, its button, and the email test | `machines.html`, `general.html`, `wizard_machines.html` |
| `_yaml_editor.html` | The YAML editor: its styles, what is wrong, the field and the scripts | `config_editor.html`, `wizard_config.html` |

The Schedule page has every task once, from `scheduler.get_job_status()`; `schedule_of()` says which schedule a task follows, for the Tasks page too. A task's own schedule is only written by the task form, which the Schedule page opens with `?next=schedule.index`, so a save, *Cancel* and the link at the top lead back to it (`redirects.next_endpoint()`).

A form in the wizard posts to the route of the ordinary page with `?next=` and the step to come back to, one of those in `web/redirects.py`. What the editor of the wizard posts and is refused is shown in the wizard again, by `refused_config()` in `routes/setup_wizard.py`. `tests/test_wizard_and_pages.py` has what each version offers.

**The copy of the settings on the remote store** (`routes/settings_copy.py`, `/transfer/copy`; `web/settings_copy.py`), on the same page. The engine [makes and sends it](backup-engine.md#settings-copy). `sender` does so in a thread of its own, one at a time, and `after_change()` asks for one after each save of the configuration. A page that asks for one waits `WAIT` seconds at most, and then says that it is still going. `shown()` gives the page what there is, with the names of the environment variables that are set and never their values, and `warning()` gives the dashboard its line. No answer holds the password or the key.

**Moving to another server** (`routes/transfer.py`, `/transfer`; `web/transfer.py`). The engine makes and opens [the export](backup-engine.md#export-file), and `apply()` writes each to a path of its own: it keeps the current configuration in the history, adds the other server's versions, writes the keys (private `0600`), adds the host keys, merges the ties, replaces the run history through SQLite's backup, and writes the configuration as source `import`. Between opening and confirming, the decrypted archive is held in `<DATA_ROOT>/.import/<token>` (`0600`, an hour at most); the token is looked up among the files there, never made into a path. The password is never stored.

### Buttons and their colours {#buttons}

A colour means one thing, so the button you most likely need stands out:

| Class | For |
| ----- | --- |
| `btn-primary` | The main action of the page, at most one: saving a form, going to the next step. None on a page with several equal actions, such as the Machines page, or one that only shows something |
| `btn-outline-secondary` | Every other button; with `active` for the choice that is shown |
| `btn-outline-danger` | What removes something, and stopping a run |
| `btn-danger` | The main action of a page when it removes or replaces something, such as deleting a task |
| `btn-warning` | Going on after a warning, inside its `.alert`, next to the page's own main button |

Bootstrap's other colours are not used for buttons. Green, yellow and red elsewhere say how something is, so an icon that only decorates has none. When the main action depends on the state, the template picks one, as `wizard_machines.html` and `wizard_schedule.html` do. A new page goes into `FILLED` in `test_buttons.py`, with its filled button or none.

### For everyone — `static/js/a11y.js` {#for-everyone}

`base.html` loads `a11y.js` on every page, before the page's own scripts. The test is described under [Checking accessibility](testing.md#checking-accessibility); this is what a page does for it:

- **Hints.** An element with a `title`, or with `data-details`, shows it on hover, on keyboard focus and by touch, in one `#hint-tip`; Escape closes it. A `title` on a text needs something to focus: `help.hint(text, title)` in `_help.html` makes it a `.hint` button. What everyone needs to know is on the page itself, such as the meaning of the *Kept* badges in `retention.legend()`.
- **`announce(text)`** tells a screen reader what happened, through `#announcer`, the only live region of the layout: the result of a test, how a search ended, and of a run `RunStatus.announcement()`, the task and the step without the figures that change every second. The log is no live region.
- **`refocus(button)`** gives a button its focus back that was disabled while it worked.
- **Icons** are decoration, with `aria-hidden="true"`; next to one that means something is its text, for the eye or as `visually-hidden`.
- **Colours of text** are the `--ink-…` values in `app.css`, per theme, as Bootstrap's own miss the contrast on the page's background. The bars that are dark in both themes take the dark ones.
- **A page's title** is its `<h1>`, and a column of buttons has a header, also when only a screen reader reads it.
- **The configuration editor** keeps Tab for indenting: Escape lets the next Tab leave it, as the line below it says.

### Languages — `i18n.py` and `translations` {#languages}

The texts in the code are the English ones; `translations/<language>/LC_MESSAGES/messages.po` holds their translation, and [Flask-Babel](https://python-babel.github.io/flask-babel/) looks them up. The `.po` files are read as they are, once per process, so there is nothing to compile. `languages()` is what can be chosen: English and what is in [`OFFERED`](#a-new-language). A text without a translation shows in English, and outside a request, as in the log, everything is English. `backup_server.language` reads the files, for the web UI and the engine.

The language of a request is the one in the `language` cookie, which the menu's form sets through `POST /language`, or else the first one the browser asks for that there is.

| Where | How |
|-------|-----|
| Template | `{{ _("Restore") }}`, `{{ _("Restore %(name)s", name=e.name) }}`; `{% trans count=n %}{{ count }} file{% pluralize %}{{ count }} files{% endtrans %}` for a number or for text with markup |
| Python | `from web.i18n import _, ngettext`; `ngettext("%(num)s minute", "%(num)s minutes", n)`. A constant of a module is made before there is a language: mark its text with `N_("…")`, and give it to `_()` where it is shown |
| Script | The same `_()` and `ngettext()`, with the values as an object, from `static/js/i18n.js`: `_("Restore %(name)s", { name })`. `base.html` puts the translations of the scripts in the page |
| Message of the engine | `{{ step.skip_reason \| stored }}`, or `stored(problem)` in Python; see below |
| Name of a step | `{{ step.step \| step_name }}`; `RunStatus.stepName()` in a script |
| Date, size, number | `clock.show()`, `format_bytes()`, `i18n.day()` and `i18n.number()`, the last two as filters too; `num()` in a script. English keeps `2027-03-14` |

**A text that says too little by itself gets an explanation** for the [translators](translating.md), such as a single word on a button. It is a comment that starts with `i18n:`, on the line above the text: `{# i18n: … #}` in a template, `// i18n: …` in a script and `# i18n: …` in Python. It is for the first text on that line only, so give the text a line of its own when there are more.

Translate a whole sentence, never one put together from parts: the order of the words differs per language. Do not translate the name of a task, file or field, or the output of rsync and SSH. A link to the documentation says that it is in English through `help.help_link()`, or `help.in_english()`.

The engine has [translations of its own](backup-engine.md#language), and the web UI takes the engine's texts from there, so each is translated once. `web/messages.py` shows a message of the engine in the language of the page: `stored()` calls `backup_server.messages.translated()` within `speaking(language())`. A figure the engine words, such as for how long a task is late, goes the same way.

A page's script is a file in `static/js`, as only the texts in those files are found; a script in a template gets its texts from the page, such as `data-confirm="{{ _("…") }}"`, the question a form or its button asks first (`confirm.js`). A flash message is shown as HTML, as some hold a link: `escape()` what comes from the request or the configuration.

After adding or changing a text:

```bash
uv run python src/web/translations/update.py
```

This adds the new texts to every `messages.po`, of the web UI and of the engine, without a translation, and takes out those that are gone; write the translations in the file. The script ends with how much of each language is translated. `tests/test_translations.py` fails on a text that has no Dutch, on one that is not in the file of a language, on a translation that lost a value or markup, and on a text in a template of a page or an email, a script or a message that does not go through `_()`.

#### A new language {#a-new-language}

**To add a language**, such as German, run the same with `--add de` and translate the two files, one for the web UI and one for the engine. They can go to `main` before they are complete: nobody can choose the language yet.

**To offer it**, put it in `OFFERED` in `backup_server/language.py`, with the number of the release it comes with. The menu then has it, and so does the language of what is sent. That is for when nine tenths of the texts are translated, of both files together, and a second person who speaks the language has read them. A test holds it to the nine tenths until that release.

**After that it stays**, also when it falls behind, as a configuration can name it: `test_a_language_that_is_offered_stays` lists the languages that were in a release.

**A language may fall behind**, except Dutch, which whoever changes a text writes too (`COMPLETE` in `tests/helpers.py`). A text without a translation, or with one marked `fuzzy`, shows in English and fails no test. When the English of a text changes it is a new text, so its old translation is gone. A mistake in a translation that is there, such as a value or markup that is missing, fails in every language. The emails in `tests/emails` are in English and Dutch only, so a better translation needs no new files there.

`update.py` writes each text on one line, however long it is. A tool for translations, such as Weblate, can do the same, so a translation changes its own lines only.

## Authentication — `auth.py`

`login_required` is a decorator that:

- In **development** (`APP_ENV=development`) — passes through unconditionally.
- In **production** — redirects to `/login` if `session["logged_in"]` is falsy. The requested page (path and query string) is kept on the server under a random token, and the login URL carries only that token (`/login?r=<token>`); after logging in the user returns to that page. Tokens are used once and expire after an hour. A redirect to the login page writes nothing to the session cookie; the login page itself puts a [CSRF token](#csrf-csrfpy) in it.

Login is a simple username/password check against `ADMIN_USER` and `ADMIN_PASSWORD` from the Flask config (set via environment variables), compared with `hmac.compare_digest`. Logging in clears the session and starts it again with `logged_in` and a new CSRF token. Logging out is a POST, from the form in the navigation bar.

### Failed logins — `login_limit.py`

`limiter` counts failed logins per client address, in memory (gunicorn runs one worker). From the fifth failure within 15 minutes, the client is refused for a minute, doubling with each further failure up to 15 minutes; a refused login answers 429, also with the right password. A login that succeeds clears the count. Each failure is logged with the address.

The address is `request.remote_addr`. Behind a reverse proxy that is the proxy's address, unless `TRUSTED_PROXIES` is set: `create_app()` then wraps the app in Werkzeug's `ProxyFix`, which takes the client's address from `X-Forwarded-For`. It trusts as many entries in that header as there are proxies, and only then, because a client can set the header itself.

### CSRF — `csrf.py`

Every request but GET, HEAD and OPTIONS must carry the session's CSRF token, or it gets a 400: JSON `{"success": false, "error": …}` for a script, the page `csrf_error.html` for a form. A form carries the token in a hidden field, `{{ csrf_field() }}`, which every form with `method="post"` needs (`tests/test_csrf.py` checks this). A script needs nothing: `base.html` puts the token in a `<meta name="csrf-token">` tag and wraps `window.fetch`, so every fetch to the app itself that is not a GET sends it in the `X-CSRF-Token` header.

A form never goes inside another form: the browser leaves the inner one out, and its button submits the outer one. For a second button beside *Save*, put its form after the first one and name it on the button, `form="…"`, as the Schedule page does (`tests/test_forms.py` checks this).

`CSRF_ENABLED` is off in `TestConfig`, so tests can post without a token; `tests/test_csrf.py` turns it on.

## Blueprints

| Blueprint | Prefix | Gated by |
|-----------|--------|----------|
| `auth` | — | — |
| `setup` | `/setup` | `login_required` only |
| `main` | — | `login_required` |
| `config_editor` | `/config` | `login_required` |
| `general` | `/general` | `login_required`, setup finished once |
| `tasks` | `/tasks` | `login_required`, `setup_complete_required` |
| `transfer` | `/transfer` | `login_required` |
| `settings_copy` | `/transfer/copy` | `login_required` + `setup_complete_required` |
| `machines` | `/machines` | `login_required` |
| `connections` | `/connections` | `login_required`: the tests and what is done on a machine; the address itself leads to `/machines/` |
| `ssh_keys` | `/ssh-keys` | `login_required`: the changes to a key; the address itself leads to `/machines/` |
| `schedule` | `/schedule` | `login_required` + `setup_complete_required` (index, run-now, status only) |
| `dashboard` | `/dashboard` | `login_required` + `setup_complete_required` |
| `activity` | `/activity` | `login_required` + `setup_complete_required` |
| `progress` | `/progress` | `login_required` + `setup_complete_required`: the stream, the state and Stop; the address itself leads to `/activity/` |
| `snapshots` | `/snapshots` | `login_required` + `setup_complete_required` |
| `help` | `/help` | — (the user guide; see [help links](#help-links-docspy)) |
| `health` | `/health` | — (answers without a login; see [the health check](#health-check-healthpy)) |

`schedule.save` and `schedule.remove` are intentionally **not** gated by `setup_complete_required` — the wizard's Schedule step calls them before setup is complete.

## Live progress — `run_state.py` and `progress.py`

`RunState` is a module-level singleton (`state = RunState()`) shared between:

- `runs.py` (writer) — calls `state.start()`, `state.add_line()`, `state.step_running()`, `state.step_done()`, `state.finish()`; for a restore also `state.restore_started()` and `state.restore_progress()`, for a check of a snapshot `state.check_started()` and `state.check_progress()`, and when a person stops a backup or a check `state.stop_requested()`.
- `progress.py` (reader) — calls `state.snapshot()` and `state.lines_from(seq)`.

The SSE endpoint at `GET /progress/stream` generates an infinite stream that:

1. Sends an initial `state` event with the current snapshot.
2. Polls every 300 ms for new lines via `lines_from(seq)`.
3. Pushes `line` events for each new log line, and a `state` event after each batch. While a run is active it also pushes a `state` event when the snapshot changed without a new line (the sync script's counters); the server time `now` and `seq` do not count as a change.
4. Sends a final `state` + `done` event when the run finishes, then closes.
5. Reconnects automatically after a 3-second back-off on network error.

The browser client, `static/js/progress.js`, uses `EventSource` and handles `line`, `state`, and `done` event types.

Besides the steps and the log, a snapshot carries what the progress bars need:

| Key | Content |
|-----|---------|
| `task` | `{name, index, total}`: the task that is running, and its place in a run of all tasks |
| `tasks` | The tasks of the run, in the order they run, from the config as the run starts; the engine runs them in the same order |
| `run` | Names the run. The Stop forms send it back, so a click on a page that shows an earlier run stops nothing |
| `results` | `{task: success}` for each task that ended, from the engine's `task_end` event; None for a task that was stopped. A run goes on after a task that failed and ends without an error, so these tell whether all went well |
| `steps[].started_at`, `ended_at` | Epoch seconds, on the server's clock |
| `estimate` | `{"backup": seconds}` for the current task, from `dashboard_data.get_step_estimates()`: the median of its last five successful backup steps. Empty without history |
| `sync` | `{snapshots_total, snapshots_done, snapshots_failed, snapshot, files, bytes, speed, bwlimit}`, with `bwlimit` in bytes per second or None, once the sync step started, read from the sync script's progress file (see [Remote sync](backup-engine.md#remote-sync)); kept after the file is removed |
| `kind` | `backup`, `restore` or `check`: `state.start(kind="restore")` gives the one step `restore` (`RESTORE_STEPS`), `kind="check"` the one step `check` (`CHECK_STEPS`); a check of several tasks has `tasks`, and starts the step over for each |
| `restore` | `{files, bytes, files_total, bytes_total, at}` of a restore, once it counted what it puts back: what it did so far, and the path rsync is at |
| `check` | The same for a check (`kind` `check`, the one step `check` of `CHECK_STEPS`): the files and bytes of the snapshot read, of all it holds |
| `stoppable`, `stopping`, `stopped` | Whether the pages offer **Stop**: while a backup or a check runs, not a restore; whether it was asked; and whether the backup or the check that ended was stopped. A stop leaves `success` true, unless something failed, or a check found a fault, before it |
| `now` | The server's time, so the page computes elapsed time on the server's clock |

The page redraws the bars every second between events, so the backup bar moves without new data.

### The Activity page — `routes/activity.py`

`/activity/` shows the run of `RunState` at the top and a page of the history below it. `?task=` and `?page=` choose what the history shows; the top does not depend on them. `/dashboard/history` and `/dashboard/history/<task>`, its addresses before 1.8.0, lead to it.

- `progress.js` follows the stream and draws the top and the log. The page can be open before a run starts: `run_status.js` tells it, and it opens the stream then. The log is a `<details>`, folded, that fills either way.
- `activity.js` fetches `/activity/history`, the same `_history.html` without the page around it, when a run starts or ends, or goes on to its next task. It swaps the contents of `#history-list`; each run has an id made of its kind and moment, so what was unfolded stays so, and the focus stays where it was.

### The running backup elsewhere — `static/js/run_status.js`

The dashboard's running card and the navbar's dot use the same snapshot, from `GET /progress/state`, through `run_status.js`. It polls instead of opening the stream: each open stream holds a server thread, and their number is limited, while a dashboard is often left open in a tab.

- `base.html` loads the script in operations mode only, then a page's script, such as `dashboard.js`, subscribes with `RunStatus.subscribe(fn)`, and `base.html` starts the one poller with `RunStatus.start(url, initial)`. `initial` is the snapshot in a `<script type="application/json" id="run-state-initial">` element, which the dashboard renders, so the card is right on the first paint.
- It polls every 2 s while a run is active and every 15 s otherwise, and not while the tab is hidden. An answer that is not JSON (the login page after the session ended) is ignored.
- `stepProgress`, `taskLabel`, `taskStates`, `outcome`, `announcement` (what a screen reader is told) and `stopQuestion` (what the page asks before it stops a run) turn a snapshot into what is shown. Their texts go through `i18n.js`. They do not touch the page, and `tests/test_dashboard_running.py` and `tests/test_stop_backup.py` run them in Node.
- When a run it saw running ends, the dashboard fetches itself and swaps the contents of `#dashboard-now` (the line at the top) and `#run-history` (warnings, stores, task table, recent runs) for the fresh ones.

The context processor `inject_run_active` gives every template `run_active` (`runs.is_run_active()`), so the dot is right before the first poll.

## Scheduler — `scheduler.py`

`get_scheduler()` returns a lazily-initialised `BackgroundScheduler` (APScheduler) singleton in the server's time zone, which `web/clock.py` reads once (`server_zone()`: `TZ`, else the system's zone, else UTC) and which also formats every time the pages show, with the zone's abbreviation. The scheduler is started once at application boot via `init_scheduler(app)`, which first calls `missed_runs.start_watching()` and then registers one job per scheduled task, with the trigger from `cron_trigger(cron)`. Which tasks run, and at what, comes from `backup_server.config_file.task_cron(task, global_schedule)`: the task's own schedule when it has one, otherwise the global one, each only when `schedule_on()` holds, a cron expression and `enabled: true`. A schedule of its own that is off does not fall back to the global one. The monthly check picks its hour with the same function, and the editor's `_schedule_errors()` refuses a schedule without `enabled` true or false, so no schedule is saved that would silently not run. The schedule pages validate an expression with the same function. APScheduler counts weekdays from Monday, cron from Sunday, so `cron_weekdays()` works the weekday field out to the days it means in cron (ranges, lists and steps included) and passes them on as day names, which both read the same. When both the day of the month and the weekday are restricted, cron runs on a day that matches either, APScheduler only on one that matches both; `cron_trigger()` then returns an `OrTrigger` of two triggers, one for each field.

The job of a task calls `runs.run_backup(app, task)`, below. `scheduler.py` uses `runs.py`, and never the other way round; `tests/test_one_run_at_a_time.py` keeps it so.

### The monthly check — `monthly_check.py`

`start_monthly_check()` adds a cron job at 00:05 on the 1st of the month, which calls `plan_monthly_check()`: when `monthly_check` is not `false`, it adds a one-off job that runs `run_monthly_check(app)` at `free_hour(crons, midnight)`, the first of `NIGHT_HOURS` (01:00 to 05:00) at which no enabled schedule fires that night, else 01:00, with six hours of grace for a server that was down. That job lives in the scheduler's memory only, so `start_monthly_check()` also calls `catch_up(app, sched)`: on the 1st, from 00:05 up to 06:00, it plans it again, at the free hour or, when that has gone by, in a minute. When `LogDB.monthly_check_since(midnight)` finds a monthly check that started that night it plans the trial of a restore alone, and nothing when `LogDB.trials.monthly_since(midnight)` finds a trial too. `checks.monthly_checks(app, config)` gives per task with snapshots a `Check` against the remote store of its newest snapshot in `synced_remote.lst`, else of its newest, which then says it was not sent. `checks.tell_checks(app, statuses)`, which `run_kinds.py` calls after every run of checks, emails those that `needs_email()` to `email_report`, with `email_admin` in copy.

After the checks, `run_monthly_check()` tries a restore of each task, as a run of its own, unless a person stopped the checks.

### Trying a restore — `trials.py`

`trials(app, config, task=None, monthly=False)` gives what is tried: a [`Trial`](backup-engine.md#trial) per task with snapshots, or of the one task, and a `SettingsTrial` when a copy of the settings was sent. `tell_trials(app, statuses)` tells about the ones that failed as `tell_checks()` does. `last_ones(log, tasks)` is what the dashboard says of the last trials, and `shown(trial)` a trial as its page shows it.

`POST /trials/task/<task>` (**Try a restore now**, on the task's page) starts `runs.run_trials()`, or says that another run is going. `GET /trials/<id>` shows a trial with its files and databases. A trial has no address below its task, as the one of the settings has no task.

## Running — `runs.py`

The one place for a run: the backups, the checks, the trials and the restores, whoever started them. `_run_lock` is the run slot, which is held for the whole of a run. Other modules use it through `try_reserve_run()`, which takes it without waiting, `release_run()` for a slot that will not be used after all, and `is_run_active()`.

`run_backup(app, task_name)` runs a backup, and is the job function of every schedule. `task_name` is one task, a list of tasks (the **Run now** of a missed run), or None for all. It:

1. Makes a private temporary folder for the sync script's progress file, and calls `state.start()` with the backup estimates and that file. If the folder cannot be made, the run goes on without a progress file.
2. Attaches `_StateHandler` to the `backup_server` logger to bridge log records into `RunState`.
3. Calls `backup_server.main.main()` with `progress_file`, and with a `StopSignal` that is in `_current_backup` while the run goes.
4. Removes the handler, calls `state.finish()` and removes the temporary folder.

`run_restore(app, restore, work_dir)` runs a restore; the route reserved the run slot, and it releases it at the end. It calls `state.start(kind="restore")`, attaches `_StateHandler`, closes restores a restart interrupted, writes the restore down with `LogDB.start_restore()`, takes the task's lock (`hold_task_lock`) without waiting, refusing when a backup of the task from the command line holds it, runs `Restore.run()` with `on_count` and `on_progress` set to the run state, stores the end, and calls `state.finish()`. A `RemoteRestore` has the steps `fetch` and `restore`, and `_current_restore` so that it can be stopped until all is fetched. As it holds the run slot, a scheduled backup waits for it, and **Run now** is refused. `init_scheduler()` calls `close_open_restores(app)` at startup.

`run_checks(app, checks, reserved=True, label=None)` runs checks of snapshots (`Check`), one after the other, as one run of kind `check`, and `run_trials()` trials of a restore, as one of kind `trial`. The route reserved the run slot; the monthly check passes `reserved=False` and waits for it, as a scheduled backup does. Both are `_run_in_turn()`, and return whether nobody stopped the run. What differs between them is a `RunKind` of `run_kinds.py`: its `label()`, how a job is written down as it starts and ends, `do()`, which runs one, and `tell()`, which gets the results after the last. `Checks.do()` takes the task's lock without waiting, refusing when a backup of the task from the command line holds it, and sets `on_count` and `on_progress` to the run state; a trial takes that lock itself, and has no counts. `start_in_background(run, app, *args)` reserves the slot and starts one of these in a thread, for a route. `init_scheduler()` calls `close_open_jobs(app)` at startup, for both kinds, and `start_monthly_check(app, scheduler)`.

`stop_run(run)` (`POST /progress/stop`) stops the backup, the check or the trial that is running, or the restore that is still fetching, and returns at once. For a backup it calls `stop()` on `_current_backup` ([Stopping a run](backup-engine.md#stopping-a-run-stoppy)); for a check or a trial it stops `_current_job`, and `_stop_jobs` keeps the ones after it from starting. `_jobs_left` says that more are to come, so a stop between two counts too; a run that did not check every task is no success. `_stop_lock` guards them. When `run` is not the run that is going, it stops nothing.

`_StateHandler` adds every record to the log. Records the engine logs with `extra={"progress": {...}}` also move the progress view along; it does not depend on the wording of the messages:

| `event` | Logged by | Action |
|---------|-----------|--------|
| `task_start` (`task`, `index`, `total`) | `main()` | `state.task_started(...)`: the steps start over as pending |
| `step_start` (`step`) | `BackupTask._begin_step()` | `state.step_running(step)` |
| `step_end` (`step`, `success`) | `BackupTask._log_step_result()` | `state.step_done(step, success)` |
| `step_skipped` (`step`) | `BackupTask._skip_step()` | `state.step_skipped(step)` |
| `step_start`, `step_end` with step `restore` | `Restore` | the same, for the restore's one step |
| `step_start`, `step_end` with step `check` | `Check` | the same, for the check's one step |
| `task_end` (`success`) | `main()` | — |

## Missed runs — `missed_runs.py`

`start_watching(app, sched)` runs when the app starts, before the jobs are registered:

1. It reads `DATA_ROOT/heartbeat`: the last time the app wrote down that it was running, so when it went down.
2. It stores the runs that were going then as interrupted (`LogDB.close_interrupted_runs`).
3. With a heartbeat, `find_missed_runs()` takes each task's current schedule and the last time it fired between the heartbeat and now (`last_fire_time()`). When the task did not start since that time, finished or not, `LogDB.add_missed_run(task, time, "down")` notes it. A newer missed run of a task replaces an older one on the dashboard.
4. It writes the heartbeat, adds the job `heartbeat` that writes it every minute, and has `on_job_not_run()` listen for two APScheduler events about a task's job. `EVENT_JOB_MISSED`: a job it would start more than five minutes late (`misfire_grace_time`) is noted with reason `late`. `EVENT_JOB_MAX_INSTANCES`: the scheduler skipped a fire time because the task's job was still running, as it runs one instance of a job at a time; each skipped time is noted with reason `busy` when the run going now includes the task (`state.tasks`), and `queued` when the job still waits for the run slot.

A failure in steps 1 to 3 is logged and does not stop the app.

`missed_run_warnings(db_path)` groups the missed runs by moment, so tasks that share a schedule get one warning. The dashboard shows them at the top of `#run-history`, so the warning goes when a run it watched ends. **Run now** posts each task as a `task` field to `/schedule/run-now`; **Dismiss** posts the notices' ids to `POST /dashboard/missed/dismiss`.

A [store that is refused](backup-engine.md#whether-a-store-is-the-one-used-before-store_markerpy), and still in the configuration, gets a warning in the same place. **Use the local store as it is** (or **remote**) posts its path as `store` to `POST /dashboard/store/accept`, which only accepts a store that is in the configuration and refused.

A [source without files](backup-engine.md#a-source-without-files) gets one as well. **Back up … without files** posts the task and its source as `task` and `source` to `POST /dashboard/source/accept`, which only accepts a source that the task has in the configuration and that was found empty.

## Weekly summary — `weekly_summary.py`

`init_scheduler()` adds the job `weekly_summary`, which runs `check_summary(app)` every five minutes. It reads `backup_config.yml` each time, so a change needs no restart, and does nothing unless `email_when` is `weekly`. `last_moment()` gives the last moment of `email_summary_day` at `email_summary_time` that passed, in the server's time zone, at its wall-clock time across summer time. A summary goes out when none was sent since that moment, covering the time since the last one, and at most the week before the moment. The first check only stores the time as the start. A summary that cannot be sent is tried again after `RETRY_SECONDS` (an hour), so a mail server that is down does not fill the log.

The mail server's settings come from `web/mail.py`: `mail_settings(app)` copies the variables in `MAIL_SETTINGS` from the app's configuration, `email_sender(app)` reads the From address from the configuration (or `GMAIL_ADDRESS` while there is none), and `configured_server()` builds the `MailServer`, or `find_configured_server()` gives it with what is wrong instead (`find_mail_server()`); `server_label()` gives its label, such as `smtp.gmail.com:465 (SSL)`, or None while its settings are not complete, for the email card of the General page and the wizard's Machines step. The scheduler passes `mail_settings(app)` and `notify_settings(app)`, together, to the engine; the email test of `/connections/email` and the check before **Run now** use `find_configured_server()`, and show its problem. The General page sets `email_when`, `email_summary_day` and `email_summary_time`, with its other settings. A value that means the same as before stays as it is written, such as `Friday` or `8:30`, and a default is written only when the setting was there (`_report_values()` in `web/settings_form.py`).

When a summary cannot be sent, `_not_sent()` gives a notification once per moment, not at each new try.

## Telling the owner — `tell.py`

`tell(app, config, what, compose, notice)` makes a warning in the [language](backup-engine.md#language) of the configuration, and sends it by email, to `email_report` and `email_admin` when the configuration has addresses, and as a [notification](backup-engine.md#push-notifications-notifypy) when that is set. It returns whether either got through; `check_stale()`, `check_one()` and `tell_checks()` go by that, so a warning is not repeated every hour while one of the two is down. `nobody_told(app)` gives the dashboard its warning: `"nowhere"` when neither is set, or what is wrong with the settings of the notifications.

`POST /connections/notification` sends a test notification and answers with one step, as the email test does; the General page and, when notifications are set, the wizard have a card for it. On the General page `message_tests.js` runs both tests, with what it shares with the Machines page in `connection_steps.js`.

## Backups that stopped — `stale.py`

`init_scheduler()` adds the job `stale_check`, which runs `check_stale(app)` every hour. `limits(config)` gives per task its limit in days: `stale_after_days`, or `default_limit_days(cron)` of the task's schedule or the global one, whether it is enabled or not; the longest gap between two fire times in the next 400 days, in the server's time zone, rounded up to whole days after taking off an hour for summer time, plus a day. A task without a schedule gets no limit. `late_tasks(app, now)` gives the tasks over their limit with the text for the dashboard: counted from the end of the last whole success, or else from the task's first run or the first time it was watched, whichever is earlier.

`check_stale()` sends one message (`tell()`) for the tasks that went late, those that stayed late for `REPEAT_SECONDS` (three days) since the last one, and those that are back, and stores that in the table `stale` only when an email or notification went out, so one that failed is tried at the next check. The dashboard calls `late_tasks()` for its warning and badges, and shows the page without them if that fails.

## The stores — `store.py`

`init_scheduler()` adds the job `store_check`, which runs `check_store(app)` every hour, and that runs `check_one()` for the local store, then for the remote store. `store(app, which, now)` (or `local_store()` and `remote_store()`) reads, for the store `which`, `LogDB.store_samples()` of the last `WINDOW_DAYS` (30) days, the file system's size and free space as each count found it, and `LogDB.last_space()`: the backups are the tasks in the configuration together, the other data the rest of the used space. `_fill_per_day()` fits a straight line through the free space by least squares; with less than `MIN_HISTORY_DAYS` (2) of counts it gives None. `days_left` is the free space over that pace, `warning` whether it is within `store_warning_days`, and `uncounted` the configured tasks whose last count on that store missed a figure. The dashboard shows a card and a warning per store from it, and leaves out a store when it fails.

`check_store()` tells it (`tell()`, with `backup_server.store_warning.compose()`) when the warning begins, again after `REPEAT_SECONDS` (three days), and once when it is over, and keeps that per store in the table `store_warning_state` (`LogDB.store_warning(store)` and `set_store_warning(..., store)`) only when an email or notification went out.

## Health check — `health.py`

`/health` and `/health/backups` answer without a login, `200` or `503`, with a JSON body and `Cache-Control: no-store`. `scheduler_problem()` reads the heartbeat that [missed runs](#missed-runs-missed_runspy) writes every minute from a scheduler job: when it is missing or older than `HEARTBEAT_LIMIT` (three minutes), the scheduler has not started or stopped, also when the web app itself still answers. `backups_status()` adds the finished setup, the number of tasks from `load_task_names()`, which refuses a broken config instead of finding no tasks, and the number of tasks in `late_tasks()` of [`stale.py`](#backups-that-stopped-stalepy), so the dashboard, the email and the health check use one rule. The answers give counts only: a broken config is reported without its message, which can name a task, and an exception as *The check failed*, with the details in the log. The image's `HEALTHCHECK` asks `/health` with busybox `wget`, which exits non-zero on a `503`.

## Snapshots — `snapshot_browser.py` and `routes/snapshots.py`

The Snapshots pages read the local store. The one thing they write there is `pins.json`, through [`pins.py`](backup-engine.md#pinned-snapshots-pinspy), when a snapshot is pinned or unpinned. `routes/snapshots.py` takes the store (`dir_backup_local`) and the task names from the configuration; any other task is a `404`. `snapshot_browser.snapshots(task_dir)` lists the dated folders (`space.SNAPSHOT_RE`, not followed through a link), newest first, so the `.in-progress-` and `.replaced-` folders of a run never show.

A path comes in the query string, `?path=sub/folder`. `split_path()` refuses `..`, `.`, empty names, a backslash and a NUL. `resolve()` takes the snapshot's name from the task folder's list, not from the request, as the route takes the task's from the configuration; it then checks the normalised path once more as a whole against the snapshot folder, and `lstat`s each folder on the way, which must be a real folder, so a link to a folder is not followed. The last name may be a link: the folder view shows it with `os.readlink()`, and a download of it is a `404`. `open_file()` opens a file with `O_NOFOLLOW` and checks it is a regular file, so a link put in its place after `resolve()` is not followed either. `list_folder()` gives at most `MAX_ENTRIES` (5,000), folders first.

A file downloads with `send_file()`. A folder downloads through `zip_stream()`, a generator that puts what it walks in a `zip_archive.ZipArchive`. That writes a `zipfile.ZipFile` with `ZIP_STORED` to `_Pipe`, an unseekable stream, so `zipfile` writes each entry's sizes after it, and yields what was written after every 1 MiB read: the download starts at once and nothing is kept on disk. Links, special files and what cannot be read are left out, listed in `NOT-INCLUDED.txt` at the end. `MAX_ARCHIVES` (2) archives run at once, a semaphore taken by `try_archive()`; the route gives it back with `Response.call_on_close`, which a WSGI server calls also when a download is broken off or never starts. A third archive gets `429`. The test client does not close a response that is not buffered, so the tests close theirs.

`GET /snapshots/<task>/find?q=<name>` finds files by name. `find_files(task_dir, query)` walks the snapshots oldest first with `_walk_files()`, `os.scandir` without following links, and keeps per path its versions: a version is extended when the next snapshot holds the same inode at that path, and a new one starts on another inode or after a snapshot without it. It yields events: `snapshot` when it starts on one, `progress` every `_HEARTBEAT` (5,000) entries, `file` after each snapshot for every path found there with all its versions so far, and `done`. The route sends them as NDJSON (`application/x-ndjson`, `X-Accel-Buffering: no` for a proxy) with the addresses of each version's folder and download added; `static/js/snapshot_find.js` reads the stream with `fetch` and a reader, puts everything into the page as text, and links only to `/snapshots/`. Stop aborts the `fetch`; the server's next write then fails and the generator is closed. `MAX_FOUND` (1,000) paths are followed, and `MAX_SEARCHES` (1) search runs at a time, with its own semaphore, given back on close as for an archive.

`GET /snapshots/<task>/compare?old=&new=&path=` is the Changes page; it redirects to put the older snapshot first, and both names are taken from the task folder's list. Its script, `static/js/snapshot_compare.js`, asks `compare/changes` with the same arguments for NDJSON. `snapshot_compare.compare(old, new, base)` walks the folder in both snapshots side by side, each folder's entries by name: an entry in one only is added or removed, with everything under it; a folder in both is walked; a file in both is unchanged when it is the same inode, and otherwise changed, as `rights` when size, modification time and type are equal and mode, owner or group are not, else `content`. A link is compared with `os.readlink()`. It yields `progress` every `_HEARTBEAT` entries and then `done`, with per group the count, the size and the first `MAX_LISTED` (2,000) files, and per folder of `base` its counts and size, largest first. The folder of `path` is resolved in each snapshot with `resolve()`, and may be in one only. A comparison takes the same place as a search.

`GET /snapshots/<task>/<snapshot>/restore?path=` is the Restore page: a file or folder of the snapshot, never the snapshot itself, a link or what Mnemosynce may not read (`404`). It shows the target from `restore.target_of()` with the task's `dir_source`, and `restore.count()` with a budget of `COUNT_BUDGET` (3 s), after which it says *at least*. `POST` to the same address, with `path` and `mode` (`replace` or `keep`), reserves the run slot with `scheduler.try_reserve_run()`, refused with a message while a backup or restore runs, and starts `scheduler.run_restore()` in a thread, then redirects to the progress view. The SSH config is the backups' (`SSH_CONFIG_PATH`), when it exists.

The task's page lists each snapshot's last check from `LogDB.last_checks()`, and has one menu per snapshot, with the checks and the download. While a run is going the checks are off, with the reason in the menu, which its button names with `aria-describedby`. The menu has Popper's `fixed` strategy, as the table scrolls sideways and would cut it off. A check is `POST /snapshots/<task>/<snapshot>/check` with `against` (`remote` or `source`) reserves the run slot, refused with a message while a run is going, starts `runs.run_checks()` in a thread with one `Check`, and redirects to the progress view. Against the remote store is offered only for a snapshot that `check.synced()` lists. `GET /snapshots/<task>/checks/<id>` shows a check's result, with each difference by path; a check of another task is a `404`.

The chart above the list comes from `snapshot_chart.chart()`, which turns the figures of `LogDB.snapshot_space()` and `retention.retention()` into a width, a rule and the texts per bar, and the totals per rule; it cuts the oldest bar off above `CUT_FROM` (3) times the next one. The template draws the bars as HTML in a `<details class="folded">`, as the comparison is: `static/js/folded.js` opens one that the address points at, such as `#compare`; `a11y.js` shows the texts of a bar, `static/js/snapshot_chart.js` keeps in the browser's storage whether it is open, and the colours are `--rule-…` in `app.css`, for the bars and the badges of `_kept.html`, with values of their own per theme.

### On the remote store — `remote_browser.py` and `routes/remote_snapshots.py` {#remote-store-pages}

`/snapshots/<task>/remote/` has the snapshots of a task on the remote store, and `/snapshots/<task>/remote/<snapshot>/?path=` a folder of one. Both answer at once with `snapshot_remote.html`, which has nothing of the remote store. Its script, `static/js/remote_snapshots.js`, asks the same address with `look=<a name for the open page>`, and gets a part of HTML, `_remote_snapshots.html` or `_remote_folder.html`, made with the same macros as the pages of the local store (`_folder.html`, `_kept.html`). When there is none, the answer is the reason as text, with a status that says what kind: `502` could not look, `403` may not read, `404` not there, `429` too many looks, `409` stopped.

The script puts a link of the part in the page itself: the address changes (`pushState`) once the next part has come, so when it does not come, both the address and what is shown stay. It keeps the parts it got, for going back. The heading of a part gets the focus, so a screen reader says where it is.

`remote_browser` calls [`remote_snapshots`](backup-engine.md#remote-snapshots) of the engine and turns what it raises into `NoLook`. A look holds a thread of the web app until the other machine answers, so `MAX_LOOKS` (3) go on at a time, and a page that asks for something else stops its look before. `remote_browser.download()` starts a [`Download`](backup-engine.md#remote-download), in a place for a look until it is known what comes. A file is sent with its `Content-Length`, and a folder goes through `ZipArchive`, with one of the `MAX_ARCHIVES` places that the local downloads have too. When the connection breaks, the generator raises: the answer then misses bytes or the end of its last chunk, and the browser shows a failed download. A download that cannot start leads back to its folder with the reason; its links have `data-direct`, so the script leaves them to the browser.

`/snapshots/<task>/remote/<snapshot>/restore?path=` is what a [restore from there](backup-engine.md#remote-restore) does before it starts, a part as the others, `_remote_restore.html`. Its card, `_restore_card.html`, is that of the local store too, with the room it needs and the room there is; when counting takes longer than a look may, it says so. A `POST` starts it with `restore_start.start()`, as the page of the local store does.

`snapshot_stores.is_gone(store)` says whether the local store was used and is not there now, from what [`store_marker`](backup-engine.md) remembers and its file; the Snapshots pages then lead to the remote store.

## Dashboard data — `dashboard_data.py`

Read-only queries against `log.db` returning plain dicts and lists. The routes stay thin — they call these functions and pass the results directly to `render_template`.

Key functions:

| Function | Returns |
|----------|---------|
| `get_summary(db_path, task_name=None)` | Of all tasks or of one: total, successful, failed and stopped runs, and the success rate, from the moment in `count_from` when there is one; the name of every task that ran |
| `get_last_results(db_path)` | Per task its last run, and the last one that nobody stopped: the result and when it started |
| `get_task_history(db_path, task_name, limit)` | Paginated list of runs with step details, newest first, the restores of `restore_run`, the checks of `check_run` and the trials of `trial_run` among them: `kind` is `backup`, `restore`, `check` or `trial`; each of the last three has the one step of that name, a check and a trial with the `id` for the link to its result, and `going` while it runs |
| `get_step_estimates(db_path, step, runs)` | Per task, the median duration in seconds of *step* over its last *runs* successful runs; for the progress bars |
| `get_task_durations(db_path, runs)` | Per task, the median duration of its last *runs* successful runs as a whole, and of each step; for the dashboard's *Usually takes* column |
| `format_duration(seconds)` | A duration as `45 s`, `12 min` or `1 h 5 min` |
| `format_bytes(size)` | A size in powers of 1000, as `340 MB` or `1.2 GB` |

`get_task_durations()` covers the steps in `STEP_ESTIMATES`, the space step included. The dashboard's *Space* column reads `LogDB.last_space()`; `GET /dashboard/space/<task>` shows a task's last count on one store, the local one or with `?store=remote` the remote one, with `LogDB.snapshot_space()` and `space.retention()`, as of today, and for the remote store the errors of its last count. While the local store shows, `remote_incomplete` puts the mark on the choice when there are such errors.
