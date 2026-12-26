/* The databases and apps in the source, below it on the task form and in the setup wizard.
 *
 * It looks when the page opens, when the source changed and with "Look again", by posting the
 * form to data-look-url; web/found_in_source.py gives what is shown. The form can be used and
 * saved meanwhile. "Use this" fills in the form and saves nothing: it adds the lines to leave
 * out that are not there yet, and has js/before_blocks.js add the dump or the command.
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
  const excludes = form.elements.namedItem("excludes");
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

  function use(one, item) {
    const lines = excludes.value.split("\n").map((line) => line.trim()).filter(Boolean);
    const added = one.use.excludes.filter((line) => !lines.includes(line));
    if (added.length) {
      excludes.value = [...lines, ...added].join("\n");
      excludes.dispatchEvent(new Event("input", { bubbles: true }));
    }
    item.replaceChildren(element("div", "fw-semibold", one.title),
      element("div", "", _("Filled in below. Look at it, and save the task to keep it.")));
    if (one.use.before) {
      form.dispatchEvent(new CustomEvent("add-before", {
        detail: { fields: one.use.before, focus: one.use.missing },
      }));
    } else {
      excludes.focus();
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
    if (one.use) {
      const button = element("button", "btn btn-sm btn-outline-secondary", _("Use this"));
      button.type = "button";
      button.setAttribute("aria-label", `${_("Use this")}: ${one.title}`);
      button.addEventListener("click", () => use(one, item));
      actions.append(button);
    }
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

  async function look() {
    looked = source();
    if (controller) controller.abort();
    const mine = controller = new AbortController();
    list.replaceChildren();
    again.hidden = true;
    const [, , path] = JSON.parse(looked);
    box.hidden = !path;
    if (!path) return;
    say(_("Looking for databases in the source…"));
    try {
      const response = await fetch(box.dataset.lookUrl, {
        method: "POST", body: new FormData(form), signal: mine.signal,
      });
      if (!response.ok) throw new Error(response.status);
      const result = await response.json();
      if (mine.signal.aborted) return;
      box.hidden = !result;
      if (!result) return;
      say(result.found.length ? ngettext("Found %(num)s database or app in the source.",
        "Found %(num)s databases and apps in the source.", result.found.length) : result.says,
      result.more, ...result.unseen);
      list.replaceChildren(...result.found.map(show));
    } catch (err) {
      if (err.name === "AbortError") return;
      console.warn("Could not look in the source", err);
      say(_("Could not look for databases in the source."));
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
