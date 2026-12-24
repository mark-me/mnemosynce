// The chart of the snapshots: the browser remembers whether it was open, and
// the figures of a bar show on hover, keyboard focus and touch. Their text
// comes from the page and is shown as text, not as HTML.
(function () {
  const KEY = "snapshot-chart-open";
  const chart = document.getElementById("snapshot-chart");

  // A browser that blocks its storage starts with the chart closed
  try { chart.open = localStorage.getItem(KEY) === "1"; } catch (e) { /* closed */ }
  chart.addEventListener("toggle", function () {
    try { localStorage.setItem(KEY, chart.open ? "1" : "0"); } catch (e) { /* not kept */ }
  });

  chart.querySelectorAll("[data-details]").forEach(function (row) {
    new bootstrap.Tooltip(row, {
      title: row.dataset.details,
      customClass: "snapshot-chart-tooltip",
      trigger: "hover focus",
    });
  });
})();
