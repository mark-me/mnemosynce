// The configuration editor, on the configuration page and in the setup wizard: CodeMirror
// over the text box that holds backup_config.yml. The text box stays visible until the
// editor is there, so the configuration can always be edited, also when CodeMirror does
// not load or run.
(function () {
  const textarea = document.getElementById("raw-yaml-input");
  const host     = document.getElementById("codemirror-host");
  const form     = document.getElementById("editor-form");
  const status   = document.getElementById("lint-status");
  if (!textarea || !host || typeof CodeMirror === "undefined") return;

  // Tab indents, so the keyboard needs another way out (WCAG 2.1.2): after
  // Escape, Tab goes on to the next field, until the editor has the focus again
  const TAB_INDENTS = {
    Tab:         cm => cm.execCommand("indentMore"),
    "Shift-Tab": cm => cm.execCommand("indentLess"),
    Esc:         cm => cm.setOption("extraKeys", { Tab: false, "Shift-Tab": false }),
  };

  // Match CodeMirror theme to the current Bootstrap theme
  const isDark = () => document.documentElement.getAttribute("data-bs-theme") === "dark";

  const editor = CodeMirror(host, {
    value: textarea.value,
    mode: "yaml",
    theme: isDark() ? "material-darker" : "default",
    lineNumbers: true,
    matchBrackets: true,
    autoCloseBrackets: true,
    styleActiveLine: true,
    indentUnit: 2,
    tabSize: 2,
    indentWithTabs: false,
    extraKeys: TAB_INDENTS,
    screenReaderLabel: textarea.getAttribute("aria-label"),
  });
  editor.on("blur", cm => cm.setOption("extraKeys", TAB_INDENTS));
  const keys = document.getElementById("editor-keys");
  keys.hidden = false;
  editor.getInputField().setAttribute("aria-describedby", keys.id);
  textarea.classList.add("d-none");

  // ?line=12 opens the editor at that line, such as the one with a mistake
  const line = Number(new URLSearchParams(location.search).get("line"));
  if (Number.isInteger(line) && line > 0) {
    editor.focus();
    editor.setCursor(line - 1, 0);
    editor.scrollIntoView(null, 100);
  }

  // Keep CodeMirror theme in sync when the user toggles dark/light
  new MutationObserver(() => {
    editor.setOption("theme", isDark() ? "material-darker" : "default");
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-bs-theme"] });

  editor.on("change", () => { textarea.value = editor.getValue(); });
  let savedValue = editor.getValue();
  const next = document.getElementById("next-btn");
  const GREY_TO_FILLED = ["btn-outline-secondary", "btn-primary"];
  const FILLED_TO_GREY = ["btn-primary", "btn-outline-secondary"];
  editor.on("change", () => {
    const dirty = editor.getValue() !== savedValue;
    status.textContent = dirty ? _("Unsaved changes") : "";
    status.className   = dirty ? "ms-auto text-warning small" : "ms-auto text-secondary small";
    // In the setup wizard the main button goes on, but saves first what is not saved yet
    if (next) {
      next.classList.replace(...(dirty ? FILLED_TO_GREY : GREY_TO_FILLED));
      form.querySelector("button[type=submit]").classList.replace(
        ...(dirty ? GREY_TO_FILLED : FILLED_TO_GREY));
    }
  });
  form.addEventListener("submit", () => {
    savedValue = editor.getValue();
  });
})();
