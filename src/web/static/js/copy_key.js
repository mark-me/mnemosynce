/* A button with data-copy copies the field with that id, such as a public key. */
document.querySelectorAll("[data-copy]").forEach((button) => {
  button.addEventListener("click", async () => {
    const field = document.getElementById(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(field.value);
    } catch {
      field.select();
      document.execCommand("copy");
      return;
    }
    announce(_("Copied to the clipboard."));
    const icon = button.innerHTML;
    button.innerHTML = '<i class="bi bi-check" aria-hidden="true"></i>';
    button.classList.replace("btn-outline-secondary", "btn-success");
    setTimeout(() => {
      button.innerHTML = icon;
      button.classList.replace("btn-success", "btn-outline-secondary");
    }, 1800);
  });
});
