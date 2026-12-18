"""Take the README's screenshots of the studio on stand-ins (dev/demo_server.py).

Headless Chrome or Edge with a throwaway profile is driven over DevTools (dev/cdp.py), at the owner's window: 1536 × 830
CSS px at Windows' 125% (so a picture is 1920 × 1038). Nothing real runs: the demo uses the stand-in engine, Claude and
browser, and its subjects are made up. Pictures go to docs/img/ (or the folder given).

Before every capture, the page's text, field values, placeholders and tooltips are scrubbed of this PC's details: the
Windows user name, the home folder, this project's folder and the demo's temporary folder are swapped for neutral
stand-ins (C:\\Users\\you, C:\\src\\reverse-engineer, C:\\demo). A capture is refused while any of them is still on the
page.

Run from the project root:  py -3 dev/shots.py [out-folder] [--port N]
"""
import argparse
import getpass
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _path in (ROOT, ROOT / "dev"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import cdp  # noqa: E402  (after the path tweak)
import demo_server  # noqa: E402

NEUTRAL_HOME = "C:\\Users\\you"
NEUTRAL_USER = "you"
WIDTH, HEIGHT, SCALE = 1536, 830, 1.25   # the owner's maximised window at Windows' 125%

# The workflow Claude (the stand-in) follows while a picture is taken: its REA calls, in order; the last one takes a
# while on the demo's engine, so the picture shows Claude on it.
WORKFLOW_CALLS = [("search_android_classes", {"query": "Sync"}), ("inspect_android_class", {"class": "SyncClient"}),
                  ("procedure_pseudo_code", {"procedure": "SyncClient.baseUrl"}), ("get_call_graph", {"address": "SyncClient.baseUrl"}),
                  ("find_xrefs_to_name", {"name": "FLAVOR"})]


def _variants(path):
    """The spellings a path can take on the page: as is, resolved, with forward slashes, and
    JSON-escaped (doubled backslashes) as it appears inside a raw result."""
    found = set()
    for base in {str(path), os.path.realpath(str(path))}:
        base = base.rstrip("\\/")
        if len(base) < 4:
            continue
        found.update({base, base.replace("\\", "/"), base.replace("\\", "\\\\")})
    return found


def user_names():
    names = set()
    for get in (getpass.getuser, os.getlogin, lambda: Path.home().name, lambda: os.environ.get("USERNAME", "")):
        try:
            name = get()
        except Exception:
            continue
        if name and len(name) >= 2:
            names.add(name)
    return sorted(names)


def replacements(demo_tmp):
    """(private text, neutral text) pairs, longest first so a folder inside another is matched
    before it. Each private path is also given as a forward-slash and a JSON-escaped spelling."""
    pairs = []
    for path, neutral in ((demo_tmp, "C:\\demo"), (ROOT, "C:\\src\\reverse-engineer"),
                          (ROOT.parent, "C:\\src"), (Path.home(), NEUTRAL_HOME),
                          (Path(tempfile.gettempdir()), NEUTRAL_HOME + "\\AppData\\Local\\Temp")):
        for spelling in _variants(path):
            if "/" in spelling:
                target = neutral.replace("\\", "/")
            elif "\\\\" in spelling:
                target = neutral.replace("\\", "\\\\")
            else:
                target = neutral
            pairs.append((spelling, target))
    pairs.sort(key=lambda pair: len(pair[0]), reverse=True)
    return pairs


# Installed in the page before its own scripts run, and called again before every capture. A
# MutationObserver keeps re-rendered text scrubbed too; it changes only what it must, so it
# never loops.
SCRUB_JS = r"""
(() => {
  const CONFIG = __CONFIG__;
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  // The user name wherever it stands as a word of its own (in a path, an email, a sentence).
  const word = (name, flags) => new RegExp("(?<![A-Za-z0-9_])" + esc(name) + "(?![A-Za-z0-9_])", flags);
  const rules = CONFIG.pairs.map(([from, to]) => [new RegExp(esc(from), "gi"), to]);
  for (const name of CONFIG.users) rules.push([word(name, "gi"), CONFIG.neutralUser]);
  const fix = (text) => {
    if (!text) return text;
    let out = text;
    for (const [re, to] of rules) out = out.replace(re, () => to);
    return out;
  };
  const ATTRS = ["value", "placeholder", "title", "aria-label", "href", "data-path"];
  const fixNode = (node) => {
    if (node.nodeType === 3) {
      const next = fix(node.nodeValue);
      if (next !== node.nodeValue) node.nodeValue = next;
      return;
    }
    if (node.nodeType !== 1) return;
    for (const attr of ATTRS) {
      if (!node.hasAttribute(attr)) continue;
      const was = node.getAttribute(attr), next = fix(was);
      if (next !== was) node.setAttribute(attr, next);
    }
    if ((node.tagName === "INPUT" || node.tagName === "TEXTAREA") && node.value) {
      const next = fix(node.value);
      if (next !== node.value) node.value = next;
    }
  };
  const walk = (root) => {
    fixNode(root);
    const it = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = it.nextNode(); n; n = it.nextNode()) fixNode(n);
  };
  window.__scrub = () => { if (document.documentElement) walk(document.documentElement); };
  window.__leaks = () => {
    const seen = [];
    const texts = [document.body ? document.body.innerText : ""];
    for (const el of document.querySelectorAll("input, textarea")) texts.push(el.value || "", el.placeholder || "");
    for (const el of document.querySelectorAll("[title]")) texts.push(el.title);
    const all = texts.join("\n").toLowerCase();
    for (const needle of CONFIG.needles) if (all.includes(needle.toLowerCase())) seen.push(needle);
    for (const name of CONFIG.users) if (word(name, "i").test(all)) seen.push("the user name");
    return seen;
  };
  if (!window.__scrubObserver) {
    window.__scrubObserver = new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "characterData" || r.type === "attributes") fixNode(r.target);
        else for (const n of r.addedNodes) walk(n);
      }
    });
    window.__scrubObserver.observe(document, { subtree: true, childList: true, characterData: true,
      attributes: true, attributeFilter: ATTRS });
  }
  window.__scrub();
})();
"""


def scrub_script(demo_tmp):
    pairs = replacements(demo_tmp)
    needles = sorted({spelling for spelling, _ in pairs}, key=len, reverse=True)
    config = {"pairs": pairs, "users": user_names(), "neutralUser": NEUTRAL_USER, "needles": needles}
    return SCRUB_JS.replace("__CONFIG__", json.dumps(config))


# The page at rest for a picture: finished motion finished, scroll positions kept.
SETTLE = "document.getAnimations().forEach((a) => { try { if (a.effect && a.effect.getComputedTiming().iterations !== Infinity) a.finish(); } catch {} })"


def shot(page, path, attempts=3):
    """Scrub, check nothing private is left, capture, and check again (a re-render between the
    check and the capture would otherwise slip through). Refuses rather than write a leak."""
    for _ in range(attempts):
        page.evaluate("window.__scrub && window.__scrub()")
        page.evaluate(SETTLE)
        page.pump(0.3)
        leaks = page.evaluate("window.__leaks ? window.__leaks() : ['the scrubber is not installed']")
        if leaks:
            continue
        data = page.screenshot()
        if page.evaluate("window.__leaks ? window.__leaks() : ['the scrubber is not installed']"):
            continue
        path.write_bytes(data)
        print(f"  wrote {path}")
        return
    raise SystemExit(f"Refused to write {path.name}: the page still shows private details ({len(leaks or [])} kinds).")


def wait(page, condition, timeout=15, after=0.8):
    if not page.wait(condition, timeout=timeout, after=after):
        print(f"  (gave up waiting for: {condition})")


def size(page, width=WIDTH, height=HEIGHT, scale=SCALE):
    page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False})


