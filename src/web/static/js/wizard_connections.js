/* The connections step of the setup wizard: a card per host, one for the email and one for the
 * notifications, each with its test, and what they say together. Once the test of a host passed, its card
 * names the databases and apps in the tasks there (web/found_in_source.py), with a link to
 * the form of the task. */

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
  banner.style.display = "block";
  announce(failed ? _("Not all connection tests passed.") : _("All connection tests passed."));
  if (failed) {
    showBanner(banner, "alert-warning", "bi-exclamation-triangle-fill",
               ngettext("%(num)s test failed: solve what it says above and test again.",
                        "%(num)s tests failed: solve what they say above and test again.", failed));
    return;
  }
  const alert = showBanner(banner, "alert-success", "bi-check-circle-fill",
                           _("All connection tests passed: you can continue."));
  if (nextBtn) {
    const next = el("a", "btn btn-sm btn-outline-secondary ms-auto", ...nextLabel());
    next.href = nextBtn.href;
    alert.append(next);
    nextBtn.replaceChildren(...nextLabel());
    nextBtn.classList.replace("btn-outline-secondary", "btn-primary");
  }
}

const nextLabel = () => [`${_("Next")} `, icon("bi-arrow-right ms-1")];

function showBanner(banner, colour, name, text) {
  const alert = el("div", `alert ${colour} py-2 d-flex align-items-center gap-2 mb-0`,
                   icon(name), el("span", "small", text));
  banner.replaceChildren(alert);
  return alert;
}

/* Run the test of a card, with what its button and badge show meanwhile */
async function testCard(card, prefix, suffix, url, body, after) {
  const btn = document.getElementById(`${prefix}-btn${suffix}`);
  btn.disabled = true;
  showBusy(btn, _("Testing…"));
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
    showLabel(btn, "bi-play", _("Run test"));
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
  forgetFound(idx);
  await testCard(`ssh-${idx}`, "ssh", `-${idx}`, TESTS.sshUrl,
                 { ...login, path: sshField(idx, "path") },
                 step => {
                   if (!step.missing_dir) return null;
                   const button = el("button", "btn btn-outline-secondary btn-sm ms-4 mt-1 js-create-dir");
                   button.type = "button";
                   showLabel(button, "bi-folder-plus", _("Make the folder"));
                   button.addEventListener("click", () => createDir(idx, step.missing_dir));
                   return button;
                 });
  if (cardState[`ssh-${idx}`]) await lookOn(idx);
}

// Per card what stops the look that is going: a new test ends the one before it
const looks = {};

function forgetFound(idx) {
  looks[idx]?.abort();
  const box = document.getElementById(`found-${idx}`);
  if (box) box.hidden = true;
}

/* Look in the source of each task on a card's host, one after the other */
async function lookOn(idx) {
  const box = document.getElementById(`found-${idx}`);
  if (!box) return;
  const { signal } = looks[idx] = new AbortController();
  const looking = el("div", "text-body-secondary", _("Looking for databases in the tasks on this machine…"));
  box.replaceChildren(looking);
  box.hidden = false;
  await lookInTasks(JSON.parse(box.dataset.tasks), signal, {
    after: (task, result) => {
      if (!result) return;
      const item = foundInTask(task, result);
      item.classList.add("mb-2");
      looking.before(item);
    },
  });
  if (signal.aborted) return;
  looking.remove();
  box.hidden = !box.children.length;
  if (!box.hidden) announce(box.textContent);
}

document.querySelectorAll("[data-tasks][data-tested]").forEach(
  box => lookOn(box.id.slice("found-".length)));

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
  if (!password) { alert(_("Enter the password of that machine to install the key.")); return; }

  const btn = document.getElementById(`copy-submit-${idx}`);
  btn.disabled = true;
  showBusy(btn, _("Installing…"));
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
