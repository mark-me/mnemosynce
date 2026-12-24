// The chart of the snapshots: the browser remembers whether it was open, and
// a11y.js shows the figures of a bar, on hover, keyboard focus and touch.
(function () {
  const KEY = "snapshot-chart-open";
  const chart = document.getElementById("snapshot-chart");

  // A browser that blocks its storage starts with the chart closed
  try { chart.open = localStorage.getItem(KEY) === "1"; } catch (e) { /* closed */ }
  chart.addEventListener("toggle", function () {
    try { localStorage.setItem(KEY, chart.open ? "1" : "0"); } catch (e) { /* not kept */ }
  });
})();
