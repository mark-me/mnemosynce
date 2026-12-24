/* The connections step of the setup wizard: a card per host, one for the email and one for the
 * notifications, each with its test, and what they say together. */

const nextUrl = document.getElementById("next-btn")?.href;

// Track pass/fail for every card. null = not yet tested.
const cardState = {};
document.querySelectorAll("[id^='card-']").forEach(card => {
  cardState[card.id.slice("card-".length)] = null;
});

function setCardBadge(card, text, colour) {
  const badge = document.getElementById(`badge-${card}`);
  badge.textContent = text;
  badge.className = `ms-auto badge ${colour}`;
}

function setCard(card, success) {
  cardState[card] = success;
  setCardBadge(card, success ? _("Passed") : _("Failed"), success ? "bg-success" : "bg-danger");
  updateOverallBanner();
}

function updateOverallBanner() {
  const states = Object.values(cardState);
  const banner = document.getElementById("overall-banner");
  const nextBtn = document.getElementById("next-btn");
  if (states.includes(null)) {
    banner.style.display = "none";
    return;
  }

  const failed = states.filter(s => !s).length;
  const arrow = '<i class="bi bi-arrow-right ms-1" aria-hidden="true"></i>';
  banner.style.display = "block";
  announce(failed ? _("Not all connection tests passed.") : _("All connection tests passed."));
  if (failed) {
    banner.innerHTML = `
      <div class="alert alert-warning py-2 d-flex align-items-center gap-2 mb-0">
        <i class="bi bi-exclamation-triangle-fill" aria-hidden="true"></i>
        <span class="small">${ngettext("%(num)s test failed — fix the issues above and re-run.",
                                       "%(num)s tests failed — fix the issues above and re-run.", failed)}</span>
      </div>`;
    return;
  }
  banner.innerHTML = `
    <div class="alert alert-success py-2 d-flex align-items-center gap-2 mb-0">
      <i class="bi bi-check-circle-fill" aria-hidden="true"></i>
      <span class="small">${_("All connection tests passed — you're good to continue.")}</span>
      ${nextUrl ? `<a href="${esc(nextUrl)}" class="btn btn-sm btn-success ms-auto">${_("Next")} ${arrow}</a>` : ""}
    </div>`;
  if (nextBtn) {
    nextBtn.innerHTML = `${_("Next")} ${arrow}`;
    nextBtn.classList.replace("btn-outline-secondary", "btn-primary");
  }
}

/* Run the test of a card, with what its button and badge show meanwhile */
async function testCard(card, prefix, suffix, url, body, after) {
  const btn = document.getElementById(`${prefix}-btn${suffix}`);
  btn.disabled = true;
  btn.innerHTML = busyLabel(_("Testing…"));
  setCardBadge(card, _("Testing…"), "bg-secondary");
  try {
    const data = await postJson(url, body);
    renderSteps(document.getElementById(`${prefix}-steps${suffix}`),
                document.getElementById(`${prefix}-results${suffix}`),
                data.steps || [], data.error || null, after);
    setCard(card, !!data.success);
  } catch (err) {
    setCard(card, false);
    requestFailed(err);
  } finally {
    btn.disabled = false;
    refocus(btn);
    btn.innerHTML = iconLabel("bi-play", _("Run test"));
  }
}

const sshField = (idx, name) => document.getElementById(`ssh-${name}-${idx}`).value.trim();

/* The user and host of a card, or null after saying that they are needed */
function sshLogin(idx) {
  const login = { user: sshField(idx, "user"), host: sshField(idx, "host") };
  if (login.user && login.host) return login;
  alert(_("User and Host are required."));
  return null;
}

async function runSshTest(idx) {
  const login = sshLogin(idx);
  if (!login) return;
  let missing;    // the folder the test did not find, as the server read it
  await testCard(`ssh-${idx}`, "ssh", `-${idx}`, TESTS.sshUrl,
                 { ...login, path: sshField(idx, "path") },
                 step => {
                   if (!step.missing_dir) return "";
                   missing = step.missing_dir;
                   return `<button type="button" class="btn btn-outline-warning btn-sm ms-4 mt-1 js-create-dir">
                             ${iconLabel("bi-folder-plus", _("Create directory"))}</button>`;
                 });
  document.querySelector(`#ssh-steps-${idx} .js-create-dir`)
    ?.addEventListener("click", () => createDir(idx, missing));
}

/* What an action on a card's host answered, where its steps are */
function showAnswer(idx, data) {
  renderSteps(document.getElementById(`ssh-steps-${idx}`),
              document.getElementById(`ssh-results-${idx}`),
              [{ label: data.detail, ok: data.success }], null);
}

async function createDir(idx, path) {
  const login = sshLogin(idx);
  if (!login) return;
  try {
    const data = await postJson(TESTS.createDirUrl, { ...login, path });
    showAnswer(idx, data);
    if (data.success) setTimeout(() => runSshTest(idx), 500);
  } catch (err) {
    requestFailed(err);
  }
}

async function copyKey(idx) {
  const form = document.getElementById(`copy-form-${idx}`);
  const field = form.querySelector("input[type=password]");
  const login = sshLogin(idx);
  if (!login) return;
  const password = field.value;
  if (!password) { alert(_("Enter the remote password to install the key.")); return; }

  const btn = document.getElementById(`copy-submit-${idx}`);
  btn.disabled = true;
  btn.innerHTML = busyLabel(_("Installing…"));
  try {
    const data = await postJson(TESTS.copyKeyUrl, { ...login, key: form.dataset.key, password });
    showAnswer(idx, data);
    if (data.success) bootstrap.Collapse.getInstance(form)?.hide();
  } catch (err) {
    requestFailed(err);
  } finally {
    field.value = "";
    btn.disabled = false;
    refocus(btn);
    btn.textContent = _("Install");
  }
}

function runNotifyTest() {
  return testCard("notify", "notify", "", TESTS.notifyUrl, {});
}

function runEmailTest() {
  return testCard("email", "email", "", TESTS.emailUrl,
                  { recipient: document.getElementById("email-recipient").value.trim() });
}
