// A link to a folded card, such as #compare, opens it.
(function () {
  function openLinked() {
    const card = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
    if (card && card.matches("details.folded")) card.open = true;
  }
  window.addEventListener("hashchange", openLinked);
  openLinked();
})();
