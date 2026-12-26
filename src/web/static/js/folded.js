// A link to a folded card, such as #compare, or to something in one opens it.
(function () {
  function openLinked() {
    const linked = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
    const card = linked && linked.closest("details.folded");
    if (!card || card.open) return;
    card.open = true;
    if (linked !== card) linked.scrollIntoView();
  }
  window.addEventListener("hashchange", openLinked);
  openLinked();
})();
