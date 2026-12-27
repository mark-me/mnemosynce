"""Whether everyone can use the web UI: WCAG 2.2, level AA, as far as a program can tell.

Opens every page of the app in a headless Chromium, on the demo data of the screenshots
(``docs-site/screenshots.py --serve``), and checks in the light and the dark theme:

- the page with axe-core (``tests/axe``), on a desktop and on a phone;
- that nothing on it runs off a narrow screen;
- that the keyboard gets everywhere and out again, and shows where it is;
- that what shows on hover can be reached with the keyboard and by touch.

It then does with the keyboard alone what the design asks for: setting up, starting a
backup, finding a file and restoring it. What starts a run is caught before it reaches the
app. A program finds only part of the problems: see "Checking accessibility" in the
developer guide for what to try by hand.

It needs Playwright with its Chromium and ``unshare``, and is skipped without them; with
``MNEMOSYNCE_ACCESSIBILITY_REQUIRED=1`` it fails instead.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
AXE = REPO / "tests" / "axe" / "axe.min.js"
REQUIRED = os.environ.get("MNEMOSYNCE_ACCESSIBILITY_REQUIRED") == "1"
LEVEL_AA = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
# Of axe's advice beyond WCAG: a page tells what it is, and its parts are named
ADVICE = ["page-has-heading-one", "heading-order", "empty-table-header", "region"]
DESKTOP = {"width": 1100, "height": 760}
STILL = "*{transition:none!important;animation:none!important;scroll-behavior:auto!important}"
PHONE = {"width": 320, "height": 640}     # the width of WCAG's reflow (1.4.10)

DOCS = "/snapshots/documents/"
# Every page: its name, its address and the endpoint that serves it. A name the demo knows
# (the screenshots') puts the app in the state that page shows, such as a running backup.
PAGES = {
    "home": ("/", "main.index"),
    "dashboard": ("/dashboard/", "dashboard.index"),
    "store-refused": ("/dashboard/", "dashboard.index"),
    "source-empty": ("/dashboard/", "dashboard.index"),
    "activity": ("/activity/", "activity.index"),
    "activity-idle": ("/activity/", "activity.index"),
    "history-of-a-task": ("/activity/?task=documents", "activity.index"),
    "space": ("/dashboard/space/nextcloud", "dashboard.space"),
    "space-large": ("/dashboard/space/nextcloud", "dashboard.space"),
    "space-remote": ("/dashboard/space/nextcloud?store=remote", "dashboard.space"),
    "snapshot-tasks": ("/snapshots/", "snapshots.index"),
    "snapshots": (DOCS, "snapshots.task"),
    "found": ("/snapshots/photos/?q=garden", "snapshots.task"),
    "browse": (DOCS + "2027-03-14/", "snapshots.browse"),
    "snapshots-remote": (DOCS + "remote/", "remote_snapshots.task"),
    "browse-remote": (DOCS + "remote/2027-03-14/?path=taxes/2026", "remote_snapshots.browse"),
    "restore-remote": (DOCS + "remote/2027-03-14/restore?path=taxes/2026",
                       "remote_snapshots.restore"),
    "changes": (DOCS + "compare?old=2027-03-08&new=2027-03-15", "snapshots.compare"),
    "restore": (DOCS + "2027-03-14/restore?path=taxes/2026", "snapshots.restore"),
    "pin": (DOCS + "2027-03-15/pin", "snapshots.pin"),
    "pinned": (DOCS + "2027-03-10/pin", "snapshots.pin"),
    "check": ("/snapshots/nextcloud/checks/1", "snapshots.check_result"),
    "trial": ("/trials/1", "trials.result"),
    "trial-failed": ("/dashboard/", "dashboard.index"),
    "editor": ("/config/", "config_editor.editor"),
    "config-history": ("/config/history/", "config_editor.history_list"),
    "config-version": (None, "config_editor.history_version"),
    "general": ("/general/", "general.index"),
    "tasks": ("/tasks/", "tasks.index"),
    "tasks-found": ("/tasks/", "tasks.index"),
    "task-new": ("/tasks/new", "tasks.new"),
    "task-form": ("/tasks/nextcloud/edit", "tasks.edit"),
    "task-found": ("/tasks/photos/edit", "tasks.edit"),
    "task-delete": ("/tasks/photos/delete", "tasks.delete"),
    "schedule": ("/schedule/", "schedule.index"),
    "machines": ("/machines/", "machines.index"),
    "transfer": ("/transfer/", "transfer.index"),
    "copy-choose": ("/transfer/", "transfer.index"),
    "copy-none": ("/dashboard/", "dashboard.index"),
    "import": (None, "transfer.import_review"),
    "wizard-stores": ("/setup/stores", "setup.step_stores"),
    "wizard-task": ("/setup/tasks", "setup.step_tasks"),
    "wizard-tasks": ("/setup/tasks", "setup.step_tasks"),
    "wizard-task-new": ("/setup/tasks/new", "setup.new_task"),
    "wizard-task-edit": ("/setup/tasks/nextcloud/edit", "setup.edit_task"),
    "wizard-config": ("/setup/config", "setup.step_config"),
    "wizard-machines": ("/setup/machines", "setup.step_machines"),
    "wizard-found": ("/setup/machines", "setup.step_machines"),
    "wizard-schedule": ("/setup/schedule", "setup.step_schedule"),
    "login": ("/login", "auth.login"),
}
# Addresses that show no page of their own: data, a download, or another page
NO_PAGE = {
    "static", "health.health", "health.backups", "help.home", "help.page",
    "progress.index", "progress.state_json", "progress.stream", "dashboard.history",
    "activity.history", "schedule.status", "snapshots.download",
    "remote_snapshots.download",
    "snapshots.find", "snapshots.compare_changes", "config_editor.history_open", "setup.index",
    "ssh_keys.index", "connections.index", "setup.old_steps",
}

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def test_every_page_is_on_the_list(app):
    """A new page is checked too: it goes into PAGES, or into NO_PAGE when it shows none."""
    served = {rule.endpoint for rule in app.url_map.iter_rules() if "GET" in rule.methods}
    listed = {endpoint for _, endpoint in PAGES.values()}
    assert served - listed - NO_PAGE == set()
    assert (listed | NO_PAGE) - served == set()


# --- the app and the browser --------------------------------------------------


def _missing(what: str):
    if REQUIRED:
        pytest.fail(f"The accessibility test needs {what}")
    pytest.skip(f"needs {what}")


class Demo:
    """The demo app of the screenshots, in a process of its own."""

    def __init__(self):
        self.process = subprocess.Popen(
            [sys.executable, str(REPO / "docs-site" / "screenshots.py"), "--serve"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        line = self.process.stdout.readline()
        if not line:
            _missing("the demo app, in a namespace of its own (unshare)")
        self.__dict__.update(json.loads(line))

    def state(self, name: str) -> None:
        """Put the app in the state of the page *name*, or in the usual one."""
        self.process.stdin.write((name if name in self.pages else "") + "\n")
        self.process.stdin.flush()
        assert self.process.stdout.readline() == "ok\n"

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(timeout=20)


@pytest.fixture(scope="module")
def demo():
    if sync_playwright is None:
        _missing("Playwright (uv run --extra screenshots)")
    if not shutil.which("unshare"):
        _missing("unshare")
    demo = Demo()
    yield demo
    demo.close()


@pytest.fixture(scope="module")
def chromium(demo):
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:
            _missing(f"Playwright's Chromium: {exc}")
        yield browser
        browser.close()


@pytest.fixture(scope="module", params=["light", "dark"])
def page(request, demo, chromium):
    """A browser window, logged in, in one of the themes."""
    context = chromium.new_context(viewport=DESKTOP, color_scheme=request.param,
                                   timezone_id=demo.zone, locale="en-GB")
    context.set_default_timeout(15_000)
    page = context.new_page()
    page.clock.install(time=datetime.fromisoformat(demo.now))
    page.goto(demo.base + "/login")
    page.fill("input[name=username]", demo.login[0])
    page.fill("input[name=password]", demo.login[1])
    page.click("main button[type=submit]")
    yield page
    context.close()


def _open(page, demo, name: str) -> None:
    """Open the page *name*, with all it can fold out open."""
    demo.state(name)
    page.set_viewport_size(DESKTOP)
    url = PAGES[name][0]
    if name == "config-version":
        page.goto(demo.base + "/config/history/")
        url = page.locator("a[href*='/config/history/2']").first.get_attribute("href")
    if name == "import":
        page.goto(demo.base + "/transfer/")
        page.fill("#export-password", "a long demo password")
        page.fill("#export-password-again", "a long demo password")
        with page.expect_download() as download:
            page.click("#export button[type=submit]")
        page.set_input_files("#import-file", {"name": "demo.export", "buffer":
                             Path(download.value.path()).read_bytes(),
                             "mimeType": "application/octet-stream"})
        page.fill("#import-password", "a long demo password")
        with page.expect_navigation():
            page.click("#import button[type=submit]")
        assert page.locator("#manifest").count(), page.content()[:500]
    else:
        response = page.goto(demo.base + url)
        assert response.status == 200
    if name == "changes":
        page.wait_for_selector("#compare-result:not([hidden])")
    if name.endswith("-remote") and name != "space-remote":
        page.wait_for_selector("#remote-part [data-title]")
    if name == "found":
        page.wait_for_selector("#found tbody tr")
        page.wait_for_selector("#find-stop", state="hidden")
    # The task form looks for databases when it opens, and shows "Look again" once it has: a
    # button that comes while Tab goes through the page would be one it passed by
    page.wait_for_function("""() => {
      const box = document.getElementById('found-in-source');
      return !box || box.hidden || !box.querySelector('[data-look-again]').hidden;
    }""")
    page.add_style_tag(content=STILL)
    page.evaluate("""() => {
      document.querySelectorAll('details').forEach(d => { d.open = true; });
      document.querySelectorAll('.collapse:not(.navbar-collapse)').forEach(
        c => c.classList.add('show'));
    }""")


# --- each page ----------------------------------------------------------------


def _axe(page) -> list[str]:
    """What axe-core finds, one line per element."""
    if not page.evaluate("() => 'axe' in window"):
        page.evaluate(AXE.read_text(encoding="utf-8"))
    found = page.evaluate("""async ([level, advice]) => {
      const run = options => axe.run(document, {...options, resultTypes: ['violations']});
      const results = [...(await run({runOnly: {type: 'tag', values: level}})).violations,
                       ...(await run({runOnly: {type: 'rule', values: advice}})).violations];
      return results.flatMap(v => v.nodes.map(n => [v.id, n.target.join(' '),
        [...n.any, ...n.all, ...n.none].map(c => c.message).join('; '), n.html.slice(0, 160)]));
    }""", [LEVEL_AA, ADVICE])
    # CodeMirror's scrolling part is reached through its text field, which axe does not see
    return [": ".join(f) for f in found
            if not (f[0] == "scrollable-region-focusable" and "CodeMirror" in f[1])]


# Each stop of the Tab key: what has the focus, and whether that can be seen
FOCUS = """() => {
  const el = document.activeElement;
  if (!el || el === document.body) return null;
  const shown = el.closest('.CodeMirror')
    || (el.matches('.btn-check') ? el.nextElementSibling : el);
  const style = getComputedStyle(shown), box = shown.getBoundingClientRect();
  el.dataset.stop ||= String(document.querySelectorAll('[data-stop]').length + 1);
  return {stop: el.dataset.stop, html: el.outerHTML.slice(0, 160),
          ring: style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2,
          seen: box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < innerHeight};
}"""
# What can take the focus and shows, but was not a stop. Of a group of radio buttons one is.
MISSED = """() => [...document.querySelectorAll(
    'a[href], button, input, select, textarea, summary, [tabindex="0"]')]
  .filter(el => !el.disabled && el.tabIndex >= 0 && el.checkVisibility({visibilityProperty: true})
          && !el.closest('.CodeMirror') && !el.dataset.stop
          && !(el.type === 'radio' && document.querySelector(`[name="${el.name}"][data-stop]`)))
  .map(el => el.outerHTML.slice(0, 160))"""


def _leave_the_editor(page) -> None:
    """In the configuration editor Tab indents: Escape lets the next Tab go on."""
    if page.evaluate("() => !!document.activeElement.closest('.CodeMirror')"):
        page.keyboard.press("Escape")


def _walk(page) -> list[str]:
    """Go through the page with Tab, and tell what is wrong."""
    wrong, stops, last = [], set(), None
    page.evaluate("() => { document.body.tabIndex = -1; document.body.focus(); scrollTo(0, 0); }")
    for _ in range(600):
        page.keyboard.press("Tab")
        at = page.evaluate(FOCUS)
        if at and at["stop"] == last and 'type="time"' in at["html"]:
            continue                                 # its hours, minutes and half of the day
        last = at and at["stop"]
        if at is None or at["stop"] in stops:
            if at and at["stop"] != "1":
                wrong.append(f"The keyboard is stuck at {at['html']}")
            break
        stops.add(at["stop"])
        if not at["ring"]:
            wrong.append(f"The focus does not show on {at['html']}")
        if not at["seen"]:
            wrong.append(f"Out of sight with the focus: {at['html']}")
        _leave_the_editor(page)
    else:
        wrong.append("Tab does not come to an end")
    return wrong + [f"Tab passes by {html}" for html in page.evaluate(MISSED)]


@pytest.mark.accessibility
@pytest.mark.parametrize("name", [n for n in PAGES if n != "login"])
def test_page(page, demo, name):
    _open(page, demo, name)
    try:
        wrong = _axe(page)
        # What shows on hover is also on something the keyboard and a touch reach
        wrong += page.evaluate("""() => [...document.querySelectorAll('[title], [data-details]')]
          .filter(el => el.checkVisibility() && el.tabIndex < 0)
          .map(el => `Only on hover: ${el.outerHTML.slice(0, 160)}`)""")
        # An icon is a letter of a font, which a screen reader may try to read
        wrong += page.evaluate("""() => [...document.querySelectorAll('i.bi:not([aria-hidden])')]
          .map(el => `An icon a screen reader may read: ${el.outerHTML}`)""")
        wrong += _walk(page)
        page.set_viewport_size(PHONE)
        wide = page.evaluate("() => document.documentElement.scrollWidth - innerWidth")
        if wide > 0:
            wrong.append(f"{wide} pixels wider than a phone: " + str(page.evaluate("""() =>
              [...document.querySelectorAll('main *')].filter(
                el => el.getBoundingClientRect().right > innerWidth + 1
                  && !el.closest('.table-responsive, .CodeMirror, pre'))
              .slice(0, 3).map(el => el.outerHTML.slice(0, 120))""")))
        wrong += [f"On a phone: {w}" for w in _axe(page)]
        assert not wrong, "\n" + "\n".join(dict.fromkeys(wrong))
    finally:
        demo.state("")


def _long_words_on_the_schedule_page(page, demo) -> list[str]:
    """Whether a long name and a long cron expression make the table wider than a phone."""
    demo.state("schedule")
    page.goto(demo.base + PAGES["schedule"][0])
    wide = page.evaluate("""() => {
      const row = document.querySelector('#task-schedules tbody tr');
      row.querySelector('td').textContent = 'a_long_name_for_a_task_without_a_space';
      row.querySelector('code').textContent = '30 2,14 1-7,15-21 * mon-fri';
      return document.documentElement.scrollWidth - innerWidth;
    }""")
    return [f"schedule with long words: {wide} pixels wider than a phone"] if wide > 0 else []


def _buttons_of_a_task(page, demo) -> list[str]:
    """Whether the buttons of a task on the dashboard stay in sight, next to a long name: its
    table scrolls, so the page itself does not get wider."""
    demo.state("dashboard")
    page.goto(demo.base + PAGES["dashboard"][0])
    right = page.evaluate("""() => {
      const row = document.querySelector('tr[data-task]');
      row.querySelector('td').firstChild.textContent = 'a_long_name_for_a_task_without_a_space';
      return row.querySelector('td:last-child a:last-child').getBoundingClientRect().right;
    }""")
    return [f"dashboard: the buttons of a task end at {right}"] if right > PHONE["width"] else []


@pytest.mark.accessibility
def test_every_page_in_dutch(chromium, demo):
    """In another language too a page fits a phone, where its longer words may not, and the
    choice of the language works."""
    context = chromium.new_context(viewport=PHONE, timezone_id=demo.zone, locale="en-GB")
    page = context.new_page()
    page.goto(demo.base + "/login")
    page.click(".navbar-toggler")
    page.click("#language > button")
    page.click("#language button[lang=nl]")
    page.wait_for_selector("html[lang=nl]")
    page.fill("input[name=username]", demo.login[0])
    page.fill("input[name=password]", demo.login[1])
    page.click("main button[type=submit]")
    page.wait_for_url(re.compile("/(dashboard/)?$"))
    wrong = []
    for name, (url, _) in PAGES.items():
        if url is None or name == "login":
            continue
        demo.state(name)
        page.goto(demo.base + url)
        assert page.evaluate("() => document.documentElement.lang") == "nl", name
        wide = page.evaluate("() => document.documentElement.scrollWidth - innerWidth")
        if wide > 0:
            wrong.append(f"{name}: {wide} pixels wider than a phone")
    wrong += _long_words_on_the_schedule_page(page, demo) + _buttons_of_a_task(page, demo)
    # The menu stays on one line of a small window, also with the dot of a running backup and
    # with a wide font, as each system has its own
    demo.state("activity")
    page.goto(demo.base + PAGES["activity"][0])
    page.add_style_tag(content="body { font-family: 'DejaVu Sans', Verdana !important; }")
    heights = {}
    for width in (1400, 1199, 1100, 992):
        page.set_viewport_size({"width": width, "height": 700})
        page.wait_for_selector("#nav-run-dot:visible")
        heights[width] = page.evaluate("() => document.querySelector('nav').offsetHeight")
    if len(set(heights.values())) > 1:
        wrong.append(f"the menu is on more lines: {heights}")
    demo.state("")
    context.close()
    assert wrong == []


@pytest.mark.accessibility
def test_the_login_page(chromium, demo):
    for theme in ("light", "dark"):
        page = chromium.new_page(color_scheme=theme, viewport=DESKTOP)
        page.goto(demo.base + "/login")
        page.add_style_tag(content=STILL)
        assert _axe(page) + _walk(page) == []
        page.fill("input[name=username]", "admin")
        page.fill("input[name=password]", "wrong")
        page.keyboard.press("Enter")
        page.wait_for_selector(".alert")
        page.add_style_tag(content=STILL)
        assert _axe(page) == []
        page.close()


@pytest.mark.accessibility
def test_the_colours_of_every_state(page, demo):
    """Badges, messages and texts in each colour the pages use, also those the demo data
    does not show, such as a step that failed."""
    page.goto(demo.base + "/dashboard/")
    page.add_style_tag(content=STILL)
    web = REPO / "src" / "web"
    source = "".join(p.read_text(encoding="utf-8") for p in [
        *(web / "templates" / "web").glob("*.html"), *(web / "static" / "js").glob("*.js")])
    texts = sorted(set(re.findall(r"\btext-(?:body-secondary|primary|secondary|success|danger|"
                                  r"warning|info)\b", source)))
    badges = sorted(set(re.findall(
        r"\b(?:text-bg-light border|text-bg-\w+|bg-warning text-dark|"
        r"bg-(?:primary|success|danger|secondary)|rule-(?!none)\w+)\b", source)))
    assert len(texts) >= 6 and len(badges) >= 10
    page.evaluate("""([texts, badges]) => {
      const all = texts.map(c => `<p class="${c}">Text <a href="#x">link</a> <code>code</code></p>`)
        .join('') + badges.map(b => `<span class="badge ${b}">${b}</span>`).join(' ');
      document.querySelector('main').innerHTML = `<h1>Colours</h1><div>${all}</div>
        <div class="card"><div class="card-header">${all}</div>
          <div class="card-body">${all}</div></div>
        <table class="table"><tbody><tr class="table-danger"><td>${all}</td></tr></tbody></table>`
        + ['success', 'danger', 'warning', 'info', 'secondary'].map(a =>
          `<div class="alert alert-${a}"><p>Text <a class="alert-link" href="#x">link</a>
           <code>code</code></p>
           <button class="btn btn-sm btn-outline-secondary">Do it</button>
           <button class="btn btn-sm btn-warning">Go on</button></div>`).join('')
        + ['primary', 'danger', 'warning'].map(b =>
          `<button class="btn btn-${b}">${b}</button>`).join(' ')
        + ['secondary', 'danger'].map(b =>
          `<button class="btn btn-outline-${b}">${b}</button>`).join(' ');
    }""", [texts, badges])
    wrong = [w for w in _axe(page) if w.startswith("color-contrast")]
    assert not wrong, "\n" + "\n".join(wrong)


# --- hints, and what a screen reader hears ------------------------------------


@pytest.mark.accessibility
def test_a_hint_shows_with_the_keyboard_and_by_touch(chromium, page, demo):
    _open(page, demo, "space")
    hint = page.locator(".hint").first
    text = hint.get_attribute("title")
    tip = page.locator("#hint-tip")
    page.keyboard.press("Tab")
    while not page.evaluate("() => document.activeElement.matches('.hint')"):
        page.keyboard.press("Tab")
    assert tip.inner_text() == text
    assert hint.get_attribute("aria-describedby") == "hint-tip"
    page.keyboard.press("Escape")
    assert tip.is_hidden() and hint.get_attribute("title") == text
    page.evaluate("() => document.activeElement.blur()")
    hint.hover()
    tip.hover()                      # it stays while the pointer is on it
    page.clock.run_for(1000)
    assert tip.is_visible()
    page.mouse.move(0, 0)
    page.clock.run_for(1000)
    assert tip.is_hidden()

    phone = chromium.new_context(viewport=PHONE, has_touch=True, is_mobile=True,
                                 storage_state=page.context.storage_state())
    touch = phone.new_page()
    touch.goto(demo.base + PAGES["space"][0])
    touch.locator(".hint").first.tap()
    assert touch.locator("#hint-tip").inner_text() == text
    phone.close()


@pytest.mark.accessibility
@pytest.mark.parametrize("name", ["dashboard", "activity"])
def test_a_screen_reader_hears_the_steps_not_the_log(page, demo, name):
    demo.state("activity")
    try:
        page.goto(demo.base + PAGES[name][0])
        said = page.locator("#announcer")
        page.wait_for_function("() => document.getElementById('announcer').textContent")
        assert said.inner_text() == "Backup running: documents, task 2 of 4, sync"
        page.evaluate("""() => {
          window.changes = 0;
          new MutationObserver(all => { window.changes += all.length; }).observe(
            document.getElementById('announcer'),
            {childList: true, characterData: true, subtree: true});
        }""")
        page.clock.run_for(10_000)
        assert page.evaluate("() => window.changes") == 0
        live = page.evaluate("""() => [...document.querySelectorAll(
          '[aria-live], [role=status], [role=log]')].map(el => el.id)""")
        assert live == ["announcer"]
    finally:
        demo.state("")


# --- with the keyboard alone --------------------------------------------------


def _tab_to(page, selector: str) -> None:
    for _ in range(400):
        page.keyboard.press("Tab")
        if page.evaluate("s => document.activeElement.matches(s)", selector):
            return
        _leave_the_editor(page)
    pytest.fail(f"Tab does not reach {selector}")


def _caught(page, path: str) -> list:
    """The forms sent to an address that ends in *path*, kept from the app."""
    sent = []

    def catch(route):
        sent.append(route.request.post_data)
        route.fulfill(status=200, content_type="text/html", body="<h1>Caught</h1>")

    page.route(re.compile(re.escape(path) + r"(\?.*)?$"), catch)
    return sent


@pytest.mark.accessibility
def test_start_a_backup_with_the_keyboard(page, demo):
    sent = _caught(page, "/schedule/run-now")
    page.goto(demo.base + "/dashboard/")
    _tab_to(page, "[aria-label='Start photos now']")
    page.keyboard.press("Enter")
    page.wait_for_selector("h1:text('Caught')")
    assert len(sent) == 1 and "task=photos" in sent[0]
    page.unroute_all()


@pytest.mark.accessibility
def test_choose_the_remote_store_on_the_space_page_with_the_keyboard(page, demo):
    demo.state("space-remote")                       # with a figure that could not be counted
    try:
        page.set_viewport_size(DESKTOP)
        page.goto(demo.base + "/dashboard/space/nextcloud")
        page.add_style_tag(content=STILL)            # the colours, not those of a transition
        assert page.locator("#remote-incomplete").is_visible()
        page.set_viewport_size(PHONE)
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        assert _axe(page) == []
        _tab_to(page, "#store-choice a:not([aria-current])")
        page.keyboard.press("Enter")
        page.wait_for_url("**/dashboard/space/nextcloud?store=remote")
        assert page.locator("#count-errors").is_visible()
        page.go_back()
        page.wait_for_selector("#remote-incomplete")
    finally:
        demo.state("")
        page.set_viewport_size(DESKTOP)


@pytest.mark.accessibility
def test_from_a_large_file_on_the_space_page_to_the_task_with_the_keyboard(page, demo):
    demo.state("space-large")
    try:
        page.set_viewport_size(PHONE)
        page.goto(demo.base + "/dashboard/space/nextcloud")
        assert page.get_by_role("region", name="Large files that keep changing").is_visible()
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        _tab_to(page, "#large-files a.btn")
        page.keyboard.press("Enter")
        page.wait_for_url("**/tasks/nextcloud/edit")
    finally:
        demo.state("")
        page.set_viewport_size(DESKTOP)


@pytest.mark.accessibility
def test_find_and_restore_a_file_with_the_keyboard(page, demo):
    sent = []
    page.goto(demo.base + "/dashboard/")
    page.keyboard.press("Tab")                       # the link past the menu
    page.keyboard.press("Enter")
    _tab_to(page, "[aria-label='Snapshots of documents']")
    page.keyboard.press("Enter")
    page.wait_for_url("**/snapshots/documents/")
    _tab_to(page, "#find-form input[name=q]")
    page.keyboard.type("return.pdf")
    page.keyboard.press("Enter")
    page.wait_for_function(
        "() => /found in/.test(document.getElementById('announcer').textContent)")
    _tab_to(page, "#found a[aria-label^='folder, snapshot']")
    page.keyboard.press("Enter")
    page.wait_for_selector("#entries")
    _tab_to(page, "[aria-label='Restore return.pdf']")
    page.keyboard.press("Enter")
    page.wait_for_selector("#restore-plan")
    _tab_to(page, "#mode-replace")
    page.keyboard.press("ArrowDown")                 # keep the current one beside it
    page.route("**/restore", lambda route: (
        sent.append(route.request.post_data),
        route.fulfill(status=200, content_type="text/html", body="<h1>Caught</h1>")))
    _tab_to(page, "#restore-start")
    page.keyboard.press("Enter")
    page.wait_for_selector("h1:text('Caught')")
    assert len(sent) == 1 and "mode=keep" in sent[0] and "return.pdf" in sent[0]
    page.unroute_all()


@pytest.mark.accessibility
def test_set_up_with_the_keyboard(page, demo):
    demo.state("wizard-stores")
    page.goto(demo.base + "/setup/stores")
    stores = _caught(page, "/setup/stores")
    for field, value in (("#local-path", "/srv/backups"), ("#remote-path", "/mnt/copy"),
                         ("#email_sender", "me@example.com"), ("#email_report", "me@example.com")):
        _tab_to(page, field)
        page.keyboard.type(value)
    _tab_to(page, "#stores-form button[type=submit]")
    page.keyboard.press("Enter")
    page.wait_for_selector("h1:text('Caught')")
    assert "%2Fsrv%2Fbackups" in stores[0] and "%2Fmnt%2Fcopy" in stores[0]
    page.unroute_all()

    demo.state("wizard-task")
    page.goto(demo.base + "/setup/tasks")
    task = _caught(page, "/setup/tasks/save")
    for field, value in (("#name", "photos"), ("#source-path", "/srv/photos"),
                         ("#excludes", "cache/")):
        _tab_to(page, field)
        page.keyboard.type(value)
    _tab_to(page, "#task-form button[type=submit]")
    page.keyboard.press("Enter")
    page.wait_for_selector("h1:text('Caught')")
    assert "%2Fsrv%2Fphotos" in task[0]
    page.unroute_all()

    demo.state("wizard-machines")
    tested = []
    finished = _caught(page, "/setup/complete")
    try:
        page.goto(demo.base + "/setup/config")
        saved = _caught(page, "/config/")
        _tab_to(page, ".CodeMirror textarea")
        page.keyboard.press("Control+Home")
        page.keyboard.press("Tab")                   # indents
        page.keyboard.type("# typed")
        page.keyboard.press("Escape")
        _tab_to(page, "#editor-form button[type=submit]")
        page.keyboard.press("Enter")
        page.wait_for_selector("h1:text('Caught')")
        assert "typed" in saved[0]

        page.goto(demo.base + "/setup/config")
        _tab_to(page, "main a[href$='/setup/machines']")
        page.keyboard.press("Enter")
        page.wait_for_url("**/setup/machines")
        page.route("**/connections/ssh", lambda route: (tested.append(1), route.fulfill(
            json={"success": True, "tested": True, "steps": [{"label": "SSH login", "ok": True}]})))
        _tab_to(page, "[data-machine][open] [data-action=test]")
        page.keyboard.press("Enter")
        page.wait_for_function(
            "() => document.getElementById('announcer').textContent.includes('Passed: SSH login')")
        assert "Every machine is ready" in page.text_content("#announcer")
        assert tested and page.evaluate(
            "() => document.activeElement.dataset.action") == "test"
        _tab_to(page, "#next-btn")
        page.keyboard.press("Enter")
        page.wait_for_url("**/setup/schedule")
        _tab_to(page, "form[action$='/setup/complete'] button")
        page.keyboard.press("Enter")
        page.wait_for_selector("h1:text('Caught')")
        assert len(finished) == 1
    finally:
        page.unroute_all()
        demo.state("")
