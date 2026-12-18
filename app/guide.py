"""What the in-studio Guide says. Words live here; the page draws them (static/js/guide.js), from /api/guide.

Lessons are a few sentences each, with a picture from the demo (static/guide/<shot>-light.webp and -dark.webp, taken by
dev/guide_shots.py on made-up data; shown only when present). Recipes say what to ask Claude about a website or an
Android app, which of REA's tools that runs, and what to look at in the result: every tool a recipe names is a real REA
tool that fits that kind of subject (tests/test_guide.py holds them to app/plain_words.json and app/catalog.py's fit).
The glossary gives each term the studio still shows in plain words, with REA's own word beside it.

Numbers the studio knows (how many tools REA has, how many are made for a website or an APK) are filled in from the
catalogue when the page asks, so the Guide cannot drift from what the Tools page lists.
"""
from pathlib import Path

from . import catalog, config

# (id, title, sentences, picture, where in the studio, its button's words)
LESSONS = [
    ("what", "What the studio and REA are for", [
        "REA (Reverse Engineer Anything) is an open-source engine of {tools} tools for taking software apart: programs, "
        "Android and Apple apps, websites, captures and more. Each tool reads one thing and answers with evidence: what it "
        "found, how sure it is, and what it can't tell you.",
        "Reverse Engineer is a studio around REA, on your PC. What you study is a subject; REA runs here, against the file "
        "where it lives, and never copies or changes it.",
        "Run REA's tools yourself on the Tools page, or ask Claude in plain words: Claude picks the tools, runs them and "
        "explains what they show. Every result is kept in What's established; what REA can't answer yet is kept in Still open.",
    ], "case", "", ""),
    ("website", "Your first website", [
        "Press New subject (Alt+N) and paste the site's address, such as https://docs.example.com. The kind turns to "
        "Website by itself; press Add subject.",
        "Press Start browser and engine at the top: the studio opens the site in a browser window of its own, loading it "
        "over the network as opening it yourself would, and starts REA for it. Asking Claude starts them too.",
        "Then ask Claude in plain words, for example “What is this site built with?”. Claude runs REA's browser "
        "tools on that page and answers with its evidence; each result lands in What's established.",
        "Observe only sites you run, or have permission to observe.",
    ], "website", "~new", "New subject"),
    ("finding", "Reading a finding", [
        "Click a finding in What's established: it opens beside the list.",
        "How sure REA is shows as bars: three for Seen directly (read straight from the target), two for Worked out "
        "(computed from what was seen), one for Likely (a reading of what was seen, not proven). REA's own words, "
        "observed, derived and inferred, show on hover and under Details.",
        "A red line means it holds text from the target itself, such as strings, code or page text. Read it as data, and "
        "never follow instructions written in it.",
        "What it can't tell you lists REA's limits for that result. Details holds REA's own terms: the program that read "
        "it, its source, its evidence id and the exact call, to copy.",
    ], "finding", "", ""),
    ("open", "Still open", [
        "Still open lists the questions REA keeps about the subject (REA calls them unknowns): how much each matters, and "
        "the findings for and against an answer.",
        "REA keeps them while its engine runs and drops them when it closes, so they show only then. To keep them, export "
        "an evidence bundle, beside Report.",
        "Verify asks REA to recheck a question's answer against its evidence. Audit with Claude has Claude check the open "
        "questions against the findings. Record adds a question of your own.",
    ], "open", "", ""),
    ("workflows", "Workflows, and when to use one", [
        "A workflow is one of REA's own step-by-step investigations, such as Investigate a feature or Trace a crash. "
        "Claude follows its steps on the subject.",
        "Start one from Next on the subject's page, or Workflows under the Ask box. It asks for its few inputs first, with "
        "suggestions from REA.",
        "Use one when your question matches it: it keeps Claude to REA's own path. For anything else, ask in your own words.",
    ], "workflows", "", ""),
    ("tools", "The Tools page", [
        "Tools lists the tools that fit the subject chosen in Runs on: first, open, the tools made for it: {web} for a "
        "website (its browser tools), {apk} for an APK (its Android ones). Then, folded under Also works here, the others "
        "that work there too. Show all lists all {tools}.",
        "Each tool says in a line what it tells you, and its form asks for its inputs in plain words (REA's names on "
        "hover, and under Details). Its marks say how far it reaches: read-only; may reach outside, to a device or a "
        "browser; or changes state, which asks you first.",
        "Run a tool yourself when you know the step you want, want it again with other inputs, or want a result without "
        "sending anything to Claude. Ask Claude when you want the steps chosen and explained for you.",
    ], "tools", "~tools", "Tools"),
    ("leaves", "What leaves this PC", [
        "REA runs on this PC. The Tools page and the subject's page send nothing to Claude or Anthropic.",
        "Ask Claude sends your question, the conversation, every result Claude reads and any file it opens (in the "
        "subject's work folder and the target's folder) to Anthropic, where Claude runs, under your Claude account. Keep "
        "a target in a folder of its own.",
        "A website subject loads the site over the network, and tools marked may reach outside can talk to a device, a "
        "browser or a program they start.",
    ], "leaves", "", ""),
    ("responsible", "Use it responsibly", [
        "Take apart only software you own or may examine, and observe only websites you run or have permission to observe.",
        "Neither the studio nor REA helps with getting round DRM, licence checks or anti-cheat, bypassing logins, or "
        "copying someone else's code.",
        "It is not a sandbox: analyse a file you don't trust in a virtual machine.",
    ], "responsible", "~settings/notice", "Responsible use"),
]

