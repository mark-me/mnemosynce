/* The texts of the scripts in the language of the page.
 *
 * _(text, values) gives the translation of an English text, with the values in the place of
 * %(name)s; ngettext(one, more, n, values) the one that fits the number n, which is in the
 * text as %(num)s. A text without a translation stays English. num(n, decimals) writes a
 * number as is usual in the language. web/i18n.py puts the translations in the page; the names are the
 * ones translations/update.py looks for.
 */
(function (root) {
  "use strict";

  const { texts = {}, forms = [] } = JSON.parse(document.getElementById("script-texts").textContent);
  const lang = document.documentElement.lang;

  function fill(text, values) {
    return text.replace(/%\((\w+)\)s/g, (all, name) => (name in values ? String(values[name]) : all));
  }

  root.num = (n, decimals = 0) => n.toLocaleString(lang,
    { minimumFractionDigits: decimals, maximumFractionDigits: decimals });

  root._ = (text, values = {}) => fill(texts[text] || text, values);

  root.ngettext = function (one, more, n, values = {}) {
    const translated = texts[one];
    const text = translated ? translated[forms[n < 200 ? n : 100 + (n % 100)]] : (n === 1 ? one : more);
    return fill(text, { num: root.num(n), ...values });
  };
})(window);
