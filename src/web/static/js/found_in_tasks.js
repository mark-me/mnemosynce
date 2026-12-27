/* The databases, apps and large files in the sources of tasks that are in the configuration: what the Tasks
 * page and the wizard's Machines step share. A task here has its name, "look" (where to ask
 * what is in its source; web/found_in_source.py answers), "edit" (its form) and, when it is to
 * be shown, "source". Everything from the server goes into the page as text.
 */
(function (root) {
  "use strict";

  function element(tag, className, ...content) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    el.append(...content);
    return el;
  }

  async function lookIn(task, signal) {
    try {
      const response = await fetch(task.look, { method: "POST", signal });
      if (!response.ok) throw new Error(response.status);
      return await response.json();
    } catch (err) {
      if (!signal.aborted) console.warn("Could not look in the source", err);
      return { found: [], more: "", unseen: [], failed: true,
               says: _("Could not look in the source.") };
    }
  }

  /* Look in one task after the other until signal aborts: before(task, number) is called ahead
   * of each, and after(task, result) with what was found, or null. */
  root.lookInTasks = async function (tasks, signal, { before, after }) {
    for (const [index, task] of tasks.entries()) {
      before?.(task, index + 1);
      const result = await lookIn(task, signal);
      if (signal.aborted) return;
      after(task, result);
    }
  };

  /* What was found in the source of a task, with the link to its form, which has what to do */
  root.foundInTask = function (task, result) {
    const item = element("div", "", element("div", "fw-semibold text-break",
                                            _("In the source of %(task)s", { task: task.name })));
    if (task.source) item.append(element("div", "font-monospace text-break", task.source));
    if (result.found.length) {
      item.append(element("ul", "mb-1 ps-3",
                          ...result.found.map((one) => element("li", "text-break", one.title))));
    }
    const more = [result.says, result.more, ...result.unseen].filter(Boolean).join(" ");
    if (more) item.append(element("div", "text-break", more));
    if (result.found.length) {
      const has = (kind) => result.found.some((one) => one.kind === kind);
      const why = [
        has("database") && _("A copy of a database that is in use may not work after a restore."),
        has("large") && _("Each snapshot keeps a large file that changed again as a whole."),
      ];
      item.append(element("div", "", why.filter(Boolean).join(" ")));
      const link = element("a", "", _("See what to do in the task"));
      link.href = task.edit;
      link.setAttribute("aria-label", `${link.textContent}: ${task.name}`);
      item.append(link);
    }
    return item;
  };
})(window);