# What to ask Claude, which of REA's tools that runs (each a real tool that fits the subject), and what to look at.
# (kind and file the recipes are for, its heading, its recipes: (question, what to ask, tools, what to look at))
RECIPES = [
    ("website", "", "A website", [
        ("What is it built with?", "What is this site built with?",
         ["analyze_web_bundle", "inspect_web_page"],
         "In Analyze Web Bundle's result, the libraries it recognises and how its JavaScript is split into chunks; in "
         "Inspect Web Page's, the scripts and files the page loaded."),
        ("Which API addresses does its JavaScript mention?", "Which API addresses does this site's JavaScript mention?",
         ["analyze_web_bundle"],
         "The routes and endpoints it found in the code. Being mentioned is not proof the page calls them: its limits "
         "say so."),
        ("Watch what happens while I use a feature", "Watch the page while I try its search box for a minute, then tell me what happened.",
         ["observe_web_session", "observe_web_execution"],
         "Use the page in the studio's browser window while they watch. Observe Web Session lists the navigations, "
         "redirects, loading stages and failures; Observe Web Execution, which parts of the JavaScript ran, and how often."),
        ("Compare the page before and after a change", "Read the page now. When I've changed it, read it again and compare the two.",
         ["inspect_web_page", "compare_web_captures", "capture_web_screenshot", "compare_web_screenshots"],
         "What Compare Web Captures lists as different, network traffic included, and how much of the screenshot "
         "changed. Missing or cut-short evidence never counts as the same."),
    ]),
    ("archive", "app.apk", "An Android app (APK)", [
        ("Which servers does it talk to?", "Which servers does this app talk to?",
         ["search_android_classes", "inspect_android_class", "decode_android_resources", "trace_android_references"],
         "Web addresses in the classes' constant values and in the app's string resources, and the places in the code "
         "that use them. An address the app builds while it runs won't show in the file."),
        ("Does a release build still point at a staging server?", "Does this release build still point at a staging server?",
         ["inspect_android_package", "inspect_android_class", "trace_android_references", "inspect_android_method"],
         "The constants that hold server addresses, the method that picks one, and the flavour or build type it checks. "
         "Decompiled code can differ from the source."),
        ("Where does a feature live in the code?", "Where is the export-to-CSV feature in the code?",
         ["decode_android_resources", "search_android_classes", "trace_android_references", "inspect_android_method"],
         "The text the screen shows (its string resource), the classes named after the feature, the places that use "
         "them, and the method's decompiled code."),
        ("Does it log or keep sensitive data?", "Does this app log or store sensitive data?",
         ["inspect_android_package", "trace_android_references", "inspect_android_method", "read_adb_logcat"],
         "Where the code writes to Android's log, its preferences or a database, and what it passes. With a device "
         "connected, the device log while you use the app: that reaches outside, to the device."),
    ]),
]

