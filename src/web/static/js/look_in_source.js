/* The databases, apps and large files in the source, below it on the task form and in the setup
 * wizard.
 *
 * It looks when the page opens, when the source changed and with "Look again", by posting the
 * form to data-look-url; web/found_in_source.py gives what is shown. The form can be used and
 * saved meanwhile. What the snapshots tell of large files, from data-known-url, is there first.
 * A button of an item fills in the form and saves nothing: it adds the lines to leave out or to
 * keep that are not there yet, and has js/before_blocks.js add the dump or the command.
 * Everything from the server goes into the page as text.
 */
(function () {
  "use strict";

  const box = document.getElementById("found-in-source");
  const form = box && box.closest("form");
  if (!form) return;
  const status = box.querySelector("[data-status]");
  const list = box.querySelector("[data-found]");
  const again = box.querySelector("[data-look-again]");
  let controller = null;
  let looked = null;

  function element(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function source() {
    const value = (name) => (form.elements.namedItem(name) || {}).value || "";
    const kind = value("source_kind");
    return JSON.stringify([kind, kind === "remote" ? value("source_login").trim() : "",
      value("source_path").trim()]);
  }

  function addLines(name, extra) {
    const field = form.elements.namedItem(name);
    const lines = field.value.split("\n").map((line) => line.trim()).filter(Boolean);
    const added = extra.filter((line) => !lines.includes(line));
    if (added.length) {
      field.value = [...lines, ...added].join("\n");
      field.dispatchEvent(new Event("input", { bubbles: true }));
    }
    return field;
  }

  function use(one, action, item) {
    let field = action.excludes && addLines("excludes", action.excludes);
    if (action.keep) {
      document.getElementById("keep-row").hidden = false;
      field = addLines("keep_large_files", action.keep);
    }
    item.replaceChildren(element("div", "fw-semibold text-break", one.title),
      element("div", "", action.done));
    if (action.before) {
      form.dispatchEvent(new CustomEvent("add-before", {
        detail: { fields: action.before, focus: action.missing },
      }));
    } else {
      field.focus();
    }
  }

  function show(one) {
    const item = element("li", "border rounded p-2 mt-2 small");
    item.append(element("div", "fw-semibold text-break", one.title), element("div", "", one.text));
    if (one.details.length) {
      const details = element("dl", "row g-0 mb-0 mt-1");
      one.details.forEach(({ label, value }) => {
        details.append(element("dt", "col-4 col-sm-3 fw-normal text-body-secondary", label),
          element("dd", "col-8 col-sm-9 mb-0 font-monospace text-break", value));
      });
      item.append(details);
    }
    const actions = element("div", "d-flex flex-wrap align-items-center gap-3 mt-2");
    one.actions.forEach((action) => {
      const button = element("button", "btn btn-sm btn-outline-secondary", action.label);
      button.type = "button";
      button.setAttribute("aria-label", `${action.label}: ${one.title}`);
      button.addEventListener("click", () => use(one, action, item));
      actions.append(button);
    });
    const link = element("a", "", one.link_text);
    Object.assign(link, { href: one.link, target: "_blank", rel: "noopener", hreflang: "en" });
    link.setAttribute("aria-label", `${one.link_text}: ${one.title}`);
    actions.append(link);
    item.append(actions);
    return item;
  }

  function say(...lines) {
    status.textContent = lines.filter(Boolean).join(" ");
  }

  /* The answer to the form as it is now; it throws when there is none */
  async function ask(url, signal) {
    const response = await fetch(url, { method: "POST", body: new FormData(form), signal });
    if (!response.ok) throw new Error(response.status);
    return response.json();
  }

  function count(found) {
    const large = found.filter((one) => one.kind === "large").length;
    const databases = found.length - large;
    return [
      databases && ngettext("Found %(num)s database or app in the source.",
        "Found %(num)s databases and apps in the source.", databases),
      large && ngettext("Found %(num)s large file to decide about.",
        "Found %(num)s large files to decide about.", large),
    ];
  }

  async function look() {
    looked = source();
    if (controller) controller.abort();
    const mine = controller = new AbortController();
    list.replaceChildren();
    again.hidden = true;
    const [, , path] = JSON.parse(looked);
    box.hidden = !path;
    if (!path) return;
    say(_("Looking for databases and large files in the source…"));
    // What is there already keeps its place, also when a button of it was used meanwhile
    const shown = new Set();
    const add = (found) => found.filter((one) => !shown.has(one.title)).forEach((one) => {
      shown.add(one.title);
      list.append(show(one));
    });
    try {
      if (box.dataset.knownUrl) {
        const known = await ask(box.dataset.knownUrl, mine.signal);
        if (mine.signal.aborted) return;
        add(known.found);
      }
      const result = await ask(box.dataset.lookUrl, mine.signal);
      if (mine.signal.aborted) return;
      box.hidden = !result;
      if (!result) return;
      add(result.found);
      say(...count(result.found), result.says, result.more, ...result.unseen);
    } catch (err) {
      if (err.name === "AbortError") return;
      console.warn("Could not look in the source", err);
      say(_("Could not look in the source."));
    }
    again.hidden = false;
  }

  form.addEventListener("change", (event) => {
    if ((event.target.name || "").startsWith("source_") && source() !== looked) look();
  });
  again.addEventListener("click", () => {
    status.focus();
    look();
  });
  look();
})();
