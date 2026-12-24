/* The connections page: the test and the trust of each host in the configuration, and of
 * another host, and the test of the email and the notifications. */

async function runTrust() {
  const host = document.getElementById("trust-host").value.trim();
  if (!host) { alert(_("Host is required.")); return; }

  const btn = document.getElementById("trust-btn");
  btn.disabled = true;
  btn.innerHTML = busyLabel(_("Scanning…"));
  try {
    const data = await postJson(TESTS.trustUrl, { host });
    renderSteps(document.getElementById("trust-steps"), document.getElementById("trust-results"),
                [{ label: data.detail, ok: data.success }], null);
  } catch (err) {
    requestFailed(err);
  } finally {
    btn.disabled = false;
    refocus(btn);
    btn.innerHTML = iconLabel("bi-shield-plus", _("Trust host key"));
  }
}

function setLoading(id, loading) {
  const btn = document.getElementById(id + "-btn");
  btn.disabled = loading;
  if (!loading) refocus(btn);
  btn.innerHTML = loading ? busyLabel(_("Testing…")) : iconLabel("bi-play", _("Run test"));
}

function setTargetBadge(idx, text, cls) {
  const badge = document.getElementById(`target-badge-${idx}`);
  badge.textContent = text;
  badge.className = `badge ${cls}`;
}

// Test one host from the configuration; a pass marks it tested
async function runTargetTest(idx) {
  const btn = document.getElementById(`target-btn-${idx}`);
  const stepsEl = document.getElementById(`target-steps-${idx}`);
  const { user, host, path } = btn.dataset;
  btn.disabled = true;
  btn.innerHTML = busyLabel(_("Testing…"));
  try {
    const data = await postJson(TESTS.sshUrl, { user, host, path });
    renderSteps(stepsEl, stepsEl, data.steps || [], data.error || null);
    // The badge shows the stored status, as the dashboard counts it: a
    // failure here does not undo a pass from another test or browser
    if (data.tested) setTargetBadge(idx, _("Tested"), "bg-success");
    else setTargetBadge(idx, data.success ? _("Not saved") : _("Failed"), "bg-danger");
  } catch (err) {
    requestFailed(err);
  } finally {
    btn.disabled = false;
    refocus(btn);
    btn.innerHTML = iconLabel("bi-play", _("Test"));
  }
}

async function runTargetTrust(idx) {
  const btn = document.getElementById(`target-trust-${idx}`);
  const stepsEl = document.getElementById(`target-steps-${idx}`);
  btn.disabled = true;
  try {
    const data = await postJson(TESTS.trustUrl, { host: btn.dataset.host });
    renderSteps(stepsEl, stepsEl, [{ label: _("Trust host key"), ok: data.success,
                                     detail: data.detail }], null);
  } catch (err) {
    requestFailed(err);
  } finally {
    btn.disabled = false;
    refocus(btn);
  }
}

async function runTest(type) {
  const value = id => document.getElementById(id).value.trim();
  let url, body;
  if (type === "ssh") {
    url = TESTS.sshUrl;
    body = { user: value("ssh-user"), host: value("ssh-host"), path: value("ssh-path") };
    if (!body.user || !body.host) { alert(_("User and Host are required.")); return; }
  } else if (type === "notify") {
    url = TESTS.notifyUrl;
    body = {};
  } else {
    url = TESTS.emailUrl;
    body = { recipient: value("email-recipient") };
  }

  setLoading(type, true);
  try {
    const data = await postJson(url, body);
    renderSteps(document.getElementById(type + "-steps"),
                document.getElementById(type + "-results"), data.steps || [], data.error || null);
  } catch (err) {
    requestFailed(err);
  } finally {
    setLoading(type, false);
  }
}
