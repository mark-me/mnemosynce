"""What the engine wrote down, in another language.

The engine writes English to the database and the log, such as why a step did not run and how a
check ended, and it says in English what is wrong with a setting of the mail server, the
notifications or the configuration. ``translated()`` recognizes such a message by the texts below
and gives it in the language in use (``backup_server.language``): that of a notification, or of
the page that shows it. What it does not recognize stays as it is, such as what rsync or SSH said,
and a message of an older version.

A text here is the engine's, word for word, with ``%(name)s`` for what differs each time; what
may stand there is in ``_VALUES``. ``tests/test_stored_messages.py`` has the engine make its
messages, and fails when one is no longer recognized.
"""

import re
from functools import cache

from .language import ENGLISH, N_, _, language, ngettext, number

_TEXTS = (
    # Why a step has no result (backup_server.stop, .database and .backup_task)
    N_("Stopped during this step"),
    N_("Not run: the run was stopped"),
    N_("No new backup: the snapshot of today is pinned"),
    N_("The file that says which snapshots are pinned cannot be read, so no snapshot is replaced "
       "or removed: %(path)s. Put it right, or remove it when none is pinned."),
    N_("Not counted: the run was stopped"),
    N_("Interrupted: Mnemosynce stopped during this step"),
    N_("Not run: the run was interrupted"),
    N_("Interrupted: Mnemosynce stopped during the restore"),
    N_("Interrupted: Mnemosynce stopped during the check"),
    N_("Previous step failed"),
    N_("No new snapshot to count"),
    N_("Another run of task '%(task)s' is in progress"),
    N_("Source or local destination not reachable (source: %(source)s, dest: %(dest)s)"),
    N_("Remote destination not reachable: %(dest)s"),
    # Also of a restore and a check (backup_server.remote)
    N_("%(location)s cannot be used: it starts with a dash, or its host does. Correct it in the "
       "configuration."),
    N_("Cannot reach host '%(host)s': no answer to ping and no SSH connection as '%(user)s'"),
    N_("Cannot reach host '%(host)s': no answer to ping and no SSH connection as '%(user)s': "
       "%(error)s"),
    N_("Host '%(host)s' answers ping, but SSH as '%(user)s' failed"),
    N_("Host '%(host)s' answers ping, but SSH as '%(user)s' failed: %(error)s"),
    # A store that is not the one used before (backup_server.store_marker)
    N_("The local store %(dest)s is not the one used before: the file .mnemosynce-store is not "
       "there, so its drive may not be mounted. Nothing was written to it. Mount the drive and "
       "run the backup again. If you replaced or emptied the store yourself, accept it on the "
       "dashboard."),
    N_("The remote store %(dest)s is not the one used before: the file .mnemosynce-store is not "
       "there, so its drive may not be mounted. Nothing was written to it. Mount the drive and "
       "run the backup again. If you replaced or emptied the store yourself, accept it on the "
       "dashboard."),
    N_("Could not look whether the local store %(dest)s is there: %(error)s"),
    N_("Could not look whether the remote store %(dest)s is there: %(error)s"),
    # A source without files (backup_server.backup_task)
    N_("The source %(source)s has no files, while the newest snapshot has, so its drive may not "
       "be mounted. No snapshot was made; the snapshots stay as they are. Mount the drive and "
       "run the backup again. If you emptied the source yourself, accept it on the dashboard."),
    # What a program said when a step failed (backup_server.backup_task)
    N_("The step failed: %(error)s"),
    N_("The task stopped on an unexpected error: %(error)s"),
    N_("The before_backup command on %(where)s failed: %(error)s"),
    N_("%(before)s (%(dump)s) on %(where)s failed: %(error)s"),
    N_("Could not count the space of %(folder)s: %(error)s"),
    # The retention (backup_server.space)
    N_("No old snapshots were removed: there is more than a year between those of %(earlier)s "
       "and %(later)s, so the server's clock may be wrong, or have been wrong. Check the clock, "
       "and remove the snapshot with the wrong date. When both dates are right, this ends by "
       "itself after a few more backups."),
    # The space of a task (backup_server.space)
    N_("Could not count the space on %(host)s: %(error)s"),
    N_("Could not count %(figure)s: %(error)s"),
    N_("Could not read the count: %(error)s"),
    # A look on the remote store (backup_server.remote_snapshots)
    N_("no answer within %(count)s seconds"),
    N_("ssh could not be started: %(error)s"),
    N_("the connection was closed too early"),
    N_("The folder %(folder)s cannot be opened there"),
    N_("rsync there gave no count"),
    # A check (backup_server.check)
    N_("Snapshot %(snapshot)s of %(task)s is not in the local store."),
    N_("Snapshot %(snapshot)s was not sent to the remote store completely yet, so it was not "
       "checked: a sync that succeeds sends it."),
    N_("The check was stopped before it started."),
    N_("The check was stopped after %(files)s; %(found)s."),
    N_("rsync stopped with exit code %(code)s after %(files)s: %(error)s. %(found)s."),
    N_("The check stopped on an error: %(error)s"),
    N_("The same as on the remote store: %(files)s, %(size)s read on both sides"),
    N_("%(found)s with the remote store; %(files)s, %(size)s read"),
    N_("The same as the source: %(files)s, %(size)s read on both sides"),
    N_("Against the source: %(damaged)s; %(files)s, %(size)s read"),
    N_("Against the source: %(damaged)s; %(count)s changed, added or removed since the backup; "
       "%(files)s, %(size)s read"),
    N_("A run of task '%(task)s' is going, from the command line: nothing was checked. "
       "Try again when it has finished."),
    # A restore (backup_server.restore)
    N_("Restored %(files)s to %(target)s on %(where)s"),
    N_("Restored %(files)s to %(target)s on %(where)s; %(same)s"),
    N_("Restored %(files)s to %(target)s on %(where)s; the current version is now %(aside)s"),
    N_("Restored %(files)s to %(target)s on %(where)s; %(same)s; the current version is now "
       "%(aside)s"),
    N_("Could not make the folder %(folder)s on %(where)s: %(error)s. Nothing was restored."),
    N_("Could not move the current version aside or make the folder %(folder)s on %(where)s: "
       "%(error)s. Nothing was restored."),
    N_("Could not reach %(where)s to check %(target)s: %(error)s. Nothing was changed."),
    N_("%(folder)s on %(where)s is a file, where the restore needs a folder. Nothing was "
       "changed."),
    N_("%(target)s on %(where)s is a folder, and the snapshot has a file there: keep the "
       "current version beside it to restore it. Nothing was changed."),
    N_("%(target)s on %(where)s is not a folder, and the snapshot has a folder there: keep the "
       "current version beside it to restore it. Nothing was changed."),
    N_("%(folder)s is on a file system mounted read-only, so Mnemosynce cannot write there (in "
       "Docker, a volume ending in :ro). Nothing was changed."),
    N_("Cannot write to %(folder)s on %(where)s: the file system is read-only, or %(user)s may "
       "not write there. Nothing was changed."),
    N_("rsync stopped with exit code %(code)s after %(files)s, at %(target)s: %(error)s. What it "
       "wrote stays."),
    N_("rsync stopped with exit code %(code)s after %(files)s: %(error)s. What it wrote stays."),
    N_("The restore stopped on an error: %(error)s"),
    N_("A run of task '%(task)s' is going, from the command line: nothing was restored. "
       "Try again when it has finished."),
    # A trial of a restore (backup_server.trial)
    N_("%(files)s came back from snapshot %(snapshot)s, all the same as here"),
    N_("%(files)s came back from snapshot %(snapshot)s, the same as here"),
    N_("Tried %(files)s of snapshot %(snapshot)s: %(found)s"),
    N_("%(files)s came back from snapshot %(snapshot)s, all the same as here; %(databases)s"),
    N_("%(files)s came back from snapshot %(snapshot)s, the same as here; %(databases)s"),
    N_("Tried %(files)s of snapshot %(snapshot)s: %(found)s; %(databases)s"),
    N_("Tried snapshot %(snapshot)s: %(databases)s"),
    N_("There is no snapshot of %(task)s on the remote store yet, so there is nothing to try."),
    N_("No snapshot of %(task)s is whole in both stores yet, so there is nothing to compare "
       "with."),
    N_("Snapshot %(snapshot)s has no file of at most %(size)s, so there is nothing to try."),
    N_("The trial was stopped."),
    N_("Interrupted: Mnemosynce stopped during the trial"),
    N_("The trial stopped on an error: %(error)s"),
    N_("the login may not read there"),
    N_("A run of task '%(task)s' is going, from the command line: nothing was tried. "
       "Try again when it has finished."),
    # The copy of the settings in a trial (backup_server.settings_trial)
    N_("There is no copy of the settings on the remote store yet, so there is nothing to try."),
    N_("The copy of the settings on the remote store still has the recovery password before this "
       "one, so there is nothing to try until the next copy."),
    N_("The copy of the settings is missing on the remote store. The next backup sends a new "
       "one."),
    N_("The copy of the settings on the remote store does not open: %(error)s"),
    N_("The copy of the settings could not be fetched from the remote store: %(error)s"),
    N_("The copy of the settings came back and opens, but there is no task in it: look at the "
       "configuration."),
    N_("The copy of the settings came back and opens: %(tasks)s, %(keys)s and %(runs)s"),
    N_("the file %(file)s is not there, so its drive may not be mounted"),
    # An SQLite database in a trial (backup_server.sqlite_trial)
    N_("%(name)s opens and is sound: %(tables)s, %(size)s"),
    N_("%(name)s opens and is sound: %(tables)s, %(size)s. It is too large to fetch, so the one "
       "in the snapshot here was tried"),
    N_("%(name)s is damaged: %(error)s. The task makes this copy: look at the database of the "
       "app itself."),
    N_("%(name)s is damaged: %(error)s. This can happen when a database is copied while its app "
       "uses it: let the task make a copy of it before the backup, or leave it out if it does "
       "not matter."),
    N_("%(name)s is an empty database, without a table. The task makes this copy: look at the "
       "database of the app itself."),
    N_("%(name)s is an empty database, without a table. Leave it out if it does not matter."),
    N_("%(name)s is not the same on the remote store as here"),
    N_("%(name)s is missing on the remote store"),
    N_("%(name)s could not be read"),
    N_("%(name)s could not be tried: %(error)s"),
    N_("it is not in snapshot %(snapshot)s"),
    N_("there is too little room for it on this server: it needs %(size)s, and %(free)s is free"),
    N_("it was copied during a write to several databases at once"),
    # An export, and the copy of the settings on the remote store (backup_server.export_file
    # and .settings_copy)
    N_("The password needs at least %(count)s characters."),
    N_("This is not a Mnemosynce export, or the file is damaged."),
    N_("This export is of a newer format than this version of Mnemosynce reads (%(running)s): "
       "update Mnemosynce first."),
    N_("This export comes from Mnemosynce %(exported)s, newer than this one (%(running)s): "
       "update Mnemosynce to that version or later first."),
    N_("The password is not the one this export was made with, or the file is damaged."),
    N_("The export is damaged: its contents cannot be read."),
    N_("The export is damaged: it says nothing of what it holds."),
    N_("No copy of the settings was sent to the remote store %(dest)s: the file "
       ".mnemosynce-store is not there. The first backup to it makes that file. If there are "
       "backups already, its drive may not be mounted."),
    N_("The copy of the settings could not be made: %(error)s"),
    N_("The copy of the settings could not be sent to the remote store: %(error)s"),
    N_("only a part of it arrived"),
    # A restore from the remote store (backup_server.remote_restore)
    N_("The restore was stopped before everything was fetched from the remote store. Nothing "
       "was changed."),
    N_("%(target)s is not in snapshot %(snapshot)s on the remote store. Nothing was changed."),
    N_("The remote store does not let Mnemosynce read all of %(target)s. Nothing was changed."),
    N_("Could not look on the remote store: %(error)s. Nothing was changed."),
    N_("There is too little room in %(folder)s to fetch it from the remote store: it needs "
       "%(size)s, and %(free)s is free. Nothing was changed."),
    N_("Could not make a folder in %(folder)s to fetch to: %(error)s. Nothing was changed."),
    N_("Fetching from the remote store stopped with exit code %(code)s after %(files)s: "
       "%(error)s. Nothing was changed."),
    # What the progress view calls a run (web.runs and web.monthly_check)
    N_("all tasks"),
    N_("Restore of %(target)s (%(snapshot)s) to %(task)s"),
    N_("Check of %(snapshot)s of %(task)s against the remote store"),
    N_("Check of %(snapshot)s of %(task)s against the source"),
    N_("Monthly check of %(tasks)s against the remote store"),
    N_("Trial of a restore of %(task)s"),
    N_("Monthly trial of a restore"),
    N_("The copy of the settings"),
    # The mail server (backup_server.mail_server)
    N_("%(server)s (not encrypted)"),
    N_("%(server)s (not encrypted, no login)"),
    N_("%(server)s (%(security)s, no login)"),
    N_("Cannot read %(setting)s (%(path)s): %(reason)s."),
    N_("SMTP_LOGIN must be 'none' or not set, not '%(value)s'."),
    N_("SMTP_LOGIN is 'none' without SMTP_HOST: Gmail needs a login."),
    N_("No mail server is set: set SMTP_HOST and SMTP_PASSWORD, or GMAIL_PASSWORD to send "
       "through Gmail."),
    N_("SMTP_SECURITY must be 'ssl', 'starttls' or 'none', not '%(value)s'."),
    N_("SMTP_SECURITY is 'none' without SMTP_LOGIN=none: a password is not sent over a "
       "connection that is not encrypted."),
    N_("SMTP_PORT must be a port number, not '%(value)s'."),
    N_("SMTP_LOGIN is 'none', but %(settings)s is set: remove one or the other."),
    N_("SMTP_LOGIN is 'none', but %(settings)s are set: remove one or the other."),
    N_("SMTP_HOST is set without SMTP_PASSWORD or SMTP_PASSWORD_FILE. For a server that needs "
       "no login, set SMTP_LOGIN=none."),
    # The notifications (backup_server.notify)
    N_("%(setting)s is set without NOTIFY_SERVICE: set it to ntfy, gotify or webhook."),
    N_("NOTIFY_SERVICE must be 'ntfy', 'gotify' or 'webhook'."),
    N_("NOTIFY_SERVICE is set without NOTIFY_URL or NOTIFY_URL_FILE."),
    N_("NOTIFY_URL must be an address without ? or #."),
    N_("NOTIFY_URL needs the topic of ntfy after the server, as in "
       "https://ntfy.example.org/topic."),
    N_("Gotify needs the token of an application: set NOTIFY_TOKEN or NOTIFY_TOKEN_FILE."),
    N_("NOTIFY_TOKEN holds a space or a character a token cannot have."),
    N_("%(setting)s holds a space or a character an address cannot have."),
    N_("%(setting)s is not a valid address."),
    N_("%(setting)s must be an address that starts with http:// or https://."),
    N_("%(setting)s must not hold a login."),
    N_("The server sends on to another address (%(code)s): set NOTIFY_URL to that address, such "
       "as the one with https."),
    N_("The server refused the login (%(code)s): check NOTIFY_TOKEN."),
    N_("The server does not know the address (404): check NOTIFY_URL."),
    N_("The server did not take the notification: it answered %(code)s."),
    N_("The certificate of the server is not trusted."),
    N_("No encrypted connection: check whether NOTIFY_URL starts with http or https."),
    N_("The server did not answer within %(count)s seconds."),
    N_("The name of the server was not found: check NOTIFY_URL."),
    N_("The server refused the connection: check the port in NOTIFY_URL."),
    N_("No connection to the server: check NOTIFY_URL, and that this server can reach it."),
    # The configuration (backup_server.config_file)
    N_("%(field)s is set without %(missing)s: fill in both, or leave out both to send no email."),
    N_("email_when must be one of %(allowed)s, not '%(value)s'."),
    N_("email_summary_day must be a day of the week, such as monday, not '%(value)s'."),
    N_("email_summary_time must be a time such as \"08:00\", not '%(value)s'."),
    N_("store_warning_days must be a whole number of days, 1 or more."),
    N_("retention must have numbers of its own, such as daily: 7, each on a line that starts "
       "further to the right."),
    N_("retention has no setting '%(name)s'; it takes %(allowed)s."),
    N_("retention: %(name)s must be a whole number of %(least)s or more, not '%(value)s'."),
    N_("monthly_check must be true or false, not '%(value)s'."),
    N_("language must be one of %(allowed)s, not '%(value)s'."),
    N_("Config file '%(file)s' does not exist."),
    N_("The configuration must be made of settings, each written as name: value."),
    N_("Missing entries %(names)s in file '%(file)s'"),
    N_("'tasks' must be a list, in which each task starts with a dash (-)."),
    N_("Task %(count)s in the list has no name, so it does not run."),
    # Why the file cannot be read at all (backup_server.config_problem)
    N_("The file is not valid YAML."),
    N_("The file is not valid YAML: see line %(count)s, column %(column)s."),
    N_("The file is not text in UTF-8."),
    N_("The file cannot be read: %(error)s."),
    N_("Task '%(task)s': another task has the same name; give each a name of its own."),
    N_("Task '%(task)s': name must be text; put it in quotes."),
    N_("Task '%(task)s': name must be the name of a folder: not empty, without a slash, and not "
       ". or .."),
    N_("Task '%(task)s': dir_source is missing."),
    N_("Task '%(task)s': dir_source must be a folder, such as /home/me or user@host:/home/me."),
    N_("Task '%(task)s': dir_source is the folder where its snapshots go; choose the folder with "
       "your own files."),
    N_("Task '%(task)s': %(field)s has an empty item: remove its dash (-)."),
    N_("Task '%(task)s': %(field)s must be a list of names, each on a line of its own that "
       "starts with a dash (-)."),
    N_("Task '%(task)s': %(field)s has '%(value)s', which is not text; put it in quotes."),
    N_("Task '%(task)s': stale_after_days must be a whole number of days, 1 or more."),
    N_("Task '%(task)s': retention must have numbers of its own, such as daily: 7, each on a "
       "line that starts further to the right."),
    N_("Task '%(task)s': retention has no setting '%(name)s'; it takes %(allowed)s."),
    N_("Task '%(task)s': retention: %(name)s must be a whole number of %(least)s or more, not "
       "'%(value)s'."),
    N_("sync_bandwidth_limit must be a speed such as 500K or 5M (bytes per second, at least "
       "512), or 0 for no limit, not '%(value)s'."),
    N_("Task '%(task)s': sync_bandwidth_limit must be a speed such as 500K or 5M (bytes per "
       "second, at least 512), or 0 for no limit, not '%(value)s'."),
    N_("Task '%(task)s': before_backup is an empty list; leave it out to run nothing."),
    N_("Task '%(task)s': %(before)s must be a command (text), or a database with its "
       "settings."),
    N_("Task '%(task)s': before_backup_timeout must be a whole number of seconds above 0."),
    N_("Task '%(task)s': before_backup_timeout is set without before_backup."),
    # Its dump settings (backup_server.dumps)
    N_("Task '%(task)s': %(before)s would write over the dump of number %(count)s, %(dest)s; set "
       "'to' to another name or folder."),
    N_("Task '%(task)s': %(before)s would write over the database file of number %(count)s; set "
       "'to' to another name or folder."),
    N_("Task '%(task)s': %(before)s must be a command, or one of %(allowed)s with its "
       "settings."),
    N_("Task '%(task)s': %(before)s: %(kind)s takes settings such as %(example)s."),
    N_("Task '%(task)s': %(before)s: %(kind)s has no setting '%(name)s'; it takes "
       "%(allowed)s."),
    N_("Task '%(task)s': %(before)s: %(kind)s needs '%(name)s'."),
    N_("Task '%(task)s': %(before)s: %(kind)s needs 'container' for a database in Docker, or "
       "'database' for one on the host, not both."),
    N_("Task '%(task)s': %(before)s: %(kind)s %(name)s must be a name of letters, digits, "
       "'_', '.' and '-', not '%(value)s'."),
    N_("Task '%(task)s': %(before)s: sqlite file must be the database file's full path, such "
       "as /srv/app/app.db, without quotes."),
    N_("Task '%(task)s': %(before)s: %(kind)s to must be a name or folder within dir_source, "
       "such as app.dump or dumps/, not '%(value)s'."),
    N_("Task '%(task)s': %(before)s: sqlite needs a dir_source without quotes."),
    N_("Task '%(task)s': %(before)s: sqlite to would write the copy over the database file "
       "itself."),
)

