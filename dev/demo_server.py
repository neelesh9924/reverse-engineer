"""Run the studio on stand-ins with sample data, for screenshots, the UI smoke test, and trying the UI.

Nothing real runs: the engine is tests/fake_rea.py (in its --demo mode), Claude is tests/fake_claude.py and a website
subject's browser is tests/fake_cdp.py. The Tools page reads the real REA catalogue when a built checkout sits beside
this project (it reads one JSON file; REA itself is never started), so it lists every real tool; otherwise it uses the
stand-in catalogue from tests/support.py. Data goes to a temporary folder, never to data/.

The sample is made up: a developer checking their own app's release build ("Pocket Ledger 1.4.2", an APK), the build
before it, a helper program with nothing found yet, and the app's docs site. Its findings come from real calls to the
stand-in engine, recorded the way the studio records any tool result, so they have the same shape as real ones (canned
content); Claude's answer about them carries the steps its run would have, each REA call with the arguments it gave.
The bench's backends are stand-in files in the temporary folder, so it shows the same instruments on any PC.

Run from the project root:  py -3 dev/demo_server.py [--port N]
It prints the link to open; Ctrl+C stops it.
"""
import argparse
import json
import secrets
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
for _path in (ROOT, TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

TOKEN = secrets.token_urlsafe(24)   # this run's sign-in link; a new one each time

ANSWER = (
    "**Partly.** The string `https://staging.example.com/v2` is in the release build (seen directly). "
    "`SyncClient.baseUrl()` returns it when the build's flavour, `BuildConfig.FLAVOR`, is `\"qa\"` (worked out from the "
    "decompiled code).\n\n"
    "Nothing shows the release flavour taking that branch, but nothing rules it out either: I left it as an open question.")


def real_or_fake_rea(tmp):
    """The real built checkout beside this project (its catalogue file only), else a stand-in whose catalogue also lists
    what the demo's engine (tests/fake_rea.py --demo) answers for the made-up app: its tools and REA's workflow for open
    questions, so the demo is the same with or without a built REA beside it."""
    real = ROOT.parent / "rea"
    if (real / "dist" / "mcp-catalog.json").is_file():
        return real
    import fake_rea
    import support

    root = support.fake_rea_checkout(tmp)
    path = root / "dist" / "mcp-catalog.json"
    catalogue = json.loads(path.read_text(encoding="utf-8"))
    have = {t["name"] for t in catalogue["tools"]}
    catalogue["tools"] += [t for t in fake_rea.DEMO_TOOLS if t["name"] not in have]
    catalogue["prompts"] += fake_rea.DEMO_PROMPTS
    path.write_text(json.dumps(catalogue), encoding="utf-8")
    return root


def _say(message):
    print(f"  demo: {message}", file=sys.stderr, flush=True)


def _record(studio, slug, engine, name, arguments, source):
    """Run one tool on the stand-in engine and keep its result as a finding."""
    try:
        result = engine.call(name, arguments)
        return studio.assistant.record(slug, name, arguments, result, source=source)
    except Exception as exc:
        _say(f"{name} on {slug} was not recorded: {exc}")
        return None


def _website_findings(studio, slug, url):
    from app import catalog, webtarget

    try:
        engine = studio.open_engine(slug)
        info = studio.web.open(slug, url)
    except Exception as exc:
        _say(f"the website sample was not opened: {exc}")
        return
    for name in ("inspect_web_page", "capture_web_screenshot"):
        tool = catalog.tool(name)
        props = ((tool or {}).get("inputSchema") or {}).get("properties") or {}
        try:
            arguments = webtarget.pin_web_arguments(props, {}, info, name)
        except Exception as exc:
            _say(f"{name} was not pinned to the sample browser: {exc}")
            continue
        _record(studio, slug, engine, name, arguments, "tools")


def _backends(tmp):
    """Stand-in backends in the temporary folder: the bench shows JADX, apktool, Ghidra and Java on, ADB and Frida off."""
    tools = tmp / "tools"
    (tools / "jdk-21").mkdir(parents=True, exist_ok=True)
    (tools / "ghidra_11.2").mkdir(parents=True, exist_ok=True)
    for name in ("jadx-mcp.jar", "apktool.bat"):
        (tools / name).write_bytes(b"stand-in for the demo\n")
    return {"java": {"active": True, "path": str(tools / "jdk-21")},
            "ghidra": {"active": True, "path": str(tools / "ghidra_11.2")},
            "jadx": {"active": True, "path": str(tools / "jadx-mcp.jar")},
            "apktool": {"active": True, "path": str(tools / "apktool.bat")},
            "adb": {"active": False, "path": ""}, "frida": {"active": False, "path": ""}}


def build(tmp, port=0):
    """Configure the studio on stand-ins with sample subjects. Returns the running httpd, with
    httpd.demo = {"app", "older", "tool", "website"}: the sample subjects' slugs."""
    from app import config, server, subjects
    from app.claude import ClaudeRunner
    import support

    tmp = Path(tmp)
    data = tmp / "data"
    data.mkdir(parents=True, exist_ok=True)
    config.DATA_DIR = data
    # The responsible-use notice counts as read, so the pictures show a finished setup.
    (data / "settings.json").write_text(json.dumps({"rea_dir": str(real_or_fake_rea(tmp)), "notice_seen": True,
                                                    "backends": _backends(tmp)}), encoding="utf-8")
    config.load()

    httpd = server.make_server(TOKEN, port=port,
                               runner=ClaudeRunner(prefix=support.fake_claude_prefix()),
                               engine_command=support.fake_rea_cmd() + ["--demo"], web_launch=support.fake_web_launch)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    studio = httpd.studio

    samples = tmp / "samples"
    samples.mkdir(exist_ok=True)
    apk = samples / "pocket-ledger-1.4.2-release.apk"
    apk.write_bytes(b"PK\x03\x04 made-up bytes for the demo: Pocket Ledger 1.4.2, release build")
    older = samples / "pocket-ledger-1.4.1-release.apk"
    older.write_bytes(b"PK\x03\x04 made-up bytes for the demo: Pocket Ledger 1.4.1, release build")
    tool = samples / "sync-helper-0.9.exe"
    tool.write_bytes(b"MZ\x90\x00 made-up bytes for the demo")

    app_slug = subjects.create("Pocket Ledger 1.4.2", str(apk), "archive")
    older_slug = subjects.create("Pocket Ledger 1.4.1", str(older), "archive")
    tool_slug = subjects.create("Sync helper 0.9", str(tool), "executable")
    web_slug = subjects.create("Docs site", "https://docs.example.com", "website")
    httpd.demo = {"app": app_slug, "older": older_slug, "tool": tool_slug, "website": web_slug}

    # The website first: one engine runs at a time, and the APK's should be the running one.
    _website_findings(studio, web_slug, "https://docs.example.com")
    try:
        engine = studio.open_engine(app_slug)
    except Exception as exc:
        _say(f"the stand-in engine did not start: {exc}")
        return httpd

    # The build before: a first look, kept from an earlier engine session.
    for name, arguments in (("inspect_android_package", {}), ("inspect_apk_signature", {}), ("list_strings", {"detail": "summary"}),
                            ("search_strings", {"pattern": "staging", "mode": "literal"}), ("search_android_classes", {"query": "Sync"}),
                            ("inspect_android_class", {"class": "SyncClient"}), ("procedure_pseudo_code", {"procedure": "SyncClient.baseUrl"}),
                            ("decode_android_resources", {}), ("binary_overview", {})):
        _record(studio, older_slug, engine, name, arguments, "claude")

    # This build: run from the Tools page and the subject's page first, then a question to Claude.
    _record(studio, app_slug, engine, "open_binary", subjects.open_arguments(app_slug), "panel")
    _record(studio, app_slug, engine, "inspect_apk_signature", {}, "tools")
    _record(studio, app_slug, engine, "decode_android_resources", {}, "tools")
    _record(studio, app_slug, engine, "read_bytes", {"address": "0x401000", "length": 64}, "tools")
    for name, arguments in (("search_android_classes", {"query": "DebugMenu"}), ("inspect_android_class", {"class": "LedgerStore"})):
        _record(studio, app_slug, engine, name, arguments, "claude")

    subjects.add_message(app_slug, "user", "Does this release build still talk to the staging server? It shouldn’t.")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    calls = (("List Strings", "list_strings", {"detail": "summary"}), ("Inspect Android Package", "inspect_android_package", {}),
             ("Search Strings", "search_strings", {"pattern": "staging", "mode": "literal"}),
             ("Trace Android References", "trace_android_references", {"name": "BuildConfig.FLAVOR"}),
             ("Procedure Pseudo Code", "procedure_pseudo_code", {"procedure": "SyncClient.baseUrl"}),
             ("Get Call Graph", "get_call_graph", {"address": "SyncClient.baseUrl"}))
    steps = [{"at": now, "text": "Starting Claude", "detail": ""}]
    for title, name, arguments in calls:
        steps.append({"at": now, "text": title, "detail": "", "tool": name, "arguments": arguments})
        _record(studio, app_slug, engine, name, arguments, "claude")
    subjects.add_message(app_slug, "claude", ANSWER, meta="8 steps · 2 min · demo", steps=steps)
    studio.assistant.touch(app_slug)
    studio.assistant.bump()
    return httpd


def stop(httpd):
    httpd.studio.close()
    httpd.shutdown()
    httpd.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the studio on stand-ins with sample data.")
    parser.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free port)")
    args = parser.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="reverse-engineer-demo-"))
    httpd = build(tmp, args.port)
    port = httpd.server_address[1]
    print(f"Reverse Engineer demo on stand-ins (data in {tmp})")
    print(f"Open: http://127.0.0.1:{port}/auth?token={TOKEN}", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop(httpd)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
