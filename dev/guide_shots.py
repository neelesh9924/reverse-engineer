"""Take the Guide's pictures (static/guide/) on the demo (dev/demo_server.py): made-up subjects, stand-ins for REA, Claude
and the observed browser.

One picture per lesson (app/guide.py LESSONS, its `shot`), in the light and the dark theme: 960 x 520 CSS px of the
window around what the lesson is about, at the owner's size (1536 x 830 CSS px at Windows' 125%, so 1200 x 650 pixels),
saved as WebP by Chrome's own capture. Like dev/shots.py it scrubs the page of this PC's user name and folders before
every capture and refuses to save a picture that still shows them. Retake them when a screen a lesson shows changes.

Run from the project root:  py -3 dev/guide_shots.py [--port N]
"""
import argparse
import base64
import json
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
import shots  # noqa: E402

OUT = ROOT / "static" / "guide"
CLIP_W, CLIP_H = 960, 520
QUALITY = 78


def capture(page, path, around, align="left", top=None):
    """Scrub, check, and save the 960 x 520 part of the window at the element `around` (a CSS selector): from its top left
    (align "left"), its top right ("right") or its centre ("centre"; its top when it is taller than the picture), kept
    inside the window. `top`, a CSS selector, puts the picture's top at that element's instead."""
    for _ in range(3):
        page.evaluate("window.__scrub && window.__scrub()")
        page.evaluate(shots.SETTLE)
        page.pump(0.3)
        if page.evaluate("window.__leaks ? window.__leaks() : ['the scrubber is not installed']"):
            continue
        box = page.evaluate(f"""(() => {{ const el = document.querySelector({json.dumps(around)}); if (!el) return null;
          const r = el.getBoundingClientRect(); const t = {json.dumps(top)} && document.querySelector({json.dumps(top)});
          return [r.left, r.top, r.right, r.bottom, innerWidth, innerHeight, t ? t.getBoundingClientRect().top : null]; }})()""")
        if not box:
            raise SystemExit(f"{path.name}: nothing on the page matches {around}")
        left, top_edge, right, bottom, width, height, given_top = box
        x = {"left": left - 10, "right": right + 10 - CLIP_W, "centre": (left + right - CLIP_W) / 2}[align]
        if given_top is not None:
            y = given_top - 10
        elif align == "centre" and bottom - top_edge <= CLIP_H - 20:
            y = (top_edge + bottom - CLIP_H) / 2
        else:
            y = top_edge - 10
        x = max(0, min(width - CLIP_W, x))
        y = max(0, min(height - CLIP_H, y))
        data = page.call("Page.captureScreenshot", {"format": "webp", "quality": QUALITY,
                                                    "clip": {"x": x, "y": y, "width": CLIP_W, "height": CLIP_H, "scale": 1}})["data"]
        if page.evaluate("window.__leaks ? window.__leaks() : ['the scrubber is not installed']"):
            continue
        path.write_bytes(base64.b64decode(data))
        print(f"  wrote {path}")
        return
    raise SystemExit(f"Refused to write {path.name}: the page still shows private details.")


