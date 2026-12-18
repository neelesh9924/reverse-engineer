// The shell: shared state, polling, routing, the sidebar, a page's head (a subject's: what it is, where it lives, its
// fingerprint, its engine), the first start, the Ask Claude panel with the trail of what Claude ran, the subject dialogs
// and the shortcuts. It renders in place: a poll updates text and attributes on existing nodes and never rebuilds an
// element that has focus. The subject's case, the Tools page and Settings belong to their own modules.
(() => {
  "use strict";

  const RE = window.RE;
  const { h, icon, put, art } = RE;
  const $ = (id) => document.getElementById(id);
  const state = RE.state;
  state.offline = false;

  const APP = "Reverse Engineer";
  const POLL_MS = 2000, BUSY_MS = 1000, OFFLINE_MS = 3000;
  const DEFAULT_HINT = "Your question and what Claude reads go to Anthropic.";

  const KINDS = {
    // art: the kind's sticker (static/art), in the menu, on a subject's head and on the first start
    executable: { label: "Executable or library", short: "Executable", icon: "chip", art: "subject", say: "a program, a DLL, an .so or a raw binary" },
    archive: { label: "Archive or app bundle", short: "Archive", icon: "archive", art: "archive", say: "an APK, an IPA, a .app or an installer" },
    artifact: { label: "Other artifact", short: "Artifact", icon: "file", art: "artifact", say: "a capture, firmware, a crash dump, a model" },
    database: { label: "Analysis database", short: "Analysis database", icon: "database", art: "database", say: "a Ghidra, Rizin or other project you already have" },
    website: { label: "Website", short: "Website", icon: "globe", art: "website", say: "a site you may observe, in a browser the studio runs" },
  };
  const kindOf = (s) => KINDS[s && s.kind] || KINDS.executable;
  const isWeb = (s) => !!s && s.kind === "website";
  const enc = encodeURIComponent;

  // ---------- small state helpers ----------
  const busy = () => !!state.job && state.job.status === "running";
  const workingOn = (slug) => busy() && state.job.slug === slug;
  const opening = new Set();   // slugs whose engine start this page asked for and is waiting on
  function engineState(s) {
    if (opening.has(s.slug)) return "starting";
    return (s.engine && s.engine.state) || "stopped";
  }
  function webState(s) {
    if (!s.web) return opening.has(s.slug) ? "starting" : "stopped";
    return s.web.state || "stopped";
  }
  function runsFor(slug) { return Object.values(state.runs || {}).filter((r) => r && r.slug === slug && r.status === "running"); }
  function setupNow() {
    if (state.setup) return state.setup;
    const c = state.checks || {};
    return { rea_ready: !!(state.catalog && state.catalog.ready), claude_ready: !!(c.claude && c.claude.ok),
      node_ready: !!(c.node && c.node.ok), notice_seen: true };
  }
  function setText(el, text) { const t = String(text ?? ""); if (el.textContent !== t) el.textContent = t; }
  function setAttr(el, name, value) {
    if (value === null || value === undefined || value === false) { if (el.hasAttribute(name)) el.removeAttribute(name); }
    else if (el.getAttribute(name) !== String(value)) el.setAttribute(name, value);
  }
  function show(el, on) { if (el.hidden === !!on) el.hidden = !on; }
  function isTyping(el) {
    return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
  }
  function dialogOpen() { return !!document.querySelector("dialog[open]"); }
  // How long an engine has run, from when it started (seconds since the epoch): "just started", "14 min", "2 h 5 min".
  function ranFor(since) {
    const s = since ? Math.max(0, Date.now() / 1000 - Number(since)) : 0;
    if (!since || s < 60) return "just started";
    const m = Math.floor(s / 60);
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
  }

  // Focus that would otherwise fall to <body> after a re-render goes to the page heading instead.
  let lastFocused = null;
  document.addEventListener("focusin", (e) => { lastFocused = e.target; });
  function rescueFocus() {
    if (dialogOpen() || !lastFocused) return;
    const active = document.activeElement;
    if (active && active !== document.body && RE.visible(active)) return;
    if (lastFocused !== active && RE.visible(lastFocused)) return;
    const target = headingNow();
    if (target) target.focus({ preventScroll: true });
  }
  function headingNow() {
    if (state.page === "subject" && !state.subjects.length) return $("emptyTitle");
    return RE.visible($("title")) ? $("title") : $("main");
  }

  // ---------- sidebar (one row per subject, updated in place) ----------
  const rows = new Map();
  function makeRow(slug) {
    const mark = h("span", { class: "tile", "aria-hidden": "true" });
    const name = h("span", { class: "name" });
    const sub = h("span", { class: "sub" });
    const dot = h("i", { class: "dot", "aria-hidden": "true" });
    const btn = h("button", { class: "nav-item subj", type: "button", "data-slug": slug, onclick: () => RE.go(enc(slug)) },
      mark, h("span", { class: "nav-text" }, name, sub), dot);
    return { li: h("li", { "data-slug": slug }, btn), btn, mark, name, sub, dot, kind: "" };
  }
  function rowStatus(s) {
    if (workingOn(s.slug)) return ["Claude is working", "busy"];
    const engine = engineState(s);
    const web = isWeb(s) ? webState(s) : null;
    if (engine === "crashed" || web === "crashed") return ["Stopped unexpectedly", "bad"];
    if (engine === "starting" || web === "starting") return [isWeb(s) ? "Starting the browser…" : "Starting REA…", "busy"];
    if (runsFor(s.slug).length) return ["Running a tool", "busy"];
    if (engine === "running") return [isWeb(s) && web === "running" ? "Browser and engine running" : "Engine running", "ok"];
    if (!isWeb(s) && s.exists === false) return [`${kindOf(s).short} · target missing`, "bad"];
    const n = s.evidence_count || 0;
    return [n ? `${kindOf(s).short} · ${n.toLocaleString()} finding${n === 1 ? "" : "s"}` : `${kindOf(s).short}${isWeb(s) ? " · closed" : ""}`, ""];
  }
  function renderList() {
    const list = $("list");
    const seen = new Set();
    let cursor = list.firstElementChild;
    for (const s of state.subjects) {
      seen.add(s.slug);
      let row = rows.get(s.slug);
      if (!row) { row = makeRow(s.slug); rows.set(s.slug, row); }
      if (row.kind !== s.kind) { row.kind = s.kind; put(row.mark, art(kindOf(s).art)); }
      const [sub, dot] = rowStatus(s);
      setText(row.name, s.name);
      setText(row.sub, sub);
      const dotClass = `dot${dot ? " " + dot : ""}`;
      if (row.dot.className !== dotClass) row.dot.className = dotClass;
      setAttr(row.btn, "aria-current", state.page === "subject" && s.slug === state.slug ? "page" : null);
      if (row.li === cursor) cursor = cursor.nextElementSibling;
      else {   // new, or the order changed: move it, keeping its focus
        const had = row.li.contains(document.activeElement) ? document.activeElement : null;
        list.insertBefore(row.li, cursor);
        if (had) had.focus({ preventScroll: true });
      }
      // A name on hover: always when the menu is folded to its tiles, else only when it is cut off.
      setAttr(row.btn, "title", `${s.name} · ${sub}`);
    }
    for (const [slug, row] of rows) {
      if (seen.has(slug)) continue;
      if (row.li.contains(document.activeElement)) {
        const next = row.li.nextElementSibling || row.li.previousElementSibling;
        (next ? next.querySelector("button") : $("newSubject")).focus({ preventScroll: true });
      }
      row.li.remove();
      rows.delete(slug);
    }
    show($("listEmpty"), !state.subjects.length);
  }

  // A subject's right-click options in the list: what its own buttons do (the head's engine button, Subject settings, the
  // dialog's copy and Remove subject), in their words and by the same functions.
  function subjectOptions(li) {
    const s = state.subjects.find((x) => x.slug === li.dataset.slug);
    if (!s) return [];
    const engine = engineAction(s);
    const where = isWeb(s) ? s.url : s.path;
    return [
      { label: "Open", run: () => go(enc(s.slug)) },
      { label: engine.label, disabled: !!engine.why, run: () => toggleEngine(s) },
      { label: "Subject settings", run: () => openSubjectDialog(s) },
      where && { label: isWeb(s) ? "Copy the address" : "Copy the path", run: () => RE.copy(where) },
      "-",
      { label: "Remove subject", danger: true, run: () => removeSubject(s) },
    ];
  }

  function renderSideFoot() {
    const known = !!state.checks && !state.checks.checking;
    show($("setupFoot"), known && RE.setupMissing(setupItems()).length > 0);
  }

  // ---------- a page's head ----------
  // A subject's: its kind's sticker in a tile, its name, its engine's state and how long it has run, and where it lives
  // (its path, or its address), its size and its SHA-256, each to copy; the engine's button, the gear and, with Ask
  // Claude folded, the button that brings it back. Tools' and Settings': the page's sticker, its title and its line.
  let titleMarkKey = "";
  let statusSig = "";
  const record = { slug: "", key: "", seq: 0, value: null };   // the open subject's record (/api/subject): size, SHA-256, …
  async function loadRecord(s) {
    const key = `${s.slug}|${s.hashing}|${s.exists}`;
    if (record.key === key) return;
    record.key = key;
    if (record.slug !== s.slug) { record.slug = s.slug; record.value = null; }
    const seq = ++record.seq;
    const reply = await RE.api(`/api/subject?slug=${enc(s.slug)}`);
    if (seq !== record.seq) return;
    record.value = reply && reply.subject && typeof reply.subject === "object" ? reply.subject : null;
    renderTop();
  }
  const LEDES = {
    tools: "REA’s tools that fit the subject they run on, each said in a line, with a form from its own schema. A result goes to the subject’s findings, as Claude’s do.",
    settings: "REA, Claude Code, Node and the analysis backends, as this PC has them. Kept in data\\settings.json beside the studio.",
    guide: "How to use the studio and REA: short lessons, what to ask about a website or an Android app, and the words it uses.",
  };
  function renderTop() {
    const page = state.page;
    const s = RE.current();
    const top = $("top");
    const onSubject = page === "subject" && !!s;
    show(top, page !== "subject" || !!s);
    let title = APP, markKey = "";
    if (page === "tools") { title = "Tools"; markKey = "tools"; }
    else if (page === "settings") { title = "Settings"; markKey = "settings"; }
    else if (page === "guide") { title = "Guide"; markKey = "guide"; }
    else if (s) { title = s.name; markKey = kindOf(s).art; }
    setText($("title"), title);
    if (markKey !== titleMarkKey && RE.brand) { titleMarkKey = markKey; put($("titleMark"), markKey ? art(markKey) : null); }
    const docTitle = page === "subject" && !s ? APP : `${title} · ${APP}`;
    if (document.title !== docTitle) document.title = docTitle;
    top.classList.toggle("head-page", !onSubject);

    // the title's chip: on Tools, how many REA has
    const count = state.catalog && state.catalog.ready ? state.catalog.count : 0;
    const version = (state.catalog && state.catalog.version) || "";
    const chipText = page === "tools" && count ? `${count.toLocaleString()} in REA${version ? " " + version : ""}` : "";
    setText($("titleChip"), chipText);
    show($("titleChip"), !!chipText);

    show($("subjectSettings"), onSubject);
    show($("engineBtn"), onSubject);
    show($("showAssist"), onSubject && !assistOpen);
    setAttr($("showAssist"), "aria-expanded", String(assistOpen && onSubject));
    show($("topSlot"), page === "tools");
    show($("bench"), onSubject);

    if (!onSubject) {
      const lede = LEDES[page] || "";
      if (statusSig !== `page:${page}`) { statusSig = `page:${page}`; put($("status"), lede ? h("span", { class: "lede" }, lede) : null); }
      return;
    }
    loadRecord(s);

    // The line under the name: built only when what it says changes (its copy buttons keep their focus).
    const engine = engineState(s);
    const web = isWeb(s) ? webState(s) : null;
    const chips = [];
    const ENGINE = { stopped: ["Engine stopped", "off"], starting: ["Starting REA…", "busy"], running: ["Engine running", "on"], crashed: ["Engine stopped unexpectedly", "bad"] };
    const [eText, eKind] = ENGINE[engine] || ENGINE.stopped;
    chips.push({ text: engine === "running" ? `${eText} · ${ranFor(s.engine && s.engine.since)}` : eText, kind: eKind,
      title: engine === "crashed" && s.engine && s.engine.error ? s.engine.error : "" });
    if (web) {
      const WEB = { stopped: ["Browser closed", "off"], starting: ["Starting the browser…", "busy"], running: ["Browser running", "on"], crashed: ["Browser stopped unexpectedly", "bad"] };
      const [wText, wKind] = WEB[web] || WEB.stopped;
      chips.push({ text: wText, kind: wKind, title: s.web && s.web.error ? s.web.error : "" });
    }
    if (workingOn(s.slug)) chips.push({ text: `Claude is working · ${RE.fmt.duration(state.job.seconds || 0)}`, kind: "busy" });
    const runs = runsFor(s.slug).length;
    if (runs) chips.push({ text: runs > 1 ? `${runs} tools running` : "A tool is running", kind: "busy" });
    if (s.hashing) chips.push({ text: "Reading the target…", kind: "busy" });
    if (!web && s.exists === false) chips.push({ text: "Target missing", kind: "bad", title: "The file is not at its path now." });
    const t = (record.value && record.slug === s.slug && record.value.target) || {};
    const where = web ? s.url || t.url || "" : s.path || t.path || "";
    const facts = {
      kind: kindOf(s).short, where, size: typeof t.size === "number" ? RE.fmt.bytes(t.size) : "",
      bytes: typeof t.size === "number" ? t.size : null, sha: t.sha256 || "",
      read: [t.format, t.architecture, t.entry_point ? `entry ${t.entry_point}` : ""].filter(Boolean).join(" · "),
    };
    const sig = JSON.stringify([chips, facts]);
    if (sig !== statusSig) {
      statusSig = sig;
      const box = $("status");
      const had = box.contains(document.activeElement) ? document.activeElement.dataset.act : "";
      const copy = (value, label, act) => { const b = RE.copyButton(value, label); b.classList.add("cp"); b.dataset.act = act; return b; };
      const sep = () => h("span", { class: "sep", "aria-hidden": "true" }, "|");
      put(box,
        chips.map((c) => h("span", { class: `chip ${c.kind}`, title: c.title || null },
          c.kind === "busy" ? h("i", { class: "pulse", "aria-hidden": "true" }) : c.kind === "on" ? h("i", { class: "dot ok", "aria-hidden": "true" })
            : c.kind === "bad" ? icon("alert", 13) : h("i", { class: "dot", "aria-hidden": "true" }), c.text)),
        h("span", { class: "kind-word" }, facts.kind),
        facts.read ? [sep(), h("span", { class: "mono" }, facts.read)] : null,
        facts.where ? [sep(), h("span", { class: "mono where", title: web ? "The site the studio observes" : "On disk where it lives; the studio never copies or changes it" }, facts.where),
          copy(facts.where, web ? "Copy the address" : "Copy the path", "copy-where")] : null,
        facts.size ? [h("span", { class: "sep far", "aria-hidden": "true" }, "|"), h("span", { class: "far", title: `${facts.bytes.toLocaleString()} bytes` }, facts.size)] : null,
        facts.sha ? [h("span", { class: "sep far", "aria-hidden": "true" }, "|"), h("span", { class: "far" }, "SHA-256 ", h("span", { class: "mono", title: facts.sha }, `${facts.sha.slice(0, 4)}…${facts.sha.slice(-4)}`)),
          (() => { const b = copy(facts.sha, "Copy the SHA-256", "copy-sha"); b.classList.add("far"); return b; })()] : null);
      if (had) { const again = box.querySelector(`[data-act="${had}"]`); if (again) again.focus({ preventScroll: true }); }
    }
    renderEngineButton(s);
  }

  // What a subject's one engine button says and does now: start or close its engine (and browser, for a website), or
  // why not. The head's button and the subject's right-click options both read it, and both press toggleEngine.
  function engineAction(s) {
    const engine = engineState(s);
    const web = isWeb(s) ? webState(s) : null;
    const starting = engine === "starting" || web === "starting";
    const running = engine === "running" || web === "running";
    let label, iconName, why = "";
    if (starting) { label = "Starting…"; iconName = "refresh"; why = "REA is starting for this subject."; }
    else if (running) { label = isWeb(s) ? "Close browser and engine" : "Close engine"; iconName = "power"; }
    else { label = isWeb(s) ? "Start browser and engine" : "Start engine"; iconName = "play"; }
    if (running && workingOn(s.slug)) why = "Claude is using the engine. Stop Claude first.";
    else if (!running && !starting && busy() && !workingOn(s.slug)) why = "Claude is working on another subject. Wait for it, or press Stop.";
    return { label, iconName, why, starting, running };
  }
  function toggleEngine(s) {
    const { why, running } = engineAction(s);
    if (why) { RE.announce(why, "assertive"); return; }
    if (running) closeEngine(s.slug, "all"); else openEngine(s.slug);
  }

  function renderEngineButton(s) {
    const btn = $("engineBtn");
    const { label, iconName, why, starting, running } = engineAction(s);
    const key = `${label}|${iconName}`;
    if (btn.dataset.key !== key) { btn.dataset.key = key; put(btn, icon(iconName, 15), h("span", null, label)); }
    setAttr(btn, "aria-disabled", starting || !!why ? "true" : null);
    setAttr(btn, "title", why || (running ? "Stops REA for this subject. Findings are kept." : isWeb(s)
      ? "Opens the site in a browser the studio controls, then starts REA. Observing a site loads it over the network."
      : "Starts REA for this subject. Claude also starts it when you ask something."));
    btn.classList.toggle("busy", starting);
    btn.dataset.action = running ? "close" : "open";
  }

  async function openEngine(slug) {
    if (opening.has(slug)) return;
    opening.add(slug);
    renderAll();
    const s = state.subjects.find((x) => x.slug === slug);
    RE.announce(isWeb(s) ? "Starting the browser and REA…" : "Starting REA…");
    const reply = await RE.post("/api/subject/open", { slug });
    opening.delete(slug);
    if (reply.error) RE.toast(reply.error, { kind: "bad" });
    else RE.announce(isWeb(s) ? "The browser and REA are running." : "REA is running.");
    await RE.refresh();
  }
  async function closeEngine(slug, what = "all") {
    const reply = await RE.post("/api/subject/close", { slug, what });
    if (reply.error) RE.toast(reply.error, { kind: "bad" });
    else RE.announce(what === "browser" ? "Browser closed." : "Engine closed.");
    await RE.refresh();
  }

  // ---------- the first start: the kinds, a paste box, the bench as it stands; and the setup banner ----------
  // The checklist is one definition (RE.setupItems), shared with Settings.
  function setupItems() { return RE.setupItems(state.checks, setupNow(), state.catalog); }

  const setupRows = new Map();
  let kindsDrawn = false;
  function renderFirstStart() {
    if (!kindsDrawn && RE.brand) {
      kindsDrawn = true;
      put($("firstKinds"), ["executable", "archive", "artifact", "database", "website"].map((k) => h("li", null,
        h("button", { class: "kind", type: "button", "data-kind": k, "aria-label": `New ${KINDS[k].label.toLowerCase()} subject: ${KINDS[k].say}` },
          RE.tile(KINDS[k].art), h("b", null, KINDS[k].label), h("small", null, KINDS[k].say)))));
      put($("emptyMark"), art("subject"));
      put($("benchMark"), art("run"));
    }
    const items = setupItems();
    RE.drawSetup($("setupList"), setupRows, items.filter((i) => i.id !== "backends"), (id) => RE.go(`~settings/${id}`));
    const known = !!state.checks && !state.checks.checking;
    const missing = known ? RE.setupMissing(items) : [];
    setText($("benchSaid"), !known ? "What this PC has for REA, being checked now…"
      : missing.length ? `What this PC has for REA, checked just now. Missing: ${missing.map((i) => i.missing).join(", ")}.`
        : "What this PC has for REA, checked just now. Nothing missing.");
    setAttr($("benchCheck"), "aria-disabled", state.checks && state.checks.checking ? "true" : null);
    drawBackendsRow();
  }
  // The backends this PC has: each one REA is handed, then a few it isn't, and the way to all of them in Settings.
  let backendsSig = "";
  function drawBackendsRow() {
    const list = state.checks && Array.isArray(state.checks.backends) ? state.checks.backends : null;
    const sig = JSON.stringify(list ? list.map((b) => [b.id, b.label, b.in_use, b.found]) : null);
    if (sig === backendsSig) return;
    backendsSig = sig;
    const box = $("benchBackends");
    if (!list) { put(box, h("span", { class: "lbl" }, "Backends · checking…")); return; }
    const on = list.filter((b) => b.in_use);
    const off = list.filter((b) => !b.in_use).sort((a, b) => Number(b.found) - Number(a.found)).slice(0, 3);
    const short = (b) => ({ java: "Java", tshark: "tshark", objdump: "objdump" }[b.id] || String(b.label).replace(/\s*\(.*\)$/, ""));
    const all = h("button", { class: "btn ghost sm", type: "button" }, `All ${list.length} in Settings`, icon("caret", 13));
    all.addEventListener("click", () => RE.go("~settings/backends"));
    put(box, h("span", { class: "lbl" }, `Backends · ${on.length} of ${list.length}`),
      on.map((b) => h("span", { class: "inst", title: `${b.label}: handed to REA` }, h("i", { "aria-hidden": "true" }), short(b), h("span", { class: "sr-only" }, ": on"))),
      off.map((b) => h("span", { class: "inst off", title: `${b.label}: ${b.found ? "found, turned off in Settings" : "not found on this PC"}` }, h("i", { "aria-hidden": "true" }), short(b),
        h("span", { class: "sr-only" }, b.found ? ": turned off" : ": not found"))),
      all);
  }

  let bannerHidden = false;   // dismissed for this window
  let bannerFirst = "rea";    // the section the banner's button opens
  function renderBanner() {
    const box = $("setupBanner");
    const known = !!state.checks && !state.checks.checking;
    const missing = known ? RE.setupMissing(setupItems()) : [];
    const want = state.page === "subject" && !!RE.current() && missing.length > 0 && !bannerHidden;
    if (!want) { if (!box.hidden && box.contains(document.activeElement)) $("title").focus(); show(box, false); return; }
    bannerFirst = missing[0].id;
    if (!box.firstChild) {
      const text = h("div", { class: "banner-text" });
      const goB = h("button", { class: "btn sm", type: "button", onclick: () => RE.go(`~settings/${bannerFirst}`) }, "Open Settings");
      const x = h("button", { class: "btn ghost sm square", type: "button", "aria-label": "Hide this notice", title: "Hide this notice",
        onclick: () => { bannerHidden = true; $("title").focus(); renderBanner(); } }, icon("x", 14));
      put(box, icon("alert", 16), text, goB, x);
    }
    const askNeeds = missing.some((i) => i.id === "rea" || i.id === "claude") ? " Asking Claude needs both REA and Claude Code." : "";
    const said = missing.map((i) => i.missing).join(", ");
    setText(box.querySelector(".banner-text"), `Setup isn’t finished: ${said.charAt(0).toUpperCase()}${said.slice(1)}.${askNeeds}`);
    show(box, true);
  }

  // ---------- pages ----------
  let toolsRenderedFor = null;   // the catalogue readiness the Tools page was last built for
  let appearance = null;
  function showPage(page, { focus = false, tool = "", anchor = "" } = {}) {
    const before = state.page;
    state.page = page;
    const s = RE.current();
    const empty = page === "subject" && !state.subjects.length;
    const app = $("app");
    app.classList.toggle("on-tools", page === "tools");
    app.classList.toggle("on-settings", page === "settings");
    app.classList.toggle("on-guide", page === "guide");
    app.classList.toggle("on-empty", empty);
    show($("subjectPage"), page === "subject" && !!s);
    show($("emptyPage"), empty);
    show($("toolsPage"), page === "tools");
    show($("settingsPage"), page === "settings");
    show($("guidePage"), page === "guide");
    setAttr($("openTools"), "aria-current", page === "tools" ? "page" : null);
    setAttr($("openSettings"), "aria-current", page === "settings" ? "page" : null);
    setAttr($("openGuide"), "aria-current", page === "guide" ? "page" : null);
    renderAll();
    if (page === "tools") enterTools(tool);
    if (page === "settings") enterSettings(anchor);
    if (page === "guide") enterGuide(anchor);
    if (page === "subject" && s) RE.store.set("lastSlug", s.slug);
    syncThread();
    if (before !== page || focus) RE.emit("route", { page, slug: state.slug });
    if (RE.brand && (before !== page || focus)) RE.brand.turn(() => {});   // the page changes as one, its area rising in
    if (focus && !dialogOpen()) {
      const target = headingNow();
      if (target) target.focus({ preventScroll: true });
    }
  }

  async function enterTools(tool) {
    const box = $("toolsPage");
    if (!RE.tools || !RE.tools.render) {
      put(box, h("p", { class: "lede" }, "The Tools page did not load. Reload the window to try again."));
      return;
    }
    const ready = !!(state.catalog && state.catalog.ready);
    if (toolsRenderedFor !== ready) {
      toolsRenderedFor = ready;
      try { await RE.tools.render(box, $("topSlot")); } catch (err) { console.error(err); RE.toast("The Tools page could not be shown.", { kind: "bad" }); }
    }
    if (tool && state.page === "tools") {
      try { await RE.tools.openTool(tool); } catch (err) { console.error(err); }
    }
  }

  async function enterGuide(anchor) {
    const box = $("guidePage");
    if (!RE.guide || !RE.guide.render) { put(box, h("p", { class: "lede" }, "The Guide did not load. Reload the window to try again.")); return; }
    try { await RE.guide.render(box, anchor); } catch (err) { console.error(err); RE.toast("The Guide could not be shown.", { kind: "bad" }); }
  }

  async function enterSettings(anchor) {
    const box = $("settingsPage");
    if (!window.studioSettings) { put(box, h("p", { class: "lede" }, "The Settings page did not load. Reload the window to try again.")); return; }
    if (!appearance) appearance = appearanceSection();
    try {
      await window.studioSettings.render({ h, icon, get: RE.api, post: RE.post, put, checks: () => state.checks, setTheme }, box, appearance);
    } catch (err) { console.error(err); RE.toast("The Settings page could not be shown.", { kind: "bad" }); return; }
    if (anchor && state.page === "settings") {
      const section = document.getElementById(`set-${anchor}`);
      if (section) {
        section.scrollIntoView({ block: "start" });
        const heading = section.querySelector("h2, h3") || section;
        heading.setAttribute("tabindex", "-1");
        heading.focus({ preventScroll: true });
      }
    }
  }

  // ---------- subject page ----------
  let panelsSig = "";
  function renderSubjectPage() {
    const s = RE.current();
    if (state.page !== "subject" || !s) return;
    renderBanner();
    if (!RE.panels || !RE.panels.render) return;
    const sig = JSON.stringify([s, opening.has(s.slug), state.job && [state.job.slug, state.job.status]]);
    if (sig === panelsSig) return;
    panelsSig = sig;
    try { RE.panels.render($("panels"), s, $("bench")); } catch (err) { console.error("The subject’s page failed to render:", err); }
  }

  function renderAll() {
    renderList();
    renderSideFoot();
    renderTop();
    if (state.page === "subject") {
      if (state.subjects.length) renderSubjectPage();
      else renderFirstStart();
    } else show($("setupBanner"), false);
    renderAssist();
  }

  // ---------- routing ----------
  // #<slug> · #~tools · #~tools/<tool> · #~settings · #~settings/<section> · #~guide · #~guide/<part> · #~new (the dialog, over
  // the current page)
  let loaded = false;
  let backHash = "";   // where #~new returns to when its dialog closes
  let newPushed = false;   // the dialog's #~new was pushed from inside the studio (Back undoes it)
  let newTarget = "";      // set when the dialog closes on a new subject: where to go instead
  let skipRoute = null;    // the hash a history.back() of our own lands on: nothing to re-route
  let newPrefill = null;   // what the first start's paste box or a kind's tile hands the New subject dialog
  function parseHash() {
    const raw = location.hash.replace(/^#/, "");
    let mark = raw;
    try { mark = decodeURIComponent(raw); } catch {}
    if (mark === "~new") return { page: "new" };
    if (mark === "~tools" || mark.startsWith("~tools/")) return { page: "tools", tool: mark.slice(7) };
    if (mark === "~settings" || mark.startsWith("~settings/")) return { page: "settings", anchor: mark.slice(10) };
    if (mark === "~guide" || mark.startsWith("~guide/")) return { page: "guide", anchor: mark.slice(7) };
    return { page: "subject", slug: mark || null };
  }
  function fallbackSlug() {
    const last = RE.store.get("lastSlug", null);
    if (last && state.subjects.some((s) => s.slug === last)) return last;
    return state.subjects.length ? state.subjects[0].slug : null;
  }
  function setSlug(slug) {
    if (state.slug === slug) return;
    state.slug = slug;
    panelsSig = "";
    RE.emit("subject", slug);
  }
  function route(user = true) {
    if (!loaded) return;
    const r = parseHash();
    if (r.page === "new") {
      if (!newDialog) newPushed = user;   // a hashchange pushed it; the first load did not
      if (!backHash) {   // opened straight from the address: put a page behind the dialog
        setSlug(fallbackSlug());
        backHash = state.slug ? `#${enc(state.slug)}` : "";
        showPage("subject");
      }
      openNewSubject();
      return;
    }
    if (newDialog) newDialog.close();
    if (r.page === "subject") {
      let slug = r.slug && state.subjects.some((s) => s.slug === r.slug) ? r.slug : null;
      if (!slug) {
        slug = fallbackSlug();
        const want = slug ? `#${enc(slug)}` : "";
        if (location.hash !== want) history.replaceState(null, "", want || location.pathname + location.search);
      }
      setSlug(slug);
    }
    backHash = location.hash;
    showPage(r.page, { focus: user, tool: r.tool, anchor: r.anchor });
  }
  function go(hash) {
    const want = "#" + String(hash || "").replace(/^#/, "");
    if (location.hash === want || (want === "#" && !location.hash)) route(true);
    else location.hash = want;
  }
  RE.go = go;
  window.addEventListener("hashchange", () => {
    if (skipRoute !== null && location.hash === skipRoute) { skipRoute = null; return; }
    skipRoute = null;
    route(true);
  });

  // ---------- polling ----------
  let timer = 0;
  let inflight = null;
  let queued = null;
  let offlineToast = null;
  const lastEngine = new Map();   // slug -> "engine|web" states seen, to notice a crash once

  function refresh() {
    if (inflight) {
      if (!queued) queued = inflight.then(() => { queued = null; return refresh(); });
      return queued;
    }
    clearTimeout(timer);
    inflight = pollOnce().finally(() => {
      inflight = null;
      const wait = state.offline ? OFFLINE_MS : busy() || Object.values(state.runs || {}).some((r) => r && r.status === "running") ? BUSY_MS : POLL_MS;
      clearTimeout(timer);
      timer = setTimeout(refresh, wait);
    });
    return inflight;
  }
  RE.refresh = refresh;

  async function pollOnce() {
    const data = await RE.api("/api/state");
    if (!data || !Array.isArray(data.subjects)) {
      goOffline(data && data.offline ? "The studio is not running. Start it again from its shortcut."
        : data && data.error ? `${data.error} Open the studio again from its shortcut.` : "The studio sent an answer it could not read.");
      return;
    }
    backOnline();
    const wasJob = state.job ? { slug: state.job.slug, status: state.job.status } : null;
    Object.assign(state, {
      subjects: data.subjects, job: data.job || null, runs: data.runs || {}, checks: data.checks || null,
      catalog: data.catalog || null, setup: data.setup || null, permissions: data.permissions || null, rev: data.rev,
      attach: data.attach || null,
    });
    try {
      if (!loaded) { loaded = true; route(false); }
      else if (state.page === "subject" && state.slug && !RE.current()) {
        // The open subject was removed: show another one (or the first start).
        setSlug(fallbackSlug());
        history.replaceState(null, "", state.slug ? `#${enc(state.slug)}` : location.pathname + location.search);
        backHash = location.hash;
        showPage("subject");
      } else if (state.page === "subject" && !state.slug && state.subjects.length) {
        setSlug(fallbackSlug());
        history.replaceState(null, "", `#${enc(state.slug)}`);
        backHash = location.hash;
        showPage("subject");
      } else renderAll();
      noticeCrashes();
      await syncThread();
      noticeJob(wasJob);
      if (state.page === "settings" && window.studioSettings && window.studioSettings.refresh) window.studioSettings.refresh(state.checks);
      RE.emit("state", data);
      rescueFocus();
    } catch (err) {
      console.error("The page could not be brought up to date:", err);
    }
  }

  let offlineMuted = false;   // the person dismissed the notice; the Ask box still says why it is blocked
  function goOffline(message) {
    const first = !state.offline;
    state.offline = true;
    if (!offlineToast && !offlineMuted) {
      offlineToast = RE.toast(message, { kind: "bad", sticky: true,
        action: { label: "Try again", keep: true, run: () => RE.refresh() },
        onClose: () => { offlineToast = null; if (state.offline) offlineMuted = true; } });
    } else if (offlineToast) offlineToast.update(message);
    if (first) renderAssist();
  }
  function backOnline() {
    if (!state.offline) return;
    state.offline = false;
    offlineMuted = false;
    if (offlineToast) { offlineToast.close(); offlineToast = null; }
    RE.toast("Connected to the studio again.", { kind: "ok" });
  }

  function noticeCrashes() {
    for (const s of state.subjects) {
      const now = `${(s.engine && s.engine.state) || "stopped"}|${s.web ? s.web.state || "stopped" : ""}`;
      const before = lastEngine.get(s.slug);
      lastEngine.set(s.slug, now);
      if (before === now) continue;
      const crashed = (s.engine && s.engine.state === "crashed") && !(before || "").startsWith("crashed");
      const webCrashed = s.web && s.web.state === "crashed" && !(before || "").endsWith("|crashed");
      if (crashed || webCrashed) {
        const what = crashed ? "REA" : "The browser";
        const error = crashed ? s.engine.error : s.web.error;
        RE.toast(`${what} stopped unexpectedly for ${s.name}${error ? `: ${error}` : "."}`, { kind: "bad",
          action: { label: "Start again", run: () => openEngine(s.slug) } });
      }
    }
  }

  // ---------- Ask Claude ----------
  let assistOpen = RE.store.get("assistOpen", true) !== false;
  const assist = {
    slug: undefined, rev: undefined, seq: 0, messages: [], nodes: new Map(), empty: null,
    asking: false, flash: "", drafts: new Map(), fileDrafts: new Map(),
    activity: null, stepKeys: [], lastStepSaid: 0, said: 0,
  };
  // The composer's attachments (static/attach.js, shared with other studios: never edited here).
  let attachJs = null;   // the module, once loaded: chip() for a sent question's files, sizeWords()
  let att = null;        // its attacher for the composer
  const attachLimits = () => (state.attach && state.attach.limits) || {};

  function applyAssistOpen() {
    $("app").classList.toggle("no-assist", !assistOpen);
    setAttr($("hideAssist"), "aria-expanded", String(assistOpen));
    renderTop();
  }
  function toggleAssist(open = !assistOpen) {
    assistOpen = !!open;
    RE.store.set("assistOpen", assistOpen);
    applyAssistOpen();
    if (assistOpen && RE.visible($("askText"))) $("askText").focus();
    else if (!assistOpen && RE.visible($("showAssist"))) $("showAssist").focus();
  }
  function focusAsk() {
    if (state.page !== "subject" || !RE.current()) { RE.toast("Open a subject to ask Claude about it.", { kind: "info" }); return; }
    if (!assistOpen) toggleAssist(true);
    $("askText").focus();
  }

  function switchThread(slug) {
    const box = $("messages");
    if (assist.slug !== undefined && assist.slug) assist.drafts.set(assist.slug, $("askText").value);
    if (att && assist.slug) assist.fileDrafts.set(assist.slug, att.files);
    if (att) att.set(slug ? assist.fileDrafts.get(slug) || [] : []);
    assist.slug = slug;
    assist.rev = undefined;
    assist.messages = [];
    assist.nodes.clear();
    assist.empty = null;
    assist.flash = "";
    if (box.contains(document.activeElement)) $("askText").focus({ preventScroll: true });
    put(box);
    if (assist.activity) { assist.activity.el.remove(); assist.activity = null; }
    assist.stepKeys = [];
    const draft = slug ? assist.drafts.get(slug) || "" : "";
    $("askText").value = draft;
    grow();
  }

  async function syncThread() {
    const s = state.page === "subject" ? RE.current() : null;
    const slug = s ? s.slug : null;
    if (slug !== assist.slug) switchThread(slug);
    if (!slug) { renderAssist(); return; }
    const rev = s.thread_rev !== undefined ? s.thread_rev : state.rev;
    if (rev === assist.rev) { renderAssist(); return; }
    assist.rev = rev;
    const seq = ++assist.seq;
    const reply = await RE.api(`/api/thread?slug=${enc(slug)}`);
    if (seq !== assist.seq || assist.slug !== slug) return;
    if (reply.error || !Array.isArray(reply.messages)) { assist.rev = undefined; return; }
    drawMessages(reply.messages);
    renderAssist();
  }

  const msgKey = (m, i) => m.id || `${i}|${m.role}|${m.at}`;
  function drawMessages(list) {
    const thread = $("thread");
    const box = $("messages");
    const nearBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
    const first = assist.messages.length === 0 && !assist.empty;
    assist.messages = list;
    if (!list.length) {
      for (const node of assist.nodes.values()) node.remove();
      assist.nodes.clear();
      if (!assist.empty) { assist.empty = emptyHint(); box.append(assist.empty); }
      return;
    }
    if (assist.empty) {
      if (assist.empty.contains(document.activeElement)) $("askText").focus({ preventScroll: true });
      assist.empty.remove(); assist.empty = null;
    }
    const keys = list.map(msgKey);
    const keep = new Set(keys);
    for (const [key, node] of assist.nodes) {
      if (keep.has(key)) continue;
      if (node.contains(document.activeElement)) $("askText").focus({ preventScroll: true });
      node.remove();
      assist.nodes.delete(key);
    }
    let before = box.firstChild;
    list.forEach((m, i) => {
      const key = keys[i];
      let node = assist.nodes.get(key);
      if (!node) { node = messageEl(m, list[i - 1]); assist.nodes.set(key, node); }
      const prev = list[i - 1];
      node.classList.toggle("cont", !!prev && prev.role === "claude" && m.role === "claude");
      if (node !== before) box.insertBefore(node, before);
      else before = before.nextSibling;
    });
    if (first || nearBottom) thread.scrollTop = thread.scrollHeight;
  }

  function timeEl(at) {
    if (!at) return null;
    return h("time", { datetime: at, title: RE.fmt.full(at) }, RE.fmt.time(at));
  }
  function markdown(text) {
    if (RE.markdown) {
      try { return RE.markdown(text || ""); } catch (err) { console.error("Markdown failed:", err); }
    }
    return h("p", { class: "plain" }, text || "");
  }
  const replyCopy = new WeakMap();   // a reply -> what its copy button does, for its right-click option
  function messageEl(m) {
    if (m.role === "user") {
      const prompt = m.prompt && m.prompt.name ? h("div", { class: "msg-prompt" }, icon("route", 13),
        h("span", null, "Workflow: ", h("b", null, m.prompt.title || RE.promptTitle(m.prompt.name) || m.prompt.name)),
        Object.entries(m.prompt.arguments || {}).filter(([, v]) => v !== "" && v !== null && v !== undefined)
          .map(([k, v]) => { const val = typeof v === "string" ? v : JSON.stringify(v);
            return h("code", { title: `REA’s name: ${k}` }, `${RE.promptArgLabel(m.prompt.name, k)}: ${val}`); })) : null;
      return h("article", { class: "msg user", "aria-label": "You" },
        h("div", { class: "msg-head" }, h("span", { class: "who" }, "You"), timeEl(m.at)),
        prompt, sentFiles(m.files), m.text ? h("div", { class: "bubble" }, m.text) : null);
    }
    if (m.role === "info") return h("div", { class: "msg info", role: "note" }, icon("info", 13), h("span", null, m.text), timeEl(m.at));
    const meta = m.meta ? h("div", { class: "msg-meta" }, m.meta) : null;
    const tools = Array.isArray(m.steps) ? m.steps.filter((x) => x && x.tool).length : 0;
    if (m.role === "error") {
      return h("article", { class: "msg error", "aria-label": "Error" }, icon("alert", 16),
        h("div", { class: "msg-body" }, h("div", { class: "msg-head" }, h("b", null, "Something went wrong"), timeEl(m.at)),
          h("div", { class: "msg-text" }, m.text), trailEl(m), meta));
    }
    const copy = m.text ? RE.copyButton(() => m.text, "Copy Claude’s reply") : null;
    const node = h("article", { class: "msg claude", "aria-label": "Claude" },
      h("div", { class: "msg-head who" }, icon("sparkle", 14), h("span", { class: "who-name" }, "Claude"),
        h("span", { class: "who-meta" }, m.at ? [" · ", timeEl(m.at)] : null, tools ? ` · ${tools} tool${tools === 1 ? "" : "s"}` : ""),
        h("span", { class: "grow" }), copy),
      m.text ? h("div", { class: "msg-text md" }, markdown(m.text)) : null,
      trailEl(m), meta);
    if (copy) replyCopy.set(node, () => RE.copy(m.text, copy));
    return node;
  }
  // A sent question's files: each a chip that opens a picture or a PDF and downloads anything else.
  function sentFiles(files) {
    if (!Array.isArray(files) || !files.length || !attachJs || !assist.slug) return null;
    return h("div", { class: "att-chips msg-files", role: "list", "aria-label": "Files you attached" }, files.map((f) => {
      const href = `/api/attachment/${enc(assist.slug)}/${enc(f.path || f.name || "")}`;
      return h("span", { role: "listitem" }, attachJs.chip(f, { href, view: !!f.view, thumb: f.view && f.kind === "picture" ? href : "" }));
    }));
  }

  // ---------- What Claude ran: the trail of a run's steps, each REA call with the ladder of the finding it recorded ----
  // The steps come with the run (app/assistant.py Job.add); a call is matched to its finding by tool, arguments and time
  // (RE.matchSteps), never by guess: an unmatched step shows no ladder, a call that failed shows as failed. A matched step
  // opens its finding in one click.
  const ROUTINE = new Set(["Starting Claude", "Getting ready"]);
  const TRAIL_SHOWN = 8;
  // A call's most telling argument, for its line in the trail ("search_strings · staging").
  const ARG_KEYS = ["address", "procedure", "name", "class", "function", "query", "pattern", "value", "url", "path", "target_path",
    "detail", "feature", "session_id", "unknown_id"];
  function firstArg(args) {
    if (!args || typeof args !== "object") return "";
    for (const k of ARG_KEYS) {
      const v = args[k];
      if (v === undefined || v === null || v === "" || typeof v === "object") continue;
      let text = String(v);
      if (/path$/.test(k)) text = text.split(/[\\/]/).pop();
      return text.length > 40 ? `${text.slice(0, 39)}…` : text;
    }
    return "";
  }
  const trails = new Set();   // the trails drawn, redrawn as the findings they match come in
  function trailEl(m, live = null) {
    const steps = (Array.isArray(m.steps) ? m.steps : []).filter((x) => x && (x.tool || !ROUTINE.has(x.text)));
    if (!steps.length) return null;
    const list = h("ol", { class: "trail-list" });
    const more = h("button", { class: "btn ghost sm trail-more", type: "button", hidden: true });
    const raw = h("div", { class: "trail-raw" });   // the calls as REA got them, under Details
    const box = h("div", { class: "trail" }, h("div", { class: "trail-h", "aria-hidden": "true" }, icon("route", 12), "What Claude ran"), list, more, raw);
    const t = { box, list, more, raw, m, live, all: false, sig: "" };
    more.addEventListener("click", () => { t.all = !t.all; t.sig = ""; drawTrail(t); });
    trails.add(t);
    drawTrail(t);
    return box;
  }
  function trailSteps(t) {
    return (Array.isArray(t.m.steps) ? t.m.steps : []).filter((x) => x && (x.tool || !ROUTINE.has(x.text)));
  }
  function drawTrail(t) {
    if (!t.box.isConnected && t.sig) { trails.delete(t); return; }
    const steps = trailSteps(t);
    const subject = state.subjects.find((x) => x.slug === assist.slug);
    const all = Array.isArray(t.m.steps) ? t.m.steps : [];
    const start = all.length ? all[0].at : "";
    const end = t.live ? "" : t.m.at || "";
    const findings = RE.panels && RE.panels.findings ? RE.panels.findings(assist.slug) : [];
    const matched = RE.matchSteps(steps, findings, { start, end, web: isWeb(subject) });
    const sig = JSON.stringify([steps.length, matched.map((e) => (e ? e.id : null)), t.all, t.live && t.live.going, t.live && t.live.seconds]);
    if (t.live) t.live.waiting = steps.length > 0 && !matched[steps.length - 1] && !!steps[steps.length - 1].tool;
    if (sig === t.sig) return;
    t.sig = sig;
    const shown = t.all ? steps : steps.slice(-TRAIL_SHOWN);
    const offset = steps.length - shown.length;
    const had = t.list.contains(document.activeElement) ? document.activeElement.dataset.step : null;
    put(t.list, shown.map((x, k) => {
      const i = offset + k;
      const e = matched[i];
      const last = !!t.live && t.live.going && i === steps.length - 1 && !e;   // a call still waiting on REA
      const arg = x.tool ? (x.arguments ? firstArg(x.arguments) : x.detail) : x.detail;
      // a call by its tool's plain title; the call as REA got it on hover and under the trail's Details
      const what = `${x.tool ? RE.words.toolTitle(x.tool) : x.text}${arg ? ` · ${arg}` : ""}`;
      const call = x.tool ? RE.evidence.rawCall(x.tool, x.arguments) : "";
      const level = e && !e.error ? RE.confidenceOf(e) : null;
      const conf = RE.CONF[level] ? level : null;   // a ladder only for a level REA named
      const failed = !!(e && e.error);
      const mark = last ? h("span", { class: "spin", "aria-hidden": "true" })
        : failed ? h("span", { class: "trail-fail", "aria-hidden": "true" }, icon("x", 12))
          : conf ? RE.ladder(conf) : h("span", { class: "trail-none", "aria-hidden": "true" });
      const said = last ? "running" : failed ? "failed" : conf ? RE.CONF[conf].word.toLowerCase() : (e ? "REA gave no confidence" : x.tool ? "no finding matched" : "");
      const label = h("span", { class: x.tool ? "step" : "plain" }, what);
      const when = last && t.live ? h("em", null, RE.fmt.duration(t.live.seconds || 0)) : null;
      const hover = [said ? `${said[0].toUpperCase()}${said.slice(1)}${conf ? ` (REA: ${RE.CONF[conf].rea})` : ""}` : "", call ? `REA’s call: ${call}` : ""].filter(Boolean).join("\n");
      if (e) {
        const b = h("button", { class: "trail-row", type: "button", "data-step": String(i), title: `${hover}\nOpens its finding`,
          "aria-label": `${what}, ${said}: open its finding` }, mark, label, when);
        b.addEventListener("click", () => {
          if (!RE.evidence.reveal(e.id)) RE.toast("That finding isn’t among the ones loaded on the subject’s page.", { kind: "info" });
        });
        return h("li", { class: `${failed ? "failed" : ""}${last ? " on" : ""}`.trim() || null, "data-tool": x.tool || null }, b);
      }
      return h("li", { class: `${last ? "on" : ""}${x.tool ? "" : " note"}`.trim() || null, title: hover || null, "data-tool": x.tool || null },
        h("span", { class: "trail-row" }, mark, label, when, said && !last ? h("span", { class: "sr-only" }, `, ${said}`) : null));
    }));
    // Details: every call of the trail as REA got it (its tool's name and arguments), to read or copy
    const calls = steps.filter((x) => x.tool).map((x) => RE.evidence.rawCall(x.tool, x.arguments));
    const keepOpen = !!(t.raw.firstChild && t.raw.firstChild.open);
    const rawFocus = t.raw.contains(document.activeElement);
    put(t.raw, calls.length ? (() => {
      const det = h("details", { class: "raw trail-calls" }, h("summary", null, icon("caret", 13), "Details: the calls as REA got them"),
        h("ol", { class: "raw-calls" }, calls.map((c) => h("li", null, h("code", null, c)))));
      det.open = keepOpen;
      return det;
    })() : null);
    if (rawFocus && t.raw.querySelector("summary")) t.raw.querySelector("summary").focus({ preventScroll: true });
    if (had) { const again = t.list.querySelector(`[data-step="${had}"]`); if (again) again.focus({ preventScroll: true }); }
    show(t.more, steps.length > TRAIL_SHOWN);
    setText(t.more, t.all ? "Show the last few" : `Show all ${steps.length}`);
  }
  function redrawTrails() { for (const t of [...trails]) drawTrail(t); }

  const STARTERS = [
    ["Give me an overview of this target.", "What it is, how it is built, and the obvious entry points."],
    ["List the interesting strings.", "URLs, keys, paths and messages worth a look."],
    ["How does <a feature> work?", "Name a feature you see; Claude traces it down to the code."],
  ];
  function emptyHint() {
    const s = RE.current();
    const workflows = h("div", { class: "suggests", hidden: true });
    const box = h("div", { class: "assist-empty" },
      RE.tile("tools", "lg"),
      h("b", null, "Take it apart with Claude"),
      h("p", null, `Claude drives REA’s tools on ${s ? s.name : "this subject"}, as in a terminal session. Every result lands in What’s established.`),
      h("div", { class: "suggests" }, h("div", { class: "suggest-label", id: "startersLabel" }, "Try asking"),
        h("ul", { class: "suggest-list", "aria-labelledby": "startersLabel" }, STARTERS.map(([title, sub]) => h("li", null,
          h("button", { class: "suggest", type: "button", onclick: () => fillAsk(title) }, h("span", null, title), h("small", null, sub)))))),
      workflows);
    RE.catalog().then((cat) => {
      const prompts = (cat && cat.prompts) || [];
      if (!prompts.length || !box.isConnected) return;
      put(workflows, h("div", { class: "suggest-label", id: "workflowsLabel" }, "REA’s workflows"),
        h("ul", { class: "suggest-list", "aria-labelledby": "workflowsLabel" }, prompts.slice(0, 4).map((p) => h("li", null,
          h("button", { class: "suggest", type: "button", onclick: () => runWorkflow(p), title: p.plain && p.description ? `REA’s own words: ${p.description}` : null },
            h("span", null, icon("route", 13), p.title || p.name), p.plain || p.description ? h("small", null, p.plain || p.description) : null)))),
        prompts.length > 4 ? h("button", { class: "btn ghost sm", type: "button", onclick: chooseWorkflow }, `All ${prompts.length} workflows`) : null);
      workflows.hidden = false;
    });
    return box;
  }
  function fillAsk(text) {
    const box = $("askText");
    box.value = text;
    grow();
    box.focus();
    const at = text.indexOf("<");
    if (at >= 0) box.setSelectionRange(at, text.indexOf(">", at) + 1);
  }

  // The running job: its trail so far, the step it is on and for how long, REA's progress when it reports one. The clock
  // is not announced; the newest step now and then is.
  function drawActivity() {
    const job = state.job;
    const mine = !!job && job.status === "running" && job.slug === assist.slug && !!assist.slug;
    if (!mine) {
      if (assist.activity) { trails.delete(assist.activity.trail); assist.activity.el.remove(); assist.activity = null; assist.stepKeys = []; }
      return;
    }
    if (!assist.activity) {
      const who = h("span", { class: "who-meta" });
      const name = h("span", { class: "who-name" });
      const bar = h("div", { class: "activity-bar", role: "progressbar", "aria-label": "REA’s progress on this step", hidden: true }, h("i"));
      const trailBox = h("div");
      const metaLine = h("p", { class: "meta" });
      const live = { going: true, seconds: 0 };
      const m = { steps: [] };
      const el = h("div", { class: "msg claude activity" },
        h("div", { class: "msg-head who" }, h("i", { class: "pulse", "aria-hidden": "true" }), name, who), trailBox, bar, metaLine);
      assist.activity = { el, who, name, bar, trailBox, metaLine, live, m, trail: null };
      assist.stepKeys = [];
      $("activity").append(el);
      const thread = $("thread");
      thread.scrollTop = thread.scrollHeight;
    }
    const a = assist.activity;
    const lastUser = [...assist.messages].reverse().find((x) => x.role === "user");
    const flow = lastUser && lastUser.prompt && lastUser.prompt.name ? lastUser.prompt.title || RE.promptTitle(lastUser.prompt.name) || lastUser.prompt.name : "";
    setText(a.name, flow || "Claude is working");
    setText(a.who, `${flow ? " · REA’s workflow" : ""} · ${RE.fmt.duration(job.seconds || 0)}`);
    const p = job.progress;
    if (p && Number(p.total) > 0) {
      a.bar.hidden = false;
      const pct = Math.max(0, Math.min(100, Math.round((Number(p.progress) / Number(p.total)) * 100)));
      setAttr(a.bar, "aria-valuenow", pct);
      setAttr(a.bar, "aria-valuemin", 0);
      setAttr(a.bar, "aria-valuemax", 100);
      setAttr(a.bar, "aria-valuetext", p.message ? `${pct}% · ${p.message}` : `${pct}%`);
      a.bar.firstChild.style.width = pct + "%";
    } else a.bar.hidden = true;
    // the run's steps so far, as a trail
    const steps = job.activity || [];
    a.m.steps = steps;
    a.live.seconds = 0;
    const lastTool = [...steps].reverse().find((x) => x.tool || !ROUTINE.has(x.text));
    if (lastTool) {
      const at = Date.parse(lastTool.at);
      a.live.seconds = isNaN(at) ? 0 : Math.max(0, Math.round((Date.now() - at) / 1000));
    }
    if (!a.trail && steps.some((x) => x.tool || !ROUTINE.has(x.text))) {
      put(a.trailBox, trailEl(a.m, a.live));
      a.trail = [...trails].find((t) => t.m === a.m) || null;
    } else if (a.trail) { a.trail.sig = ""; drawTrail(a.trail); }
    setText(a.metaLine, !lastTool ? "Getting ready. Each result lands in What’s established as it comes."
      : a.live.waiting ? `Still on this step · ${RE.fmt.duration(a.live.seconds)}. Each result lands in What’s established as it comes.`
        : "Reading what REA gave back. Each result lands in What’s established as it comes.");
    const thread = $("thread");
    const keys = steps.map((x) => `${x.at}|${x.text}|${x.detail || ""}`);
    const added = keys.filter((k) => !assist.stepKeys.includes(k)).length;
    assist.stepKeys = keys;
    if (added && thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120) thread.scrollTop = thread.scrollHeight;
    // Say the newest step now and then, never every second.
    if (added && Date.now() - assist.lastStepSaid > 8000 && steps.length) {
      assist.lastStepSaid = Date.now();
      RE.announce(`Claude: ${steps[steps.length - 1].text}`);
    }
  }

  function noticeJob(was) {
    const job = state.job;
    const now = job ? { slug: job.slug, status: job.status } : null;
    const startedHere = now && now.status === "running" && (!was || was.status !== "running" || was.slug !== now.slug);
    if (startedHere && now.slug === assist.slug) { assist.lastStepSaid = Date.now(); RE.announce("Claude is working on it."); }
    const ended = was && was.status === "running" && (!now || now.status !== "running" || now.slug !== was.slug);
    if (!ended) return;
    if (was.slug !== assist.slug) {
      const s = state.subjects.find((x) => x.slug === was.slug);
      if (s) RE.announce(`Claude finished working on ${s.name}.`);
      return;
    }
    const last = assist.messages[assist.messages.length - 1];
    if (job && job.status === "stopped") RE.announce("Stopped.");
    else if (last && last.role === "error") RE.announce(`Claude stopped with an error: ${last.text}`, "assertive");
    else if (job && job.status === "error" && job.error) RE.announce(`Claude stopped with an error: ${job.error}`, "assertive");
    else if (last && last.role === "claude") {
      const first = String(last.text || "").replace(/[#*_`>|]/g, "").replace(/\s+/g, " ").trim().match(/^.{1,200}?[.!?](\s|$)|^.{1,200}/);
      RE.announce(`Claude replied: ${first ? first[0].trim() : ""}`);
    } else RE.announce("Claude finished.");
  }

  function blockReason() {
    const s = RE.current();
    const st = setupNow();
    const c = state.checks || {};
    if (state.offline) return "Not connected to the studio.";
    if (!s) return "Open a subject first.";
    if (!st.rea_ready) return "REA isn’t built yet, so Claude has no tools to use. See Settings.";
    if (st.claude_ready === false && c.claude && !c.checking) return "Claude Code isn’t signed in. See Settings.";
    return "";
  }
  function renderAssist() {
    const s = state.page === "subject" ? RE.current() : null;
    setText($("assistContext"), s ? s.name : "");
    drawActivity();
    const text = $("askText");
    const send = $("sendBtn");
    const stop = $("stopBtn");
    const why = blockReason();
    const runningHere = !!s && workingOn(s.slug);
    const runningElsewhere = busy() && !runningHere;
    const hold = !!why || assist.asking || busy();
    text.readOnly = !!why;
    setAttr(text, "aria-disabled", why ? "true" : null);
    setAttr(send, "aria-disabled", hold ? "true" : null);
    if (!runningHere && document.activeElement === stop) text.focus({ preventScroll: true });
    show(stop, runningHere);
    setAttr(text, "placeholder", runningHere ? "Your next question waits for Claude…" : s ? `Ask Claude about ${s.name}…` : "Ask Claude…");
    let hint = DEFAULT_HINT, tone = "";
    if (assist.flash) { hint = assist.flash; tone = "bad"; }
    else if (why) { hint = why; tone = "warn"; }
    else if (assist.asking) { hint = isWeb(s) ? `Starting the browser and REA for ${s.name}…` : `Starting REA for ${s.name}…`; tone = "busy"; }
    else if (runningHere) { hint = "Claude is working. Wait for the answer, or press Stop."; tone = "busy"; }
    else if (runningElsewhere) {
      const other = state.subjects.find((x) => x.slug === state.job.slug);
      hint = `Claude is working on ${other ? other.name : "another subject"}. One question at a time.`;
      tone = "busy";
    }
    const hintBox = $("askHint");
    setText(hintBox, hint);
    if (hintBox.dataset.tone !== tone) hintBox.dataset.tone = tone;
    const canClear = !!s && assist.messages.length > 0 && !runningHere;
    setAttr($("assistClear"), "aria-disabled", canClear ? null : "true");
    $("composer").classList.toggle("pending", assist.asking);
    show($("workflowBtn"), !!s && !!(state.catalog && state.catalog.ready));
    const clip = $("attachBtn");
    const most = attachLimits();
    show(clip, !!s && !!att);
    setAttr(clip, "aria-disabled", why ? "true" : null);
    setAttr(clip, "title", attachJs && most.message
      ? `Attach files of any kind: up to ${attachJs.sizeWords(most.message)} in all and ${most.count} files with one question` : "Attach files");
  }

  function grow() {
    const box = $("askText");
    box.style.height = "auto";
    box.style.height = Math.min(box.scrollHeight, 240) + "px";
  }

  async function sendAsk(slug, body, { clearComposer = true } = {}) {
    if (assist.asking) return false;
    assist.asking = true;
    assist.flash = "";
    renderAssist();
    const reply = await RE.post("/api/ask", { slug, ...body });
    assist.asking = false;
    if (reply.error) {
      assist.flash = reply.error;
      RE.announce(reply.error, "assertive");
    } else {
      if (clearComposer) {
        $("askText").value = ""; assist.drafts.delete(slug); grow();
        if (att && assist.slug === slug) att.clear();
        assist.fileDrafts.delete(slug);
      }
      RE.announce("Sent. Claude is working on it.");
    }
    renderAssist();
    await RE.refresh();
    return !reply.error;
  }

  async function submitAsk(e) {
    e.preventDefault();
    const s = RE.current();
    const text = $("askText").value.trim();
    if (!text || !s) return;
    const why = blockReason();
    if (why) { RE.announce(why, "assertive"); return; }
    if (busy()) { RE.announce("Claude is still working. Wait for the answer, or press Stop.", "assertive"); return; }
    await sendAsk(s.slug, { text, files: att ? att.payload() : [] });
  }

  async function chooseWorkflow() {
    const s = RE.current();
    if (!s) return;
    const cat = await RE.catalog();
    const prompts = (cat && cat.prompts) || [];
    if (!prompts.length) { RE.toast(cat && cat.ready ? "REA lists no workflows." : "REA isn’t built yet, so it has no workflows.", { kind: "info" }); return; }
    let d = null;
    const list = h("ul", { class: "pick-list" }, prompts.map((p) => h("li", null,
      h("button", { class: "pick", type: "button", onclick: () => { d.close(); runWorkflow(p); }, title: p.plain && p.description ? `REA’s own words: ${p.description}` : null },
        h("span", { class: "pick-title" }, icon("route", 14), p.title || p.name),
        p.plain || p.description ? h("small", null, p.plain || p.description) : null))));
    d = RE.dialog.open({ title: "Start one of REA’s workflows", art: "workflow", wide: true,
      body: [h("p", { class: "modal-text" }, `A workflow is one of REA’s own step-by-step investigations. Claude follows it on ${s.name}.`), list] });
  }
  async function runWorkflow(prompt, given = {}) {
    const s = RE.current();
    if (!s) return;
    if (!RE.forms || !RE.forms.promptDialog) { RE.toast("Workflows could not load. Reload the window to try again.", { kind: "bad" }); return; }
    const why = blockReason();
    if (why) { RE.toast(why, { kind: "bad" }); return; }
    const prefill = { ...given };
    const names = (prompt.arguments || []).map((a) => a.name);
    if (names.includes("target_path") && s.path && !isWeb(s)) prefill.target_path = s.path;
    let picked = null;
    try { picked = await RE.forms.promptDialog(prompt, { slug: s.slug, prefill }); } catch (err) { console.error(err); }
    if (!picked) return;
    if (busy()) { RE.toast("Claude is still working. Wait for the answer, or press Stop.", { kind: "info" }); return; }
    if (!assistOpen) toggleAssist(true);
    const typed = $("askText").value.trim();
    const text = typed || `Follow the REA workflow “${prompt.title || prompt.name}”.`;
    await sendAsk(s.slug, { text, prompt: picked }, { clearComposer: !!typed });
  }

  async function clearConversation() {
    const s = RE.current();
    if (!s || $("assistClear").getAttribute("aria-disabled") === "true") return;
    const ok = await RE.confirm({ title: "Clear this conversation?", danger: true, confirmLabel: "Clear conversation",
      message: `Claude’s conversation about ${s.name} is forgotten. Findings stay as they are; clear those from What’s established.` });
    if (!ok) return;
    const reply = await RE.post("/api/clear", { slug: s.slug });
    if (reply.error) RE.toast(reply.error, { kind: "bad" });
    else RE.announce("Conversation cleared.");
    await RE.refresh();
    $("askText").focus();
  }

  async function stopRun() {
    if (!busy()) { RE.toast("Claude isn’t working on anything.", { kind: "info" }); return; }
    const reply = await RE.post("/api/stop", {});
    if (reply.error) RE.toast(reply.error, { kind: "bad" });
    else RE.announce("Stopping Claude…");
    await RE.refresh();
  }

  // ---------- the Ask panel's width ----------
  // As the window has it (app.css: 360 px, 320 under 1440, 300 under 1300) until the owner drags it; then theirs.
  const ASSIST_MIN = 300;
  const assistMax = () => Math.max(ASSIST_MIN, Math.min(720, Math.round(window.innerWidth * 0.45)));
  const assistNatural = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--assist-w")) || 360;
  function setAssistWidth(px, save = true) {
    const own = Number(px);
    if (!own) $("app").style.removeProperty("--assist-w");
    const w = Math.round(Math.max(ASSIST_MIN, Math.min(assistMax(), own || assistNatural())));
    if (own) $("app").style.setProperty("--assist-w", w + "px");
    const handle = $("assistResize");
    setAttr(handle, "aria-valuemin", ASSIST_MIN);
    setAttr(handle, "aria-valuemax", assistMax());
    setAttr(handle, "aria-valuenow", w);
    setAttr(handle, "aria-valuetext", `${w} pixels wide`);
    if (save) RE.store.set("assistWidth", w);
    return w;
  }
  function wireResize() {
    const handle = $("assistResize");
    let dragging = false;
    handle.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      dragging = true;
      handle.setPointerCapture(e.pointerId);
      document.body.classList.add("resizing");
      e.preventDefault();
    });
    handle.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const right = $("assist").getBoundingClientRect().right;
      setAssistWidth(right - e.clientX, false);
    });
    const end = (e) => {
      if (!dragging) return;
      dragging = false;
      try { handle.releasePointerCapture(e.pointerId); } catch {}
      document.body.classList.remove("resizing");
      RE.store.set("assistWidth", Number(handle.getAttribute("aria-valuenow")));
    };
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    handle.addEventListener("dblclick", () => { RE.store.set("assistWidth", undefined); setAssistWidth(0, false); });
    handle.addEventListener("keydown", (e) => {
      const now = Number(handle.getAttribute("aria-valuenow")) || assistNatural();
      const step = e.shiftKey ? 64 : 16;
      const next = { ArrowLeft: now + step, ArrowRight: now - step, Home: ASSIST_MIN, End: assistMax() }[e.key];
      if (next === undefined) return;
      e.preventDefault();
      setAssistWidth(next);
    });
    window.addEventListener("resize", () => setAssistWidth(RE.store.get("assistWidth", 0), false));
    setAssistWidth(RE.store.get("assistWidth", 0), false);
  }

  // ---------- form fields for the dialogs ----------
  function field({ id, label, control, hint, optional = false }) {
    control.id = id;
    const hintId = `${id}-hint`, errId = `${id}-err`;
    const hintEl = h("span", { class: "field-hint", id: hintId, hidden: !hint }, hint || "");
    const err = h("span", { class: "field-error", id: errId, hidden: true });
    const wrap = h("div", { class: "field wide" },
      h("label", { class: "field-label", for: id }, label, optional ? h("span", { class: "opt" }, " (optional)") : null),
      control, hintEl, err);
    const describe = () => setAttr(control, "aria-describedby", [err.hidden ? null : errId, hintEl.hidden ? null : hintId].filter(Boolean).join(" ") || null);
    describe();
    return {
      el: wrap, control,
      hint(text) { hintEl.textContent = text || ""; hintEl.hidden = !text; describe(); },
      error(text) {
        err.textContent = text || ""; err.hidden = !text;
        setAttr(control, "aria-invalid", text ? "true" : null);
        describe();
      },
    };
  }

  const KIND_ORDER = ["executable", "archive", "artifact", "database", "website"];
  const KIND_HELP = {
    executable: "EXE, DLL, SYS, ELF, Mach-O, .so, .dylib…",
    archive: "APK, IPA, AAB, ASAR, MSIX, JAR, ZIP…",
    database: "A saved REA, Ghidra, Hopper, IDA or Binary Ninja project",
    artifact: "A capture, firmware image, dump, model or other file",
    website: "A live site, observed in a browser the studio controls",
  };
  const EXT_KIND = {};
  for (const e of "apk ipa aab xapk apks zip asar msix msixbundle appx appxbundle jar war ear nupkg crx xpi vsix".split(" ")) EXT_KIND[e] = "archive";
  for (const e of "exe dll sys so dylib elf o ko efi scr ocx cpl drv mui node axf out".split(" ")) EXT_KIND[e] = "executable";
  for (const e of "gpr rep hop i64 idb bndb rzdb rea".split(" ")) EXT_KIND[e] = "database";
  for (const e of "pcap pcapng sr bin img fw hex dmp mdmp onnx tflite pt gguf sqlite db dol com".split(" ")) EXT_KIND[e] = "artifact";
  const FORMATS = [["", "Detect from the file’s header (usual)"], ["raw-binary", "Raw binary: headerless bytes"],
    ["dos-com", "DOS COM program"], ["gamecube-dol", "GameCube or Wii DOL"]];
  const ARCHES = ["x86", "x86_64", "arm", "arm64", "6502", "m68k"];

  function cleanPath(text) {
    let t = String(text || "").trim();
    const m = t.match(/^(["'])(.*)\1$/);
    if (m) t = m[2].trim();
    return t;
  }
  const looksLikeUrl = (t) => /^\s*["']?(https?:\/\/|www\.)/i.test(t);
  function baseName(p) {
    const file = cleanPath(p).split(/[\\/]/).filter(Boolean).pop() || "";
    const dot = file.lastIndexOf(".");
    return (dot > 0 ? file.slice(0, dot) : file).slice(0, 120);
  }
  function hostOf(u) {
    try { return new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(u) ? u : `https://${u}`).hostname; } catch { return ""; }
  }

  // ---------- new subject ----------
  // The kinds as tiles (radios), the path or the address, the name; how REA reads a raw file behind Advanced. What the
  // first start hands over (a pasted path or link, a kind's tile) comes in filled.
  let newDialog = null;
  function openNewSubject() {
    if (newDialog) { const first = RE.focusables(newDialog.el)[0]; if (first) first.focus(); return; }
    const given = newPrefill || {};
    newPrefill = null;
    const kindName = "ns-kind";
    const radios = {};
    const kindTiles = h("div", { class: "kind-picks", role: "radiogroup", "aria-labelledby": "ns-kind-label", "aria-describedby": "ns-kind-hint" },
      KIND_ORDER.map((k) => {
        const r = h("input", { type: "radio", name: kindName, value: k, id: `ns-kind-${k}`, class: "kind-radio" });
        radios[k] = r;
        return h("label", { class: "kind-pick", for: r.id }, r, RE.tile(KINDS[k].art), h("span", null, KINDS[k].label));
      }));
    const kindHint = h("span", { class: "field-hint", id: "ns-kind-hint" });
    const kind = {   // the chosen kind, read and set as the old select was
      get value() { const on = KIND_ORDER.find((k) => radios[k].checked); return on || "executable"; },
      set value(k) { for (const key of KIND_ORDER) radios[key].checked = key === k; },
      dataset: {},
    };
    kind.value = given.kind && KINDS[given.kind] ? given.kind : "executable";
    const kindF = { el: h("fieldset", { class: "field wide kind-field" }, h("legend", { class: "field-label", id: "ns-kind-label" }, "Kind"), kindTiles, kindHint),
      control: radios[kind.value], hint(text) { kindHint.textContent = text || ""; }, error() {} };
    const path = h("input", { class: "input mono", type: "text", autocomplete: "off", spellcheck: "false", placeholder: "C:\\Users\\you\\Downloads\\app.apk" });
    const url = h("input", { class: "input mono", type: "text", inputmode: "url", autocomplete: "off", spellcheck: "false", placeholder: "https://example.com" });
    const name = h("input", { class: "input", type: "text", maxlength: 120, autocomplete: "off", placeholder: "Filled from the file name" });
    const fmt = h("select", { class: "input" }, FORMATS.map(([v, l]) => h("option", { value: v }, l)));
    const arch = h("select", { class: "input" }, h("option", { value: "" }, "Choose the CPU family"), ARCHES.map((a) => h("option", { value: a }, a)));
    const entry = h("input", { class: "input mono", type: "text", autocomplete: "off", spellcheck: "false", placeholder: "0x1000" });

    const pathF = field({ id: "ns-path", label: "Full path on this PC", control: path,
      hint: "Paste it as Explorer’s “Copy as path” gives it; quotes are fine. The file stays where it is and REA reads it there." });
    const urlF = field({ id: "ns-url", label: "Website address", control: url,
      hint: "The studio opens this in a browser it controls so REA can observe it. Observing a site loads it over the network, like opening it yourself." });
    const nameF = field({ id: "ns-name", label: "Name", control: name, optional: true, hint: "How it shows in the menu." });
    const fmtF = field({ id: "ns-format", label: "Format", control: fmt, hint: "Leave this unless REA can’t tell what the file is." });
    const archF = field({ id: "ns-arch", label: "CPU family", control: arch, hint: "Raw binaries need it." });
    const entryF = field({ id: "ns-entry", label: "Entry / load address", control: entry, hint: "In hex. File offset 0 is mapped here." });
    const advanced = h("details", { class: "advanced" }, h("summary", null, icon("caret", 13), "Advanced: how REA reads the file"),
      h("div", { class: "fields" }, fmtF.el, archF.el, entryF.el));
    const problem = h("div", { class: "form-error", role: "alert", hidden: true });
    const make = h("button", { class: "btn primary", type: "submit" }, icon("plus", 15), h("span", null, "Add subject"));
    const cancel = h("button", { class: "btn", type: "button", onclick: () => newDialog && newDialog.close() }, "Cancel");
    const form = h("form", { class: "form", novalidate: true },
      h("div", { class: "fields" }, kindF.el, pathF.el, urlF.el, nameF.el), advanced, problem,
      h("div", { class: "modal-foot" }, cancel, make));

    let kindTouched = !!given.kind, nameTouched = false;
    const sync = () => {
      const k = kind.value;
      const web = k === "website";
      const plain = web || k === "database";
      pathF.el.hidden = web; path.disabled = web;
      urlF.el.hidden = !web; url.disabled = !web;
      advanced.hidden = plain; fmt.disabled = plain;
      const raw = !plain && fmt.value === "raw-binary";
      const dol = !plain && fmt.value === "gamecube-dol";
      archF.el.hidden = !raw; arch.disabled = !raw;
      entryF.el.hidden = !(raw || dol); entry.disabled = !(raw || dol);
      entryF.hint(raw ? "Required for a raw binary, in hex, like 0x1000. File offset 0 is mapped here."
        : "Optional for a GameCube DOL; if given, it must equal the entry in the DOL header (hex, like 0x80003100).");
      kindF.hint(!kindTouched && kind.dataset.guessed ? `Guessed from the file’s extension; change it if it’s wrong. ${KIND_HELP[k]}` : KIND_HELP[k]);
      setAttr(name, "placeholder", web ? "Filled from the address" : "Filled from the file name");
    };
    const fillName = () => {
      if (nameTouched) return;
      name.value = kind.value === "website" ? hostOf(url.value.trim()) : baseName(path.value);
    };
    // A server error stays only until the user changes something it may be about.
    const clearProblem = () => { problem.hidden = true; };
    for (const k of KIND_ORDER) {
      radios[k].addEventListener("change", () => { kindTouched = true; delete kind.dataset.guessed; clearProblem(); sync(); fillName(); });
    }
    fmt.addEventListener("change", () => { clearProblem(); fmtF.error(""); sync(); });
    name.addEventListener("input", () => { nameTouched = name.value.trim() !== ""; nameF.error(""); });
    const takePath = () => {
      pathF.error("");
      clearProblem();
      if (looksLikeUrl(path.value)) {   // a web address in the path box: this is a website subject
        url.value = cleanPath(path.value);
        path.value = "";
        kind.value = "website";
        kindTouched = true;
        sync();
        fillName();
        url.focus();
        url.setSelectionRange(url.value.length, url.value.length);
        RE.announce("That’s a web address, so the kind is now Website.");
        return;
      }
      const ext = (cleanPath(path.value).match(/\.([a-z0-9]+)$/i) || [])[1];
      const guess = ext && EXT_KIND[ext.toLowerCase()];
      if (guess && !kindTouched && kind.value !== guess) { kind.value = guess; kind.dataset.guessed = "1"; sync(); }
      fillName();
    };
    path.addEventListener("input", takePath);
    path.addEventListener("blur", () => { const c = cleanPath(path.value); if (c !== path.value) path.value = c; });
    url.addEventListener("input", () => { urlF.error(""); clearProblem(); fillName(); });
    arch.addEventListener("change", () => { archF.error(""); clearProblem(); });
    entry.addEventListener("input", () => { entryF.error(""); clearProblem(); });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (make.getAttribute("aria-disabled") === "true") return;
      for (const f of [pathF, urlF, archF, entryF, nameF, fmtF]) f.error("");
      problem.hidden = true;
      const k = kind.value;
      const body = { kind: k, name: name.value.trim() };
      let bad = null;
      if (k === "website") {
        let u = url.value.trim();
        if (!u) bad = [urlF, "Give the website’s address."];
        else {
          if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(u)) u = `https://${u}`;
          let parsed = null;
          try { parsed = new URL(u); } catch {}
          if (!parsed || !parsed.hostname) bad = [urlF, "That isn’t a web address. Try one like https://example.com."];
          else if (!/^https?:$/.test(parsed.protocol)) bad = [urlF, "Only http and https addresses can be observed."];
          else if (parsed.username || parsed.password) bad = [urlF, "Leave the user name and password out of the address."];
          url.value = u;
        }
        body.url = u;
        if (!body.name) body.name = hostOf(u);
      } else {
        const p = cleanPath(path.value);
        path.value = p;
        if (!p) bad = [pathF, "Give the file’s full path."];
        else if (/^(\\\\|\/\/)/.test(p)) bad = [pathF, "Network paths aren’t supported. Copy the file to this PC first."];
        else if (!/^[a-zA-Z]:[\\/]/.test(p) && !p.startsWith("/")) bad = [pathF, "Give the full path, starting with the drive letter, like C:\\Users\\you\\app.exe."];
        body.path = p;
        if (!body.name) body.name = baseName(p);
        if (k !== "database" && fmt.value) {
          body.format = fmt.value;
          const ep = entry.value.trim();
          if (fmt.value === "raw-binary") {
            if (!arch.value) bad = bad || [archF, "Choose the CPU family the bytes are for."];
            if (!/^0x[0-9a-f]{1,16}$/i.test(ep)) bad = bad || [entryF, "Give the address in hex, like 0x1000."];
            body.architecture = arch.value;
            body.entry_point = ep;
          } else if (fmt.value === "gamecube-dol" && ep) {
            if (!/^0x[0-9a-f]{1,16}$/i.test(ep)) bad = bad || [entryF, "Give the address in hex, like 0x80003100, or leave it empty."];
            body.entry_point = ep;
          }
        }
      }
      if (bad) {
        const [f, message] = bad;
        if (advanced.contains(f.el)) advanced.open = true;
        f.error(message);
        f.control.focus();
        return;
      }
      make.setAttribute("aria-disabled", "true");
      put(make, icon("refresh", 15), h("span", null, "Adding…"));
      const reply = await RE.post("/api/subjects/new", body);
      make.removeAttribute("aria-disabled");
      put(make, icon("plus", 15), h("span", null, "Add subject"));
      if (reply.problems || reply.error || !reply.slug) {
        const lines = reply.problems || [reply.error || "The subject could not be added."];
        // The server names the input at fault when it can: the error goes on that field.
        const at = { path: pathF, url: urlF, name: nameF, format: fmtF, architecture: archF, entry_point: entryF }[reply.field];
        if (at && !at.el.hidden) {
          if (advanced.contains(at.el)) advanced.open = true;
          at.error(lines.join(" "));
          at.control.focus();
          return;
        }
        put(problem, icon("alert", 16), h("div", null, lines.map((l) => h("div", null, l))));
        problem.hidden = false;
        return;
      }
      await RE.refresh();
      const slug = reply.slug;
      RE.toast(`Added ${body.name || "the subject"}.`, { kind: "ok" });
      newTarget = `#${enc(slug)}`;   // the dialog's entry becomes the new subject's page
      if (newDialog) newDialog.close();
      else go(enc(slug));
    });

    if (given.text) {
      if (looksLikeUrl(given.text)) { kind.value = "website"; kindTouched = true; url.value = cleanPath(given.text); }
      else { path.value = cleanPath(given.text); }
    }
    sync();
    if (given.text && !looksLikeUrl(given.text)) takePath(); else fillName();
    const web = kind.value === "website";
    newDialog = RE.dialog.open({
      title: "New subject", art: "found", body: form, wide: true,
      initialFocus: web ? url : path,
      onClose: () => {
        newDialog = null;
        const pushed = newPushed, target = newTarget;
        newPushed = false; newTarget = "";
        if (location.hash !== "#~new") return;
        if (target) { history.replaceState(null, "", target); route(true); return; }   // the new subject
        // Opened from inside the studio: step back off the entry the dialog pushed, so Back is not
        // spent on a copy of this page. A deep link to #~new has nothing to go back to here.
        if (pushed) { skipRoute = backHash || ""; history.back(); }
        else history.replaceState(null, "", backHash || location.pathname + location.search);
      },
    });
  }
  function newSubjectWith(prefill) { newPrefill = prefill; go("~new"); }

  // ---------- one subject: its name, REA's analysis settings, remove ----------
  // Remove a subject, asked first: the dialog's Remove subject and its right-click options both come here.
  async function removeSubject(s, done) {
    const ok = await RE.confirm({ title: `Remove ${s.name}?`, danger: true, confirmLabel: "Remove subject",
      message: `This forgets ${s.name} here: its conversation, its findings, its work folder (REA’s outputs and exports)${isWeb(s) ? " and its browser profile" : ""}. The ${isWeb(s) ? "website" : "target file"} itself is not touched.` });
    if (!ok) return;
    const reply = await RE.post("/api/remove", { slug: s.slug });
    if (reply.error) { RE.toast(reply.error, { kind: "bad" }); return; }
    if (RE.store.get("lastSlug", null) === s.slug) RE.store.set("lastSlug", undefined);
    if (done) done();
    RE.toast(`Removed ${s.name}.`, { kind: "ok" });
    await RE.refresh();
    rescueFocus();
  }

  function openSubjectDialog(s) {
    if (!s) return;
    const name = h("input", { class: "input", type: "text", value: s.name, maxlength: 120, autocomplete: "off" });
    const nameF = field({ id: "sd-name", label: "Name", control: name });
    const where = isWeb(s) ? s.url : s.path;
    const rec = record.slug === s.slug && record.value ? record.value : null;
    const target = h("div", { class: "field wide" }, h("span", { class: "field-label", id: "sd-target-label" }, isWeb(s) ? "Website address" : "Target file"),
      h("div", { class: "readonly", "aria-labelledby": "sd-target-label", role: "group" }, h("code", null, where || "—"),
        where ? RE.copyButton(where, isWeb(s) ? "Copy the address" : "Copy the path") : null),
      rec && rec.created ? h("span", { class: "field-hint" }, "Added ", h("time", { datetime: rec.created, title: RE.fmt.full(rec.created) }, RE.fmt.full(rec.created))) : null);
    const save = h("button", { class: "btn primary", type: "submit" }, "Save name");
    let d = null;
    const form = h("form", { class: "form sd-section", novalidate: true }, h("div", { class: "fields" }, nameF.el, target),
      h("div", { class: "modal-foot" }, h("button", { class: "btn", type: "button", onclick: () => d.close() }, "Close"), save));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const next = name.value.trim();
      if (!next) { nameF.error("Give it a name."); name.focus(); return; }
      if (next === s.name) { d.close(); return; }
      save.setAttribute("aria-disabled", "true");
      const reply = await RE.post("/api/rename", { slug: s.slug, name: next });
      save.removeAttribute("aria-disabled");
      if (reply.error || reply.problems) { nameF.error(reply.error || reply.problems.join(" ")); name.focus(); return; }
      d.close();
      RE.toast(`Renamed to ${next}.`, { kind: "ok" });
      RE.refresh();
    });
    name.addEventListener("input", () => nameF.error(""));
    // REA's analysis settings, for this subject's engine (js/panels.js), when its page is the one built
    const analysis = state.slug === s.slug && RE.panels && RE.panels.analysisFor ? RE.panels.analysisFor(s.slug) : null;
    const remove = h("button", { class: "btn danger", type: "button" }, icon("trash", 14), h("span", null, "Remove subject"));
    remove.addEventListener("click", () => removeSubject(s, () => d.close()));
    const danger = h("div", { class: "danger-zone" },
      h("div", null, h("b", null, "Remove this subject"),
        h("p", null, "Forgets its conversation, findings and work folder on this PC. The target itself is left as it is.")), remove);
    d = RE.dialog.open({ title: "Subject settings", art: kindOf(s).art, body: [form, analysis ? analysis.el : null, danger], wide: !!analysis, initialFocus: name,
      onClose: () => { if (analysis) analysis.dispose(); } });
  }

  // ---------- theme ----------
  let themeButtons = [];
  function themeSync() {
    const dark = window.studioTheme.resolved() === "dark";
    const btn = $("themeBtn");
    const label = dark ? "Switch to light theme" : "Switch to dark theme";
    const key = dark ? "sun" : "moon";
    if (btn.dataset.icon !== key) { btn.dataset.icon = key; put(btn, icon(key, 17)); }
    setAttr(btn, "aria-label", label);
    setAttr(btn, "title", label);
    const choice = window.studioTheme.get();
    for (const b of themeButtons) setAttr(b, "aria-pressed", String(b.dataset.value === choice));
  }
  async function setTheme(choice) {
    window.studioTheme.set(choice);
    const reply = await RE.post("/api/settings", { values: { theme: choice } });
    if (reply.error || reply.problems) RE.toast(`The theme was changed here but not saved: ${reply.error || reply.problems.join(" ")}`, { kind: "bad" });
  }
  function toggleTheme() {
    const next = window.studioTheme.resolved() === "dark" ? "light" : "dark";
    setTheme(next);
    RE.announce(`${next === "dark" ? "Dark" : "Light"} theme.`);
  }
  // Passed to the Settings page; built once so its buttons keep focus when pressed.
  function appearanceSection() {
    const choices = [["auto", "Match the system"], ["light", "Light"], ["dark", "Dark"]];
    themeButtons = choices.map(([value, label]) => h("button", { class: "btn", type: "button", "data-value": value,
      "aria-pressed": String(window.studioTheme.get() === value), onclick: () => setTheme(value) }, label));
    return h("section", { class: "panel", id: "set-appearance", "aria-labelledby": "set-appearance-title" },
      h("header", { class: "panel-head" }, h("span", { class: "panel-mark" }, icon("moon", 17)),
        h("div", null, h("h2", { id: "set-appearance-title" }, "Appearance"), h("p", null, "The studio’s own look. Saved for this PC."))),
      h("div", { class: "form" }, h("div", { class: "segmented", role: "group", "aria-label": "Theme" }, themeButtons)));
  }

  // ---------- shortcuts ----------
  const SHORTCUTS = [
    ["Ctrl+K", "Search subjects, pages, tools and actions"],
    ["Alt+N", "New subject"],
    ["Ctrl+/", "Ask Claude about the open subject"],
    ["Alt+↑ / Alt+↓", "Previous or next subject"],
    ["Esc", "Close the finding open beside the list"],
    ["Shift+F10", "The options a right-click gives, for the subject, finding, question, tool or row in focus"],
    ["Enter", "Send your question (in the Ask box)"],
    ["Shift+Enter", "New line (in the Ask box)"],
    ["↑", "Bring back your last question (in an empty Ask box)"],
    ["?", "This list"],
  ];
  function showShortcuts() {
    const table = h("table", { class: "keys" },
      h("caption", { class: "sr-only" }, "Keyboard shortcuts"),
      h("thead", null, h("tr", null, h("th", { scope: "col" }, "Keys"), h("th", { scope: "col" }, "What it does"))),
      h("tbody", null, SHORTCUTS.map(([keys, what]) => h("tr", null,
        h("td", null, keys.split(" / ").map((k, i) => [i ? " or " : null, ...k.split("+").map((part, j) => [j ? "+" : null, h("kbd", null, part)])])),
        h("td", null, what)))));
    const done = h("button", { class: "btn", type: "button" }, "Close");
    const d = RE.dialog.open({ title: "Keyboard shortcuts", body: table, actions: [done], initialFocus: done });
    done.addEventListener("click", () => d.close());
  }
  function stepSubject(dir) {
    if (!state.subjects.length) return;
    const at = state.subjects.findIndex((s) => s.slug === state.slug);
    const next = state.subjects[(at + dir + state.subjects.length) % state.subjects.length];
    if (next) go(enc(next.slug));
  }
  document.addEventListener("keydown", (e) => {
    if (e.defaultPrevented || e.isComposing) return;
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (mod && !e.altKey && !e.shiftKey && (key === "k" || e.code === "KeyK")) {
      e.preventDefault();
      if (RE.palette) RE.palette.open();
      return;
    }
    if (dialogOpen()) return;
    if (mod && !e.altKey && (key === "/" || e.code === "Slash")) { e.preventDefault(); focusAsk(); return; }
    if (e.altKey && !mod && !e.shiftKey && (key === "n" || e.code === "KeyN")) { e.preventDefault(); go("~new"); return; }
    if (e.altKey && !mod && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); stepSubject(e.key === "ArrowUp" ? -1 : 1); return; }
    if (!mod && !e.altKey && e.key === "?" && !isTyping(e.target)) { e.preventDefault(); showShortcuts(); }
  });

  // Actions other modules (the palette, the subject's page) can call.
  // A question put in a subject's Ask box, for the person to send (the Guide's recipes): its page opens with Ask Claude.
  function askOn(slug, text) {
    if (!state.subjects.some((s) => s.slug === slug)) return;
    assist.drafts.set(slug, String(text || ""));
    if (!assistOpen) toggleAssist(true);
    if (state.page === "subject" && state.slug === slug) { fillAsk(String(text || "")); return; }
    go(enc(slug));
    setTimeout(() => { if (state.slug === slug && RE.visible($("askText"))) { $("askText").focus(); grow(); } }, 120);
  }
  RE.shell = { newSubject: () => go("~new"), toggleTheme, toggleAssist: () => toggleAssist(), focusAsk, stopRun, showShortcuts,
    openEngine, closeEngine, chooseWorkflow, runWorkflow, askOn, assistOpen: () => assistOpen };

  // ---------- wire up ----------
  for (const [id, name, size] of [
    ["showAssist", "sparkle", 15], ["assistClear", "trash", 16], ["hideAssist", "panel", 16], ["sendBtn", "send", 16],
    ["stopBtn", "x", 14], ["sideNote", "info", 14], ["honestMark", "info", 18],
    ["subjectSettings", "gear", 18], ["setupFoot", "alert", 14], ["openPalette", "search", 15], ["shortcutsBtn", "keyboard", 17],
    ["workflowBtn", "route", 14], ["emptyNew", "plus", 15], ["dropMark", "folder", 18],
  ]) { const el = $(id); if (el && name) el.prepend(icon(name, size)); }

  $("newSubject").addEventListener("click", () => go("~new"));
  $("firstDrop").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("firstPath").value.trim();
    $("firstPath").value = "";
    newSubjectWith(text ? { text } : {});
  });
  $("firstKinds").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-kind]");
    if (b) newSubjectWith({ kind: b.dataset.kind });
  });
  $("benchCheck").addEventListener("click", async () => {
    if ($("benchCheck").getAttribute("aria-disabled") === "true") return;
    await RE.post("/api/check", {});
    RE.announce("Checking again.");
    RE.refresh();
  });
  $("openTools").addEventListener("click", () => go("~tools"));
  $("openSettings").addEventListener("click", () => go("~settings"));
  $("openGuide").addEventListener("click", () => go("~guide"));
  $("setupFoot").addEventListener("click", () => go("~settings"));
  $("openPalette").addEventListener("click", () => RE.palette && RE.palette.open());
  $("shortcutsBtn").addEventListener("click", showShortcuts);
  $("subjectSettings").addEventListener("click", () => openSubjectDialog(RE.current()));
  $("engineBtn").addEventListener("click", () => {
    const s = RE.current();
    if (s) toggleEngine(s);
  });
  $("showAssist").addEventListener("click", () => toggleAssist(true));
  $("hideAssist").addEventListener("click", () => toggleAssist(false));
  $("assistClear").addEventListener("click", clearConversation);
  $("workflowBtn").addEventListener("click", chooseWorkflow);
  $("themeBtn").addEventListener("click", toggleTheme);
  $("stopBtn").addEventListener("click", stopRun);
  $("askForm").addEventListener("submit", submitAsk);
  const askText = $("askText");
  askText.addEventListener("input", () => {
    grow();
    if (assist.flash) { assist.flash = ""; renderAssist(); }
  });
  askText.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey) {
      e.preventDefault();
      if ($("sendBtn").getAttribute("aria-disabled") !== "true") $("askForm").requestSubmit();
      else if (askText.value.trim()) RE.announce(blockReason() || (assist.asking ? "Still sending." : "Claude is still working. Wait for the answer, or press Stop."), "assertive");
      return;
    }
    if (e.key === "ArrowUp" && !e.shiftKey && !e.altKey && !e.ctrlKey && !askText.value) {
      const last = [...assist.messages].reverse().find((m) => m.role === "user" && m.text);
      if (last) { e.preventDefault(); askText.value = last.text; grow(); askText.setSelectionRange(last.text.length, last.text.length); }
    }
  });
  $("sendBtn").addEventListener("click", (e) => {
    if ($("sendBtn").getAttribute("aria-disabled") === "true") {
      e.preventDefault();
      RE.announce(blockReason() || (assist.asking ? "Still sending." : "Claude is still working. Wait for the answer, or press Stop."), "assertive");
    }
  });
  // Skip links move focus without touching the address (the hash is the router's).
  $("skip").addEventListener("click", (e) => { e.preventDefault(); $("main").focus(); });
  $("skipAsk").addEventListener("click", (e) => { e.preventDefault(); focusAsk(); });
  // the trail's ladders come in as the findings they match are read
  RE.on("findings", (data) => { if (data && data.slug === assist.slug) redrawTrails(); });

  window.studioTheme.onChange(themeSync);
  themeSync();
  applyAssistOpen();
  wireResize();
  // Attachments: a paperclip, a drop on the Ask panel, a paste in the composer. attach.js is a
  // module, so it is imported; the first poll waits for it, so sent files draw as chips.
  const attachIn = import("/static/attach.js").then((mod) => {
    attachJs = mod;
    att = mod.attacher({ button: $("attachBtn"), chips: $("askFiles"), zones: [$("assist")], paste: [$("askForm")],
      limits: attachLimits, blocked: () => !!blockReason() });
    $("attachBtn").addEventListener("click", () => { const why = blockReason(); if (why) RE.announce(why, "assertive"); });
  }).catch((err) => console.error("Attachments could not load:", err));
  // The studios' shared script (static/brand.js) gives the stickers and the right-click options. It is a module too.
  // Once both are in (or have failed: the page works without either), the menu's own stickers and Ask Claude's are set,
  // and the first poll draws the rest.
  const brandIn = import("/static/brand.js").then((mod) => { RE.brand = mod; })
    .catch((err) => console.error("The shared script could not load:", err));
  Promise.all([attachIn, brandIn]).finally(() => {
    for (const [id, name] of [["newSubject", "found"], ["openTools", "tools"], ["openSettings", "settings"], ["openGuide", "guide"]]) {
      $(id).prepend(RE.tile(name));
    }
    // Right-click options (brand.js menu) on a subject in the list, a reply of Claude's, and a file waiting to be sent
    // (its × is attach.js's own remove, given its place among the chips).
    if (RE.brand) {
      RE.brand.menu($("list"), "li[data-slug]", subjectOptions);
      RE.brand.menu($("messages"), ".msg.claude", (el) => (replyCopy.has(el) ? [{ label: "Copy Claude’s reply", run: replyCopy.get(el) }] : []));
      RE.brand.menu($("askFiles"), ".att-chip", (el) => (att ? [{ label: "Remove", danger: true, run: () => {
        const at = [...$("askFiles").querySelectorAll(".att-chip")].indexOf(el);
        if (at >= 0) att.remove(at);
      } }] : []));
    }
    put($("assistMark"), art("chat"));
    refresh();
  });
})();
