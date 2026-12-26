/* What runs before the backup, on the task form: "Add another" and "Remove".
 *
 * Each command or database dump is a block with [data-before]. The names and ids of
 * its fields end in a number of its own, which web/task_form.py reads in order. With
 * one block it can be "Nothing" and shows no number; with more, each has its number
 * and "Remove". A new block is a copy of the one in <template id="another-before">,
 * whose names end in 0. After each change a "change" event has checked_form.js show
 * the fields that go with the choices, and check the form. An "add-before" event on the
 * form adds one that is filled in, for js/look_in_source.js, and shows the section when
 * the setup wizard hid it. Without this script the
 * form changes the blocks there are, and leaves one out with "Nothing".
 */
(function () {
  "use strict";

  const blocks = document.getElementById("before-blocks");
  const add = document.getElementById("add-before");
  if (!blocks || !add) return;
  const another = document.getElementById("another-before").content;
  // The highest number in use: "before_kind" is the first, "before_kind_2" the second
  let last = Math.max(...[...blocks.querySelectorAll("input[value=none]")].map(
    (input) => Number(input.name.split("_")[2] || 1)));

  function show() {
    const all = [...blocks.children];
    const several = all.length > 1;
    all.forEach((block, index) => {
      ["mt-2", "border", "rounded", "p-2"].forEach((name) => block.classList.toggle(name, several));
      block.querySelector("[data-several]").hidden = !several;
      block.querySelector("[data-remove]").hidden = !several;
      block.querySelector("[data-number]").textContent = index + 1;
      const none = block.querySelector("input[value=none]");
      const label = block.querySelector(`label[for="${none.id}"]`);
      label.hidden = several && !none.checked;
      none.hidden = none.disabled = label.hidden;
      // The first of the buttons that show
      label.nextElementSibling.nextElementSibling.classList.toggle("rounded-start", label.hidden);
    });
    document.getElementById("before-order").hidden = !several;
    add.hidden = !several && all[0].querySelector("input[value=none]").checked;
  }

  function changed() {
    blocks.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function append() {
    last += 1;
    const block = another.cloneNode(true).firstElementChild;
    [block, ...block.querySelectorAll("*")].forEach((el) => {
      ["name", "id", "for", "aria-labelledby", "data-show-when"].forEach((attribute) => {
        const value = el.getAttribute(attribute);
        if (value) el.setAttribute(attribute, value.replace(/([_-])0(?= |=|$)/g, `$1${last}`));
      });
    });
    blocks.append(block);
    return block;
  }

  add.querySelector("button").addEventListener("click", () => {
    const block = append();
    changed();
    block.querySelector("input:checked").focus();
  });

  // In the block that has nothing yet, or in a new one after the others
  blocks.closest("form").addEventListener("add-before", (event) => {
    const { fields, focus } = event.detail;
    const first = blocks.firstElementChild;
    const block = blocks.children.length === 1 && first.querySelector("input[value=none]").checked
      ? first : append();
    const inputs = [...block.querySelectorAll("[name]")];
    const named = (name) => inputs.filter((input) => input.name.replace(/_\d+$/, "") === name);
    Object.entries(fields).forEach(([name, value]) => named(name).forEach((input) => {
      if (input.type === "radio") input.checked = input.value === value;
      else input.value = value;
    }));
    blocks.closest(".card").hidden = false;
    changed();
    ((focus && named(focus)[0]) || block.querySelector("input:checked")).focus();
  });

  blocks.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (!button) return;
    const block = button.closest("[data-before]");
    const next = block.nextElementSibling || block.previousElementSibling;
    block.remove();
    changed();
    next.querySelector("input:checked").focus();
  });

  blocks.addEventListener("change", show);
  show();
})();
