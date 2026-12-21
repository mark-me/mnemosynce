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
 * page, so tests run them in Node.
 */
(function (root) {
  "use strict";

  const ACTIVE_MS = 2000;
  const IDLE_MS = 15000;

  function fmtDuration(secs) {
    secs = Math.max(0, Math.round(secs));
    if (secs < 60) return `${secs} s`;
    const mins = Math.round(secs / 60);
    if (mins < 60) return `${mins} min`;
    return `${Math.floor(mins / 60)} h ${mins % 60} min`;
  }

  // The step that is running, or null between steps
  function currentStep(snap) {
    return (snap.steps || []).find(s => s.state === "running") || null;
  }

  // How far the current step is: { step, pct, tone, text }. pct is 0-100, or
  // null for "busy, no idea how far". now is the server's clock, in seconds.
  function stepProgress(snap, now) {
    const step = currentStep(snap);
    if (!step) return { step: null, pct: null, tone: "", text: "Starting" };
    if (step.name === "restore" || step.name === "check") {
      const r = step.name === "check" ? snap.check : snap.restore;
      if (!r) {
        return { step, pct: null, tone: "",
                 text: step.name === "check" ? "Counting the snapshot" : "Checking the source" };
      }
      const pct = r.bytes_total ? 100 * r.bytes / r.bytes_total
        : r.files_total ? 100 * r.files / r.files_total : null;
      return { step, pct: pct === null ? null : Math.min(100, pct), tone: "",
               text: `${r.files} of ${r.files_total} file${r.files_total === 1 ? "" : "s"}` };
    }
    if (step.name === "backup") {
      const elapsed = step.started_at ? now - step.started_at : 0;
      const expected = (snap.estimate || {}).backup;
      if (!expected) {
        return { step, pct: null, tone: "", text: `${fmtDuration(elapsed)} · no estimate yet` };
      }
      if (elapsed < expected) {
        return { step, pct: Math.min(99, 100 * elapsed / expected), tone: "",
                 text: `about ${fmtDuration(expected - elapsed)} left` };
      }
      return { step, pct: 99, tone: "warning",
               text: `taking longer than usual (usually ${fmtDuration(expected)})` };
    }
    if (step.name === "sync") {
      const sync = snap.sync;
      if (!sync) return { step, pct: null, tone: "", text: "Checking the remote store" };
      if (!sync.snapshots_total) return { step, pct: null, tone: "", text: "No snapshots to send" };
      const handled = sync.snapshots_done + (sync.snapshots_failed || 0);
      const current = Math.min(handled + 1, sync.snapshots_total);
      return { step, pct: 100 * handled / sync.snapshots_total,
               tone: sync.snapshots_failed ? "warning" : "",
               text: `snapshot ${current} of ${sync.snapshots_total}` };
    }
    return { step, pct: null, tone: "", text: "Removing old snapshots" };
  }

  // The task being worked on, as "home (task 2 of 4)" in a run of several
  function taskLabel(snap) {
    const task = snap.task || {};
    if (!task.name) return snap.task_name || "";
    return task.total > 1 ? `${task.name} · task ${task.index} of ${task.total}` : task.name;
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
  // on after a task that failed, so the run's own result is not enough.
  function outcome(snap) {
    if (snap.kind === "restore") {
      return snap.success ? { ok: true, text: "Restored" }
                          : { ok: false, text: "The restore failed: see Details" };
    }
    if (snap.kind === "check") {
      return snap.success ? { ok: true, text: "No faults found" }
                          : { ok: false, text: "Faults found, or the check did not complete: see the history" };
    }
    const results = snap.results || {};
    const failed = Object.keys(results).filter(t => !results[t]);
    const total = Object.keys(results).length;
    if (snap.success === false) return { ok: false, text: "The backup run stopped with an error" };
    if (failed.length) {
      return { ok: false,
               text: total > 1 ? `${failed.length} of ${total} tasks failed: ${failed.join(", ")}`
                               : `${failed[0]} failed` };
    }
    return { ok: true, text: total > 1 ? `All ${total} tasks succeeded` : "Succeeded" };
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
      } catch (_) {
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

  const api = { fmtDuration, currentStep, stepProgress, taskLabel, taskStates, outcome,
                subscribe, start };
  root.RunStatus = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
