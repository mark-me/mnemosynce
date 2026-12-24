/* What cannot be undone asks first: a form, or a button that sends one, with the question in
 * data-confirm. */
document.addEventListener("submit", (event) => {
  const question = event.submitter?.dataset.confirm || event.target.dataset.confirm;
  if (question && !confirm(question)) event.preventDefault();
});
