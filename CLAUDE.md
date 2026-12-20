# Reverse Engineer: notes for Claude

A local desktop studio that drives [REA](https://github.com/morluto/rea) (`rea-agents`) with
Claude, on the user's own Windows PC. Read README.md first: it says what the studio does, what
leaves the PC, and how the pieces fit. CONTRIBUTING.md has the rules for changes; SECURITY.md
has the security model.

## Standing rules

- **Keep it small.** Python standard library only, no build step; the page is plain HTML, CSS
  and JavaScript with no framework and nothing loaded from outside `127.0.0.1`. Remove dead code
  rather than keeping fallbacks.
- **Local, except a website subject.** REA runs locally and the studio opens no connection of its
  own. The one exception is a website subject (`subjects.is_website`): the studio opens that URL
  in a browser it controls (`app/webtarget.py`) so REA's web tools have a `cdp_endpoint`. Keep
  this boundary; don't add network reach elsewhere.
- **Be honest about Claude.** Claude is Anthropic's model: the user's question, the conversation,
  every tool result Claude reads and every file it opens go to Anthropic. Never claim in code,
  docs or UI text that no data leaves the PC.
- **Claude gets no shell.** Its runs get REA's tools through `/mcp` plus Read, Glob and Grep in the
  subject's work folder and the folder that holds the target (`claude.readable_places`: only the
  target itself when that folder is a general one, never a folder subject's parent). `Bash`,
  `Write`, `Edit`, `WebFetch` and `WebSearch` are denied in `app/claude.py`.
- **`/mcp` fails closed.** `Studio.claude_policy` refuses any call it cannot check against REA's
  catalogue and the running engine's tool list; state-changing tools (`destructiveHint`) and
  `claude.NEEDS_PERMISSION` unless the user turned on `claude_destructive`; paths outside the
  target, its folder and the work folder (outputs: the work folder only; `claude_path_problem`);
  and a local inspector or Electron endpoint the user has not used. Browser tools
  (`webtarget.is_browser_tool`) are pinned to the subject's browser.
- **Within REA's limits.** Improve how the studio uses what REA already does. Never add
  capabilities beyond REA's own, nor anything for circumventing protections or reaching other
  people's accounts or data (RESPONSIBLE_USE.md, REA's DISCLAIMER.md).
- **The user's targets.** The studio only analyses a target the user pointed it at. The target
  is referenced where it lives, never copied or modified.
- **REA is the engine, not ours.** Never vendor or fork REA here. The studio drives the user's
  separate checkout (default `../rea`, or the path in Settings), built there once.
- **One engine, one session.** The studio owns one `rea mcp` stdio subprocess at a time and is its
  only MCP client (`app/rea.py`). It serialises tool calls, so Claude (via `/mcp`) and the Tools
  page share the same opened target. Forwarded JSON-RPC ids are rewritten into the studio's own
  id space. REA's own `rea mcp --http` takes one client at a time; don't rely on it.
- **Backends are the user's to manage.** `app/backends.py` is the one source of truth: how each
  backend is detected and the environment variable that hands it to REA. A tool already on PATH
  can't be hidden from REA by a toggle; the UI says so.
- **Claude uses its default login.** `app/claude.py` passes no `CLAUDE_CONFIG_DIR` and scrubs
  `CLAUDE*`, `MCP_*` and the Anthropic API-key variables from the run's environment. No
  CLAUDE.md is read and nothing is remembered between runs.
- **Accessibility is part of done.** Accessible names, `<label for>`, hints through
  `aria-describedby`, errors through `aria-invalid`, focus never lost on re-render, dialogs that
  trap and return focus.
- **What the studio finds by itself shows as found** (the owner's word, 18 Nov 2026; their other
  studios do the same). REA's folder, Node, Claude Code and each backend's path: the whole path in
  its box, Found by itself beside the name (Not found when nothing was), and Find it once the box
  is emptied. A box left as found is saved empty, so it stays the studio's to find
  (`settings.js` `foundParts`, `asSaved`).
