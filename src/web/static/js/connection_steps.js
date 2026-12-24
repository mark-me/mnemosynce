/* What the connections page and the wizard's connections step share: asking the server for a
 * test, and showing its steps. */

const TESTS = document.getElementById("connection-tests").dataset;

// Text from the server (host output, paths, error messages) is inserted as
// text: escape it before it goes into HTML.
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function postJson(url, body) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return resp.json();
}

function requestFailed(err) {
  alert(_("Request failed: %(error)s", { error: err }));
}

/* What a button shows: that its test is going, or an icon and its name */
const busyLabel = text => `<span class="spinner-border spinner-border-sm me-1"></span>${text}`;
const iconLabel = (icon, text) => `<i class="bi ${icon} me-1" aria-hidden="true"></i>${text}`;

function stepIcon(step) {
  const [icon, said] = step.ok ? ["bi-check-circle-fill text-success", _("Passed:")]
    : step.warning ? ["bi-exclamation-triangle-fill text-warning", _("Warning:")]
      : ["bi-x-circle-fill text-danger", _("Failed:")];
  return `<i class="bi ${icon} me-2" aria-hidden="true"></i><span class="visually-hidden">${said} </span>`;
}

/* The steps of a test, or why there was none; after(step) gives what goes below a step. */
function renderSteps(stepsEl, resultsEl, steps, errorMsg, after = () => "") {
  stepsEl.innerHTML = errorMsg
    ? `<div class="text-danger small step-result">${iconLabel("bi-exclamation-triangle", esc(errorMsg))}</div>`
    : steps.map(step => {
      const detail = step.detail
        ? `<div class="step-detail text-body-secondary">${esc(step.detail)}</div>` : "";
      return `<div class="step-result">${stepIcon(step)}${esc(step.label)}${detail}${after(step)}</div>`;
    }).join("");
  resultsEl.style.display = "block";
  announce(stepsEl.textContent);
}