def both_themes(page, name, around, align="left", ready=None, top=None):
    for theme in ("light", "dark"):
        shots.theme(page, theme)
        if ready:
            shots.wait(page, ready, after=0.4)
        capture(page, OUT / f"{name}-{theme}.webp", around, align, top)
    shots.theme(page, "light")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Take the Guide's pictures on the demo.")
    parser.add_argument("--port", type=int, default=0, help="the demo's port on 127.0.0.1 (default: any free port)")
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="reverse-engineer-guide-"))
    httpd = demo_server.build(tmp, args.port)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    from app import config

    chrome = config.browser_path()
    if not chrome:
        demo_server.stop(httpd)
        raise SystemExit("Chrome or Edge is needed for the Guide's pictures.")
    app, web = httpd.demo["app"], httpd.demo["website"]
    try:
        with cdp.Browser(chrome, shots.WIDTH, shots.HEIGHT) as browser:
            page = browser.page()
            shots.size(page)
            page.call("Page.enable")
            page.call("Runtime.enable")
            script = shots.scrub_script(tmp)
            page.call("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            page.navigate(f"{base}/auth?token={demo_server.TOKEN}")
            shots.wait(page, "document.querySelectorAll('#list li').length >= 3")
            page.evaluate(script)

            # 1. what the studio is for: a subject as a case, its engine running, its open questions listed
            shots.go(page, app)
            shots.wait(page, "document.querySelectorAll('#subjectPage .frow').length >= 5 && document.querySelectorAll('#subjectPage .uq-item').length >= 3", timeout=30)
            page.evaluate("document.getElementById('main').scrollTop = 0")
            both_themes(page, "case", "#stage")

            # 3. reading a finding: one open beside the list, as evidence
            shots.open_finding(page, "Procedure Pseudo Code")
            both_themes(page, "finding", "#subjectPage .case")
            page.evaluate("document.querySelector('#subjectPage .fd [data-act=close-finding]').click()")
            page.pump(0.4)

            # 4. still open: REA's questions, each with how much it matters and its evidence for and against
            page.evaluate("document.querySelector('#pn-unknowns .uq-item[data-key=unk_1] .uq-q').getAttribute('aria-expanded') === 'false' && "
                          "document.querySelector('#pn-unknowns .uq-item[data-key=unk_1] .uq-q').click()")
            both_themes(page, "open", "#pn-unknowns", align="right")

            # 5. workflows: REA's own step-by-step investigations, to pick from
            page.evaluate("RE.shell.chooseWorkflow()")
            shots.wait(page, "!!document.querySelector('dialog[open] .pick-list')")
            both_themes(page, "workflows", "dialog[open]", align="centre")
            page.key("Escape", "Escape", 27)
            shots.wait(page, "!document.querySelector('dialog[open]')", after=0.3)

            # 6. the Tools page: the tools that fit the APK, one tool's form in plain words beside the list
            shots.go(page, "~tools")
            shots.wait(page, "!!document.getElementById('tlAll')")
            page.evaluate("document.getElementById('tlAll').getAttribute('aria-pressed') === 'true' && document.getElementById('tlAll').click()")
            shots.go(page, "~tools/search_android_classes")
            shots.wait(page, "!!document.querySelector('#tool-search_android_classes-body .tl-said')")
            page.evaluate("document.getElementById('toolsPage').scrollTop = 0")
            page.evaluate("(() => { const i = document.querySelector('#tool-search_android_classes-body .f-field[data-key=query] input'); if (i) { i.value = 'Sync';"
                          " i.dispatchEvent(new Event('input', {bubbles: true})); } })()")
            both_themes(page, "tools", "#toolsPage .tl-main")

            # 2. your first website: New subject with a site's address pasted, the kind turned to Website
            shots.go(page, app)
            shots.go(page, "~new")
            shots.wait(page, "!!document.querySelector('dialog[open]')")
            page.evaluate("(() => { const p = document.getElementById('ns-path'); p.value = 'https://docs.example.com';"
                          " p.dispatchEvent(new Event('input', {bubbles: true})); })()")
            shots.wait(page, "document.querySelector('dialog[open] .kind-radio:checked').value === 'website'")
            both_themes(page, "website", "dialog[open]", align="centre")
            page.key("Escape", "Escape", 27)
            shots.wait(page, "!document.querySelector('dialog[open]')", after=0.3)

            # 8. responsible use: what the studio and REA are for, in Settings
            shots.go(page, "~settings/notice")
            shots.wait(page, "!!document.getElementById('set-notice')", timeout=25)
            page.evaluate("document.getElementById('set-notice').scrollIntoView({ block: 'start' })")
            # from its right edge, so the backends beside it (and the program paths this PC has) stay out of the picture
            both_themes(page, "responsible", "#set-notice", align="right")

            # 7. what leaves this PC: the first start says it plainly (every sample subject removed; the demo's folder goes after)
            shots.go(page, web)
            page.evaluate("Promise.all(RE.state.subjects.map((s) => RE.post('/api/remove', { slug: s.slug }))).then(() => RE.refresh())")
            shots.wait(page, "!document.getElementById('emptyPage').hidden && document.querySelectorAll('#setupList .setup-row').length >= 4", timeout=20)
            both_themes(page, "leaves", "#emptyPage .honest", align="centre", top="#firstKinds")
    finally:
        demo_server.stop(httpd)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
