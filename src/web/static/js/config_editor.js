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
    extraKeys: {
      Tab:         cm => cm.execCommand("indentMore"),
      "Shift-Tab": cm => cm.execCommand("indentLess"),
    },
  });
  textarea.classList.add("d-none");

  // Keep CodeMirror theme in sync when the user toggles dark/light
  new MutationObserver(() => {
    editor.setOption("theme", isDark() ? "material-darker" : "default");
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-bs-theme"] });

  editor.on("change", () => { textarea.value = editor.getValue(); });
  let savedValue = editor.getValue();
  editor.on("change", () => {
    const dirty = editor.getValue() !== savedValue;
    status.textContent = dirty ? "Unsaved changes" : "";
    status.className   = dirty ? "ms-auto text-warning small" : "ms-auto text-secondary small";
  });
  form.addEventListener("submit", () => {
    savedValue = editor.getValue();
  });
})();