# What a value in a message is, where it is not just anything
_VALUES = {
    "aside": r".*/.+",  # from the home folder it does not start with a slash
    "before": r"before_backup(?: number \d+)?",
    "code": r"-?\d+",
    "count": r"\d+",
    "damaged": r"no damaged file|\d+ damaged files?",
    "databases": r"\d+ databases?: [^;.]+",
    "earlier": r"\d{4}-\d\d-\d\d",
    "figure": r"[^:]+",
    "files": r"[\d,]+ files?",
    "free": r"[\d,.]+ (?:bytes|kB|MB|GB|TB)",
    "found": r"[Nn]o difference found so far|\d+ differences?: [^;.]+",
    "keys": r"\d+ SSH keys?",
    "later": r"\d{4}-\d\d-\d\d",
    "reason": r"there is no such file|it is a folder|Mnemosynce may not read it|"
              r"it could not be read as text",
    "runs": r"\d+ runs?",
    "same": r"[^;]+ the same already",
    "security": r"SSL|STARTTLS",
    "server": r"\S+:\d+",
    "setting": r"[A-Z_]+",
    "field": r"[a-z_]+",
    "settings": r"[A-Z_]+(?: and [A-Z_]+)*",
    "size": r"[\d,.]+ (?:bytes|kB|MB|GB|TB)",
    "snapshot": r"\d{4}-\d\d-\d\d",
    "tables": r"\d+ tables?",
    "tasks": r"\d+ tasks?",
    "where": r"this machine|[^\s;]+",
    "task": r".*?",  # its name may be the thing that is wrong: empty
}


