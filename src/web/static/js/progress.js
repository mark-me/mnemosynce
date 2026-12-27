/* What runs now, on the Activity page: the state of the run, its progress bars and its log, from
 * the stream of /progress/stream. The stream ends with the run; RunStatus tells of the next one.
 */
(function () {
  "use strict";

  const { fmtDuration, fmtBytes } = RunStatus;

  // ---- State ---------------------------------------------------------------
  let autoscroll  = true;
  let lineCount   = 0;
  let eventSource = null;

  const logEl          = document.getElementById("log-output");
  const countEl        = document.getElementById("line-count");
  const statusBadge    = document.getElementById("status-badge");
  const taskLabel      = document.getElementById("task-label");
  const timingLabel    = document.getElementById("timing-label");
  const runBtn         = document.getElementById("run-btn");
  const idleText       = document.getElementById("idle-text");
  const runDetails     = document.getElementById("run-details");
  const logBox         = document.getElementById("log");
  const actionBar      = document.getElementById("action-bar");
  const actionBarMsg   = document.getElementById("action-bar-msg");
  const btnEditConfig  = document.getElementById("btn-edit-config");
  const btnTestConns   = document.getElementById("btn-test-connections");

  // Patterns detected in the log stream that trigger specific action buttons.
  // Each entry: { re: RegExp, msg: string, buttons: string[] }
  const LOG_ACTIONS = [
    {
      re: /username and password not accepted|smtpauthenticationerror|badcredentials/i,
      msg: _("The mail server refused the login: fix the mail settings and try again."),
      buttons: ["connections"],
    },
    {
      re: /cannot reach back-up (local|source)/i,
      msg: _("A folder of the backup was not found: check the configuration."),
      buttons: ["config"],
    },
    {
      re: /cannot reach back-up remote/i,
      msg: _("The remote store could not be reached: test the connections."),
      buttons: ["connections"],
    },
  ];
  let _actionTriggered = false;

  function checkLogForActions(line) {
    if (_actionTriggered) return;
    for (const action of LOG_ACTIONS) {
      if (action.re.test(line)) {
        _actionTriggered = true;
        actionBarMsg.textContent = action.msg;
        if (action.buttons.includes("config"))       btnEditConfig.style.display  = "";
        if (action.buttons.includes("connections"))  btnTestConns.style.display   = "";
        actionBar.style.display = "";
        break;
      }
    }
  }

  // ---- Helpers -------------------------------------------------------------
  function levelClass(line) {
    const low = line.toLowerCase();
    if (low.includes("error"))   return "log-line-error";
    if (low.includes("warning")) return "log-line-warning";
    if (low.includes("debug"))   return "log-line-debug";
    return "log-line-info";
  }

  function showCount() {
    countEl.textContent = ngettext("%(num)s line", "%(num)s lines", lineCount);
  }

  function appendLine(text) {
    const div = document.createElement("div");
    div.className = levelClass(text);
    div.textContent = text;
    logEl.appendChild(div);
    lineCount++;
    showCount();
    if (autoscroll) logEl.scrollTop = logEl.scrollHeight;
    checkLogForActions(text);
  }

  function applyState(snap) {
    // Status badge
    const active  = snap.active;
    // A run goes on after a task that failed: the results of the tasks count too
    const success = snap.success === null ? null
      : snap.success && !Object.values(snap.results || {}).some(ok => ok === false);
    const stopped = success && snap.stopped;
    statusBadge.className = "badge " + (
      active          ? "bg-primary pulse" :
      success === null || stopped ? "bg-secondary" :
      success          ? "bg-success"      : "bg-danger"
    );
    statusBadge.textContent = (
      active           ? _("Running")    :
      stopped          ? _("Stopped")    :
      success          ? _("Completed")  : _("Failed")
    );

    statusBadge.hidden = logBox.hidden = !active && success === null;
    idleText.hidden = active;
    if (active) runDetails.hidden = false;      // and it stays when the run ends

    // Task label and timing
    if (snap.task_name) taskLabel.textContent = snap.task_name;
    if (snap.started)   timingLabel.textContent = _("Started %(time)s", { time: snap.started });
    if (snap.ended)     timingLabel.textContent += ` · ${_("Ended %(time)s", { time: snap.ended })}`;

    // Reset action bar when a new run starts
    if (active && _actionTriggered) {
      _actionTriggered = false;
      actionBar.style.display = "none";
      btnEditConfig.style.display  = "none";
      btnTestConns.style.display   = "none";
    }

    // Run button
    runBtn.disabled = active;

    // Step badges
    const stateMap = { pending:"bg-secondary", running:"bg-primary pulse", success:"bg-success",
                       failed:"bg-danger", stopped:"bg-secondary", skipped:"text-bg-light border" };
    const iconMap  = { pending:"circle", running:"arrow-repeat", success:"check",
                       failed:"x", stopped:"stop-fill", skipped:"dash-circle" };
    // A restore has other steps than a backup: the badges follow the run
    const box = document.getElementById("step-badges");
    const names = (snap.steps || []).map(step => step.name);
    if (names.length && names.join() !== [...box.children].map(el => el.id.slice(5)).join()) {
      box.replaceChildren(...names.map(name => {
        const el = document.createElement("span");
        el.id = "step-" + name;
        return el;
      }));
    }
    (snap.steps || []).forEach(step => {
      const el = document.getElementById("step-" + step.name);
      if (!el) return;
      const cls   = stateMap[step.state] || "bg-secondary";
      const icon  = iconMap[step.state]  || "circle";
      el.className = `badge step-badge ${cls}`;
      el.innerHTML = `<i class="bi bi-${icon} me-1" aria-hidden="true"></i>${esc(RunStatus.stepName(step.name))}<span class="visually-hidden">: ${esc(RunStatus.stateName(step.state))}</span>`;
    });

    // Progress bars; the server's clock counts, the page may run ahead or behind
    lastSnap = snap;
    if (active || wasActive) announce(RunStatus.announcement(snap));
    wasActive = active;
    if (typeof snap.now === "number") clockSkew = snap.now - Date.now() / 1000;
    renderProgress();
  }

  // ---- Progress bars -------------------------------------------------------
  let lastSnap  = null;
  let clockSkew = 0;
  let wasActive = false;

  const progressCard = document.getElementById("progress-card");
  const progressTask = document.getElementById("progress-task");
  const backupFill   = document.getElementById("backup-fill");
  const backupText   = document.getElementById("backup-text");
  const syncFill     = document.getElementById("sync-fill");
  const syncText     = document.getElementById("sync-text");
  const syncDetail   = document.getElementById("sync-detail");

  function esc(s) {
    return String(s).replace(/[&<>"']/g, c => (
      { "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
  }

  // pct: 0-100, or null for "busy, no idea how far" (a striped full bar)
  function setBar(fill, pct, tone) {
    const busy = pct === null;
    fill.className = "progress-bar" + (tone ? ` bg-${tone}` : "") +
      (busy ? " progress-bar-striped progress-bar-animated" : "");
    fill.style.width = `${busy ? 100 : Math.max(0, Math.min(100, pct))}%`;
    if (busy) fill.parentElement.removeAttribute("aria-valuenow");
    else fill.parentElement.setAttribute("aria-valuenow", String(Math.round(pct)));
  }

  // A step that ended, was skipped or had to stop; true when it was handled
  function setFinished(step, fill, text, snap) {
    if (step.state === "success") {
      setBar(fill, 100, "success");
      const took = step.ended_at && step.started_at ? step.ended_at - step.started_at : null;
      text.textContent = took === null ? _("Done") : _("Done in %(time)s", { time: fmtDuration(took) });
    } else if (step.state === "failed") {
      setBar(fill, 100, "danger");
      text.textContent = _("Failed");
    } else if (step.state === "stopped") {
      setBar(fill, 100, "secondary");
      text.textContent = _("Stopped");
    } else if (step.state === "skipped") {
      setBar(fill, 0);
      text.textContent = _("Skipped");
    } else if (step.state === "pending") {
      setBar(fill, 0);
      // i18n: a step of a run that has not started yet
      text.textContent = snap.active ? _("Waiting") : _("Did not run");
    } else if (!snap.active) {
      setBar(fill, 100, "secondary");
      text.textContent = _("Stopped");
    } else {
      return false;
    }
    return true;
  }

  function renderBackup(step, snap, now) {
    if (setFinished(step, backupFill, backupText, snap)) return;
    const elapsed  = step.started_at ? now - step.started_at : 0;
    const expected = (snap.estimate || {}).backup;
    if (!expected) {
      setBar(backupFill, null);
      backupText.textContent = _("%(time)s · no estimate yet", { time: fmtDuration(elapsed) });
    } else if (elapsed < expected) {
      setBar(backupFill, Math.min(99, 100 * elapsed / expected));
      backupText.textContent = _("about %(time)s left", { time: fmtDuration(expected - elapsed) });
    } else {
      setBar(backupFill, 99, "warning");
      backupText.textContent =
        _("taking longer than usual (%(time)s, usually %(usual)s)",
          { time: fmtDuration(elapsed), usual: fmtDuration(expected) });
    }
  }

  function renderSync(step, snap) {
    const sync = snap.sync;
    syncDetail.textContent = "";
    if (step.state === "running" && snap.active) {
      if (!sync) {
        setBar(syncFill, null);
        syncText.textContent = _("Checking the remote store");
      } else if (sync.snapshots_total === 0) {
        setBar(syncFill, null);
        syncText.textContent = _("No snapshots to send");
      } else {
        // The bar counts the snapshots dealt with, sent or failed
        const handled = sync.snapshots_done + (sync.snapshots_failed || 0);
        const current = Math.min(handled + 1, sync.snapshots_total);
        setBar(syncFill, 100 * handled / sync.snapshots_total, sync.snapshots_failed ? "warning" : "");
        syncText.textContent = sync.snapshot
          ? _("snapshot %(current)s of %(total)s (%(name)s)",
              { current, total: sync.snapshots_total, name: sync.snapshot })
          : sentText(sync);
        const failed = failedText(sync);
        if (sync.snapshot) {
          syncDetail.textContent =
            ngettext("%(num)s file · %(size)s sent", "%(num)s files · %(size)s sent", sync.files,
                     { size: fmtBytes(sync.bytes) }) +
            speedText(sync) + (failed ? ` · ${failed}` : "");
        } else {
          syncDetail.textContent = failed;
        }
      }
      return;
    }
    setFinished(step, syncFill, syncText, snap);
    if (sync && sync.snapshots_total && step.state !== "pending") {
      syncText.textContent += ` · ${sentText(sync)}`;
      syncDetail.textContent = failedText(sync);
    }
  }

  // The speed of the sync, and the limit set for it: "· 1.0 MB/s (limit 1.0 MB/s)"
  function speedText(sync) {
    const limit = sync.bwlimit ? ` ${_("(limit %(speed)s/s)", { speed: fmtBytes(sync.bwlimit) })}` : "";
    return sync.speed ? ` · ${fmtBytes(sync.speed)}/s${limit}` : limit ? ` ·${limit}` : "";
  }

  function sentText(sync) {
    return ngettext("%(done)s of %(num)s snapshot sent", "%(done)s of %(num)s snapshots sent",
                    sync.snapshots_total, { done: sync.snapshots_done });
  }

  function failedText(sync) {
    const n = sync.snapshots_failed || 0;
    return n ? ngettext("%(num)s snapshot failed", "%(num)s snapshots failed", n) : "";
  }

  const restoreRow    = document.getElementById("restore-row");
  const restoreFill   = document.getElementById("restore-fill");
  const restoreText   = document.getElementById("restore-text");
  const restoreDetail = document.getElementById("restore-detail");
  const restoreLabel  = document.getElementById("restore-label");
  const stopForm      = document.getElementById("stop-form");
  const stopButton    = document.getElementById("stop-button");
  const backupRows    = document.getElementById("backup-rows");

  // A restore, a check of snapshots or a trial: the step it is at, with the files and
  // bytes dealt with of all there are. Only a restore can have two: first it
  // fetches from the remote store
  function renderRestore(snap) {
    const check = snap.kind === "check";
    progressCard.style.display = "";
    backupRows.style.display = "none";
    restoreRow.style.setProperty("display", "flex", "important");
    const steps = snap.steps || [];
    const step = steps.findLast(s => s.state !== "pending") || steps[0];
    restoreLabel.textContent = RunStatus.stepLabel(step ? step.name : snap.kind);
    const task = snap.task || {};
    progressTask.textContent = task.total > 1
      ? _("%(run)s · task %(index)s of %(total)s: %(task)s",
          { run: snap.task_name, index: task.index, total: task.total, task: task.name })
      : snap.task_name || RunStatus.stepLabel(snap.kind);
    const r = check ? snap.check : snap.restore;
    // i18n: the file that is being copied now
    restoreDetail.textContent = r && r.at ? _("at %(path)s", { path: r.at }) : "";
    if (step && setFinished(step, restoreFill, restoreText, snap)) {
      if (r) restoreText.textContent += ` · ${RunStatus.filesText(r)}`;
      return;
    }
    if (!r) {
      setBar(restoreFill, null);
      restoreText.textContent = RunStatus.beforeCount(step ? step.name : snap.kind);
      return;
    }
    const pct = r.bytes_total ? 100 * r.bytes / r.bytes_total
      : r.files_total ? 100 * r.files / r.files_total : null;
    setBar(restoreFill, pct === null ? null : Math.min(100, pct));
    restoreText.textContent =
      `${RunStatus.filesText(r)} · ${_("%(done)s of %(total)s",
        { done: fmtBytes(r.bytes), total: fmtBytes(r.bytes_total) })}`;
  }

  function renderProgress() {
    const snap = lastSnap;
    stopForm.hidden = !(snap && snap.stoppable);
    stopForm.elements.run.value = (snap && snap.run) || "";
    stopButton.disabled = !!(snap && snap.stopping);
    stopButton.querySelector("span").textContent =
      snap && snap.stopping ? _("Stopping…")
        : { check: _("Stop the check"), restore: _("Stop the restore"), trial: _("Stop the trial") }[snap && snap.kind]
          || _("Stop the backup");
    if (snap && ["restore", "check", "trial"].includes(snap.kind)) {
      renderRestore(snap);
      return;
    }
    backupRows.style.display = "";
    restoreRow.style.setProperty("display", "none", "important");
    restoreDetail.textContent = "";
    const task = snap && snap.task;
    if (!task || !task.name) {
      progressCard.style.display = "none";
      return;
    }
    progressCard.style.display = "";
    progressTask.textContent = task.total > 1
      ? _("Task %(index)s of %(total)s: %(task)s", { index: task.index, total: task.total, task: task.name })
      : _("Task: %(task)s", { task: task.name });
    const steps = Object.fromEntries((snap.steps || []).map(s => [s.name, s]));
    const now = Date.now() / 1000 + clockSkew;
    if (steps.backup) renderBackup(steps.backup, snap, now);
    if (steps.sync)   renderSync(steps.sync, snap);
  }

  // The backup bar moves with the clock, between state updates too
  setInterval(() => { if (lastSnap && lastSnap.active) renderProgress(); }, 1000);

  stopForm.addEventListener("submit", event => {
    if (lastSnap && !confirm(RunStatus.stopQuestion(lastSnap))) event.preventDefault();
  });

  function toggleAutoscroll() {
    autoscroll = !autoscroll;
    document.getElementById("autoscroll-icon").className =
      autoscroll ? "bi bi-arrow-bar-down" : "bi bi-pause";
    document.getElementById("autoscroll-btn").setAttribute("aria-pressed", String(autoscroll));
  }

  function clearLog() {
    logEl.replaceChildren();
    lineCount = 0;
    showCount();
  }

  document.getElementById("autoscroll-btn").addEventListener("click", toggleAutoscroll);
  document.getElementById("clear-btn").addEventListener("click", clearLog);
  logBox.addEventListener("toggle", () => {
    if (logBox.open && autoscroll) logEl.scrollTop = logEl.scrollHeight;
  });

  // ---- SSE -----------------------------------------------------------------
  function connect() {
    if (eventSource) eventSource.close();
    clearLog();                                 // the stream starts with the first line
    eventSource = new EventSource(logEl.dataset.stream);

    eventSource.addEventListener("line", e => appendLine(e.data));

    eventSource.addEventListener("state", e => {
      try { applyState(JSON.parse(e.data)); } catch {}
    });

    eventSource.addEventListener("done", () => {
      eventSource.close();
      eventSource = null;
    });

    eventSource.onerror = () => {
      // Brief back-off then reconnect so the page stays live
      setTimeout(connect, 3000);
    };
  }

  // Apply the server-rendered initial state immediately, then open the stream
  applyState(JSON.parse(document.getElementById("run-state").textContent));
  connect();
  // A run that starts while the page is open, such as by its schedule
  RunStatus.subscribe(snap => { if (snap.active && !eventSource) connect(); });
})();
