/* The Machines step of the setup wizard, next to js/machines.js, which has the cards of the
 * machines: the tests of the email and the notifications, going on once every machine is ready,
 * and the databases, apps and large files in the tasks on a machine whose test passed
 * (web/found_in_source.py), with a link to the form of the task. */

function setCardBadge(card, text, colour) {
  const badge = document.getElementById(`badge-${card}`);
  badge.textContent = text;
  badge.className = `ms-auto badge ${colour}`;
}

/* The test of the email or the notifications, with its badge */
async function testMessage(card, url, body) {
  setCardBadge(card, _("Testing…"), "bg-secondary");
  const passed = await runCard(card, url, body);
  setCardBadge(card, passed ? _("Passed") : _("Failed"), passed ? "bg-success" : "bg-danger");
}

function runNotifyTest() {
  return testMessage("notify", TESTS.notifyUrl, {});
}

function runEmailTest() {
  return testMessage("email", TESTS.emailUrl, { recipient: field("email-recipient") });
}

/* Every machine is ready: the main action is to go on. A screen reader says it after how the test
 * of this login went, as only the last thing announced is read. */
function goOnWhenReady(row) {
  const said = document.getElementById("all-ready");
  if (!said.hidden || document.querySelector("[data-machine] [data-ready][hidden]")) return;
  said.hidden = false;
  announce(`${row.querySelector("[data-steps]").textContent} ${said.textContent}`);
  const next = document.getElementById("next-btn");
  next.replaceChildren(`${_("Next")} `, icon("bi-arrow-right ms-1"));
  next.classList.replace("btn-outline-secondary", "btn-primary");
}

// Per login what stops the look that is going: a new test ends the one before it
const looks = new Map();

/* Look in the source of each task of a login, one after the other. The card of a machine that is
 * ready is folded: it opens when there is something to say. */
async function lookOn(row) {
  const box = row.querySelector("[data-tasks]");
  if (!box) return;
  looks.get(row)?.abort();
  const controller = new AbortController();
  looks.set(row, controller);
  const looking = el("div", "text-body-secondary", _("Looking for databases and large files in the tasks on this machine…"));
  box.replaceChildren(looking);
  box.hidden = false;
  await lookInTasks(JSON.parse(box.dataset.tasks), controller.signal, {
    after: (task, result) => {
      if (!result) return;
      const item = foundInTask(task, result);
      item.classList.add("mb-2");
      looking.before(item);
      row.closest("[data-machine]").open = true;
    },
  });
  if (controller.signal.aborted) return;
  looking.remove();
  box.hidden = !box.children.length;
  if (!box.hidden) announce(box.textContent);
}

document.addEventListener("machine-testing", event => {
  looks.get(event.target)?.abort();
  const box = event.target.querySelector("[data-tasks]");
  if (box) box.hidden = true;
});
document.addEventListener("machine-tested", event => {
  goOnWhenReady(event.target);
  if (event.detail.success) lookOn(event.target);
});
document.querySelectorAll("[data-login]").forEach(row => {
  if (row.querySelector("[data-tested]")) lookOn(row);
});
