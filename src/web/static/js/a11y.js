/* What the pages share for the keyboard, touch and a screen reader.
 *
 * Hints: an element with a title, or with data-details, shows it next to it on
 * hover, on keyboard focus and, for a .hint button, on a touch or click. The
 * browser shows a title on hover only. Escape closes it, and it stays while the
 * pointer is on it (WCAG 1.4.13). Its text goes in as text, not as HTML. The
 * listeners are on the document, so what a script adds later has hints too.
 *
 * announce(text) lets a screen reader say what changed, without moving to it.
 * It says a text once, so a page may call it at every update.
 * refocus(button) gives a button the focus back after it was switched off for
 * as long as it worked, unless the user moved on.
 */
(function (root) {
  "use strict";

  const HAS_HINT = "[title], [data-details]";
  const tip = document.createElement("div");
  tip.id = "hint-tip";
  tip.className = "hint-tip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.append(tip);

  let owner = null;      // the element whose hint shows
  let title = null;      // its title, taken off so the browser does not show it too
  let described = null;  // the aria-describedby it had
  let timer = null;

  function place(el) {
    const box = el.getBoundingClientRect();
    const gap = 6;
    const width = tip.offsetWidth;
    const height = tip.offsetHeight;
    const left = Math.max(gap, Math.min(box.left + box.width / 2 - width / 2,
                                        document.documentElement.clientWidth - width - gap));
    const above = box.top - height - gap;
    tip.style.left = `${left}px`;
    tip.style.top = `${above >= gap ? above : box.bottom + gap}px`;
  }

  function hide() {
    clearTimeout(timer);
    if (!owner) return;
    // A script may have given it another title in the meantime
    if (title !== null && !owner.hasAttribute("title")) owner.setAttribute("title", title);
    if (described === null) owner.removeAttribute("aria-describedby");
    else owner.setAttribute("aria-describedby", described);
    owner = title = described = null;
    tip.hidden = true;
  }

  function show(el) {
    clearTimeout(timer);
    if (el === owner) return;
    hide();
    const text = el.dataset.details || el.getAttribute("title");
    if (!text) return;
    owner = el;
    title = el.getAttribute("title");
    described = el.getAttribute("aria-describedby");
    el.removeAttribute("title");
    // Not again what its name says already
    if (text !== el.getAttribute("aria-label")) el.setAttribute("aria-describedby", tip.id);
    tip.textContent = text;
    tip.hidden = false;
    place(el);
  }

  const hinted = target => (target instanceof Element ? target.closest(HAS_HINT) : null);

  document.addEventListener("pointerover", event => {
    if (event.pointerType === "touch") return;
    if (tip.contains(event.target) || (owner && owner.contains(event.target))) {
      clearTimeout(timer);
      return;
    }
    const el = hinted(event.target);
    if (el) show(el);
    else if (owner && owner !== document.activeElement) {
      clearTimeout(timer);
      timer = setTimeout(hide, 200);   // time to move onto the hint
    }
  });
  document.addEventListener("focusin", event => {
    const el = hinted(event.target);
    // Only where the focus shows: a click on a button is not a question about it
    if (el && el === event.target && el.matches(":focus-visible")) show(el);
    else if (el !== owner) hide();
  });
  document.addEventListener("focusout", hide);
  document.addEventListener("click", event => {
    const el = event.target instanceof Element && event.target.closest(".hint, [data-details]");
    if (el) show(el);
    else if (!tip.contains(event.target)) hide();
  });
  document.addEventListener("keydown", event => { if (event.key === "Escape") hide(); });
  document.addEventListener("scroll", () => { if (owner) place(owner); }, true);

  // ---- What changed, for a screen reader ----------------------------------
  const announcer = document.getElementById("announcer");
  let said = "";

  root.announce = function (text) {
    text = String(text || "").replace(/\s+/g, " ").trim();
    if (!text || text === said) return;
    said = text;
    announcer.textContent = text;
  };

  root.refocus = function (button) {
    if (document.activeElement === document.body || document.activeElement === null) button.focus();
  };
})(window);
