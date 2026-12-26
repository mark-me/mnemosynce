/* The task form and the form of the General page: shows the fields that go
 * with each choice, and checks the form as it is typed. It works on the form
 * with data-check-url, and shows what it finds in the element with data-checks.
 *
 * An element with data-show-when="field=value[,value]" shows only while that
 * radio button or switch has one of the values, or with "field^=" while one of
 * those whose name starts with field has. Of each ready-made dump, only the
 * names its database takes, each marked optional or not. The check posts the
 * form to the server, a moment after the last key, and shows what a save
 * would refuse, the notes, such as a host without a trusted key, and the
 * next runs of the schedule. Everything from the server goes into the page
 * as text. The folded part, "More settings", says what is set in it, and opens
 * when an error is about a field in it. With data-check-later the first check waits for the first change, so
 * what a save refused stays on the page. Without this script every field shows, and a save checks the same.
 */
(function () {
  "use strict";

  const form = document.querySelector("form[data-check-url]");
  if (!form) return;
  const checks = form.querySelector("[data-checks]");
  const nextRuns = document.getElementById("next-runs");
  const more = document.getElementById("more-settings");
  let timer = null;
  let controller = null;
  let shown = null;

  function chosen(field) {
    const [name, match] = field.endsWith("^") ? [field.slice(0, -1), "^="] : [field, "="];
    const inputs = [...form.querySelectorAll(`input[name${match}"${name}"]:checked`)];
    return inputs.length ? inputs.map((input) => input.value) : [""];
  }

  function showChoices() {
    form.querySelectorAll("[data-show-when]").forEach((el) => {
      const [name, values] = el.dataset.showWhen.split("=");
      el.hidden = !chosen(name).some((value) => values.split(",").includes(value));
    });
    form.querySelectorAll("[data-dump-kind]").forEach(showNames);
  }

  function showNames(dumpKind) {
    const option = dumpKind.selectedOptions[0];
    const required = option.dataset.required.split(" ").filter(Boolean);
    const optional = option.dataset.optional.split(" ").filter(Boolean);
    dumpKind.closest("[data-before]").querySelectorAll("[data-dump-field]").forEach((el) => {
      const field = el.dataset.dumpField;
      el.hidden = !required.includes(field) && !optional.includes(field);
      el.querySelector("[data-optional-mark]").hidden = required.includes(field);
    });
  }

  function alert(kind, items) {
    const box = document.createElement("div");
    box.className = `alert alert-${kind} py-2`;
    const list = document.createElement("ul");
    list.className = "mb-0 ps-3";
    items.forEach((item) => {
      const li = document.createElement("li");
      li.className = "small";
      li.textContent = item.text;
      if (item.link) {
        const a = document.createElement("a");
        a.href = item.link;
        a.className = "alert-link ms-1";
        a.textContent = item.link_text;
        li.append(a);
      }
      list.append(li);
    });
    box.append(list);
    return box;
  }

  function show(result) {
    // The same again is not drawn again: a screen reader would repeat it
    const found = JSON.stringify([result.errors, result.notes]);
    if (found !== shown) showChecks(result);
    shown = found;
    if (more) more.querySelector("[data-more-text]").textContent = result.more.text;
    if (!nextRuns) return;
    nextRuns.hidden = !result.next_runs.length;
    nextRuns.textContent = result.next_runs.length
      ? _("Next runs: %(times)s", { times: result.next_runs.join(" · ") }) : "";
  }

  function showChecks(result) {
    checks.replaceChildren();
    if (result.errors.length) {
      const box = alert("danger", result.errors.map((text) => ({ text })));
      box.id = "form-errors";
      checks.append(box);
    }
    // Only when the errors change, so who closes it is not worked against
    if (more && result.more.wrong) more.open = true;
    if (result.notes.length) checks.append(alert("warning", result.notes));
  }

  async function check() {
    if (controller) controller.abort();
    controller = new AbortController();
    try {
      const response = await fetch(form.dataset.checkUrl, {
        method: "POST", body: new FormData(form), signal: controller.signal,
      });
      if (response.ok) show(await response.json());
    } catch (err) {
      if (err.name !== "AbortError") console.warn("The form could not be checked", err);
    }
  }

  function later() {
    clearTimeout(timer);
    timer = setTimeout(check, 400);
  }

  form.addEventListener("input", later);
  form.addEventListener("change", () => { showChoices(); later(); });
  showChoices();
  if (!("checkLater" in form.dataset)) check();
})();