def _amount(text: str) -> int:
    return int(re.sub(r"\D", "", text))


def _files(text: str) -> str:
    return ngettext("%(count)s file", "%(count)s files", _amount(text),
                    count=number(_amount(text)))


def _size(text: str) -> str:
    amount, unit = text.split(" ")
    value = float(amount.replace(",", ""))
    if unit == "bytes":
        return ngettext("%(count)s byte", "%(count)s bytes", int(value), count=number(value))
    return f"{number(value, 1)} {unit}"


def _damaged(text: str) -> str:
    if text.startswith("no"):
        return _("no damaged file")
    return ngettext("%(count)s damaged file", "%(count)s damaged files", _amount(text),
                    count=number(_amount(text)))


def _found(text: str) -> str:
    """The differences a check found: how many in all, and of each kind."""
    if text[:2].lower() == "no":
        return _("no difference found so far") if text[0] == "n" \
            else _("No difference found so far")
    total, kinds, listed = re.fullmatch(
        r"(\d+) differences?: (.+?)(?: \(the first (\d+) listed\))?", text).groups()
    words = {"missing": _("%(count)s missing"), "extra": _("%(count)s extra"),
             "different": _("%(count)s different"), "damaged": _("%(count)s damaged"),
             "changed": _("%(count)s changed"), "added": _("%(count)s added"),
             "removed": _("%(count)s removed"), "unreadable": _("%(count)s not readable")}
    found = ngettext("%(count)s difference: %(kinds)s", "%(count)s differences: %(kinds)s",
                     int(total), count=number(int(total)), kinds=_each(kinds, words))
    return found + (" " + _("(the first %(count)s listed)", count=number(int(listed)))
                    if listed else "")


