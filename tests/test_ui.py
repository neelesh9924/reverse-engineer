"""Headless-browser smoke test of the page, over the demo server (dev/demo_server.py) on stand-ins.

It loads the studio in headless Chrome or Edge (dev/cdp.py) and checks what a user would hit
first: the page loads without script errors, a subject shows its findings, the Tools page lists
tools and builds a form, Settings renders, the new-subject dialog opens, closes on Escape and
opens again, Ctrl+K opens the palette, every button has an accessible name, and each view has
exactly one visible h1. Past that first look it opens every finding card, shows the website
subject's screenshot, opens a subject with no findings, checks a dialog returns focus, jumps to a
page from the palette, toggles the theme, runs a tool from the Tools page, asks Claude (the
stand-in) and gets an answer, and checks a 400px-wide window never scrolls sideways.

Then the studios' shared look (docs/the-look.md): every sticker keeps to its band at every width the layout changes at,
measured by its box and by its pixels; an engine started before your eyes sends its gears to the bar; the look is
drawn (the stickers, the bar's amber and its teeth, the menu's ground, the display face, nothing moving on and on); and
the Tools page opens with the tall top Settings has, its side in view as the top folds.

Skipped when no Chrome or Edge is found, or when REVERSE_ENGINEER_SKIP_UI=1 (as CI sets).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
for _path in (REPO, REPO / "dev", REPO / "tests"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import cdp  # noqa: E402  (after the path tweak)

# Accessible name of every button, as far as a smoke test can tell: its text, aria-label,
# aria-labelledby's text, or title. Returns the buttons that have none.
UNNAMED_BUTTONS = r"""
(() => {
  const named = (b) => {
    if ((b.textContent || "").trim()) return true;
    if ((b.getAttribute("aria-label") || "").trim()) return true;
    const ids = (b.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    if (ids.some((id) => ((document.getElementById(id) || {}).textContent || "").trim())) return true;
    if ((b.getAttribute("title") || "").trim()) return true;
    return false;
  };
  return [...document.querySelectorAll("button")].filter((b) => !named(b))
    .map((b) => b.outerHTML.slice(0, 160));
})()
"""

# The h1 elements a user can see (rendered, not inside anything hidden).
VISIBLE_H1 = r"""
(() => [...document.querySelectorAll("h1")].filter((el) =>
  el.checkVisibility ? el.checkVisibility() : el.getClientRects().length > 0)
  .map((el) => (el.id || "") + ": " + (el.textContent || "").trim().slice(0, 60)))()
"""

OPEN_DIALOG = "document.querySelector('dialog[open]')"

# ---- the studios' shared look: a sticker keeps to its band (docs/the-look.md) ----
# In the page: every sticker in a band (the top bar, a page's flood, Ask Claude's head) wholly inside the band's own
# ground, clear of its edge strip (the 15 px its ::after draws from 1 px above its foot) with room to spare, over no
# control, text, panel or chip, and taking no pointer. Returns what it found and the stickers it looked at.
STICKERS = r"""(room) => {
  const visible = (el) => {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n)
      if (s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) === 0) return false
    }
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0
  }
  const meets = (a, b) => a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 2).join('.')}` : ''}`
    + (el.tagName === 'IMG' ? ` (${(el.getAttribute('src') || '').split('/').pop()})` : ` “${(el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 28)}”`)
  // a box as it shows: clipped by every box from `from` up that clips what it holds (what scrolls it)
  const clipped = (r, from) => {
    for (let n = from; n && n !== document.documentElement; n = n.parentElement) {
      if (getComputedStyle(n).overflow === 'visible') continue
      const c = n.getBoundingClientRect()
      r = { left: Math.max(r.left, c.left), right: Math.min(r.right, c.right), top: Math.max(r.top, c.top), bottom: Math.min(r.bottom, c.bottom) }
    }
    return r
  }
  const shown = (el) => clipped(el.getBoundingClientRect(), el.parentElement)
  const found = []
  const subjects = []
  const all = [...document.querySelectorAll('img.sticker')]
  for (const sticker of document.querySelectorAll('img.sticker, .top-stamp, .head-stamp')) {
    if (!visible(sticker) || sticker.closest('.nav-mark, .state-art, dialog, .flying, .msg, button, a')) continue
    const band = sticker.closest('.flood, .topbar, .new-head, .assist-head, .job-head')
    if (!band) continue
    let box = band.getBoundingClientRect()
    let last = band
    const parts = [band]
    for (let next = band.nextElementSibling; next && next.classList.contains('flood') && Math.abs(next.getBoundingClientRect().top - box.bottom) < 2; next = next.nextElementSibling) {
      const r = next.getBoundingClientRect()
      box = { left: Math.min(box.left, r.left), right: Math.max(box.right, r.right), top: box.top, bottom: r.bottom }
      last = next
      parts.push(next)
    }
    // the part of it that shows: what scrolls its band may take it out of sight (a top's sticker drifting up as the
    // page scrolls it away), its band never (a sticker cut by its own band is a sticker cut)
    const s = clipped(sticker.getBoundingClientRect(), band.parentElement)
    if (s.right - s.left < 1 || s.bottom - s.top < 1) continue
    const after = getComputedStyle(last, '::after')
    const edged = after.content !== 'none' && after.display !== 'none' && Number(after.opacity) > 0
    if (edged && meets(s, { left: box.left, right: box.right, top: box.bottom - 1 - room, bottom: box.bottom + 14 })) found.push(`${name(sticker)} meets the edge of ${name(last)}`)
    if (s.top < box.top - 0.5 || s.left < box.left - 0.5 || s.right > box.right + 0.5 || s.bottom > box.bottom + 0.5) found.push(`${name(sticker)} outside its band ${name(band)}`)
    // what it could cover: the part of each that shows, and for one outside the band only where the sticker itself is
    // outside the band (behind the band, a thing is the band's to hide, not the sticker's)
    for (const el of document.querySelectorAll('button, a[href], input, select, textarea, h1, h2, h3, h4, p, .seal, .panel, .card, .chip')) {
      if (el.contains(sticker) || sticker.contains(el) || !visible(el)) continue
      const r = shown(el)
      if (!meets(s, r)) continue
      const o = { left: Math.max(s.left, r.left), right: Math.min(s.right, r.right), top: Math.max(s.top, r.top), bottom: Math.min(s.bottom, r.bottom) }
      const inBand = parts.some((part) => part.contains(el))
      const behindBand = !inBand && o.left >= box.left - 0.5 && o.right <= box.right + 0.5 && o.top >= box.top - 0.5 && o.bottom <= box.bottom + 0.5
      if (!behindBand) found.push(`${name(sticker)} covers ${name(el)}`)
    }
    if (sticker.tagName === 'IMG') {
      if (getComputedStyle(sticker).pointerEvents !== 'none') found.push(`${name(sticker)} takes the pointer`)
      subjects.push({ index: all.indexOf(sticker), name: name(sticker) })
    }
  }
  return { found, subjects }
}"""
# The time-driven motion finished (a sticker at rest, a pop landed); the reader's scroll-driven motion kept.
SETTLE = r"""() => {
  for (const a of document.getAnimations()) {
    const t = a.effect && a.effect.getComputedTiming()
    if (a.timeline === document.timeline && t && t.iterations !== Infinity) a.finish()
  }
}"""
# How many of a sticker's own pixels (it drawn with no edge anywhere, against the same ground without it) change when
# the edges come back: none, when nothing paints over it. Takes three PNGs of its box, as base64.
COMPARE = r"""async ([normal, noEdge, bare]) => {
  const load = async (b64) => {
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
    const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }))
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height)
    const g = canvas.getContext('2d')
    g.drawImage(bitmap, 0, 0)
    return g.getImageData(0, 0, bitmap.width, bitmap.height).data
  }
  const [a, b, c] = await Promise.all([normal, noEdge, bare].map(load))
  const far = (p, q, i) => Math.abs(p[i] - q[i]) + Math.abs(p[i + 1] - q[i + 1]) + Math.abs(p[i + 2] - q[i + 2]) > 36
  let own = 0
  let changed = 0
  for (let i = 0; i < a.length; i += 4) {
    if (!far(b, c, i)) continue
    own++
    if (far(a, b, i)) changed++
  }
  return { own, changed }
}"""
EDGES_OFF = ".edged::after { visibility: hidden !important; }"
# Everything that scrolls moved on by `by` pixels, or back to its top (0).
SCROLL = r"""(by) => {
  for (const el of [document.scrollingElement, ...document.querySelectorAll('*')]) {
    if (!el || !el.getClientRects().length) continue
    if (by === 0) { if (el.scrollTop) el.scrollTop = 0; continue }
    const s = getComputedStyle(el)
    if ((el === document.scrollingElement || /(auto|scroll)/.test(s.overflowY)) && el.scrollHeight > el.clientHeight + 10) el.scrollTop += by
  }
}"""
# A wide window, a phone, and each side of every width the page's layout changes at (1500, 1100 and 760 px).
LOOK_SIZES = ((1920, 1040), (1501, 900), (1499, 900), (1101, 800), (1100, 800), (761, 900), (760, 900), (393, 852))


def _problem_events(events):
    """Script exceptions and console or log errors, as short readable lines."""
    found = []
    for event in events:
        method, params = event.get("method"), event.get("params") or {}
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails") or {}
            text = (details.get("exception") or {}).get("description") or details.get("text") or "an exception"
            found.append(f"exception: {text.splitlines()[0]} ({details.get('url', '')}:{details.get('lineNumber', '')})")
        elif method == "Runtime.consoleAPICalled" and params.get("type") in ("error", "assert"):
            parts = [str(arg.get("value", arg.get("description", ""))) for arg in params.get("args") or []]
            found.append("console." + params.get("type") + ": " + " ".join(parts)[:300])
        elif method == "Log.entryAdded" and (params.get("entry") or {}).get("level") == "error":
            entry = params["entry"]
            found.append(f"log ({entry.get('source')}): {entry.get('text', '')[:300]} {entry.get('url', '')}")
    return found


def _browser():
    if os.environ.get("REVERSE_ENGINEER_SKIP_UI") == "1":
        return None
    from app import config
    return config.browser_path()


class PageSmokeTest(unittest.TestCase):
    """One demo server and one headless page, shared by the checks below (which run in order)."""

    maxDiff = None   # show every page error, not the first few

    @classmethod
    def setUpClass(cls):
        chrome = _browser()
        if not chrome:
            raise unittest.SkipTest("no Chrome or Edge found (or REVERSE_ENGINEER_SKIP_UI=1)")
        import demo_server

        cls.demo_server = demo_server
        cls.tmp = Path(tempfile.mkdtemp(prefix="reverse-engineer-ui-"))
        cls.httpd = demo_server.build(cls.tmp)
        cls.browser = cdp.Browser(chrome).start()
        try:
            cls.page = cls.browser.page()
            for domain in ("Page", "Runtime", "Log"):
                cls.page.call(f"{domain}.enable")
            base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
            cls.page.navigate(f"{base}/auth?token={demo_server.TOKEN}")
            cls.loaded = cls.page.wait("document.readyState === 'complete' && window.RE && "
                                       "document.querySelectorAll('#list li').length >= 3", timeout=30, after=1.5)
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        browser = getattr(cls, "browser", None)
        if browser is not None:
            browser.close()
        httpd = getattr(cls, "httpd", None)
        if httpd is not None:
            cls.demo_server.stop(httpd)
        if getattr(cls, "tmp", None):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- helpers ----

    def go(self, hash_):
        self.page.evaluate(f"location.hash = {json.dumps(hash_)}")

    def until(self, condition, what, timeout=20):
        self.assertTrue(self.page.wait(condition, timeout=timeout, after=0.3), f"{what} (waited for: {condition})")

    def escape(self):
        self.page.key("Escape", "Escape", 27)

    def assert_view_is_sound(self, view):
        unnamed = self.page.evaluate(UNNAMED_BUTTONS)
        self.assertEqual(unnamed, [], f"{view}: buttons without an accessible name")
        h1s = self.page.evaluate(VISIBLE_H1)
        self.assertEqual(len(h1s), 1, f"{view}: expected exactly one visible h1, found {h1s}")

    def assert_no_page_errors(self, when):
        self.page.pump(0.5)
        problems = _problem_events(self.page.events)
        self.assertEqual(problems, [], f"script or console errors {when}")

    # ---- the checks ----

    def test_01_loads_without_errors(self):
        self.assertTrue(self.loaded, "the studio did not finish loading with the demo's three subjects")
        self.assert_no_page_errors("on load")

    def test_02_subject_page_shows_findings(self):
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .ev').length >= 1",
                   "the subject page shows no finding")
        self.assert_view_is_sound("subject page")

    def test_03_tools_page_lists_tools_and_builds_a_form(self):
        self.go("~tools")
        self.until("document.querySelectorAll('#toolsPage:not([hidden]) .tl-tool').length > 0",
                   "the Tools page lists no tools")
        self.page.evaluate("document.querySelector('#toolsPage button[data-name][aria-expanded]').click()")
        self.until("(() => { const b = document.querySelector('#toolsPage button[data-name][aria-expanded=\"true\"]');"
                   " const body = b && document.getElementById(b.getAttribute('aria-controls'));"
                   " return body && !body.hidden && body.querySelector('form'); })()",
                   "opening a tool did not build its form")
        self.assert_view_is_sound("Tools page")

    def test_04_settings_page_renders(self):
        self.go("~settings")
        self.until("(() => { const p = document.getElementById('settingsPage');"
                   " return p && !p.hidden && p.querySelectorAll('h2, h3').length > 0; })()",
                   "the Settings page did not render")
        self.assert_view_is_sound("Settings page")

    def test_05_new_subject_dialog_closes_on_escape_and_reopens(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not come back")
        self.go("~new")
        self.until(OPEN_DIALOG, "#~new opened no dialog")
        self.assertEqual(self.page.evaluate(UNNAMED_BUTTONS), [], "new-subject dialog: buttons without a name")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the new-subject dialog")
        self.go("~new")
        self.until(OPEN_DIALOG, "a second #~new did not open the dialog again")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the reopened dialog")

    def test_06_ctrl_k_opens_the_palette(self):
        self.page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
        self.page.key("k", "KeyK", 75, modifiers=2)
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('[role=combobox]')",
                   "Ctrl+K did not open the palette")
        self.assertEqual(self.page.evaluate(UNNAMED_BUTTONS), [], "palette: buttons without a name")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the palette")

    def test_07_every_finding_card_opens_and_renders(self):
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .ev').length >= 5",
                   "the subject page lost its findings")
        self.page.evaluate("document.querySelectorAll('#subjectPage .ev:not([open]) > summary')"
                           ".forEach((s) => s.click())")
        self.until("[...document.querySelectorAll('#subjectPage .ev')].every((d) => d.open && "
                   "d.querySelector('.ev-body') && d.querySelector('.ev-body').textContent.trim().length > 0)",
                   "a finding card opened without a rendered body")
        empty = self.page.evaluate("[...document.querySelectorAll('#subjectPage .ev')]"
                                   ".filter((d) => d.querySelector('.ev-body').getClientRects().length === 0)"
                                   ".map((d) => d.id)")
        self.assertEqual(empty, [], "finding bodies that render nothing visible")
        self.assert_view_is_sound("subject page with every finding open")
        self.assert_no_page_errors("after opening every finding")

    def test_08_website_subject_shows_its_screenshot(self):
        self.go(self.httpd.demo["website"])
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .ev').length >= 2",
                   "the website subject shows no finding")
        self.page.evaluate("document.querySelectorAll('#subjectPage .ev:not([open]) > summary')"
                           ".forEach((s) => s.click())")
        self.until("[...document.querySelectorAll('#subjectPage .ev-img')].some((img) => img.complete && "
                   "img.naturalWidth > 0)", "the captured screenshot did not render as an image")
        self.assert_view_is_sound("website subject page")

    def test_09_subject_without_findings_renders(self):
        self.go(self.httpd.demo["tool"])
        self.until("(() => { const t = document.getElementById('title');"
                   " return !document.getElementById('subjectPage').hidden && t && /Updater/.test(t.textContent); })()",
                   "the subject without findings did not open")
        self.until("document.querySelector('#panels').textContent.trim().length > 0", "its panels are empty")
        self.assert_view_is_sound("subject page without findings")
        self.assert_no_page_errors("on a subject without findings")

    def test_10_subject_settings_dialog_returns_focus(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('subjectSettings').hidden",
                   "the subject settings button is not shown")
        self.page.evaluate("document.getElementById('subjectSettings').focus();"
                           "document.getElementById('subjectSettings').click()")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.contains(document.activeElement)",
                   "subject settings opened no dialog with focus inside")
        self.assertEqual(self.page.evaluate(UNNAMED_BUTTONS), [], "subject settings: buttons without a name")
        self.escape()
        self.until(f"!{OPEN_DIALOG} && document.activeElement && document.activeElement.id === 'subjectSettings'",
                   "closing the dialog did not return focus to its opener")

    def test_11_palette_search_navigates(self):
        self.page.key("k", "KeyK", 75, modifiers=2)
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('[role=combobox]')", "Ctrl+K did not open the palette")
        self.page.call("Input.insertText", {"text": "Settings"})
        self.until(f"{OPEN_DIALOG}.querySelectorAll('[role=option]').length > 0", "the palette found nothing for Settings")
        self.page.key("Enter", "Enter", 13)
        self.until(f"!{OPEN_DIALOG} && location.hash === '#~settings' && !document.getElementById('settingsPage').hidden",
                   "choosing Settings in the palette did not open Settings")

    def test_12_theme_toggle_switches_and_stays_in_sync(self):
        before = self.page.evaluate("document.documentElement.dataset.theme || ''")
        self.page.evaluate("document.getElementById('themeBtn').click()")
        self.until(f"(document.documentElement.dataset.theme || '') !== {json.dumps(before)}",
                   "the theme toggle did not change the theme")
        label = self.page.evaluate("document.getElementById('themeBtn').getAttribute('aria-label')")
        now = self.page.evaluate("document.documentElement.dataset.theme")
        self.assertNotIn(now, label.lower(), "the theme toggle should name the theme it switches to")
        self.page.evaluate("document.getElementById('themeBtn').click()")
        self.until(f"(document.documentElement.dataset.theme || '') === {json.dumps(before)}",
                   "the theme toggle did not switch back")

    def test_13_tools_page_runs_a_tool(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not open")
        self.go("~tools/binary_overview")
        self.until("(() => { const b = document.querySelector('#toolsPage button[aria-label=\"Run Binary Overview\"]');"
                   " return b && b.getClientRects().length > 0; })()", "#~tools/binary_overview did not open the tool")
        self.page.evaluate("document.querySelector('#toolsPage button[aria-label=\"Run Binary Overview\"]').click()")
        self.until("(() => { const s = document.querySelector('#toolsPage .tl-run .tl-run-status');"
                   " return s && !s.classList.contains('running'); })()", "the run never finished", timeout=40)
        status = self.page.evaluate("document.querySelector('#toolsPage .tl-run .tl-run-status').textContent")
        self.assertEqual(status.strip(), "Done", "running Binary Overview on the stand-in did not succeed")
        self.until("document.querySelector('#toolsPage .tl-run .tl-run-body').textContent.trim().length > 0",
                   "the run's result is empty")
        when = self.page.evaluate("document.querySelector('#toolsPage .tl-run time').textContent")
        self.assertRegex(when.strip(), r"^\d\d:\d\d$", "a run's time is not the studio's 24-hour clock")
        self.assert_view_is_sound("Tools page after a run")

    def test_14_asking_claude_gets_an_answer(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden",
                   "the subject page with the Ask panel did not open")
        count = self.page.evaluate("document.querySelectorAll('#messages > *').length")
        self.page.evaluate("const t = document.getElementById('askText'); t.focus(); t.value = 'What is this?';"
                           "t.dispatchEvent(new Event('input', {bubbles: true}));"
                           "document.getElementById('sendBtn').click()")
        self.until(f"document.querySelectorAll('#messages > *').length >= {count + 2} && "
                   "/Done\\./.test(document.getElementById('messages').lastElementChild.textContent)",
                   "Claude's answer did not appear", timeout=60)
        self.assert_view_is_sound("subject page after an answer")

    def test_15_narrow_window_has_no_sideways_scroll(self):
        self.page.call("Emulation.setDeviceMetricsOverride",
                       {"width": 400, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        try:
            for view in (self.httpd.demo["app"], "~tools", "~settings"):
                self.go(view)
                self.page.pump(1.0)
                wide = self.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                self.assertLessEqual(wide, 1, f"{view}: the page scrolls sideways at 400px")
        finally:
            self.page.call("Emulation.clearDeviceMetricsOverride")

    # ---- keyboard focus, ranking and errors (each of these once lost focus or misled) ----

    def enter(self):
        self.page.key("Enter", "Enter", 13, text="\r")

    def active(self):
        return self.page.evaluate("(() => { const a = document.activeElement; return a ? "
                                  "(a.getAttribute('aria-label') || a.id || a.tagName) : ''; })()")

    def test_16_tools_search_opens_the_best_match(self):
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tlSearch')",
                   "the Tools page did not open")
        self.page.evaluate("{ const s = document.getElementById('tlSearch'); s.focus(); s.value = 'decompile all';"
                           "s.dispatchEvent(new Event('input', {bubbles: true})); }")
        first = self.page.evaluate("[...document.querySelectorAll('#tlList .tl-toggle')]"
                                   ".find((b) => b.offsetParent !== null).dataset.name")
        self.assertEqual(first, "decompile_all", "the exact title match is not listed first")
        self.enter()
        self.until("location.hash === '#~tools/decompile_all'", "Enter in the search did not open Decompile All")
        self.clear_search()

    def clear_search(self):
        self.page.evaluate("{ const s = document.getElementById('tlSearch'); s.value = '';"
                           "s.dispatchEvent(new Event('input', {bubbles: true})); }")

    def test_17_cancelling_a_run_keeps_focus_in_the_form(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not open")
        self.go("~tools/decompile_all")
        run = "document.querySelector('#toolsPage button[aria-label=\"Run Decompile All\"]')"
        cancel = "document.querySelector('#toolsPage button[aria-label=\"Cancel Decompile All\"]')"
        self.until(f"{run} && {run}.getClientRects().length > 0 && "
                   "document.querySelector('#tool-decompile_all-body input').value", "the tool did not open prefilled")
        self.page.evaluate(f"{run}.focus()")
        self.enter()
        self.until(f"document.activeElement === {cancel}", "Run did not hand focus to Cancel")
        self.page.pump(0.5)
        self.enter()
        self.page.pump(0.1)
        self.assertIn(self.active(), ("Cancel Decompile All", "Run Decompile All"), "pressing Cancel dropped focus")
        self.until("(() => { const s = document.querySelector('#tool-decompile_all .tl-run .tl-run-status');"
                   " return s && !s.classList.contains('running'); })()", "the cancelled run never ended", timeout=30)
        self.until(f"document.activeElement === {run}", "focus did not come back to Run after the cancel")

    def test_18_unstarring_in_favourites_keeps_focus(self):
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden", "the Tools page did not open")
        self.clear_search()
        for title in ("Binary Overview", "List Strings"):
            self.page.evaluate(f"document.querySelector('#toolsPage button[aria-label=\"Favourite: {title}\"]').click()")
        self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=\"fav\"]').click()")
        self.until("[...document.querySelectorAll('#tlList .tl-tool')].filter((e) => !e.hidden).length === 2",
                   "Favourites does not show the two starred tools")
        self.page.evaluate("document.querySelector('#toolsPage button[aria-label=\"Favourite: Binary Overview\"]').focus()")
        self.enter()
        self.page.pump(0.3)
        self.assertEqual(self.active(), "Favourite: List Strings", "un-starring dropped focus")
        self.enter()
        self.page.pump(0.3)
        self.assertNotIn(self.active(), ("BODY", "title", ""), "un-starring the last favourite dropped focus")
        self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=\"all\"]').click()")

    def test_19_declining_a_state_changing_tool_runs_nothing(self):
        self.go("~tools/export_evidence_bundle")
        run = "document.querySelector('#toolsPage button[aria-label=\"Run Export Evidence Bundle\"]')"
        self.until(f"{run} && {run}.getClientRects().length > 0 && "
                   "document.querySelector('#tool-export_evidence_bundle-body input').value",
                   "the tool did not open prefilled")
        self.page.evaluate("RE.store.set('tools.recent', [])")
        self.page.evaluate(f"{run}.click()")
        self.until(OPEN_DIALOG, "a state-changing tool ran without asking")
        message = self.page.evaluate(f"{OPEN_DIALOG}.textContent")
        self.assertEqual(message.count("change state"), 1, "the question says the same thing twice")
        self.assertEqual(self.page.evaluate("document.querySelectorAll('#tool-export_evidence_bundle .tl-run').length"), 0,
                         "the run showed as running behind the question")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the question")
        self.page.pump(0.3)
        self.assertEqual(self.page.evaluate("document.querySelectorAll('#tool-export_evidence_bundle .tl-run').length"), 0)
        self.assertNotIn("export_evidence_bundle", self.page.evaluate("RE.store.get('tools.recent', [])"),
                         "a tool that never ran went into Recent")

    def test_20_new_subject_dialog_leaves_no_dead_history(self):
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden", "the Tools page did not open")
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not open")
        for _ in range(2):
            self.go("~new")
            self.until(OPEN_DIALOG, "#~new opened no dialog")
            self.escape()
            self.until(f"!{OPEN_DIALOG} && location.hash === {json.dumps('#' + self.httpd.demo['app'])}",
                       "closing the dialog did not come back to the subject")
        self.page.evaluate("history.back()")
        self.until("location.hash === '#~tools'", "Back was spent on a copy of the subject page")

    def test_21_a_server_error_in_new_subject_marks_the_path(self):
        self.go("~new")
        self.until(OPEN_DIALOG, "#~new opened no dialog")
        self.page.evaluate("{ const p = document.getElementById('ns-path'); p.focus();"
                           f"p.value = {json.dumps(str(self.tmp / 'nothing-here.exe'))};"
                           "p.dispatchEvent(new Event('input', {bubbles: true}));"
                           f"{OPEN_DIALOG}.querySelector('button[type=submit]').click(); }}")
        self.until("document.getElementById('ns-path').getAttribute('aria-invalid') === 'true'",
                   "the server's path error was not put on the path field")
        described = self.page.evaluate("document.getElementById('ns-path').getAttribute('aria-describedby')")
        self.assertIn("ns-path-err", described)
        self.assertIn("no file", self.page.evaluate("document.getElementById('ns-path-err').textContent"))
        self.assertTrue(self.page.evaluate(f"{OPEN_DIALOG}.querySelector('.form-error').hidden"))
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the dialog")

    def test_22_a_backend_path_error_marks_its_field(self):
        self.go("~settings")
        self.until("document.querySelector('#settingsPage [data-path]')", "Settings shows no backend path")
        field = self.page.evaluate("document.querySelector('#settingsPage [data-path]').id")
        self.page.evaluate(f"{{ const p = document.getElementById({json.dumps(field)});"
                           f"p.value = {json.dumps(str(self.tmp / 'no-such-backend'))};"
                           "[...document.querySelectorAll('#settingsPage button')]"
                           ".find((b) => b.textContent.trim() === 'Save backends').click(); }")
        self.until(f"document.getElementById({json.dumps(field)}).getAttribute('aria-invalid') === 'true' && "
                   f"document.activeElement === document.getElementById({json.dumps(field)})",
                   "the backend's path error was not put on its field")
        self.page.evaluate(f"{{ const p = document.getElementById({json.dumps(field)}); p.value = '';"
                           "p.dispatchEvent(new Event('input', {bubbles: true})); }")

    def test_23_settings_and_the_shell_share_one_checklist(self):
        self.go("~settings")
        self.until("document.querySelectorAll('#settingsPage .setup-row').length > 0", "Settings shows no checklist")
        rows = self.page.evaluate("document.querySelectorAll('#settingsPage .setup-row').length")
        items = self.page.evaluate("RE.setupItems(RE.state.checks, RE.state.setup, RE.state.catalog).length")
        self.assertEqual(rows, items)
        self.assertIn("notice", self.page.evaluate("RE.setupItems(RE.state.checks, RE.state.setup).map((i) => i.id)"))

    def test_24_analysis_settings_are_named_and_set_on_enter(self):
        self.go(self.httpd.demo["app"])
        self.until("document.querySelector('#pn-analysis .pn-toggle')", "the subject has no Analysis settings panel")
        self.page.evaluate("{ const t = document.querySelector('#pn-analysis .pn-toggle');"
                           "if (t.getAttribute('aria-expanded') !== 'true') t.click(); }")
        self.until("document.querySelector('#pn-analysis input[data-act=keep]')", "no analysis setting was listed",
                   timeout=30)
        names = self.page.evaluate("[...document.querySelectorAll('#pn-analysis .pn-setting')].map((li) => "
                                   "[li.dataset.key, li.querySelector('label.pn-check').textContent])")
        for key, label in names:
            self.assertIn(key, label, "a Keep checkbox does not say which setting it keeps")
        self.page.evaluate("{ const i = document.querySelector('#pn-analysis input[data-act=value]'); i.focus(); i.value = '120'; }")
        self.enter()
        self.until("/ set\\./.test(document.getElementById('live').textContent) || "
                   "!!document.querySelector('#pn-analysis .field-error:not([hidden])')",
                   "Enter in an analysis setting did nothing")

    def test_25_a_dropped_file_goes_with_the_question(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('attachBtn').hidden",
                   "the Ask panel has no paperclip")
        self.until("!(RE.state.job && RE.state.job.status === 'running')", "an earlier run did not end", timeout=60)
        count = self.page.evaluate("document.querySelectorAll('#messages > *').length")
        # Dropped on the Ask panel, as from Explorer: a chip in the composer.
        self.page.evaluate("{ const dt = new DataTransfer();"
                           "dt.items.add(new File(['started\\nfailed at 0x401000\\n'], 'run.log', { type: 'text/plain' }));"
                           "document.getElementById('assist').dispatchEvent(new DragEvent('drop', "
                           "{ dataTransfer: dt, bubbles: true, cancelable: true })); }")
        self.until("document.querySelectorAll('#askFiles .att-chip').length === 1 && "
                   "!!document.querySelector('#askFiles .att-remove[aria-label=\"Remove run.log\"]')",
                   "the dropped file has no chip in the composer")
        self.page.evaluate("{ const box = document.getElementById('askText'); box.focus(); box.value = 'Where did it fail?';"
                           "box.dispatchEvent(new Event('input', {bubbles: true}));"
                           "document.getElementById('sendBtn').click(); }")
        self.until(f"document.querySelectorAll('#messages > *').length >= {count + 2} && "
                   "/Done\\./.test(document.getElementById('messages').lastElementChild.textContent)",
                   "Claude's answer did not appear", timeout=60)
        self.assertEqual(self.page.evaluate("document.querySelectorAll('#askFiles .att-chip').length"), 0,
                         "the sent file stayed in the composer")
        # On the sent question: a chip that downloads the file, served back sandboxed.
        sent = self.page.evaluate("(async () => { const a = [...document.querySelectorAll('#messages .msg.user "
                                  ".msg-files a.att-chip')].pop(); if (!a) return null; const r = await fetch(a.href);"
                                  "return [a.getAttribute('download'), a.getAttribute('aria-label'), r.status,"
                                  "r.headers.get('content-disposition'), r.headers.get('content-security-policy'),"
                                  "await r.text()]; })()")
        self.assertIsNotNone(sent, "the sent question shows no chip for its file")
        download, label, status, disposition, policy, text = sent
        self.assertEqual((download, status, text), ("run.log", 200, "started\nfailed at 0x401000\n"))
        self.assertIn("Download run.log", label)
        self.assertTrue(disposition.startswith("attachment;") and policy.startswith("sandbox"), (disposition, policy))
        self.assert_view_is_sound("subject page after sending a file")

    def test_26_what_the_studio_found_is_in_its_box_and_found_again(self):
        """What the studio finds by itself (the owner's word, 18 Nov 2026), as their other studios show it: the whole path
        in the box, Found by itself beside the name, and Find it once the box is emptied. Left as found, it is saved
        empty: it stays the studio's to find. A path of the user's own shows no chip."""
        kept = self.tmp / "data" / "settings.json"
        saved = lambda: json.loads(kept.read_text(encoding="utf-8"))  # noqa: E731
        self.go(self.httpd.demo["app"])
        self.go("~settings")
        # a backend's box holds what was found for it as soon as its row is drawn (here: the browser these checks run in)
        self.until("!!document.querySelector('#settingsPage [data-path=\"chrome\"]')", "Settings shows no browser backend")
        first = self.page.evaluate("[document.querySelector('#settingsPage [data-path=\"chrome\"]').value,"
                                   " (RE.state.checks.backends.find((b) => b.id === 'chrome') || {}).found_path || '']")
        self.assertTrue(first[1], "the browser these checks run in was not found")
        self.assertEqual(first[0], first[1], "the browser backend's box did not hold its found path when Settings opened")
        box, chip, find = ("document.getElementById('set-in-claude_bin')", "document.querySelector('[data-found=\"claude\"]')",
                           "document.querySelector('[data-find=\"claude\"]')")
        found = "(RE.state.checks.claude && RE.state.checks.claude.found && RE.state.checks.claude.path)"
        seen = "((el) => !!el && !el.hidden && el.getClientRects().length > 0)"
        # Claude Code (the demo's stand-in): the path its check found, in the box, with the chip and no Find it
        self.until(f"(() => {{ const b = {box}, c = {chip}; return !!b && !!b.value && b.value === {found} && {seen}(c)"
                   f" && c.textContent === 'Found by itself' && c.classList.contains('ok') && {find}.hidden; }})()",
                   "Claude Code's box does not hold the path it found, with Found by itself beside its name")
        # emptied: the chip goes and Find it comes; Find it looks again, puts the path back and leaves focus in the box
        self.page.evaluate(f"{{ const b = {box}; b.focus(); b.value = ''; b.dispatchEvent(new Event('input', {{bubbles: true}})); }}")
        self.until(f"{seen}({find}) && {chip}.hidden", "an emptied box offers no Find it, or keeps its chip")
        self.assertEqual(self.page.evaluate(f"{find}.getAttribute('aria-label')"), "Find it: Claude Code")
        self.page.evaluate(f"{{ const f = {find}; f.focus(); f.click(); }}")
        self.until(f"(() => {{ const b = {box}; return b.value === {found} && {seen}({chip}) && {find}.hidden"
                   " && document.activeElement === b; })()", "Find it did not put the found path back in the box", timeout=60)
        # left as found, it is saved empty (the stand-in's command is no program the server would take as a path)
        self.page.evaluate("document.querySelector('#set-claude button[type=submit]').click()")
        self.until(f"[...document.querySelectorAll('#set-claude .result')].some((n) => n.textContent.trim() === 'Saved.')"
                   f" || {box}.getAttribute('aria-invalid') === 'true'", "saving Claude's settings said nothing")
        self.assertIsNone(self.page.evaluate(f"{box}.getAttribute('aria-invalid')"),
                          self.page.evaluate("document.getElementById('set-claude').textContent"))
        self.assertEqual(saved().get("claude_bin", ""), "")
        self.until(f"{seen}({chip}) && {box}.value === {found}", "after saving, the box no longer shows what was found")
        # a path of the user's own: kept as given, with no chip, when Settings is opened again and the checks are drawn
        own = sys.executable
        self.page.evaluate(f"{{ const b = {box}; b.value = {json.dumps(own)}; b.dispatchEvent(new Event('input', {{bubbles: true}}));"
                           " document.querySelector('#set-claude button[type=submit]').click(); }")
        for _ in range(100):
            if saved().get("claude_bin") == own:
                break
            self.page.pump(0.2)
        self.assertEqual(saved().get("claude_bin"), own)
        self.until("document.querySelector('#set-claude button[type=submit]').getAttribute('aria-disabled') !== 'true'",
                   "the save did not finish")
        self.go(self.httpd.demo["app"])
        self.until("document.getElementById('settingsPage').hidden", "Settings did not close")
        self.go("~settings")
        self.until(f"(() => {{ const b = {box}; return !!b && b.value === {json.dumps(own)} && !!{found} && {chip}.hidden"
                   f" && {find}.hidden; }})()", "a path of the user's own was replaced, or shows a chip or Find it")
        # emptied, Find it sets the user's path aside and finds the studio's again
        self.page.evaluate(f"{{ const b = {box}; b.value = ''; b.dispatchEvent(new Event('input', {{bubbles: true}}));"
                           f" const f = {find}; f.focus(); f.click(); }}")
        self.until(f"(() => {{ const b = {box}; return b.value === {found} && {seen}({chip}) && {find}.hidden; }})()",
                   "Find it did not set the user's own path aside and find the studio's again", timeout=60)
        self.assertEqual(saved().get("claude_bin", ""), "")
        # the REA folder the demo names itself: the user's own, so no chip and no Find it
        rea = self.page.evaluate("[document.getElementById('set-in-rea_dir').value, document.querySelector('[data-found=\"rea\"]').hidden,"
                                 " document.querySelector('[data-find=\"rea\"]').hidden]")
        self.assertEqual(rea, [saved()["rea_dir"], True, True])
        # Node and the backends, as this PC's checks found them: each found path in its box with the chip, else Not found
        self.until("RE.state.checks && !RE.state.checks.checking && Array.isArray(RE.state.checks.backends)", "the checks did not settle", timeout=60)
        rows = self.page.evaluate(
            "(() => { const c = RE.state.checks, out = [];"
            " const add = (name, path, own) => { const chip = document.querySelector(`[data-found=\"${name}\"]`);"
            "   const input = chip.closest('.field').querySelector('input');"
            "   out.push([name, path, own, input.value, chip.hidden ? '' : chip.textContent, input.dataset.found || '']); };"
            " add('node', c.node && c.node.found ? c.node.path || '' : '', '');"
            " for (const b of c.backends) if (b.configurable) add(`bk-${b.id}`, b.found_path || '', b.path || '');"
            " return out; })()")
        self.assertTrue(any(name == "bk-chrome" and path for name, path, *_ in rows), "the browser these checks run in was not found")
        for name, path, own_path, value, chip_text, marked in rows:
            if own_path:
                continue
            if path:
                self.assertEqual((value, chip_text, marked), (path, "Found by itself", path), name)
            else:
                self.assertEqual((value, chip_text), ("", "Not found"), name)
        # Save backends with them as found: none is saved as the user's own path
        self.page.evaluate("[...document.querySelectorAll('#settingsPage button')].find((b) => b.textContent.trim() === 'Save backends').click()")
        self.until("!!document.querySelector('#set-backends .results .result')", "saving the backends said nothing")
        self.assertTrue(self.page.evaluate("!!document.querySelector('#set-backends .results .result.ok')"),
                        self.page.evaluate("document.querySelector('#set-backends .results').textContent"))
        found_paths = {name[3:]: path for name, path, *_ in rows if name.startswith("bk-")}
        for key, entry in saved().get("backends", {}).items():
            self.assertFalse(entry.get("path") and entry.get("path") == found_paths.get(key), f"{key}: its found path was saved as the user's own")
        self.assert_view_is_sound("Settings page with found paths")

    # ---- the studios' shared look (docs/the-look.md) ----

    def size(self, width, height):
        self.page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})

    def sticker_pixels(self, subjects):
        """The pixel test: each band sticker's box shot as it is, with the edges hidden, and with the edges and the
        sticker hidden. None of the sticker's own pixels may change when the edges come back."""
        said = []
        width, height = self.page.evaluate("[innerWidth, innerHeight]")
        for subject in subjects:
            nth = f"document.querySelectorAll('img.sticker')[{subject['index']}]"
            box = self.page.evaluate(f"(() => {{ const b = {nth}.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }})()")
            x, y = max(0, int(box[0]) - 2), max(0, int(box[1]) - 2)
            clip = {"x": x, "y": y, "width": min(width, int(box[2]) + 3) - x, "height": min(height, int(box[3]) + 3) - y, "scale": 1}
            if clip["width"] < 8 or clip["height"] < 8:
                continue
            shots = [self.page.call("Page.captureScreenshot", {"format": "png", "clip": clip})["data"]]
            self.page.evaluate(f"(() => {{ const s = new CSSStyleSheet(); s.replaceSync({json.dumps(EDGES_OFF)}); "
                               "document.adoptedStyleSheets = [...document.adoptedStyleSheets, s]; window.__edgesOff = s; })()")
            shots.append(self.page.call("Page.captureScreenshot", {"format": "png", "clip": clip})["data"])
            self.page.evaluate(f"(() => {{ {nth}.style.visibility = 'hidden'; }})()")
            shots.append(self.page.call("Page.captureScreenshot", {"format": "png", "clip": clip})["data"])
            self.page.evaluate(f"(() => {{ {nth}.style.visibility = ''; "
                               "document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== window.__edgesOff); })()")
            seen = self.page.evaluate(f"({COMPARE})({json.dumps(shots)})")
            if seen["changed"] > 6:
                said.append(f"{subject['name']}: {seen['changed']} of its {seen['own']} pixels covered by an edge")
        return said

    def stickers_kept(self, where):
        """A place looked at as it is and with its scrolling parts moved on a little (a top folded, a pane scrolled): by
        its boxes both times; by its pixels while the window itself is not scrolled (a shot is cut from the window)."""
        said, looked = [], 0
        for by in (0, 140):
            if by:
                self.page.evaluate(f"({SCROLL})({by})")
                self.page.pump(0.4)
            self.page.evaluate(f"({SETTLE})()")
            self.page.pump(0.2)
            seen = self.page.evaluate(f"({STICKERS})(4)")
            found = list(seen["found"])
            looked += len(seen["subjects"])
            if not self.page.evaluate("window.scrollY"):
                found += self.sticker_pixels(seen["subjects"])
            said += [f"{where}{' scrolled' if by else ''}: {f}" for f in found]
        self.page.evaluate(f"({SCROLL})(0)")
        return said, looked

    def test_27_every_sticker_keeps_to_its_band_at_every_width(self):
        kept, looked = [], 0
        try:
            for width, height in LOOK_SIZES:
                self.size(width, height)
                for view in (self.httpd.demo["app"], self.httpd.demo["website"], "~tools", "~settings"):
                    self.go(view)
                    self.page.pump(1.2)
                    said, seen = self.stickers_kept(f"{width} {view}")
                    kept += said
                    looked += seen
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(kept, [])
        self.assertGreaterEqual(looked, 60, "too few stickers in a band were looked at for the check to mean anything")

    def test_28_an_engine_started_before_your_eyes_sends_its_gears_to_the_bar(self):
        bar = "((document.querySelector('#topArt img') || {}).src || '').split('/static/')[1]"
        self.go(self.httpd.demo["tool"])
        self.until(f"!document.querySelector('#engineBtn').hidden && {bar}", "the subject's bar with its sticker")
        if self.page.evaluate(bar) == "art/run.webp":   # its engine was left running: closed first
            self.page.evaluate("document.querySelector('#engineBtn').click()")
            self.until(f"{bar} !== 'art/run.webp' && document.querySelector('#engineBtn').dataset.action === 'open'", "the engine closed", timeout=30)
        before = self.page.evaluate(bar)
        self.page.evaluate("(() => { window.__flew = []; new MutationObserver(() => { const f = document.querySelector('.flying'); "
                           "if (f) window.__flew.push(f.src.split('/static/')[1]); }).observe(document.body, { childList: true }); })()")
        self.page.evaluate("document.querySelector('#engineBtn').click()")
        self.until(f"{bar} === 'art/run.webp'", "two gears on the bar once the engine runs", timeout=30)
        self.page.pump(0.5)
        self.assertEqual([before, self.page.evaluate("[...new Set(window.__flew)]")], ["art/subject.webp", ["art/run.webp"]])

    def test_29_the_shared_look_is_drawn(self):
        was = self.page.evaluate("window.studioTheme.get()")
        self.page.evaluate("window.studioTheme.set('light')")
        try:
            self.go(self.httpd.demo["app"])
            self.until("document.querySelectorAll('#list .nav-mark img.sticker').length >= 3 && "
                       "[...document.querySelectorAll('img.sticker')].every((i) => i.complete)", "the stickers loaded")
            look = self.page.evaluate("""(() => {
              const top = document.getElementById('top');
              return {
                studio: document.documentElement.dataset.studio,
                undrawn: [...document.querySelectorAll('img.sticker')].filter((i) => !i.naturalWidth).map((i) => i.src.split('/static/')[1]),
                bar: getComputedStyle(top).backgroundColor,
                teeth: getComputedStyle(top, '::after').content !== 'none',
                menu: getComputedStyle(document.getElementById('sidebar')).backgroundColor,
                face: [...document.fonts].some((f) => f.family.replace(/"/g, '') === 'Bricolage Grotesque' && f.status === 'loaded'),
                kinds: ['archive.webp', 'subject.webp', 'website.webp'].filter((name) =>
                  ![...document.querySelectorAll('#list .nav-mark img')].some((i) => i.src.endsWith('/art/' + name))),
                endless: document.getAnimations().filter((a) => a.effect && a.effect.getComputedTiming().iterations === Infinity
                  && !/^(pulse|spin)$/.test(a.animationName || '')).map((a) => a.animationName || 'an animation'),
              };
            })()""")
        finally:
            self.page.evaluate(f"window.studioTheme.set({json.dumps(was)})")
        self.assertEqual(look, {"studio": "reverse", "undrawn": [], "bar": "rgb(168, 82, 10)", "teeth": True, "menu": "rgb(67, 42, 8)",
                                "face": True, "kinds": [], "endless": []})

    def test_30_a_poll_while_settings_is_being_drawn_changes_nothing(self):
        """Settings reads its values before it draws its sections. A poll that lands in between (as one did while these
        checks went from page to page) has nothing to update yet, and must leave it at that: no error, nothing thrown."""
        said = self.page.evaluate("""(async () => {
          const real = window.fetch, log = console.error, errors = [], pause = (ms) => new Promise((r) => setTimeout(r, ms));
          console.error = (...args) => { errors.push(args.map(String).join(' ').slice(0, 120)); };
          window.fetch = (url, ...rest) => (String(url).includes('/api/settings') ? pause(2600).then(() => real(url, ...rest)) : real(url, ...rest));
          try {
            location.hash = '~tools';
            await pause(400);
            location.hash = '~settings';
            await pause(2300);   // longer than a poll's turn, so one has landed; Settings' values are not back yet
            const drawn = !!document.querySelector('#settingsPage .settings');
            let direct = 'kept';
            try { window.studioSettings.refresh(window.RE.state.checks); } catch (err) { direct = String(err); }
            return [drawn, direct, errors];
          } finally { window.fetch = real; console.error = log; }
        })()""")
        self.assertEqual(said, [False, "kept", []])
        self.until("document.querySelector('#settingsPage .settings')", "Settings drawn once its values are back")

    # ---- right-click options (docs/the-look.md, "Right-click options") ----

    def right_click(self, target):
        """A right-click near the top left of the element `target` (a JavaScript expression), as a mouse gives it: the
        element is scrolled to the top of what scrolls it, and clicked where it shows (a tool open with its results can
        be taller than the window, and what scrolls it ends under the page's top)."""
        self.page.evaluate(f"{target}.scrollIntoView({{ block: 'start' }})")
        self.page.pump(0.3)   # the scroll is over before the list opens: a scroll closes it
        x, y = self.page.evaluate(f"""(() => {{ const el = {target}; const r = el.getBoundingClientRect();
          let box = {{ left: Math.max(r.left, 0), top: Math.max(r.top, 0), right: Math.min(r.right, innerWidth), bottom: Math.min(r.bottom, innerHeight) }};
          for (let n = el.parentElement; n && n !== document.documentElement; n = n.parentElement) {{
            if (getComputedStyle(n).overflow === 'visible') continue;
            const c = n.getBoundingClientRect();
            box = {{ left: Math.max(box.left, c.left), top: Math.max(box.top, c.top), right: Math.min(box.right, c.right), bottom: Math.min(box.bottom, c.bottom) }};
          }}
          return [box.left + Math.min(60, (box.right - box.left) / 2), box.top + Math.min(14, (box.bottom - box.top) / 2)]; }})()""")
        for kind, button, buttons in (("mouseMoved", "none", 0), ("mousePressed", "right", 2), ("mouseReleased", "right", 0)):
            self.page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": button, "buttons": buttons,
                                                        "clickCount": 0 if kind == "mouseMoved" else 1})
        self.page.pump(0.2)

    def menu_items(self):
        """The open list's options: [label, in red, turned off]; [] when none is open."""
        return self.page.evaluate("[...document.querySelectorAll('.ctx-menu .ctx-item')].map((b) =>"
                                  " [b.textContent, b.classList.contains('danger'), b.getAttribute('aria-disabled') === 'true'])")

    def options_of(self, target):
        self.right_click(target)
        items = self.menu_items()
        self.assertTrue(items, f"a right-click on {target} opened no list")
        return items

    def choose(self, label):
        self.page.evaluate(f"[...document.querySelectorAll('.ctx-menu .ctx-item')].find((b) => b.textContent === {json.dumps(label)}).click()")
        self.until("!document.querySelector('.ctx-menu')", f"choosing {label} left the list open")

    def confirm_in_dialog(self, label):
        self.page.evaluate(f"[...{OPEN_DIALOG}.querySelectorAll('button')].find((b) => b.textContent.trim() === {json.dumps(label)}).click()")

    def test_31_right_click_gives_a_things_own_options_and_delete_goes_the_studios_way(self):
        """A right-click on a subject, a finding, a tool and a run lists what its own buttons do, in their words, Delete
        last and in red, and each option does what its button does. Remove subject and Delete finding ask as the studio's
        own Remove asks, and remove it the same way. The menu's nav tabs keep the browser's own menu."""
        app = self.httpd.demo["app"]
        self.go(app)
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('engineBtn').hidden",
                   "the subject page did not open")
        self.until("!(RE.state.job && RE.state.job.status === 'running')", "an earlier run did not end", timeout=60)
        # a subject in the list: Open, the bar's engine button in its own words, Subject settings, the path, Remove last
        row = f"document.querySelector('#list li[data-slug=\"{app}\"]')"
        engine = self.page.evaluate("document.getElementById('engineBtn').textContent.trim()")
        self.assertEqual(self.options_of(row), [["Open", False, False], [engine, False, False], ["Subject settings", False, False],
                                                ["Copy the path", False, False], ["Remove subject", True, False]])
        self.assertTrue(self.page.evaluate(f"{row}.classList.contains('ctx-on')"), "the subject is not marked while its list is open")
        self.escape()
        self.until("!document.querySelector('.ctx-menu')", "Escape did not close the list")
        tool = self.httpd.demo["tool"]
        self.right_click(f"document.querySelector('#list li[data-slug=\"{tool}\"]')")
        self.choose("Open")
        self.until(f"location.hash === {json.dumps('#' + tool)}", "Open did not open the subject")
        self.right_click(f"document.querySelector('#list li[data-slug=\"{tool}\"]')")
        self.choose("Subject settings")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('#sd-name').value === 'Updater utility'",
                   "Subject settings did not open the subject's own dialog")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close Subject settings")
        # the menu's nav tabs keep the browser's own menu
        self.right_click("document.getElementById('openTools')")
        self.assertEqual(self.menu_items(), [], "a nav tab opened a list")

        # Remove subject, from a right-click: asked as the dialog's Remove asks, then gone as it goes (the target stays)
        sample = self.tmp / "samples" / "throwaway-sample.bin"
        sample.write_bytes(b"MZ invented bytes for a right-click check")
        slug = self.page.evaluate(f"RE.post('/api/subjects/new', {{ kind: 'executable', name: 'Throwaway sample',"
                                  f" path: {json.dumps(str(sample))} }}).then((r) => RE.refresh().then(() => r.slug))")
        self.assertTrue(slug, "the throwaway subject was not added")
        mine = f"document.querySelector('#list li[data-slug=\"{slug}\"]')"
        self.until(mine, "the throwaway subject is not in the list")
        self.right_click(mine)
        self.choose("Remove subject")
        self.until(OPEN_DIALOG, "Remove subject asked nothing")
        asked = self.page.evaluate(f"{OPEN_DIALOG}.textContent")
        self.assertIn("Remove Throwaway sample?", asked)
        self.assertIn("This forgets Throwaway sample here", asked)
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the question")
        self.page.pump(0.5)
        self.assertTrue(self.page.evaluate(f"!!{mine}"), "a subject went without a yes")
        self.right_click(mine)
        self.choose("Remove subject")
        self.until(OPEN_DIALOG, "Remove subject asked nothing the second time")
        self.confirm_in_dialog("Remove subject")
        self.until(f"!{mine} && !RE.state.subjects.some((s) => s.slug === {json.dumps(slug)})", "the subject was not removed")
        self.assertFalse((self.tmp / "data" / "subjects" / slug).exists(), "its folder on this PC is still there")
        self.assertTrue(sample.exists(), "the target file itself was touched")

        # a finding: Open, then what the buttons in it do, Delete finding last
        self.go(app)
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .pn-card').length >= 3", "the subject's findings")
        card = "document.querySelector('#subjectPage .pn-card')"
        tool_name = self.page.evaluate("document.querySelector('#subjectPage .pn-card small').textContent.split(' · ')[0]")
        items = self.options_of(card)
        labels = [label for label, *_ in items]
        self.assertEqual(labels[0], "Close" if self.page.evaluate(f"{card}.querySelector('.ev').open") else "Open")
        for label in ("Run again", f"Open {tool_name} in Tools", "Copy JSON"):
            self.assertIn(label, labels)
        self.assertLess(labels.index("Run again"), labels.index(f"Open {tool_name} in Tools"))
        self.assertLess(labels.index(f"Open {tool_name} in Tools"), labels.index("Copy JSON"))
        self.assertEqual(items[-1], ["Delete finding", True, False])
        self.assertEqual([label for label, danger, _ in items if danger], ["Delete finding"])
        if labels[0] == "Close":
            self.choose("Close")
            self.until(f"!{card}.querySelector('.ev').open", "Close did not close the finding")
            self.right_click(card)
        self.choose("Open")
        self.until(f"{card}.querySelector('.ev').open && {card}.querySelector('.ev-body')", "Open did not open the finding")
        before, first = self.page.evaluate(f"[document.querySelectorAll('#subjectPage .pn-card').length, {card}.dataset.key]")
        self.right_click(card)
        self.choose("Run again")
        self.until(f"document.querySelector('#subjectPage .pn-card[data-key=\"{first}\"] .ev-page')",
                   "Run again showed no result in the finding", timeout=40)
        self.until(f"document.querySelectorAll('#subjectPage .pn-card').length === {before + 1}", "Run again added no finding")
        # Delete finding: asked first, then gone from the page and from this PC
        key = self.page.evaluate(f"{card}.dataset.key")
        total = lambda: self.page.evaluate(f"RE.api('/api/evidence?slug={app}').then((r) => r.total)")  # noqa: E731
        had = total()
        self.right_click(card)
        self.choose("Delete finding")
        self.until(OPEN_DIALOG, "Delete finding asked nothing")
        self.assertIn("Delete this finding?", self.page.evaluate(f"{OPEN_DIALOG}.textContent"))
        self.confirm_in_dialog("Delete finding")
        self.until(f"!document.querySelector('#subjectPage .pn-card[data-key=\"{key}\"]')", "the finding stayed on the page")
        self.assertEqual(total(), had - 1, "the finding is still kept")

        # Claude's reply: its copy button, in its words
        self.assertEqual(self.options_of("document.querySelector('#messages .msg.claude')"), [["Copy Claude’s reply", False, False]])
        self.escape()

        # a tool: Open and its star; once open, Run and the buttons under its form; a run: Show in findings, Remove last
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tool-binary_overview')", "the Tools page")
        self.clear_search()
        self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=\"all\"]').click();"
                           "{ const t = document.getElementById('tool-binary_overview'); if (t.classList.contains('open')) t.querySelector('.tl-toggle').click(); }")
        box = "document.getElementById('tool-binary_overview')"
        star = "Remove from favourites" if self.page.evaluate("RE.store.get('tools.favourites', []).includes('binary_overview')") else "Add to favourites"
        self.assertEqual([label for label, *_ in self.options_of(box)], ["Open", star])
        self.choose("Open")
        self.until(f"{box}.classList.contains('open') && {box}.querySelector('form')", "Open did not open the tool")
        self.assertEqual([label for label, *_ in self.options_of(box)],
                         ["Close", "Run", star, "Reset", "Copy arguments", "Paste arguments…"])
        runs = self.page.evaluate(f"{box}.querySelectorAll('.tl-run').length")
        self.choose("Run")
        self.until(f"{box}.querySelectorAll('.tl-run').length === {min(runs + 1, 5)} && "
                   f"!{box}.querySelector('.tl-run .tl-run-status').classList.contains('running')", "Run ran nothing", timeout=40)
        run = f"{box}.querySelector('.tl-run')"
        self.assertEqual(self.options_of(run), [["Show in findings", False, False], ["Remove this result", True, False]])
        self.choose("Remove this result")
        self.until(f"{box}.querySelectorAll('.tl-run').length === {min(runs + 1, 5) - 1}", "Remove this result removed nothing")
        self.assert_no_page_errors("using the right-click options")

    # ---- the Tools page's top (docs/the-look.md) ----

    def test_32_the_tools_page_opens_with_the_tall_top_settings_has(self):
        """Every page opens with a band of the studio's colour, its own sticker inside (docs/the-look.md). A subject's bar
        is compact, as a workspace's is; the Tools page, a page of its own, opens with the tall top Settings has (its
        title large over a hand's stroke, its sticker large, a phone's sticker kept) at every width the layout changes
        at. The top folds as the page scrolls, and the tools' side, held in view as the list scrolls, stays wholly in
        view under it at every point of the fold, on a window short enough that the side scrolls on its own."""
        top = """(() => { const h1 = document.getElementById('title'), art = document.querySelector('#topArt img');
          return { height: Math.round(document.getElementById('top').getBoundingClientRect().height),
                   title: getComputedStyle(h1).fontSize, stroke: getComputedStyle(h1, '::after').content !== 'none',
                   art: art && art.getClientRects().length ? art.offsetWidth : 0 }; })()"""   # its size, not its tilted box
        side = """(() => { const page = document.getElementById('toolsPage'), side = page.querySelector('.tl-side');
          const p = page.getBoundingClientRect(), s = side.getBoundingClientRect();
          return { top: document.getElementById('top').getBoundingClientRect().height, held: Math.abs(s.top - p.top
                   - parseFloat(getComputedStyle(page).paddingTop)) <= 1, below: s.bottom - p.bottom,
                   tight: side.scrollHeight > p.bottom - s.top }; })()"""
        seen, tops, held, cut, tight = {}, [], [], [], False
        try:
            for width, height in LOOK_SIZES:
                self.size(width, height)
                for view, ready in (("~settings", "#settingsPage .settings"), ("~tools", "#toolsPage .tl-tool")):
                    self.go(view)
                    self.until(f"!!document.querySelector({json.dumps(ready)}) && document.querySelector('#topArt img')"
                               " && document.querySelector('#topArt img').complete", f"{view} at {width} px")
                    self.page.evaluate(f"({SCROLL})(0)")
                    self.page.pump(0.4)
                    self.page.evaluate(f"({SETTLE})()")
                    self.page.pump(0.2)
                    seen[view, width] = self.page.evaluate(top)
            # the fold, where the page scrolls in its own pane and the side is held (from 1181 px), on a window a little
            # shorter than the side needs under the folded top
            self.size(1440, 900)
            self.page.pump(0.4)
            self.size(1440, self.page.evaluate("document.querySelector('#toolsPage .tl-side').scrollHeight") + 120)
            for by in (0, 40, 70, 90, 110, 130, 140, 200, 400):
                self.page.evaluate(f"document.getElementById('toolsPage').scrollTop = {by}")
                self.page.pump(0.3)
                now = self.page.evaluate(side)
                tops.append(now["top"])
                if now["held"]:
                    held.append(by)
                    tight = tight or now["tight"]
                    if now["below"] > 0.5:
                        cut.append(f"scrolled {by} px: the side ends {now['below']:.0f} px below the window")
        finally:
            self.page.evaluate(f"({SCROLL})(0)")
            self.size(self.browser.width, self.browser.height)
        differ = {width: [seen["~tools", width], seen["~settings", width]] for width, _ in LOOK_SIZES
                  if seen["~tools", width] != seen["~settings", width]}
        self.assertEqual(differ, {}, "the Tools page's top is not Settings' (its height, title, stroke and sticker; Tools first)")
        self.assertEqual([width for width, _ in LOOK_SIZES if not seen["~tools", width]["art"]], [], "the Tools page's top has no sticker")
        self.assertEqual([width for width, _ in LOOK_SIZES if width > 760 and seen["~tools", width]["height"] < 150], [],
                         "the Tools page's top is not tall")
        self.assertLess(tops[-1], tops[0], "the Tools page's top did not fold as the page scrolled")
        self.assertEqual(cut, [])
        self.assertTrue(held and tight, f"the side was never held with less room than it needs (held at {held})")

    def test_99_no_errors_along_the_way(self):
        self.assert_no_page_errors("while using the page")


if __name__ == "__main__":
    unittest.main()
