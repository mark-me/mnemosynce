/* The history on the Activity page: put in again when a run starts or ends, and between the tasks
 * of a run. What is open stays open, and the keyboard stays where it was.
 */
(function () {
  "use strict";

  const list = document.getElementById("history-list");
  // When the history on the page is another one: a run started or ended, or went to its next task
  const moment = snap => [snap.active, snap.run, (snap.task || {}).index].join();
  let shown = moment(JSON.parse(document.getElementById("run-state").textContent));

  async function refresh() {
    let html;
    try {
      const response = await fetch(list.dataset.url);
      if (!response.ok || response.redirected) return;       // such as logged out meanwhile
      html = await response.text();
    } catch {
      return;                                                // the next change tries again
    }
    const open = [...list.querySelectorAll(".accordion-collapse.show")].map(el => el.id);
    const at = list.contains(document.activeElement)
      ? document.activeElement.getAttribute("aria-controls") : null;
    list.innerHTML = html;
    for (const id of open) {
      const button = list.querySelector(`[aria-controls="${id}"]`);
      if (!button) continue;
      document.getElementById(id).classList.add("show");
      button.classList.remove("collapsed");
      button.setAttribute("aria-expanded", "true");
    }
    if (at) list.querySelector(`[aria-controls="${at}"]`)?.focus({ preventScroll: true });
  }

  RunStatus.subscribe(snap => {
    if (moment(snap) === shown) return;
    shown = moment(snap);
    refresh();
  });
})();