def _databases(text: str) -> str:
    """The databases a trial tried: how many in all, and what became of them."""
    total, kinds = re.fullmatch(r"(\d+) databases?: (.+)", text).groups()
    # i18n: how many of the databases that were tried are sound, are empty, and so on
    words = {"sound": _("%(count)s sound"), "empty": _("%(count)s empty"),
             "untried": _("%(count)s not tried"), "damaged": _("%(count)s damaged"),
             "missing": _("%(count)s missing"), "different": _("%(count)s different"),
             "unreadable": _("%(count)s not readable")}
    return ngettext("%(count)s database: %(kinds)s", "%(count)s databases: %(kinds)s",
                    int(total), count=number(int(total)), kinds=_each(kinds, words))


def _each(kinds: str, words: dict[str, str]) -> str:
    """``1 missing, 2 extra`` with the words for each kind."""
    each = []
    for part in kinds.split(", "):
        count, _space, kind = part.partition(" ")
        each.append(words[kind] % {"count": number(int(count))})
    return ", ".join(each)


def _tables(text: str) -> str:
    return ngettext("%(count)s table", "%(count)s tables", _amount(text),
                    count=number(_amount(text)))


def _same(text: str) -> str:
    if text == "it was the same already":
        return _("it was the same already")
    if text == "all were the same already":
        return _("all were the same already")
    return ngettext("%(count)s of them was the same already",
                    "%(count)s of them were the same already", _amount(text),
                    count=number(_amount(text)))


