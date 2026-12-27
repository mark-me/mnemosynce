/* "Look for databases and large files" on the Tasks page: looks in the source of every task, one after the
 * other, and shows each result as it comes. It starts only with a click, and Stop ends it: what
 * was found until then stays.
 */
(function () {
  "use strict";

  const start = document.getElementById("look-start");
  if (!start) return;
  const stop = document.getElementById("look-stop");
  const card = document.getElementById("look-result");
  const status = document.getElementById("look-status");
  const list = document.getElementById("look-list");
  const tasks = JSON.parse(card.dataset.tasks);
  let controller = null;

  function running(on) {
    // The button with the focus goes away: the other one gets it
    const at = document.activeElement;
    start.disabled = on;
    stop.hidden = !on;
    if (on && at === start) stop.focus();
    if (!on && (at === stop || at === document.body)) start.focus();
  }

  function summary(stopped, found, failed) {
    const lines = [stopped ? _("Stopped.") : _("Done.")];
    lines.push(found ? ngettext("Found something in %(num)s task.",
                                "Found something in %(num)s tasks.", found)
      : _("No database, app or large changing file found that needs something."));
    if (failed) {
      lines.push(ngettext("Could not look in %(num)s task.", "Could not look in %(num)s tasks.",
                          failed));
    }
    return lines.join(" ");
  }

  start.addEventListener("click", async () => {
    if (controller) return;
    controller = new AbortController();
    const { signal } = controller;
    let found = 0, failed = 0;
    list.replaceChildren();
    card.hidden = false;
    running(true);
    await lookInTasks(tasks, signal, {
      before: (task, number) => {
        status.textContent = _("Looking in %(task)s, task %(at)s of %(total)s…",
          { task: task.name, at: number, total: tasks.length });
      },
      after: (task, result) => {
        const seen = result || { found: [], more: "", unseen: [], failed: true,
                                 says: _("Could not look in the source.") };
        if (seen.found.length) found += 1;
        if (seen.failed) failed += 1;
        const item = document.createElement("li");
        item.className = "list-group-item small";
        item.append(foundInTask(task, seen));
        list.append(item);
      },
    });
    status.textContent = summary(signal.aborted, found, failed);
    announce(status.textContent);
    running(false);
    controller = null;
  });

  stop.addEventListener("click", () => controller && controller.abort());
})();
