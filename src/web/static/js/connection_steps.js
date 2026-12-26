/* What the pages with a test share, which are Machines, General and the wizard's machines
 * step: asking the server for a test, and showing its steps. */

const TESTS = document.getElementById("connection-tests").dataset;

/* An element with its classes and what is in it: elements, and text, which stays text whatever
 * it holds, such as the output of a host */
function el(tag, className, ...content) {
  const element = document.createElement(tag);
  element.className = className;
  element.append(...content);
  return element;
}

function icon(name) {
  const element = el("i", `bi ${name}`);
  element.setAttribute("aria-hidden", "true");
  return element;
}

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
function showBusy(button, text) {
  button.replaceChildren(el("span", "spinner-border spinner-border-sm me-1"), text);
}

function showLabel(button, name, text) {
  button.replaceChildren(icon(`${name} me-1`), text);
}

function stepElement(step, after) {
  const [name, said] = step.ok ? ["bi-check-circle-fill text-success", _("Passed:")]
    : step.warning ? ["bi-exclamation-triangle-fill text-warning", _("Warning:")]
      : ["bi-x-circle-fill text-danger", _("Failed:")];
  const line = el("div", "step-result", icon(`${name} me-2`),
                  el("span", "visually-hidden", `${said} `), step.label);
  if (step.detail) line.append(el("div", "step-detail text-body-secondary", step.detail));
  const more = after?.(step);
  if (more) line.append(more);
  return line;
}

/* The steps of a test, or why there was none; after(step) gives an element to go below a step. */
function renderSteps(stepsEl, resultsEl, steps, errorMsg, after) {
  if (errorMsg) {
    stepsEl.replaceChildren(el("div", "text-danger small step-result",
                               icon("bi-exclamation-triangle me-1"), errorMsg));
  } else {
    stepsEl.replaceChildren(...steps.map(step => stepElement(step, after)));
  }
  resultsEl.style.display = "block";
  announce(stepsEl.textContent);
}

/* Run the test of a card that is not a machine's, and show its steps in the card. Whether it
 * passed. */
async function runCard(test, url, body) {
  const btn = document.getElementById(`${test}-btn`);
  btn.disabled = true;
  showBusy(btn, _("Testing…"));
  try {
    const data = await postJson(url, body);
    renderSteps(document.getElementById(`${test}-steps`),
                document.getElementById(`${test}-results`), data.steps || [], data.error || null);
    return Boolean(data.success);
  } catch (err) {
    requestFailed(err);
    return false;
  } finally {
    btn.disabled = false;
    refocus(btn);
    showLabel(btn, "bi-play", _("Run test"));
  }
}