def _figure(text: str) -> str:
    return {"the task folder": _("the task folder"),
            "the size and free space of the file system":
            _("the size and free space of the file system"),
            "the space the task takes": _("the space the task takes"),
            "what each snapshot added": _("what each snapshot added"),
            "the size as full copies": _("the size as full copies"),
            "what deleting a snapshot would free": _("what deleting a snapshot would free"),
            }.get(text, text)


def _tasks(text: str) -> str:
    return ngettext("%(count)s task", "%(count)s tasks", _amount(text),
                    count=number(_amount(text)))


def _keys(text: str) -> str:
    return ngettext("%(count)s SSH key", "%(count)s SSH keys", _amount(text),
                    count=number(_amount(text)))


def _runs(text: str) -> str:
    # i18n: runs of a task that are in the history
    return ngettext("%(count)s run", "%(count)s runs", _amount(text),
                    count=number(_amount(text)))


def _where(text: str) -> str:
    return _("this machine") if text == "this machine" else text


def _reason(text: str) -> str:
    return {"there is no such file": _("there is no such file"),
            "it is a folder": _("it is a folder"),
            "Mnemosynce may not read it": _("Mnemosynce may not read it"),
            "it could not be read as text": _("it could not be read as text")}[text]


def _settings(text: str) -> str:
    return f" {_('and')} ".join(text.split(" and "))


