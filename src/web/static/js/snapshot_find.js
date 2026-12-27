/* Find a file in all snapshots of a task, on its Snapshots page.
 *
 * Reads the NDJSON that /snapshots/<task>/find sends while it walks the
 * snapshots, and shows each file found with its versions, updating a file's
 * row as later snapshots extend or add a version. Stop aborts the request,
 * which ends the search on the server. Everything from the server goes into
 * the page as text; links only to the Snapshots pages.
 */
(function () {
  "use strict";

  const form = document.getElementById("find-form");
  if (!form) return;
  const input = form.querySelector("input[name=q]");
  const findButton = document.getElementById("find-start");
  const stopButton = document.getElementById("find-stop");
  const status = document.getElementById("find-status");
  const table = document.getElementById("found");
  const tbody = table.querySelector("tbody");
  let controller = null;
  let rows = new Map();

  // of: the snapshot it is about, for who hears the link without its line
  function link(href, text, of) {
    const a = document.createElement("a");
    if (typeof href === "string" && href.startsWith("/snapshots/")) a.href = href;
    a.textContent = text;
    a.setAttribute("aria-label", _("%(text)s, snapshot %(name)s", { text, name: of }));
    return a;
  }

  function versionItem(v) {
    const li = document.createElement("li");
    const dates = document.createElement("span");
    dates.className = "font-monospace";
    dates.textContent = v.first === v.last ? v.first : _("%(first)s to %(last)s", v);
    li.append(dates, ` · ${v.size_text} · ${_("changed %(when)s", { when: v.mtime_text })}`);
    // A name that is not UTF-8, for one, has no address
    if (v.browse) li.append(" · ", link(v.browse, _("folder"), v.first));
    li.append(" · ", v.download ? link(v.download, _("download"), v.first) : _("(only in the zip of the folder)"));
    return li;
  }

  function showFile(ev) {
    let row = rows.get(ev.path);
    if (!row) {
      row = document.createElement("tr");
      const path = document.createElement("td");
      path.className = "font-monospace text-break";
      path.textContent = ev.path;
      const versions = document.createElement("td");
      const list = document.createElement("ul");
      list.className = "list-unstyled mb-0 small";
      versions.append(list);
      row.append(path, versions);
      tbody.append(row);
      rows.set(ev.path, row);
    }
    row.querySelector("ul").replaceChildren(...ev.versions.map(versionItem));
    table.hidden = false;
  }

  function show(ev) {
    if (ev.type === "snapshot") {
      status.textContent = _("Searching %(name)s, snapshot %(at)s of %(total)s…",
        { name: ev.snapshot, at: ev.done + 1, total: ev.total });
    } else if (ev.type === "progress") {
      status.textContent = _("Searching %(name)s: %(count)s files and folders…",
        { name: ev.snapshot, count: num(ev.scanned) });
    } else if (ev.type === "file") {
      showFile(ev);
    } else if (ev.type === "done") {
      const where = ngettext("%(num)s snapshot", "%(num)s snapshots", ev.total);
      let text = ngettext("%(num)s file found in %(where)s.", "%(num)s files found in %(where)s.", ev.files, { where });
      if (ev.more) text += " " + ngettext("%(num)s more matched and is not listed: give more of the name.", "%(num)s more matched and are not listed: give more of the name.", ev.more);
      status.textContent = text;
      announce(text);
    }
  }

  function running(on) {
    // The button with the focus goes away: the other one gets it
    const at = document.activeElement;
    findButton.disabled = on;
    stopButton.hidden = !on;
    if (on && at === findButton) stopButton.focus();
    if (!on && at === stopButton) findButton.focus();
  }

  async function find(query) {
    controller = new AbortController();
    rows = new Map();
    tbody.replaceChildren();
    table.hidden = true;
    status.textContent = _("Searching…");
    announce(status.textContent);
    running(true);
    try {
      const url = `${form.dataset.url}?q=${encodeURIComponent(query)}`;
      const response = await fetch(url, { signal: controller.signal });
      const type = response.headers.get("Content-Type") || "";
      if (!response.ok || !type.startsWith("application/x-ndjson")) {
        status.textContent = response.ok
          ? _("The search did not start: log in again, and try once more.")
          : (await response.text()).trim();
        announce(status.textContent);
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let end;
        while ((end = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, end);
          buffer = buffer.slice(end + 1);
          if (line) show(JSON.parse(line));
        }
      }
    } catch (err) {
      status.textContent = err.name === "AbortError"
        ? ngettext("Stopped. %(num)s file found until then.", "Stopped. %(num)s files found until then.", rows.size)
        : _("The search broke off; try again.");
      announce(status.textContent);
    } finally {
      running(false);
      controller = null;
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const query = input.value.trim();
    if (query && !controller) find(query);
  });
  stopButton.addEventListener("click", () => controller && controller.abort());

  // A link to a file's history (from the Changes page) gives the name to find
  const asked = new URLSearchParams(window.location.search).get("q");
  if (asked) {
    input.value = asked;
    find(asked.trim());
  }
})();
