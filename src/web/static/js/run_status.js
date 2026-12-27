/* Run status: whether a backup, a restore or a check is running, for the dashboard and
 * the navbar.
 *
 * RunStatus.start polls the run state (/progress/state) and hands every
 * snapshot to the parts of the page that RunStatus.subscribe registered: every 2 s while a backup runs, every 15 s while
 * none does, so a scheduled run shows up too, and not at all while the tab is
 * hidden. Polling instead of the progress stream, as each open stream holds a
 * server thread and their number is limited.
 *
 * The other functions turn a snapshot into what the page shows. They touch no
 * page, so tests run them in Node. Their texts go through i18n.js, which is loaded first.
 */
(function (root) {
  "use strict";

  const ACTIVE_MS = 2000;
  const IDLE_MS = 15000;

  function fmtDuration(secs) {
    secs = Math.max(0, Math.round(secs));
    if (secs < 60) return _("%(secs)s s", { secs });
    const mins = Math.round(secs / 60);
    if (mins < 60) return _("%(mins)s min", { mins });
    return _("%(hours)s h %(mins)s min", { hours: Math.floor(mins / 60), mins: mins % 60 });
  }

  function fmtBytes(n) {
    const units = ["B", "kB", "MB", "GB", "TB"];
    let i = 0;
    while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
    return `${num(n, i ? 1 : 0)} ${units[i]}`;
  }

  // A step by its name, as the history shows it, and at the start of a line
  function stepName(name) {
    return {
      // i18n: the name of a step: copying a source into a new snapshot
      backup: _("backup"),
      // i18n: the name of a step: removing the snapshots that no rule keeps
      retention: _("retention"),
      // i18n: the name of a step: copying the snapshots to the remote store
      sync: _("sync"),
      // i18n: the name of a step: counting what the snapshots take
      space: _("space"),
      // i18n: the name of a step: putting something back from a snapshot
      restore: _("restore"),
      // i18n: the name of a step: copying something from the remote store to this server
      fetch: _("fetch"),
      // i18n: the name of a step: reading a snapshot again and comparing it
      check: _("check"),
      // i18n: the name of a step: fetching a few files to see whether a restore works
      trial: _("trial"),
    }[name] || name;
  }

  function stepLabel(name) {
    const text = stepName(name);
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function stateName(state) {
    return {
      pending: _("pending"), running: _("running"), success: _("succeeded"),
      failed: _("failed"), stopped: _("stopped"), skipped: _("skipped"),
    }[state] || state;
  }

  // What the run does, or how it ended: "running", "finished", "stopped", "failed" or "ended"
  function title(snap, state) {
    const titles = {
      backup: { running: _("Backup running"), finished: _("Backup finished"),
                stopped: _("Backup stopped"), failed: _("Backup failed"), ended: _("Backup ended") },
      restore: { running: _("Restore running"), finished: _("Restore finished"),
                 stopped: _("Restore stopped"), failed: _("Restore failed"), ended: _("Restore ended") },
      check: { running: _("Check running"), finished: _("Check finished"),
               stopped: _("Check stopped"), failed: _("Check failed"), ended: _("Check ended") },
      trial: { running: _("Trial running"), finished: _("Trial finished"),
               stopped: _("Trial stopped"), failed: _("Trial failed"), ended: _("Trial ended") },
    };
    return (titles[snap.kind] || titles.backup)[state];
  }

  // Why nothing else can start now
  function busyText(snap) {
    return { restore: _("A restore is running"), check: _("A check is running"),
             trial: _("A trial is running") }[snap.kind]
      || _("A backup is running");
  }

  // How many of the files are dealt with, in a restore or a check
  function filesText(r) {
    return ngettext("%(done)s of %(num)s file", "%(done)s of %(num)s files", r.files_total,
                    { done: num(r.files) });
  }

  // What a restore or a check does before it knows how many files there are
  function beforeCount(step) {
    return { fetch: _("Checking the remote store"), restore: _("Checking the source"),
             trial: _("Fetching and comparing") }[step]
      || _("Counting the snapshot");
  }

  // The step that is running, or null between steps
  function currentStep(snap) {
    return (snap.steps || []).find(s => s.state === "running") || null;
  }

  // How far the current step is: { step, pct, tone, text }. pct is 0-100, or
  // null for "busy, no idea how far". now is the server's clock, in seconds.
  function stepProgress(snap, now) {
    const step = currentStep(snap);
    if (!step) return { step: null, pct: null, tone: "", text: _("Starting") };
    if (["fetch", "restore", "check", "trial"].includes(step.name)) {
      const r = step.name === "check" ? snap.check : snap.restore;
      if (!r) {
        return { step, pct: null, tone: "", text: beforeCount(step.name) };
      }
      const pct = r.bytes_total ? 100 * r.bytes / r.bytes_total
        : r.files_total ? 100 * r.files / r.files_total : null;
      return { step, pct: pct === null ? null : Math.min(100, pct), tone: "",
               text: filesText(r) };
    }
    if (step.name === "backup") {
      const elapsed = step.started_at ? now - step.started_at : 0;
      const expected = (snap.estimate || {}).backup;
      if (!expected) {
        return { step, pct: null, tone: "", text: _("%(time)s · no estimate yet", { time: fmtDuration(elapsed) }) };
      }
      if (elapsed < expected) {
        return { step, pct: Math.min(99, 100 * elapsed / expected), tone: "",
                 text: _("about %(time)s left", { time: fmtDuration(expected - elapsed) }) };
      }
      return { step, pct: 99, tone: "warning",
               text: _("taking longer than usual (usually %(time)s)", { time: fmtDuration(expected) }) };
    }
    if (step.name === "sync") {
      const sync = snap.sync;
      if (!sync) return { step, pct: null, tone: "", text: _("Checking the remote store") };
      if (!sync.snapshots_total) return { step, pct: null, tone: "", text: _("No snapshots to send") };
      const handled = sync.snapshots_done + (sync.snapshots_failed || 0);
      const current = Math.min(handled + 1, sync.snapshots_total);
      return { step, pct: 100 * handled / sync.snapshots_total,
               tone: sync.snapshots_failed ? "warning" : "",
               text: _("snapshot %(current)s of %(total)s", { current, total: sync.snapshots_total }) };
    }
    return { step, pct: null, tone: "", text: _("Removing old snapshots") };
  }

  // The task being worked on, as "home (task 2 of 4)" in a run of several
  function taskLabel(snap) {
    const task = snap.task || {};
    if (!task.name) return snap.task_name || "";
    return task.total > 1
      ? _("%(task)s · task %(index)s of %(total)s", { task: task.name, index: task.index, total: task.total })
      : task.name;
  }

  // What each task of the run is doing: { task: "running" | "waiting" }.
  // Tasks that ended are left out: the table shows their result after the run.
  function taskStates(snap) {
    const states = {};
    if (!snap.active) return states;
    const results = snap.results || {};
    const current = (snap.task || {}).name;
    (snap.tasks || []).forEach(name => {
      if (name === current) states[name] = "running";
      else if (!(name in results)) states[name] = "waiting";
    });
    return states;
  }

  // How the run ended: { ok, text }, from the result of each task. A run goes
  // on after a task that failed, so the run's own result is not enough. With
  // stopped: a person stopped it, and nothing failed before that.
  function outcome(snap) {
    if (snap.kind === "restore") {
      if (snap.success && snap.stopped) {
        return { ok: false, stopped: true, text: _("Stopped: nothing was changed") };
      }
      return snap.success ? { ok: true, text: _("Restored") }
                          : { ok: false, text: _("The restore failed: see Details") };
    }
    if (snap.kind === "check") {
      if (snap.success && snap.stopped) {
        const all = (snap.tasks || []).length;
        const done = Object.values(snap.results || {}).filter(ok => ok).length;
        return { ok: false, stopped: true,
                 text: all > 1
                   ? _("Stopped: %(done)s of %(total)s tasks checked, no fault found so far", { done, total: all })
                   : _("Stopped: no fault found so far") };
      }
      return snap.success ? { ok: true, text: _("No faults found") }
                          : { ok: false, text: _("Faults found, or the check did not complete: see the history") };
    }
    if (snap.kind === "trial") {
      if (snap.success && snap.stopped) {
        return { ok: false, stopped: true, text: _("Stopped: nothing was changed") };
      }
      return snap.success ? { ok: true, text: _("The restore works") }
                          : { ok: false, text: _("The trial failed: see the history") };
    }
    const results = snap.results || {};
    // null: the task was stopped, by a person
    const failed = Object.keys(results).filter(t => results[t] === false);
    const total = Object.keys(results).length;
    if (snap.success === false) return { ok: false, text: _("The backup run stopped with an error") };
    if (failed.length) {
      return { ok: false,
               text: total > 1
                 ? _("%(count)s of %(total)s tasks failed: %(tasks)s",
                     { count: failed.length, total, tasks: failed.join(", ") })
                 : _("%(task)s failed", { task: failed[0] }) };
    }
    if (snap.stopped) {
      const all = (snap.tasks || []).length;
      const done = Object.keys(results).filter(t => results[t]).length;
      return { ok: false, stopped: true,
               text: all > 1 ? _("Stopped: %(done)s of %(total)s tasks finished", { done, total: all })
                 : done ? _("Stopped while counting the space: the backup is complete")
                 : _("Stopped: earlier snapshots are as they were") };
    }
    return { ok: true, text: total > 1 ? _("All %(total)s tasks succeeded", { total }) : _("Succeeded") };
  }

  // What stopping the run does now, to ask before it is done
  function stopQuestion(snap) {
    if (snap.kind === "check") return _("Stop the check? It only reads: nothing changes.");
    if (snap.kind === "trial") return _("Stop the trial? Nothing changes: what was fetched is removed.");
    if (snap.kind === "restore") {
      return _("Stop the restore? It is still fetching, so nothing at the source has changed.");
    }
    const task = (snap.task || {}).name;
    const step = (currentStep(snap) || {}).name;
    const lines = [_("Stop this backup?"), ""];
    if (step === "backup") {
      lines.push(_("The snapshot of %(task)s that is being made is removed. Earlier snapshots stay as they are.", { task }));
    } else if (step === "retention") {
      lines.push(_("Removing old snapshots of %(task)s finishes first. The new snapshot stays, and the next run sends it to the remote store.", { task }));
    } else if (step === "sync") {
      lines.push(_("The new snapshot of %(task)s stays on the local store. The next run sends what is not on the remote store yet.", { task }));
    } else if (step === "space") {
      lines.push(_("The backup of %(task)s is complete; only counting its space stops.", { task }));
    } else {
      lines.push(_("Snapshots that are complete stay as they are."));
    }
    const waiting = Object.entries(taskStates(snap)).filter(([, st]) => st === "waiting")
      .map(([name]) => name);
    if (waiting.length) {
      lines.push(ngettext("This task does not run: %(tasks)s.", "These tasks do not run: %(tasks)s.",
                          waiting.length, { tasks: waiting.join(", ") }));
    }
    lines.push(_("The schedule does not change."));
    return lines.join("\n");
  }

  // What a screen reader says of the run: the task and the step while it runs,
  // without the figures that change all the time, and how it ended
  function announcement(snap) {
    if (!snap.active) return `${title(snap, "ended")}. ${outcome(snap).text}`;
    const step = currentStep(snap);
    const task = taskLabel(snap).replace(" · ", ", ");
    const at = step && step.name !== snap.kind ? `, ${stepName(step.name)}` : "";
    return `${title(snap, "running")}: ${task}${at}`;
  }

  // ---- Polling -------------------------------------------------------------
  // One poller per page; every part of the page that shows the run subscribes.
  const subscribers = [];
  let started = false;

  function subscribe(fn) {
    subscribers.push(fn);
  }

  function publish(snap) {
    const skew = typeof snap.now === "number" ? snap.now - Date.now() / 1000 : 0;
    subscribers.forEach(fn => {
      try { fn(snap, skew); } catch (err) { console.error(err); }
    });
  }

  // Poll url; initial is a snapshot the page already has, to show at once
  function start(url, initial) {
    if (started) return;
    started = true;
    let timer = null;
    let active = false;

    async function poll() {
      timer = null;
      try {
        const resp = await fetch(url, { headers: { Accept: "application/json" } });
        // After the session ended the server answers with the login page
        if (resp.ok && (resp.headers.get("Content-Type") || "").includes("json")) {
          const snap = await resp.json();
          active = !!snap.active;
          publish(snap);
        }
      } catch {
        // Offline, or the server restarts: try again at the idle pace
        active = false;
      }
      schedule();
    }

    function schedule() {
      if (timer !== null || document.hidden) return;
      timer = setTimeout(poll, active ? ACTIVE_MS : IDLE_MS);
    }

    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        clearTimeout(timer);
        timer = null;
      } else if (timer === null) {
        poll();
      }
    });

    if (initial) {
      active = !!initial.active;
      publish(initial);
      schedule();
    } else {
      poll();
    }
  }

  const api = { fmtDuration, fmtBytes, filesText, stepName, stepLabel, beforeCount, stateName, title, busyText,
                currentStep, stepProgress, taskLabel, taskStates, outcome,
                stopQuestion, announcement,
                subscribe, start };
  root.RunStatus = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