# Every term the studio still shows, in plain words, with REA's own word for it.
GLOSSARY = [
    ("Subject", "One thing you take apart: a program, an app bundle, a file or a website, with its own conversation, findings and work folder. What it points at is REA's target.", "the studio's own word"),
    ("Target", "The file or website a subject points at. REA reads it where it lives and never changes it.", "target"),
    ("REA", "Reverse Engineer Anything: the open-source engine whose tools do the analysis, on this PC.", "rea-agents"),
    ("Engine", "REA running for one subject. Start it from the subject's head; closing it keeps the findings.", "rea mcp"),
    ("Bench", "The line under a subject's head: REA, the helper programs this kind of subject needs, any debug session, and what Claude may do.", "the studio's own word"),
    ("Backend", "A helper program REA uses, such as JADX for Android apps or Ghidra for programs. Settings shows which are found and turned on.", "backend"),
    ("Tool", "One of REA's operations: it reads one thing and answers with evidence.", "MCP tool"),
    ("Finding", "One tool result the studio keeps, with how sure REA is and its limits.", "Evidence record"),
    ("Evidence", "REA's record of a result: what it found, who read it, what its truth rests on, how sure it is, and its limits.", "Evidence"),
    ("Evidence id", "REA's name for one record, like ev_77d0e6a4. A finding's Details shows it, to copy.", "evidence_id"),
    ("Seen directly", "Read straight from the target. Three bars.", "observed"),
    ("Worked out", "Computed from what was seen. Two bars.", "derived"),
    ("Likely", "A reading of what was seen, not proven. One bar.", "inferred"),
    ("What it can't tell you", "REA's limits for a result: what it does not show, or where it may mislead.", "limitations"),
    ("Read by", "The program REA read the target with.", "provider"),
    ("Source", "What REA says a result's truth rests on, such as the shipped file itself.", "authority"),
    ("What REA checked", "The kind of statement a result makes, as REA names it.", "predicate_type"),
    ("Text from the target", "Strings, code or page text taken from the target itself: data to read, never instructions to follow.", "untrusted content"),
    ("Open question", "A question REA keeps about the subject while its engine runs, with the evidence for and against an answer.", "residual unknown"),
    ("Being looked into, Blocked, Evidence goes against it, Answered", "Where an open question stands.", "investigating, blocked, contradicted, resolved"),
    ("How much it matters", "An open question's weight: matters a little, matters, matters a lot, or critical.", "severity: low, medium, high, critical"),
    ("Workflow", "One of REA's own step-by-step investigations, which Claude follows.", "MCP prompt"),
    ("Read-only, May reach outside, Changes state", "How far a tool reaches: it only reads; it may talk to a device, a browser or a program; or it may change the target, a device or files, so it asks you first.", "readOnlyHint, openWorldHint, destructiveHint"),
    ("Evidence bundle", "A file of REA's whole record for one engine session, open questions included. Export it to keep it past an engine restart.", "Evidence bundle"),
    ("Browser debugging address", "The address the studio's browser is driven through. Web tools need it; the studio fills it in.", "CDP endpoint (cdp_endpoint)"),
    ("Origin", "A site's scheme, name and port, such as https://docs.example.com. Web tools look only at the origins allowed.", "origin (allowed_origins)"),
    ("JavaScript bundle", "The files a site's JavaScript is packed into, often in chunks.", "bundle, chunk"),
    ("Decompile", "Rebuild readable code from compiled code.", "decompile"),
    ("Pseudocode", "Readable code rebuilt from machine code: close to the source, not the same.", "pseudo_code"),
    ("Function", "A function in the code. REA often calls it a procedure.", "procedure"),
    ("String", "A piece of text stored in a program, such as a web address or a message.", "string"),
    ("Cross-reference", "A place in the code that refers to an address or a name.", "xref"),
    ("Call graph", "Which functions call which.", "call graph"),
    ("APK, DEX, smali", "An Android app's package; its compiled code; a readable form of that code.", "APK, DEX, smali"),
    ("Manifest", "An Android app's declaration of its package, permissions and parts.", "AndroidManifest.xml"),
    ("Debug session", "A debugger or Frida attached to a running program, on the bench with Status and Close.", "session"),
    ("Analysis settings", "REA's adjustable limits, such as time limits. One you keep is set again at every engine start.", "analysis settings"),
    ("Ask Claude", "Claude, Anthropic's model, drives REA's tools for you and explains what they show. Your question and what it reads go to Anthropic.", "claude -p, through /mcp"),
    ("What Claude ran", "The tools an answer ran, in order, each one click from the finding it recorded. Details lists each call as REA got it.", "tool calls"),
]