- **Reverse Engineer's own look: the case on a bench** (the owner, 17 Dec 2026, on the sample made
  from what the studio is for: "Build it"). The calm look of 11 Dec stood "below the baseline, so
  plain"; on 15 Dec a build that copied a reference drew "what is your work then as an AI
  agent!?", and its sizes "wtf is this font scale?". So the page comes from the studio's own job,
  a case built from evidence, and a reference lends its qualities, never its shapes:
  - A subject's page is the case: What's established (the findings in `evidence.jsonl`, with the
    chips All, Observed, Derived, Inferred and From the target, Search, Report and the evidence
    bundles in its head) beside Still open (REA's unknowns from `list_unknowns`: counts by status
    that filter, each question with its severity, its evidence for and against, Verify, Audit with
    Claude, and Record), with Next under it (the quick actions and REA's workflows). A finding
    opens beside the list, drawn as evidence: provider, authority, evidence id and when; the red
    line when it holds text from the target; its result (code as numbered lines); its limits; and
    Bears on, the open questions whose evidence names it.
  - REA keeps its unknowns in its running engine only and drops them when it closes, so with the
    engine closed Still open says so plainly, with Start engine and Import a bundle. It never shows
    a list from before as current: a kept copy would drift from REA's and could contradict it.
  - REA's confidence is a ladder of three bars, its plain word nearby (observed: Seen directly, three, green; derived:
    Worked out, two, blue; inferred: Likely, one, violet; the word shown on chips and rows, the tooltip and name where a
    row is narrow, REA's own word on hover): shape and words carry it, never colour alone. Red marks only text from the
    target, blocked and contradicted. The accent is amber, `#b4530a` (dark `#f2a14a`); filled, as
    the main action and where you are in the menu, it stays a deep amber in both themes, so white
    words read on it.
  - What Claude ran: an answer ends with the tools it ran, each matched to the finding it recorded
    by the tool, its arguments and the time (`RE.matchSteps`; a step keeps both, `Job.add`), never
    guessed: a step with no such finding shows no ladder.
  - The bench under the head: REA and its version (lit while its engine runs; it opens REA's
    session), the backends this kind of subject needs, on or off, a debug session as an
    instrument with Status and Close, and whether Claude may change state.
  - Tools: each tool's reach as REA marks it (read-only, may reach outside, changes state), its form
    beside the list, the runs on the subject under the list (held at the view's foot) with
    progress and Cancel. The first start: the kinds as tiles, a paste box, the bench as this PC
    has it, and what leaves the PC.
  - Plus Jakarta Sans (`static/fonts`, OFL, Job Studio's files; NOTICE.md). Sized for the owner's
    screen, 1536×830 CSS px at Windows' 125% (look with Playwright's viewport 1536×830 and
    deviceScaleFactor 1.25): words 14 px, page titles 24, buttons and fields 36 (small 30, extra
    small 24), no words under 11 or over 24. Every colour a plain hex in `app.css`'s one table,
    light and dark.
  - Checked by `tests/test_look.py` (no browser, so CI runs it) and `tests/test_ui.py` (the case's
    two columns, Still open closed, the ladders, the trail's matching, Bears on, the bench, the
    reach, the first start, AA in both themes, focus at every stop, no holes at 1356, 1536 and
    1600 px, the type scale).
- **Plain words, a Tools page that fits, and a Guide** (the owner, 18 Dec 2026, a senior Android developer new to
  reverse engineering: "how do i use this even? my rea for reverse engineering a website, i cant even understand tools in
  it", then "it shows weird technical things here and there, train me too to use it efficiently!"). Their picks:
  - **The Tools page fits the open subject.** With a subject in Runs on, it lists the tools REA's own metadata ties to
    that kind of subject: each tool's contract group (`src/contracts/toolContracts.ts`) and kind, its family
    (`toolFamilies.ts`), REA's README table of targets and docs' "Choosing families for common workflows", and the inputs
    it reads; an app bundle's platform (APK, Apple, HarmonyOS, Electron) from its file, every platform when the file tells
    none. Never guess a tool's fit: decide each from REA's own contract and schema. Only the tools that keep REA's
    session state, Evidence bundles, open questions, evidence views, analysis settings and reconstruction checks fit
    every kind; a tool whose inputs name a local file to open, a program address or function, a process to launch, an
    app bundle, a saved pcap or a Node or Electron process does not fit a website (as the owner was told, 18 Dec 2026:
    "for a website, its browser tools plus a few general ones"). The fitted list comes in two tiers: first, open, "Made
    for this website / this APK / …", the fitting tools whose REA contract kind is a provider of that kind of target
    (`providers` in the data file: a website's browser-provider tools, an APK's Android, ADB, Apktool, JEB and Flutter
    ones); then, folded, "Also works here (N)", the rest that fit. "Show all" lists every tool; with no subject every tool
    shows; a search offers what the fit leaves out; favourites, recent and a search list without tiers. One data file,
    `app/plain_words.json`, holds each tool's plain line, group, kind and fit (`groups` with REA's ground for each, a
    tool's own `fits` and `why` where its inputs differ from its group's), the `providers`, and the plain words for
    fields; `app/catalog.py` joins them to the catalogue (`fit_keys`, `fits`, `made_for`, `made`, `field_words`), and a
    subject's brief carries its `fit` and `made_for`. A tool the file does not know (a newer REA) keeps REA's own words,
    marked, and fits no subject until the file names it.
  - **Plain words everywhere, the technical details one click away.** Each tool says in a line what it tells you, never
    more than REA's description (REA's text under its Details); each field has a plain label and help written from REA's
    own description of it (else the plain reading of its name, never an invented meaning), its raw name on hover and
    under the form's Details. A finding says who read it ("Read by JADX (the Android decompiler)"), its source, how sure
    (Seen directly, Worked out, Likely: REA's observed, derived, inferred) and what it can't tell you; Still open says its
    states and weights plainly; What Claude ran names each call by its tool's title. REA's own terms are never removed:
    they stay on hover and under a Details fold, to copy. Leave alone what is the target's own content and what must be
    copied as it is (paths, SHA-256, URLs). Claude is asked to answer in the same words (`app/claude.py`).
  - **A Guide page** (`#~guide`, under Tools and Settings): eight lessons with pictures from the demo
    (`dev/guide_shots.py` into `static/guide/`), recipes for a website and an APK whose every tool is a real REA tool
    that fits (`tests/test_guide.py`), and a glossary of every term the studio shows with REA's word (`app/guide.py`).
- **Tests only grow.** Never delete, skip or weaken a failing test to make a run pass: fix the
  code, or, if the test itself looks wrong, stop and ask the user first. CI's "Test count guard"
  fails a green run with fewer tests than the repo variable `MIN_TESTS` (268 when it was set up).
  Raise it when tests are added; a change that lowers the count says so in its commit message.

## How it fits together

- `launch.py`, `Launch Reverse Engineer.vbs`: the venv, the app window (brought to the front), one
  running studio (starting it again opens another window on it), stop when the window is gone.
- `app/server.py`: the API, the page and `/mcp`. Host check, per-launch cookie, Origin + JSON on
  every change, CSP on every reply, `/mcp` on the running Claude request's own bearer token.
  `parts_of` checks a path as text before the filesystem is touched.
- `app/rea.py`: `ReaEngine` (one subprocess and an MCP stdio client: handshake, `forward`,
  `request`, `call`, `cancel`, `close`) and `Engines` (the active subject's engine, swapped when
  another subject is opened, never away from a busy one). `command=` lets tests inject a stand-in.
- `app/mcp.py`: forwards one JSON-RPC message from Claude to the engine and records tool results.
- `app/claude.py`: `ClaudeRunner` (`prefix=` lets tests inject a stand-in), the run command and its
  permissions, the system prompt (studio preamble + REA's instructions), stream-json parsing.
- `app/assistant.py`: one Claude job at a time, the conversation, and turning tool results into
  findings (`entry_for`); a run's steps keep each REA call's tool and arguments (`Job.add`), for
  What Claude ran. `app/evidence.py`: findings on disk, per subject.
- `app/catalog.py`: reads REA's built `dist/mcp-catalog.json`, groups the tools (`_RULES`), and joins the studio's plain
  words and each tool's fit to them (`app/plain_words.json`). `app/guide.py`: what the Guide says, served at `/api/guide`.
- `app/attachments.py`, `static/attach.js`, `static/attach.css` and `tests/test_attachments.py` are
  SHARED byte for byte with sibling studios: never edit a copy here alone; change it in one studio,
  then copy it to all, so the copies stay identical.
- A question's files go to `subjects.attachments_dir` (`work/attachments`, which Claude's Read and
  `claude_path_problem` both allow), are told to Claude by `attachments.for_claude`, and come back
  from `/api/attachment/<slug>/<name>` (`parts_of` first).
- `app/subjects.py`, `app/settings.py`, `app/checks.py`, `app/config.py`, `app/webtarget.py`,
  `app/winjob.py`: subjects on disk, Settings, readiness checks, configuration, a website
  subject's browser, Windows job objects. A file's kind by its extension is one list
  (`subjects._EXT_KINDS`), sent in `/api/state` as `kinds` for New subject: never a second list in the page
  (they had disagreed about SQLite files and saved projects, 18 Dec 2026). A SQLite file is an artifact; an
  analysis database is a saved REA, Ghidra, Hopper, IDA, Binary Ninja or Rizin project.
- `static/`: `index.html`, `app.js` (the shell), `settings.js`, `theme.js`, and `js/` modules that
  share `window.RE` (`core.js`, `markdown.js`, `evidence.js`, `forms.js`, `tools.js`,
  `panels.js`, `palette.js`, `guide.js`); `core.js` holds the plain words REA's terms share (`RE.CONF`, `RE.words`,
  `RE.rawDetails`, `RE.meaning`). Styles: `app.css` (the look: its colour table, the face, the shell,
  the controls) and `css/` (`render.css` results, `tools.css`, `panels.css` the case), then
  `attach.css`.
- `static/brand.css`, `static/brand.js`, `static/fonts/` (Bricolage, Caveat), `docs/the-look.md`
  and `dev/brand_tokens.py` are the studios' shared look, kept here byte for byte as their one
  copy: never edit a copy here alone; change them only as all the studios change. This studio no
  longer loads `brand.css` or follows the-look.md's floods, stamps and bands; `brand.js` gives
  the stickers and the right-click options (`menu`) alone. It is a module, so `app.js` brings it
  in by `import()` before its first drawing, as it does `attach.js`, and keeps it as `RE.brand`;
  `RE.art(name)` draws a sticker and `RE.tile(name)` its tile. `static/art/` holds the stickers,
  drawn in the studios' one style; each sits flat in a tile (the first start's own picture stands
  on its own), and no decorative motion runs on past five seconds (`tests/test_look.py`, and in a
  browser `tests/test_ui.py`).
