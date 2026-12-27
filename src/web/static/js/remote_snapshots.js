/* The snapshots of a task on the remote store, their folders, and what a restore from them does.
 *
 * The page opens without them. This asks for them at the address of the page, with look=<a name
 * for this open page>, and gets a part of HTML that the server made
 * (web/routes/remote_snapshots.py). A link in that part opens in the page, so what is there stays
 * until the next part has come, and also when it does not come: then the reason is above it, and
 * the address stays that of what is shown. A download goes by the browser itself. Going back shows a part again without asking.
 */
(function () {
  "use strict";

  const box = document.getElementById("remote");
  if (!box) return;
  const root = new URL(box.dataset.root, window.location.href).href;
  const part = document.getElementById("remote-part");
  const looking = document.getElementById("remote-looking");
  const problem = document.getElementById("remote-problem");
  const why = problem.querySelector("[data-why]");
  const test = problem.querySelector("[data-test]");
  // The server stops the look of this page that it no longer waits for
  const name = Array.from(crypto.getRandomValues(new Uint32Array(2)), n => n.toString(36)).join("");
  const parts = new Map();
  let controller = null;
  let asked = null;    // the last address asked for, for "Try again"

  function show(html, moveFocus) {
    part.innerHTML = html;
    const heading = part.querySelector("[data-title]");
    document.title = `${heading.dataset.title} - Mnemosynce`;
    if (moveFocus) {
      heading.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }

  function fail(text, connection) {
    why.textContent = text;
    test.hidden = !connection;
    problem.hidden = false;
    announce(text);
  }

  /* Ask for the part at *url*. push: it was chosen on this page, so it gets a place in the
     history once it is there. */
  async function open(url, push) {
    if (controller) controller.abort();
    const mine = controller = new AbortController();
    asked = { url, push };
    // The button in it can have the focus, and goes away
    const again = problem.contains(document.activeElement);
    problem.hidden = true;
    looking.hidden = false;
    part.setAttribute("aria-busy", "true");
    announce(looking.textContent);
    const address = new URL(url);
    address.searchParams.set("look", name);
    try {
      const response = await fetch(address, { signal: mine.signal });
      const text = await response.text();
      if (response.redirected) {   // to the login: come back here after it
        window.location.assign(url);
      } else if (response.ok) {
        parts.set(url, text);
        if (push) window.history.pushState(null, "", url);
        show(text, push || again);
      } else {
        const said = (response.headers.get("Content-Type") || "").startsWith("text/plain");
        fail(said ? text : _("Mnemosynce could not answer; try again."), response.status === 502);
      }
    } catch (err) {
      if (err.name !== "AbortError") fail(_("Mnemosynce did not answer; try again."), false);
    } finally {
      if (controller === mine) {
        controller = null;
        looking.hidden = true;
        part.removeAttribute("aria-busy");
      }
    }
  }

  part.addEventListener("click", event => {
    const link = event.target.closest("a[href]");
    if (!link || "direct" in link.dataset || !link.href.startsWith(root) || event.button || event.ctrlKey || event.metaKey
        || event.shiftKey || event.altKey) return;
    event.preventDefault();
    open(link.href, true);
  });

  problem.querySelector("[data-again]").addEventListener("click", () => open(asked.url, asked.push));

  window.addEventListener("popstate", () => {
    const url = window.location.href;
    if (!parts.has(url)) {
      open(url, false);
      return;
    }
    if (controller) controller.abort();
    problem.hidden = true;
    show(parts.get(url), true);
  });

  open(window.location.href, false);
})();