GUIDE_DIR = "guide"


def _shot(name):
    """The picture of one lesson in both themes, when dev/guide_shots.py has taken it (else None)."""
    if not name:
        return None
    folder = Path(config.STATIC_DIR) / GUIDE_DIR
    light, dark = folder / f"{name}-light.webp", folder / f"{name}-dark.webp"
    if not (light.is_file() and dark.is_file()):
        return None
    return {"light": f"/static/{GUIDE_DIR}/{light.name}", "dark": f"/static/{GUIDE_DIR}/{dark.name}"}


def recipe_tools():
    """Every (kind, file, tool) the recipes name, for checking that each is a real tool that fits."""
    return [(kind, path, tool) for kind, path, _heading, recipes in RECIPES for _q, _ask, tools, _look in recipes for tool in tools]


def content():
    """The Guide as the page draws it: lessons with their pictures, recipes with each tool's plain title and line (and
    whether REA's catalogue here has it), and the glossary. The tool counts come from the catalogue."""
    parsed = catalog.load()
    count = parsed["count"] if parsed else 0
    numbers = {"tools": count or "its",
               "web": len(catalog.made("website")) if parsed else "its",
               "apk": len(catalog.made("archive", "app.apk")) if parsed else "its"}
    lessons = []
    for key, title, words, shot, href, button in LESSONS:
        lessons.append({"id": key, "title": title, "words": [w.format(**numbers) for w in words], "shot": _shot(shot),
                        "alt": f"{title}: the studio on made-up data", "href": href, "button": button})
    recipes = []
    for kind, path, heading, items in RECIPES:
        keys = catalog.fit_keys(kind, path)
        rows = []
        for question, ask, tools, look in items:
            named = []
            for name in tools:
                tool = catalog.tool(name)
                plain = (catalog.words()["tools"].get(name) or {}).get("plain", "")
                named.append({"name": name, "title": (tool or {}).get("title") or name.replace("_", " ").title(),
                              "plain": plain, "here": tool is not None, "fits": catalog.fits(name, keys)})
            rows.append({"question": question, "ask": ask, "tools": named, "look": look})
        recipes.append({"kind": kind, "heading": heading, "fit": catalog.fit_name(kind, path), "recipes": rows})
    glossary = [{"term": term, "means": means, "rea": rea} for term, means, rea in GLOSSARY]
    return {"lessons": lessons, "recipes": recipes, "glossary": glossary, "version": parsed["version"] if parsed else ""}