def theme(page, which):
    page.evaluate(f"window.studioTheme.set({json.dumps(which)})")   # headless reports a dark system theme
    wait(page, f"document.documentElement.dataset.theme === {json.dumps(which)}", after=0.4)


def go(page, hash_):
    page.evaluate(f"location.hash = {json.dumps(hash_)}")
    page.pump(0.6)


def open_finding(page, title):
    """The newest finding with this title, open beside the list."""
    wait(page, "document.querySelectorAll('#subjectPage .frow').length >= 3")
    page.evaluate(f"(() => {{ const b = [...document.querySelectorAll('#subjectPage .frow-btn')].find((x) => x.querySelector('.t b')"
                  f" && x.querySelector('.t b').textContent === {json.dumps(title)}); if (b) b.click(); }})()")
    wait(page, "!document.querySelector('#subjectPage .fd').hidden")


def start_workflow(page, slug):
    """Claude (the stand-in) on one of REA's workflows, its last call still running on the demo's engine."""
    os.environ["FAKE_CLAUDE_TOOL"] = ",".join(name for name, _ in WORKFLOW_CALLS)
    os.environ["FAKE_CLAUDE_ARGS"] = json.dumps([arguments for _, arguments in WORKFLOW_CALLS])
    page.evaluate(f"RE.post('/api/ask', {{ slug: {json.dumps(slug)}, text: 'Run Investigate a feature on the sync: where does the app decide which server to use?',"
                  " prompt: { name: 'investigate_feature', arguments: { feature: 'how the sync picks its server' } } }).then(() => RE.refresh())")
    wait(page, f"RE.state.job && RE.state.job.status === 'running' && (RE.state.job.activity || []).filter((x) => x.tool).length >= {len(WORKFLOW_CALLS)}",
         timeout=40, after=2.5)


