/* The cards of the machines, on the Machines page and in the setup wizard: trusting a host key,
 * installing a key, testing a login and making a folder. And another machine, on the page only.
 * A login says with the events "machine-testing" and "machine-tested" that its test begins and
 * how it went, for js/wizard_machines.js. */

/* The user and folder of a login: those of the configuration, or what is filled in */
function loginOf(row, host) {
  const value = name => row.querySelector(`[data-field=${name}]`)?.value.trim() ?? row.dataset[name];
  return { user: value("user"), host, path: value("path") };
}

function showSteps(row, steps, error, after) {
  renderSteps(row.querySelector("[data-steps]"), row.querySelector("[data-results]"),
              steps, error || null, after);
}

/* A step of a machine is done: its card says so, and that it is ready once nothing is missing */
function stepDone(card, step) {
  card.querySelectorAll(`[data-missing=${step}]`).forEach(e => { e.hidden = true; });
  card.querySelectorAll(`[data-done=${step}]`).forEach(e => { e.hidden = false; });
  const left = card.querySelector("[data-missing]:not([hidden])");
  const known = card.querySelector("[data-badge]");     // a machine of the configuration
  card.querySelector("[data-ready]").hidden = Boolean(left) || !known;
}

function showTested(card, row, data) {
  const badge = row.querySelector("[data-badge]");
  if (!badge) return;
  // The badge shows the stored status, as the dashboard counts it: a failure here does not undo
  // a pass from another test or browser
  badge.toggleAttribute("data-tested", Boolean(data.tested));
  badge.textContent = data.tested ? _("Tested") : data.success ? _("Not saved") : _("Failed");
  badge.className = `badge ${data.tested ? "bg-success" : "bg-danger"}`;
  if (!card.querySelector("[data-badge]:not([data-tested])")) stepDone(card, "test");
}

const ACTIONS = {
  async trust(card) {
    const data = await postJson(TESTS.trustUrl, { host: card.dataset.host });
    renderSteps(card.querySelector("[data-trust-steps]"), card.querySelector("[data-trust-results]"),
                [{ label: data.detail, ok: data.success }], null);
    if (data.success) stepDone(card, "trust");
  },

  async install(card, row) {
    const { user, host } = loginOf(row, card.dataset.host);
    const field = row.querySelector("[data-password]");
    const password = field.value;
    field.value = "";
    if (!user) return showSteps(row, [], _("User and Host are required."));
    if (!password) {
      return showSteps(row, [], _("Enter the password of that machine to install the key."));
    }
    const data = await postJson(TESTS.copyKeyUrl, { user, host, key: card.dataset.key, password });
    showSteps(row, [{ label: data.detail, ok: data.success }]);
  },

  async test(card, row) {
    const login = loginOf(row, card.dataset.host);
    if (!login.user) return showSteps(row, [], _("User and Host are required."));
    row.dispatchEvent(new CustomEvent("machine-testing", { bubbles: true }));
    const data = await postJson(TESTS.sshUrl, login);
    showSteps(row, data.steps || [], data.error, step => makeFolder(card, row, login, step));
    showTested(card, row, data);
    row.dispatchEvent(new CustomEvent("machine-tested", {
      bubbles: true, detail: { success: Boolean(data.success) } }));
  },
};

/* The button that makes the folder a test did not find, and tests again */
function makeFolder(card, row, login, step) {
  if (!step.missing_dir) return null;
  const button = el("button", "btn btn-outline-secondary btn-sm ms-4 mt-1 js-create-dir");
  button.type = "button";
  showLabel(button, "bi-folder-plus", _("Make the folder"));
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const data = await postJson(TESTS.createDirUrl, { ...login, path: step.missing_dir });
      if (!data.success) return showSteps(row, [{ label: data.detail, ok: false }]);
      const test = row.querySelector("[data-action=test]");
      test.focus();
      test.click();
    } catch (err) {
      requestFailed(err);
    }
  });
  return button;
}

document.querySelectorAll("[data-machine] [data-action]").forEach(button => {
  const label = [...button.childNodes];
  button.addEventListener("click", async () => {
    button.disabled = true;
    showBusy(button, button.textContent.trim());
    try {
      await ACTIONS[button.dataset.action](button.closest("[data-machine]"),
                                           button.closest("[data-login]"));
    } catch (err) {
      requestFailed(err);
    } finally {
      button.disabled = false;
      button.replaceChildren(...label);
      refocus(button);
    }
  });
});

/* Another machine, which is not in the configuration */
const field = id => document.getElementById(id).value.trim();

async function runTest() {
  const body = { user: field("ssh-user"), host: field("ssh-host"), path: field("ssh-path") };
  if (!body.user || !body.host) { alert(_("User and Host are required.")); return; }
  await runCard("ssh", TESTS.sshUrl, body);
}

async function runTrust() {
  const host = field("ssh-host");
  if (!host) { alert(_("Host is required.")); return; }
  const btn = document.getElementById("trust-btn");
  btn.disabled = true;
  showBusy(btn, _("Scanning…"));
  try {
    const data = await postJson(TESTS.trustUrl, { host });
    renderSteps(document.getElementById("ssh-steps"), document.getElementById("ssh-results"),
                [{ label: data.detail, ok: data.success }], null);
  } catch (err) {
    requestFailed(err);
  } finally {
    btn.disabled = false;
    refocus(btn);
    showLabel(btn, "bi-shield-plus", _("Trust host key"));
  }
}
