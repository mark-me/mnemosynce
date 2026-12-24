// Loaded before a script of the web UI that a test runs in Node: the texts of an English page,
// as base.html gives them to i18n.js.
globalThis.window = globalThis;
globalThis.document = {
  documentElement: { lang: "en" },
  getElementById: () => ({ textContent: "{}" }),
};
require("../../src/web/static/js/i18n.js");
