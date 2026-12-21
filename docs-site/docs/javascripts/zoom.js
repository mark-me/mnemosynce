/* Zoom in on a screenshot of the web UI in the user guide: a click, or Enter
   or Space on one that has focus, shows it as large as the window allows, over
   the page. A click anywhere or Escape closes it again. Wired up on the
   document, so it also works on pages the theme's instant navigation loads. */
(function () {
  var SELECTOR = ".md-typeset img.screenshot";
  var dialog;

  function zoomer() {
    if (dialog && document.body.contains(dialog)) return dialog;
    dialog = document.createElement("dialog");
    dialog.className = "screenshot-zoom";
    dialog.setAttribute("aria-label", "Screenshot, enlarged");
    dialog.appendChild(document.createElement("img"));
    dialog.addEventListener("click", function () { dialog.close(); });
    document.body.appendChild(dialog);
    return dialog;
  }

  function zoom(img) {
    var d = zoomer();
    var big = d.querySelector("img");
    big.src = img.currentSrc || img.src;
    big.alt = img.alt;
    d.showModal();
  }

  // Each screenshot can be reached with the keyboard and says what it does
  function prepare() {
    document.querySelectorAll(SELECTOR).forEach(function (img) {
      img.tabIndex = 0;
      img.setAttribute("role", "button");
      img.title = "Enlarge";
    });
  }

  document.addEventListener("click", function (event) {
    var img = event.target.closest && event.target.closest(SELECTOR);
    if (img) zoom(img);
  });
  document.addEventListener("keydown", function (event) {
    var img = event.target.closest && event.target.closest(SELECTOR);
    if (img && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      zoom(img);
    }
  });
  // Instant navigation replaces the page's content without loading it again
  if (window.document$) {
    window.document$.subscribe(prepare);
  } else {
    document.addEventListener("DOMContentLoaded", prepare);
  }
})();
