/* The remote store's section on the SSH keys page and in the setup wizard:
 * Trust host key, Install it (with the store's password, once) and Test, each
 * through the Connections page's own endpoints, so the test is the sync's:
 * a login with its SSH settings, and a look at the folder. Everything from
 * the server goes into the page as text.
 */
(function () {
  "use strict";

  const box = document.querySelector("[data-remote-store]");
  if (!box) return;
  const results = box.closest(".card-body").querySelector("[data-results]");
  const { user, host, path, key } = box.dataset;

  function line(ok, label, detail) {
    const li = document.createElement("li");
    const icon = document.createElement("i");
    icon.className = `bi ${ok ? "bi-check-circle-fill text-success" : "bi-x-circle-fill text-danger"} me-1`;
    const said = document.createElement("span");
    said.className = "visually-hidden";
    said.textContent = `${ok ? _("Passed:") : _("Failed:")} `;
    li.append(icon, said, label);
    if (detail) {
      const span = document.createElement("span");
      span.className = "text-body-secondary";
      span.textContent = ` — ${detail}`;
      li.append(span);
    }
    results.append(li);
    announce(results.textContent);
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    return response.json();
  }

  const actions = {
    async trust() {
      const data = await post(box.dataset.trustUrl, { host });
      line(data.success, _("Trust host key"), data.detail);
    },
    async install() {
      const field = box.querySelector("[data-password]");
      const password = field.value;
      field.value = "";
      if (!password) { line(false, _("Install it"), _("Enter the store's password first.")); return; }
      const data = await post(box.dataset.installUrl, { user, host, key, password });
      line(data.success, _("Install it"), data.detail);
    },
    async test() {
      const data = await post(box.dataset.testUrl, { user, host, path });
      (data.steps || []).forEach((step) => line(step.ok, step.label, step.detail));
      if (data.error) line(false, _("Test"), data.error);
    },
  };

  box.querySelectorAll("[data-action]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      results.replaceChildren();
      try {
        await actions[button.dataset.action]();
      } catch (err) {
        line(false, button.textContent.trim(), _("The request failed."));
      } finally {
        button.disabled = false;
        refocus(button);
      }
    });
  });
})();
