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
  findings (`entry_for`). `app/evidence.py`: findings on disk, per subject.
- `app/catalog.py`: reads REA's built `dist/mcp-catalog.json` and groups the tools (`_RULES`).
- `app/attachments.py`, `static/attach.js`, `static/attach.css` and `tests/test_attachments.py` are
  SHARED byte for byte with sibling studios: never edit a copy here alone; change it in one studio,
  then copy it to all, so the copies stay identical.
- A question's files go to `subjects.attachments_dir` (`work/attachments`, which Claude's Read and
  `claude_path_problem` both allow), are told to Claude by `attachments.for_claude`, and come back
  from `/api/attachment/<slug>/<name>` (`parts_of` first).
- `app/subjects.py`, `app/settings.py`, `app/checks.py`, `app/config.py`, `app/webtarget.py`,
  `app/winjob.py`: subjects on disk, Settings, readiness checks, configuration, a website
  subject's browser, Windows job objects.
- `static/`: `index.html`, `app.js` (the shell), `settings.js`, `theme.js`, and `js/` modules that
  share `window.RE` (`core.js`, `markdown.js`, `evidence.js`, `forms.js`, `tools.js`,
  `panels.js`, `palette.js`), styles in `brand.css` (first), then `app.css` and `css/`.
- `static/brand.css`, `static/brand.js`, `static/fonts/`, `docs/the-look.md` and
  `dev/brand_tokens.py` are the look this studio SHARES byte for byte with its sibling studios
  (the colours, the menu's ground, the controls, dialogs and toasts, and the bar's pieces):
  never edit a copy here alone; change it in one studio, then copy it to all. Read
  `docs/the-look.md` before changing the page: it is the bar every page clears. `static/app.css`
  and `static/css/` hold this studio's own parts and layout, and `static/art/` its stickers,
  drawn in the studios' one style. `brand.js` is a module, so `app.js` brings it in by
  `import()` before its first drawing, as it does `attach.js`, and keeps it as `RE.brand`;
  `RE.art(name)` draws a sticker. A sticker sits inside its band, clear of the band's edge,
  and no decorative motion runs on past five seconds (`tests/test_look.py`, and in a browser
  `tests/test_ui.py`).
- `dev/`: `demo_server.py` (the studio on stand-ins with sample data), `shots.py` (README
  screenshots, scrubbed of the user's name and folders), `cdp.py` (a small DevTools client),
  `brand_tokens.py` (the shared look's colour table and its contrast check).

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