- `dev/`: `demo_server.py` (the studio on stand-ins with made-up subjects, among them an APK,
  Pocket Ledger, on `fake_rea.py --demo`), `shots.py` (README screenshots at 1536×830 and 125%,
  scrubbed of the user's name and folders), `guide_shots.py` (the Guide's pictures, the same way),
  `cdp.py` (a small DevTools client), `brand_tokens.py` (the shared look's colour table and its
  contrast check).

## Working here (Windows)

- Node for REA: `config.node_command()` uses a `node_bin` from Settings, else fnm's Node 24 if fnm
  is installed and has it (so the machine's default Node is left alone), else `node` on PATH.
- Tests: `py -3 -m unittest discover -s tests -t tests`. They never start real Node, REA or
  Claude: `tests/fake_rea.py` is an MCP-over-stdio stand-in, `tests/fake_claude.py` drives the
  studio's `/mcp` as Claude would, `tests/fake_cdp.py` stands in for DevTools. Everything else is
  the real code; keep it so (no test-only branches in `app/` or `static/`).
  `tests/test_ui.py` needs Chrome or Edge and is skipped without one.
- **Never run REA from here** while developing or testing: use the stand-ins. The studio runs
  REA only when the user launches it and opens a subject.
- **A check isn't evidence until it has failed on purpose:** break the code, see the test fail,
  put it back.
- Write files with the Write/Edit tools, not shell heredocs (they mangle backslashes). Files are
  UTF-8 with LF line endings.
- Screenshots: only from `dev/shots.py` over the demo, never from real subjects.