def _before(text: str) -> str:
    """The field of a task as it is, or which one of its list."""
    name, _space, number = text.partition(" number ")
    return _("%(name)s number %(count)s", name=name, count=number) if number else name


def _dump(text: str) -> str:
    return _("a command") if text == "a command" else text


def _error(text: str) -> str:
    """Why, which can be a message of the engine as well."""
    return _("no reason given") if text == "no reason given" else translated(text)


_SHOWN = {"before": _before, "count": lambda text: number(int(text)), "damaged": _damaged,
          "databases": _databases, "dump": _dump, "error": _error, "figure": _figure,
          "files": _files, "found": _found, "free": _size,
          "keys": _keys, "reason": _reason, "runs": _runs, "same": _same,
          "settings": _settings, "size": _size,
          "tables": _tables, "tasks": _tasks, "where": _where}


@cache
def _patterns() -> list[tuple[str, re.Pattern]]:
    """Each text with what recognizes it. The one with the most words of its own goes first,
    as a value can be anything, also the rest of a longer text."""
    found = []
    for text in _TEXTS:
        parts = re.split(r"%\((\w+)\)s", text)
        pattern = "".join(
            f"(?P<{part}>{_VALUES.get(part, '.+?')})" if i % 2 else re.escape(part)
            for i, part in enumerate(parts))
        found.append((len("".join(parts[::2])), text, re.compile(pattern, re.DOTALL)))
    found.sort(key=lambda entry: -entry[0])
    return [(text, pattern) for _length, text, pattern in found]


