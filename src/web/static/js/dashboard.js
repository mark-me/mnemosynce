/* The running backup on the dashboard: the card above the summary, the markers in the task
 * table and the start buttons, from every snapshot of the run state that RunStatus
 * (run_status.js) polls. All text goes in as text, never as HTML.
 */
(function () {
  "use strict";

  const $ = id => document.getElementById(id);
  const card = $("run-card");
  const STEP_STYLE = {
    pending: ["bg-secondary", "circle"],
    running: ["bg-primary", "arrow-repeat"],
    success: ["bg-success", "check"],
    failed:  ["bg-danger", "x"],
    stopped: ["bg-secondary", "stop-fill"],
    skipped: ["text-bg-light border", "dash-circle"],
  };

  let lastSnap = null;
  let skew = 0;
  let watching = false;  // saw this run active, so its end is shown here

  function icon(name) {
    const i = document.createElement("i");
    i.className = `bi bi-${name} me-1`;
    i.setAttribute("aria-hidden", "true");
    return i;
  }

  function renderSteps(snap) {
    const box = $("run-steps");
    box.replaceChildren(...(snap.steps || []).map(step => {
      const [cls, ic] = STEP_STYLE[step.state] || STEP_STYLE.pending;
      const badge = document.createElement("span");
      badge.className = `badge ${cls}`;
      const state = document.createElement("span");
      state.className = "visually-hidden";
      state.textContent = `: ${RunStatus.stateName(step.state)}`;
      badge.append(icon(ic), RunStatus.stepLabel(step.name), state);
      return badge;
    }));
  }

  function renderProgress() {
    const snap = lastSnap;
    const p = RunStatus.stepProgress(snap, Date.now() / 1000 + skew);
    $("run-step").textContent = p.step ? RunStatus.stepLabel(p.step.name) : "";
    const fill = $("run-fill");
    const busy = p.pct === null;
    fill.className = "progress-bar" + (p.tone ? ` bg-${p.tone}` : "") +
      (busy ? " progress-bar-striped progress-bar-animated" : "");
    fill.style.width = `${busy ? 100 : Math.max(0, Math.min(100, p.pct))}%`;
    const bar = fill.parentElement;
    if (busy) bar.removeAttribute("aria-valuenow");
    else bar.setAttribute("aria-valuenow", String(Math.round(p.pct)));
    bar.setAttribute("aria-valuetext", p.text);
    $("run-text").textContent = busy || !["backup", "restore", "check", "trial"].includes(p.step.name) || p.tone
      ? p.text : `${Math.round(p.pct)}% · ${p.text}`;
  }

  // The rows of the card are flex boxes, whose display beats the hidden
  // attribute: they are shown and hidden with d-none
  function show(id, visible) {
    $(id).classList.toggle("d-none", !visible);
  }

  function setTitle(iconName, text) {
    $("run-title").replaceChildren(icon(iconName), text);
  }

  function renderRunning(snap) {
    card.hidden = false;
    card.className = "card shadow-sm mb-4 border-primary";
    setTitle("arrow-repeat", RunStatus.title(snap, "running"));
    $("run-task").textContent = RunStatus.taskLabel(snap);
    $("run-time").textContent = snap.started ? _("started %(time)s", { time: snap.started }) : "";
    show("run-steps", true);
    show("run-progress", true);
    $("run-outcome").hidden = true;
    $("run-dismiss").hidden = true;
    const stop = $("run-stop");
    stop.hidden = !snap.stoppable;
    stop.elements.run.value = snap.run || "";
    stop.querySelector("button").disabled = !!snap.stopping;
    stop.querySelector("span").textContent = snap.stopping ? _("Stopping…") : _("Stop");
    renderSteps(snap);
    renderProgress();
  }

  function renderEnded(snap) {
    const result = RunStatus.outcome(snap);
    card.hidden = false;
    const tone = result.ok ? "success" : result.stopped ? "secondary" : "danger";
    card.className = `card shadow-sm mb-4 border-${tone}`;
    $("run-stop").hidden = true;
    setTitle(result.ok ? "check-circle" : result.stopped ? "stop-circle" : "x-circle",
             RunStatus.title(snap, result.ok ? "finished" : result.stopped ? "stopped" : "failed"));
    $("run-task").textContent = "";
    $("run-time").textContent = snap.ended ? _("ended %(time)s", { time: snap.ended }) : "";
    show("run-progress", false);
    // The steps are those of the last task; after a run of several the
    // result says which tasks failed instead
    show("run-steps", (snap.tasks || []).length <= 1);
    const out = $("run-outcome");
    out.hidden = false;
    out.className = `small ${result.stopped ? "text-body-secondary" : `text-${tone}`}`;
    out.textContent = result.text;
    $("run-dismiss").hidden = false;
    renderSteps(snap);
  }

  // The running task and the ones still to come, and the start buttons
  function renderRows(snap) {
    const states = RunStatus.taskStates(snap);
    document.querySelectorAll("tr[data-task]").forEach(row => {
      const badge = row.querySelector("[data-run-badge]");
      if (!badge) return;
      const st = states[row.dataset.task];
      badge.hidden = !st;
      if (st === "running") {
        const step = RunStatus.currentStep(snap);
        badge.className = "badge ms-1 fw-normal bg-primary";
        badge.replaceChildren(icon("arrow-repeat"),
          step ? `${_("Running")} · ${RunStatus.stepLabel(step.name)}` : _("Running"));
      } else if (st === "waiting") {
        badge.className = "badge ms-1 fw-normal text-bg-light border";
        badge.replaceChildren(icon("hourglass-split"), _("Waiting"));
      }
    });
    document.querySelectorAll("[data-start-button]").forEach(btn => {
      btn.disabled = !!snap.active;
      btn.title = snap.active ? RunStatus.busyText(snap)
                              : btn.getAttribute("aria-label");
    });
  }

  // After a run, the line at the top, the warnings, the task table and the recent runs, as the
  // server shows them now, without reloading the page
  async function refreshHistory() {
    try {
      const resp = await fetch(window.location.href, { headers: { Accept: "text/html" } });
      if (!resp.ok) return;
      const doc = new DOMParser().parseFromString(await resp.text(), "text/html");
      const now = doc.getElementById("dashboard-now");
      if (now) $("dashboard-now").replaceChildren(...now.childNodes);
      const fresh = doc.getElementById("run-history");
      // The keyboard stays on the button it was on
      const at = $("run-history").contains(document.activeElement)
        ? document.activeElement.getAttribute("aria-label") : null;
      if (fresh) $("run-history").replaceChildren(...fresh.childNodes);
      const same = at && $("run-history").querySelector(`[aria-label="${CSS.escape(at)}"]`);
      if (same) same.focus();
      if (lastSnap) renderRows(lastSnap);
    } catch { /* the next visit shows it */ }
  }

  $("run-stop").addEventListener("submit", event => {
    if (lastSnap && !confirm(RunStatus.stopQuestion(lastSnap))) event.preventDefault();
  });

  $("run-dismiss").addEventListener("click", () => { card.hidden = true; });

  RunStatus.subscribe((snap, clockSkew) => {
    lastSnap = snap;
    skew = clockSkew;
    if (snap.active || watching) announce(RunStatus.announcement(snap));
    if (snap.active) {
      watching = true;
      renderRunning(snap);
    } else if (watching) {
      watching = false;
      renderEnded(snap);
      // The run is written to the history as it ends; a moment for the
      // server to let go of the run
      setTimeout(refreshHistory, 1500);
    }
    renderRows(snap);
  });

  // The backup bar moves with the clock, between polls too
  setInterval(() => { if (lastSnap && lastSnap.active) renderProgress(); }, 1000);
})();
