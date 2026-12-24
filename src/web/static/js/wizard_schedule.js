/* The schedule step of the setup wizard: the quick presets, and what a cron expression means. */
(function () {
  "use strict";

  const input = document.getElementById("cron-input");
  const description = document.getElementById("cron-description");
  const MEANINGS = {
    "0 2 * * *": _("Every day at 02:00"),
    "0 3 * * 0": _("Every Sunday at 03:00"),
    "0 4 1 * *": _("1st of every month at 04:00"),
    "0 */6 * * *": _("Every 6 hours"),
  };

  function describe() {
    description.textContent = MEANINGS[input.value.trim()] || _("Custom schedule");
  }

  input.addEventListener("input", describe);
  document.querySelectorAll("[data-cron]").forEach((button) => {
    button.addEventListener("click", () => { input.value = button.dataset.cron; describe(); });
  });
  describe();
})();