def recognized(message: str) -> tuple[str, dict[str, str]] | None:
    """Which text *message* is made from, with the values in it; None when it is not known."""
    for text, pattern in _patterns():
        if match := pattern.fullmatch(message):
            return text, match.groupdict()
    return None


def translated(message: str | None) -> str:
    """A message of the engine in the language in use."""
    if not message or language() == ENGLISH or not (known := recognized(message)):
        return message or ""
    text, values = known
    shown = {name: _SHOWN[name](value) if name in _SHOWN else value
             for name, value in values.items()}
    return _(text) % shown if shown else _(text)


def step_name(name: str) -> str:
    """A step of a run, as the history and a notification name it."""
    names = {
        # i18n: the name of a step: copying a source into a new snapshot
        "backup": _("backup"),
        # i18n: the name of a step: removing the snapshots that no rule keeps
        "retention": _("retention"),
        # i18n: the name of a step: copying the snapshots to the remote store
        "sync": _("sync"),
        # i18n: the name of a step: counting what the snapshots take
        "space": _("space"),
        # i18n: the name of a step: putting something back from a snapshot
        "restore": _("restore"),
        # i18n: the name of a step: copying something from the remote store to this server
        "fetch": _("fetch"),
        # i18n: the name of a step: reading a snapshot again and comparing it
        "check": _("check"),
        # i18n: the name of a step: fetching a few files to see whether a restore works
        "trial": _("trial"),
    }
    return names.get(name, name)