def stop_workflow(page):
    page.evaluate("RE.post('/api/stop', {}).then(() => RE.refresh())")
    wait(page, "!(RE.state.job && RE.state.job.status === 'running')", timeout=40)
    for key in ("FAKE_CLAUDE_TOOL", "FAKE_CLAUDE_ARGS"):
        os.environ.pop(key, None)


def long_run(page):
    """A long call from the Tools page (the demo's Decompile All, reporting how far it is), left running."""
    go(page, "~tools/decompile_all")
    run = "document.querySelector('#toolsPage button[aria-label=\"Run Decompile All\"]')"
    wait(page, f"{run} && {run}.getClientRects().length > 0 && document.querySelector('#tool-decompile_all-body input').value")
    page.evaluate(f"{run}.click()")
    wait(page, "!!document.querySelector('#confirmRun, dialog[open]')", timeout=5, after=0.2)
    page.evaluate("(() => { const d = document.querySelector('dialog[open]'); if (!d) return;"
                  " const yes = [...d.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Run it'); if (yes) yes.click(); })()")
    wait(page, "!!document.querySelector('#tlRuns .run .pbar:not(.unknown)')", timeout=20, after=1.2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Take the README's screenshots of the studio on stand-ins.")
    parser.add_argument("out", nargs="?", default=str(ROOT / "docs" / "img"), help="the folder for the pictures (default docs/img)")
    parser.add_argument("--port", type=int, default=0, help="the demo's port on 127.0.0.1 (default: any free port)")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="reverse-engineer-shots-"))
    httpd = demo_server.build(tmp, args.port)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    from app import config

    chrome = config.browser_path()
    if not chrome:
        demo_server.stop(httpd)
        raise SystemExit("Chrome or Edge is needed for screenshots.")
    app = httpd.demo["app"]
    try:
        with cdp.Browser(chrome, WIDTH, HEIGHT) as browser:
            page = browser.page()
            size(page)
            page.call("Page.enable")
            page.call("Runtime.enable")
            script = scrub_script(tmp)
            page.call("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            page.navigate(f"{base}/auth?token={demo_server.TOKEN}")
            wait(page, "document.querySelectorAll('#list .nav-item, #list li').length >= 3")
            page.evaluate(script)   # in case the page loaded before the script was registered
            go(page, app)
            wait(page, "document.querySelectorAll('#subjectPage .frow').length >= 5 && document.querySelectorAll('#subjectPage .uq-item').length >= 3", timeout=30)
            theme(page, "light")
            shot(page, out / "subject-light.png")
            theme(page, "dark")
            shot(page, out / "subject-dark.png")
            theme(page, "light")

            # a finding open as evidence, while Claude follows one of REA's workflows
            start_workflow(page, app)
            open_finding(page, "Procedure Pseudo Code")
            page.evaluate("document.getElementById('thread').scrollTop = 1e6")
            shot(page, out / "findings.png")
            stop_workflow(page)

            # Tools: the tools that fit the APK, an Android tool's form beside the list, a long run with its progress and Cancel
            long_run(page)
            page.evaluate("document.getElementById('tlAll').getAttribute('aria-pressed') === 'true' && document.getElementById('tlAll').click()")
            go(page, "~tools/search_android_classes")
            wait(page, "!!document.querySelector('#tool-search_android_classes-body .tl-said')")
            page.evaluate("document.getElementById('toolsPage').scrollTop = 0")
            page.evaluate("(() => { const i = document.querySelector('#tool-search_android_classes-body .f-field[data-key=query] input'); if (i) { i.value = 'Sync';"
                          " i.dispatchEvent(new Event('input', {bubbles: true})); } })()")
            shot(page, out / "tools.png")
            wait(page, "!document.querySelector('#tlRuns .run .spin')", timeout=60, after=0.4)

            # an Android tool's result under its form
            go(page, "~tools/inspect_android_package")
            run = "document.querySelector('#toolsPage button[aria-label=\"Run Inspect Android Package\"]')"
            wait(page, f"{run} && {run}.getClientRects().length > 0 && document.querySelector('#tool-inspect_android_package-body input').value")
            page.evaluate(f"{run}.click()")
            wait(page, "!!document.querySelector('#tool-inspect_android_package-body .tl-run-status.ok, #tool-inspect_android_package-body .tl-run-status.bad')", timeout=30)
            page.evaluate("document.querySelector('#tool-inspect_android_package-body .tl-run').scrollIntoView({ block: 'start' })")
            shot(page, out / "tool-form.png")

            # the Guide: its lessons, with their pictures
            go(page, "~guide")
            wait(page, "document.querySelectorAll('#guidePage .lesson').length === 8 && [...document.querySelectorAll('#guidePage .shot-frame img.when-light')]"
                       ".every((i) => { i.loading = 'eager'; return i.complete && i.naturalWidth > 0; })", timeout=30)
            shot(page, out / "guide.png")

            go(page, "~settings")
            wait(page, "document.querySelectorAll('#settingsPage .backend').length > 0", timeout=25)
            shot(page, out / "settings.png")

            go(page, app)
            go(page, "~new")
            wait(page, "document.querySelector('dialog[open]')")
            page.evaluate("(() => { const p = document.getElementById('ns-path'); p.value = 'D:\\\\builds\\\\pocket-ledger-1.5.0-beta.apk';"
                          " p.dispatchEvent(new Event('input', {bubbles: true})); })()")
            shot(page, out / "new-subject.png")
            page.key("Escape", "Escape", 27)
            wait(page, "!document.querySelector('dialog[open]')", after=0.3)

            # the first start: every sample subject removed (the demo's folder is thrown away after)
            page.evaluate("Promise.all(RE.state.subjects.map((s) => RE.post('/api/remove', { slug: s.slug }))).then(() => RE.refresh())")
            wait(page, "!document.getElementById('emptyPage').hidden && document.querySelectorAll('#setupList .setup-row').length >= 4", timeout=20)
            shot(page, out / "first-start.png")
    finally:
        for key in ("FAKE_CLAUDE_TOOL", "FAKE_CLAUDE_ARGS"):
            os.environ.pop(key, None)
        demo_server.stop(httpd)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
