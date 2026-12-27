/* What changed between two snapshots, on the Changes page.
 *
 * Asks the server for the changes as NDJSON: progress now and then while it
 * walks both snapshots, then the result, which this shows: the number and
 * size of the files added, changed and removed, the changes per folder, and
 * the files, each with links to its folder in both snapshots and to its
 * history. Stop aborts the request, which ends the comparison on the server.
 * Everything from the server goes into the page as text.
 */
(function () {
  "use strict";

  const root = document.getElementById("changes");
  if (!root) return;
  const status = document.getElementById("compare-status");
  const stop = document.getElementById("compare-stop");
  const result = document.getElementById("compare-result");
  const controller = new AbortController();

  function link(href, text, title) {
    const a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    if (title) a.title = title;
    return a;
  }

  function cell(content, className) {
    const td = document.createElement("td");
    if (className) td.className = className;
    if (content instanceof Node) td.append(content); else td.textContent = content;
    return td;
  }

  function withPath(base, path) {
    return path ? `${base}${base.includes("?") ? "&" : "?"}path=${encodeURIComponent(path)}` : base;
  }

  /* Whether an address can name it, as can_be_asked() in web/snapshot_folder.py: half a character is
     what is left here of a byte that is not UTF-8 */
  function canBeAsked(path) {
    return !/[\p{Surrogate}\\]/u.test(path);
  }

  function folderOf(path) {
    const i = path.lastIndexOf("/");
    return i < 0 ? "" : path.slice(0, i);
  }

  function nameOf(path) {
    return path.slice(path.lastIndexOf("/") + 1);
  }

  function fileLinks(group, path, isLink) {
    const span = document.createElement("span");
    span.className = "small text-nowrap";
    const folder = folderOf(path);
    const parts = [];
    const asked = canBeAsked(folder);
    // i18n: a link to a folder in the older of two snapshots
    if (asked && group !== "added") parts.push(link(withPath(root.dataset.browseOld, folder), _("before"), _("Its folder in the older snapshot")));
    // i18n: a link to a folder in the newer of two snapshots
    if (asked && group !== "removed") parts.push(link(withPath(root.dataset.browseNew, folder), _("after"), _("Its folder in the newer snapshot")));
    // Finding a file finds files, not links
    if (!isLink && canBeAsked(nameOf(path))) parts.push(link(`${root.dataset.find}?q=${encodeURIComponent(nameOf(path))}#find`, _("history"), _("Find it in all snapshots")));
    parts.forEach((a, i) => { if (i) span.append(" · "); span.append(a); });
    return span;
  }

  function show(done) {
    const total = done.groups.added.count + done.groups.changed.count + done.groups.removed.count;
    const count = num(done.scanned);
    status.textContent = total
      ? ngettext("%(num)s file changed, in %(count)s files and folders compared.", "%(num)s files changed, in %(count)s files and folders compared.", total, { count })
      : _("Nothing changed, in %(count)s files and folders compared.", { count });
    for (const group of ["added", "changed", "removed"]) {
      const found = done.groups[group];
      document.getElementById(`count-${group}`).textContent = num(found.count);
      document.getElementById(`size-${group}`).textContent = found.size_text;
      const rows = found.files.map(f => {
        const tr = document.createElement("tr");
        const name = document.createElement("span");
        name.textContent = f.path;
        if (f.change === "rights") {
          const badge = document.createElement("span");
          badge.className = "badge text-bg-secondary ms-2";
          badge.textContent = _("rights or owner only");
          name.append(badge);
        }
        const size = f.old_size_text && f.old_size_text !== f.size_text
          ? `${f.old_size_text} → ${f.size_text}` : f.size_text;
        tr.append(cell(name, "font-monospace text-break"), cell(size, "text-end text-nowrap"),
                  cell(fileLinks(group, f.path, f.link), "text-end"));
        return tr;
      });
      document.querySelector(`#files-${group} tbody`).replaceChildren(...rows);
      const more = document.getElementById(`more-${group}`);
      more.hidden = !found.more;
      more.textContent = found.more
        ? _("%(count)s more not listed: open a folder below to see its own.", { count: num(found.more) }) : "";
    }
    const folders = done.folders.map(f => {
      const tr = document.createElement("tr");
      const name = f.path
        ? (canBeAsked(f.path) ? link(withPath(root.dataset.compare, f.path), f.path) : f.path)
        : Object.assign(document.createElement("span"), { className: "text-body-secondary", textContent: _("Files in this folder") });
      tr.append(cell(name, "font-monospace text-break"), cell(num(f.added), "text-end"),
                cell(num(f.changed), "text-end"), cell(num(f.removed), "text-end"),
                cell(f.size_text, "text-end text-nowrap"));
      return tr;
    });
    document.querySelector("#by-folder tbody").replaceChildren(...folders);
    result.hidden = false;
  }

  async function run() {
    try {
      const response = await fetch(root.dataset.url, { signal: controller.signal });
      const type = response.headers.get("Content-Type") || "";
      if (!response.ok || !type.startsWith("application/x-ndjson")) {
        status.textContent = response.ok
          ? _("The comparison did not start: log in again, and try once more.")
          : (await response.text()).trim();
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
          if (!line) continue;
          const ev = JSON.parse(line);
          if (ev.type === "progress") status.textContent = _("Comparing: %(count)s files and folders…", { count: num(ev.scanned) });
          else if (ev.type === "done") show(ev);
        }
      }
    } catch (err) {
      status.textContent = err.name === "AbortError" ? _("Stopped.") : _("The comparison broke off; try again.");
    } finally {
      stop.hidden = true;
      announce(status.textContent);
    }
  }

  stop.addEventListener("click", () => controller.abort());
  run();
})();
