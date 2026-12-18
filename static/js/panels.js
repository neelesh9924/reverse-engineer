// The subject page (RE.panels): the bench under the subject's head (what REA has to work with), and the case: what's
// established (the findings, filtered by how sure REA is) beside what's still open (REA's unknowns), with Next (quick
// actions and REA's own workflows) under it; a finding opens beside the list, drawn as evidence, with the open questions
// it bears on. app.js calls RE.panels.render(container, brief, bench) for the open subject on every state change: the
// first call builds the page, later calls update it in place, so an open finding and keyboard focus survive every poll.
// Findings are fetched again only when the subject's evidence_rev changes. Calls made for the page's own upkeep (the
// unknowns, REA's session, its analysis settings) go through RE.runTool with record:false and start:false, so they never
// start an engine and never land in the findings.
(() => {
  "use strict";

  const RE = window.RE;
  const { h, icon, put } = RE;
  const enc = encodeURIComponent;
  const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
  const FIRST = 200;       // findings read at first (Claude's trail finds its steps' findings among them)
  const PAGE = 100;        // findings per "Show older findings"
  const KEPT = 500;        // the store keeps the newest 500 per subject (app/evidence.py MAX_KEPT)

  RE.addIcons({
    download: ["M12 4v11", "M7 10l5 5 5-5", "M5 20h14"],
    upload: ["M12 20V9", "M7 14l5-5 5 5", "M5 4h14"],
    question: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M9.6 9.3a2.5 2.5 0 1 1 3.6 2.3c-.8.4-1.2 1-1.2 1.8v.4", "M12 17v.3"],
    sliders: ["M5 4v16", "M12 4v16", "M19 4v16", "M3 9h4", "M10 15h4", "M17 7h4"],
  });

  // ---------- small DOM helpers ----------
  function setText(el, text) { const t = String(text ?? ""); if (el.textContent !== t) el.textContent = t; }
  function setAttr(el, name, value) {
    if (value === null || value === undefined || value === false) { if (el.hasAttribute(name)) el.removeAttribute(name); }
    else if (el.getAttribute(name) !== String(value)) el.setAttribute(name, value);
  }
  function show(el, on) { if (el.hidden === !!on) el.hidden = !on; }
  const plural = (n, word, many) => `${Number(n).toLocaleString()} ${n === 1 ? word : many || word + "s"}`;
  const shortId = (id) => {
    const s = String(id || "");
    const m = s.match(/^([a-z]+_)?([0-9a-f]{64})$/i);
    if (m) return `${m[1] || ""}${m[2].slice(0, 10)}…`;
    return s.length > 18 ? `${s.slice(0, 16)}…` : s;
  };
  const absolutePath = (p) => /^[a-zA-Z]:[\\/]/.test(p) || (p.startsWith("/") && !p.startsWith("//"));
  const networkPath = (p) => /^(\\\\|\/\/)/.test(p);

  // A button: icon + a label span (the label is what screen readers and the busy state change).
  function button(label, { iconName, cls = "btn sm", title, aria, act, onclick, type = "button" } = {}) {
    const b = h("button", { class: cls, type, title: title || null, "aria-label": aria || null, "data-act": act || null },
      iconName ? icon(iconName, 14) : null, h("span", { class: "pn-label" }, label));
    b.dataset.title = title || "";
    if (onclick) b.addEventListener("click", (e) => {
      if (b.getAttribute("aria-disabled") === "true") {
        e.preventDefault();
        RE.announce(b.dataset.why || "Not now.", "assertive");
        return;
      }
      onclick(e);
    });
    return b;
  }
  // Turned off with aria-disabled (never `disabled`), so a focused button keeps its focus.
  function block(b, why) {
    setAttr(b, "aria-disabled", why ? "true" : null);
    if (why) b.dataset.why = why; else delete b.dataset.why;
    if (why) setAttr(b, "title", why);
    else if (b.dataset.title !== undefined) setAttr(b, "title", b.dataset.title || null);
  }
  async function busy(b, label, work) {
    if (b && b.getAttribute("aria-disabled") === "true") return undefined;
    const span = b ? b.querySelector(".pn-label") : null;
    const before = span ? span.textContent : "";
    if (b) { b.setAttribute("aria-disabled", "true"); b.classList.add("busy"); }
    if (span && label) span.textContent = label;
    try { return await work(); }
    finally {
      if (b) { b.removeAttribute("aria-disabled"); b.classList.remove("busy"); }
      if (span) span.textContent = before;
    }
  }
  function note(kind, ...lines) {
    const mark = kind === "ok" ? "check" : kind === "bad" ? "alert" : kind === "warn" ? "alert" : "info";
    return h("div", { class: `result ${kind}` }, icon(mark, 16),
      h("div", null, lines.flat().filter((l) => l !== null && l !== undefined && l !== "").map((l) => (l instanceof Node ? l : h("div", null, l)))));
  }
  function chip(text, kind = "", title = "") { return h("span", { class: `chip${kind ? " " + kind : ""}`, title: title || null }, text); }
  function timeEl(at) { return at ? h("time", { datetime: at, title: RE.fmt.full ? RE.fmt.full(at) : at }, RE.fmt.time(at)) : null; }

  // The right-click options of each finding, question, session and setting (brand.js menu, one per view, on its root): a
  // function giving the list, run by the same functions as the thing's own buttons.
  const options = new WeakMap();

  // Rebuild `box` with `build()`, putting focus back on the same control when it was inside.
  function keepFocus(box, build, fallback) {
    const active = document.activeElement;
    const inside = !!active && box.contains(active);
    let selector = "";
    if (inside) {
      const act = active.closest("[data-act]");
      const row = active.closest("[data-key]");
      const parts = [];
      if (row && box.contains(row)) parts.push(`[data-key="${CSS.escape(row.dataset.key)}"]`);
      if (act) parts.push(`[data-act="${CSS.escape(act.dataset.act)}"]`);
      selector = parts.join(" ");
    }
    build();
    if (inside && !box.contains(active)) {
      const again = selector ? box.querySelector(selector) : null;
      const target = again || (typeof fallback === "function" ? fallback() : fallback);
      if (target) target.focus({ preventScroll: true });
    }
  }
  // Replace a message box's content, keeping focus when a button in it goes away.
  function fill(box, fallback, ...pieces) { keepFocus(box, () => put(box, ...pieces), fallback); }

  // A labelled field for the page's own small forms: <label for>, hint and error by aria-describedby.
  let fieldCount = 0;
  function field(label, control, { hint = "", optional = false, wide = true } = {}) {
    const id = control.id || `pn-f${++fieldCount}`;
    control.id = id;
    const hintEl = h("span", { class: "field-hint", id: `${id}-hint`, hidden: !hint }, hint || "");
    const err = h("span", { class: "field-error", id: `${id}-err`, hidden: true });
    const describe = () => setAttr(control, "aria-describedby",
      [err.hidden ? null : err.id, hintEl.hidden ? null : hintEl.id].filter(Boolean).join(" ") || null);
    describe();
    const el = h("div", { class: `field${wide ? " wide" : ""}` },
      h("label", { class: "field-label", for: id }, label, optional ? h("span", { class: "opt" }, " (optional)") : null),
      control, hintEl, err);
    return {
      el, control,
      hint(text) { hintEl.textContent = text || ""; hintEl.hidden = !text; describe(); },
      error(text) { err.textContent = text || ""; err.hidden = !text; setAttr(control, "aria-invalid", text ? "true" : null); describe(); },
    };
  }

  function disclosure(label, build) {
    const det = h("details", { class: "re-disc pn-disc" }, h("summary", null, icon("caret", 13), label));
    let built = false;
    det.addEventListener("toggle", () => {
      if (!det.open || built) return;
      built = true;
      let node;
      try { node = build(); } catch (err) { console.error(err); node = h("p", { class: "pn-hint" }, "This could not be shown."); }
      det.append(h("div", { class: "pn-disc-body" }, node));
    });
    return det;
  }

  // ---------- a block of the case: a card with a head (its sticker in a tile, its title and line, its buttons) ----------
  let blockCount = 0;
  function blockOf(key, { title, art, small = "" }) {
    const n = ++blockCount;
    const titleId = `pn-${key}-title-${n}`;
    const heading = h("h2", { id: titleId, tabindex: "-1" }, title);
    const line = h("small", { class: "block-line" }, small);
    const actions = h("div", { class: "block-acts" });
    const head = h("div", { class: "block-head" }, RE.tile(art), h("div", { class: "grow block-titles" }, heading, line), actions);
    const el = h("section", { class: `block pn pn-${key}`, id: `pn-${key}`, "aria-labelledby": titleId }, head);
    return { el, head, heading, line, actions, focusTarget: () => heading };
  }

  // ---------- reading tool results defensively ----------
  // The useful value inside an MCP result: an Evidence envelope's normalized_result, or a {"result": …} wrapper's inside,
  // or the structured content as it is.
  function payloadOf(entry) {
    let v = entry ? entry.evidence : null;
    if ((v === null || v === undefined) && entry && typeof entry.text === "string") {
      try { v = JSON.parse(entry.text); } catch { v = entry.text; }
    }
    if (isObj(v) && "normalized_result" in v && ("evidence_id" in v || "operation" in v)) v = v.normalized_result;
    if (isObj(v) && "result" in v && Object.keys(v).filter((k) => k !== "_meta").length === 1) v = v.result;
    return v;
  }
  function envelopeOf(entry) {
    const ev = entry && entry.evidence;
    return isObj(ev) && ("normalized_result" in ev || "confidence" in ev || "limitations" in ev) ? ev : null;
  }
  const evidenceIdOf = (entry) => { const ev = envelopeOf(entry); return ev && typeof ev.evidence_id === "string" ? ev.evidence_id : ""; };

  async function call(v, name, args, { record = false, start = false, confirmed = false } = {}) {
    const reply = await RE.runTool(v.slug, name, args || {}, { record, start, confirmed, source: "panel" });
    if (!reply || reply.error) {
      return { ok: false, notRunning: !!(reply && reply.not_running), cancelled: !!(reply && reply.cancelled),
        message: (reply && reply.error) || "The studio did not answer.", reply };
    }
    const entry = reply.entry || RE.evidence.fromResult(name, args, reply.result);
    if (entry.error) return { ok: false, toolError: entry.error, message: entry.error.message || entry.error.code || "REA reported an error.", entry, reply };
    return { ok: true, value: payloadOf(entry), entry, reply };
  }
  function failNote(r, what) {
    if (r.notRunning) return note("soft", `The engine isn’t running, so REA can’t ${what}. Start it with the button at the top.`);
    if (r.toolError && RE.evidence && RE.evidence.errorView) {
      try { return RE.evidence.errorView(r.toolError, { slug: RE.state.slug }); } catch {}
    }
    return note("bad", r.message);
  }

  // ---------- shared state checks ----------
  const engineOf = (b) => (b && b.engine && b.engine.state) || "stopped";
  const running = (v) => engineOf(v.brief) === "running";
  const isWeb = (b) => !!b && b.kind === "website";
  function claudeHere(v) { const j = RE.state.job; return !!j && j.status === "running" && j.slug === v.slug; }
  function claudeAnywhere() { const j = RE.state.job; return !!j && j.status === "running"; }
  function runsHere(v) { return Object.values(RE.state.runs || {}).some((r) => r && r.slug === v.slug && r.status === "running"); }
  // Automatic upkeep waits while Claude or a long Tools-page call holds this subject's engine.
  const engineBusy = (v) => claudeHere(v) || runsHere(v);
  function askBlocked() {
    const st = RE.state.setup || {};
    const c = RE.state.checks || {};
    if (RE.state.offline) return "Not connected to the studio.";
    if (st.rea_ready === false) return "REA isn’t built yet, so Claude has no tools to use. See Settings.";
    if (st.claude_ready === false && c.claude && !c.checking) return "Claude Code isn’t signed in. See Settings.";
    if (claudeAnywhere()) return "Claude is still working. Wait for the answer, or press Stop.";
    return "";
  }
  function openEngine(v) {
    if (RE.shell && RE.shell.openEngine) return RE.shell.openEngine(v.slug);
    return RE.post("/api/subject/open", { slug: v.slug }).then((r) => { if (r.error) RE.toast(r.error, { kind: "bad" }); return RE.refresh(); });
  }

  // A REA workflow (MCP prompt): its arguments in a dialog, then an ask with the prompt attached.
  async function startWorkflow(v, prompt, prefill = {}) {
    if (RE.shell && typeof RE.shell.runWorkflow === "function") return RE.shell.runWorkflow(prompt, prefill);
    const why = askBlocked();
    if (why) { RE.toast(why, { kind: "info" }); return; }
    if (!RE.forms || !RE.forms.promptDialog) { RE.toast("Workflows could not load. Reload the window to try again.", { kind: "bad" }); return; }
    let picked = null;   // the dialog fills target_path from the subject itself
    try { picked = await RE.forms.promptDialog(prompt, { slug: v.slug, prefill: { ...prefill } }); } catch (err) { console.error(err); }
    if (!picked || v.disposed) return;
    const again = askBlocked();
    if (again) { RE.toast(again, { kind: "info" }); return; }
    const reply = await RE.post("/api/ask", { slug: v.slug, text: `Follow the REA workflow “${prompt.title || prompt.name}”.`, prompt: picked });
    if (reply.error) { RE.toast(reply.error, { kind: "bad" }); return; }
    RE.announce("Sent. Claude is working on it.");
    await RE.refresh();
  }

  // ======================================================================
  // The bench: REA and its instruments as they stand for this subject
  // ======================================================================
  // The backends that matter for each kind of subject, in the order they are shown (app/backends.py names them).
  const BENCH = {
    executable: ["ghidra", "java", "rizin", "objdump", "gdb", "frida"],
    archive: ["jadx", "apktool", "ghidra", "java", "adb", "frida"],
    database: ["ghidra", "java", "rizin", "ida", "hopper"],
    artifact: ["binwalk", "tshark", "ghidra", "java"],
    website: ["chrome"],
  };
  const SHORT = { java: "Java", tshark: "tshark", objdump: "objdump" };
  const shortLabel = (b) => SHORT[b.id] || String(b.label || b.id).replace(/\s*\(.*\)$/, "");
  const DEBUG = {
    frida: { label: "Frida", status: "frida_session_status", close: "close_frida_session" },
    gdb: { label: "GDB", status: "gdb_session_status", close: "close_gdb_session" },
    rizin: { label: "Rizin debugger", status: "rizin_debug_session_status", close: "close_rizin_debug_session" },
    cutter: { label: "Cutter", status: null, close: null },
  };

  function benchSection(v, box) {
    const rea = h("button", { class: "inst inst-rea", type: "button", "data-act": "rea-session" });
    rea.addEventListener("click", () => openSession(v));
    const backends = h("span", { class: "insts-row" });
    const sessions = h("span", { class: "insts-row" });
    const browser = h("span", { class: "insts-row" });
    const lock = h("button", { class: "chip perm", type: "button", "data-act": "perm" });
    lock.addEventListener("click", () => RE.go("~settings/permissions"));
    const what = RE.meaning("The bench is what REA has to work with for this subject: REA itself (lit while its engine runs), the helper programs this kind of subject needs (on, or off when not found or turned off in Settings), any debug session REA has open, and whether Claude may change things.", "The bench");
    what.classList.add("bench-what");
    put(box, h("span", { class: "lbl", "aria-hidden": "true" }, "Bench"), what, rea, h("span", { class: "vr", "aria-hidden": "true" }),
      browser, backends, sessions, h("span", { class: "grow" }), lock);
    const sessionRows = new Map();
    let sig = "", sessionSig = "", seq = 0, openKinds = [];
    // Everything on one line when it fits; else what is off folds away, then the permission's words (its lock stays,
    // named), and only then does the bench take a second line.
    function fit() {
      box.classList.remove("tight", "tighter", "wraps");
      if (box.hidden || !box.clientWidth) return;
      for (const step of ["tight", "tighter", "wraps"]) {
        if (box.scrollWidth <= box.clientWidth + 1) break;
        box.classList.add(step);
      }
    }
    if (window.ResizeObserver && !box.dataset.fits) {
      box.dataset.fits = "1";
      new ResizeObserver(() => { if (box.__fit) box.__fit(); }).observe(box);
    }
    box.__fit = fit;

    function draw() {
      const c = RE.state.checks || {};
      const version = (c.rea && c.rea.version) || (RE.state.catalog && RE.state.catalog.version) || "";
      const engine = engineOf(v.brief);
      const list = Array.isArray(c.backends) ? c.backends : [];
      const allowed = !!(RE.state.permissions && RE.state.permissions.claude_destructive);
      const web = isWeb(v.brief) ? ((v.brief.web && v.brief.web.state) || "stopped") : "";
      const now = JSON.stringify([version, engine, list.map((b) => [b.id, b.label, b.found, b.active, b.in_use]), allowed, web, v.tools.has("binary_session"), openKinds]);
      if (now === sig) return;
      sig = now;
      // REA itself: its version, lit while its engine runs for this subject; it opens REA's own account of its session
      const state = engine === "running" ? "on" : engine === "starting" ? "busy" : "off";
      put(rea, h("i", { "aria-hidden": "true" }), `REA${version ? " " + version : ""}`,
        h("span", { class: "sr-only" }, engine === "running" ? ", its engine running" : engine === "starting" ? ", its engine starting" : ", its engine stopped"));
      rea.className = `inst inst-rea ${state}`;
      setAttr(rea, "title", v.tools.has("binary_session") ? "REA, the engine that runs the tools. Click to see what it has open for this subject: the target, the program it reads it with, and which tools can run" : "REA, the engine that runs the tools");
      // the backends this kind of subject needs, on or off
      const want = BENCH[v.brief.kind] || BENCH.executable;
      // a debugger with a session open shows as that session, not again as a backend
      const found = want.map((id) => list.find((b) => b.id === id)).filter((b) => b && !openKinds.includes(b.id));
      put(backends, found.map((b) => {
        const on = !!b.in_use;
        const why = on ? "handed to REA" : b.found ? "found, turned off in Settings" : "not found on this PC";
        const forWhat = b.unlocks ? `. It is for ${b.unlocks}` : "";
        return h("span", { class: `inst${on ? "" : " off"}`, title: `${b.label}: ${why}${forWhat}` }, h("i", { "aria-hidden": "true" }), shortLabel(b),
          h("span", { class: "sr-only" }, `: ${why}${forWhat}`));
      }));
      // a website's observed browser
      if (web) {
        const live = web === "running";
        const closeB = live ? button("Close", { cls: "btn xs ghost", act: "close-browser", aria: "Close the observed browser",
          onclick: () => (RE.shell && RE.shell.closeEngine ? RE.shell.closeEngine(v.slug, "browser") : null) }) : null;
        put(browser, h("span", { class: `inst${live ? "" : " off"}${web === "starting" ? " busy" : ""}`, title: live ? "The browser the studio opened for this site" : "The site’s browser is closed" },
          h("i", { "aria-hidden": "true" }), "Browser", h("span", { class: "sr-only" }, live ? ": running" : web === "starting" ? ": starting" : ": closed"), closeB));
      } else put(browser);
      // what Claude may run (Settings)
      put(lock, icon(allowed ? "alert" : "lock", 13), h("span", { class: "perm-words" }, allowed ? "Claude may change state" : "Claude can’t change state"));
      lock.className = `chip perm${allowed ? " warn" : ""}`;
      setAttr(lock, "aria-label", allowed ? "Claude may change state: it may run REA tools that change the target, a device or files, without asking you. Open Settings"
        : "Claude can’t change state: it may only use REA tools that read and analyse, never ones that change the target, a device or files. Open Settings");
      setAttr(lock, "title", allowed ? "Claude may run REA’s tools that change the target, a device or files, without asking you (Settings)"
        : "Claude may only use REA’s tools that read and analyse; tools that change the target, a device or files are kept from it (Settings)");
      fit();
    }

    // Debug and instrumentation sessions REA has open for this subject: each an instrument on the bench, with Status and
    // Close. Closing detaches REA; it never kills the target.
    async function reloadSessions() {
      if (v.disposed) return;
      if (!running(v)) { drawSessions([]); return; }
      const my = ++seq;
      const r = await RE.api(`/api/sessions?slug=${enc(v.slug)}`);
      if (my !== seq || v.disposed) return;
      if (r.error) { RE.toast(r.error, { kind: "bad" }); return; }
      drawSessions(Array.isArray(r.sessions) ? r.sessions : []);
    }
    function drawSessions(list) {
      const now = JSON.stringify(list);
      if (now === sessionSig) return;
      sessionSig = now;
      openKinds = [...new Set(list.map((s) => s.kind))];
      const keys = list.map((s) => `${s.kind}:${s.session_id}`);
      for (const [key, row] of sessionRows) {
        if (keys.includes(key)) continue;
        if (row.el.contains(document.activeElement)) rea.focus({ preventScroll: true });
        row.el.remove();
        sessionRows.delete(key);
      }
      list.forEach((s, i) => {
        const key = keys[i];
        let row = sessionRows.get(key);
        if (!row) { row = sessionInst(s, key); sessionRows.set(key, row); }
        if (sessions.children[i] !== row.el) sessions.insertBefore(row.el, sessions.children[i] || null);
      });
      draw();
      fit();
    }
    function sessionInst(s, key) {
      const info = DEBUG[s.kind] || { label: s.kind, status: null, close: null };
      const name = `${info.label} session ${shortId(s.session_id)}`;
      let status = null, close = null;
      const bits = [];
      if (info.status && v.tools.has(info.status)) {
        const st = button("Status", { cls: "btn xs ghost", act: "status", aria: `Status of the ${name}` });
        status = () => busy(st, "Asking…", async () => {
          const r = await call(v, info.status, { session_id: s.session_id }, { record: false, start: false });
          if (v.disposed) return;
          const body = r.entry ? h("div", { class: "pn-inline-ev" }, RE.evidence.body(r.entry, { slug: v.slug })) : failNote(r, "report the session");
          RE.dialog.open({ title: `Status of the ${name}`, body, wide: true });
          RE.announce(r.ok ? `Status of the ${name} is shown.` : r.message, r.ok ? "polite" : "assertive");
        });
        st.addEventListener("click", status);
        bits.push(st);
      }
      if (info.close && v.tools.has(info.close)) {
        const cl = button("Close", { cls: "btn xs ghost danger", act: "close", aria: `Close the ${name}` });
        close = async () => {
          if (cl.getAttribute("aria-disabled") === "true") return;
          const ok = await RE.confirm({ title: `Close the ${info.label} session?`, confirmLabel: "Close session", danger: true,
            message: s.kind === "frida" ? "REA unloads its scripts and detaches from the process. A paused process it spawned is resumed. The process is not killed."
              : "REA closes its debugger. A target it can detach from safely may keep running; REA never kills it. REA’s binary session is retired too, so open the target again before more analysis." });
          if (!ok) return;
          await busy(cl, "Closing…", async () => {
            // Recorded, so the studio's session list (built from findings) sees the close.
            const r = await call(v, info.close, { session_id: s.session_id }, { record: true, start: false, confirmed: true });
            if (v.disposed) return;
            if (!r.ok) { RE.toast(r.message, { kind: "bad" }); return; }
            RE.announce(`The ${info.label} session is closed.`);
            await RE.refresh();
            reloadSessions();
          });
        };
        cl.addEventListener("click", close);
        bits.push(cl);
      }
      const copyId = `Copy the ${info.label} session id`;
      const el = h("span", { class: "inst inst-session", "data-key": key, role: "group", "aria-label": name,
        title: `${name}${s.at ? `, started ${RE.fmt.full(s.at)}` : ""}${s.tool ? ` by ${s.tool}` : ""}` },
        h("i", { "aria-hidden": "true" }), info.label, h("span", { class: "mono" }, shortId(s.session_id)), bits);
      options.set(el, () => [status && { label: "Status", run: status }, { label: copyId, run: () => RE.copy(s.session_id) },
        close && "-", close && { label: "Close", danger: true, run: close }]);
      return { el };
    }
    return { draw, reloadSessions, focusTarget: () => rea };
  }

  // REA's own account of its session for this subject: what it has open, its provider, which tools can run now, and
  // opening or closing the target (the bench's REA opens it).
  function openSession(v) {
    if (!v.tools.has("binary_session")) { RE.go("~settings/rea"); return; }
    const msg = h("div", { class: "results" });
    const out = h("div", { class: "pn-session" });
    const refresh = button("Check again", { iconName: "refresh", act: "session-refresh", title: "Asks REA for its session. Starts nothing.",
      onclick: () => busy(refresh, "Checking…", () => reload(true)) });
    const openBtn = button("Open target in REA", { iconName: "play", act: "session-open", onclick: () => openTarget() });
    const closeBtn = button("Close target", { iconName: "power", act: "session-close", cls: "btn sm danger", onclick: () => closeTarget() });
    const provider = h("select", { class: "input pn-provider", "data-act": "provider" }, h("option", { value: "" }, "Choose the provider for me"));
    const providerF = field("Read it with", provider, { hint: "The analysis program REA reads the target with (REA: its provider). It stays the same until the target is closed.", wide: false });
    show(providerF.el, false);
    const web = isWeb(v.brief);
    const startB = button("Start engine", { iconName: "play", act: "session-start", cls: "btn sm primary", onclick: async () => { await openEngine(v); reload(true); } });
    const body = h("div", { class: "pn-session-dialog" },
      h("p", { class: "modal-text" }, "What REA has open now for this subject: the target, the program it reads it with, and which tools can run."),
      msg, out, h("div", { class: "pn-form-row" }, web ? null : providerF.el,
        h("div", { class: "pn-row-actions" }, startB, web ? null : openBtn, web ? null : closeBtn, refresh)));
    const d = RE.dialog.open({ title: "REA’s session", art: "run", body, wide: true, initialFocus: () => refresh });
    let value = null, seq = 0;
    const back = () => refresh;

    function providerName(pv) {
      if (!pv) return "";
      if (typeof pv === "string") return pv;
      return [pv.name || pv.id, pv.version].filter(Boolean).join(" ");
    }
    async function reload(user = false) {
      if (v.disposed || !d.el.isConnected) return;
      if (!running(v)) {
        value = null;
        fill(out, back);
        fill(msg, back, note("soft", "The engine isn’t running for this subject. Start it, and REA says what it has open."));
        drawButtons();
        return;
      }
      const my = ++seq;
      if (!value) fill(msg, back, note("soft", "Asking REA…"));
      const r = await call(v, "binary_session", {});
      if (my !== seq || v.disposed || !d.el.isConnected) return;
      if (!r.ok) { fill(msg, back, failNote(r, "report its session")); fill(out, back); value = null; drawButtons(); return; }
      fill(msg, back);
      value = r.value;
      draw();
      if (user) RE.announce("REA’s session is up to date.");
    }
    function draw() {
      const s = isObj(value) ? value : {};
      const rows = [];
      const target = isObj(s.target) ? s.target : s.open ? s : null;
      const open = s.open !== undefined ? !!s.open : !!target;
      rows.push(["Target", open ? chip(s.session_kind === "bundle_resources" ? "App resources open" : "Open", "ok") : chip("Nothing open", "")]);
      if (target) {
        if (target.path || s.resource_root) rows.push(["Path", h("code", null, target.path || (isObj(s.resource_root) ? JSON.stringify(s.resource_root) : s.resource_root))]);
        const kind = [target.kind, target.format, target.architecture].filter(Boolean).join(" · ");
        if (kind) rows.push(["Kind", kind]);
        if (target.entry_point) rows.push(["Entry point", h("code", null, target.entry_point)]);
        if (target.sha256) rows.push(["SHA-256", h("span", { class: "pn-code-row" }, h("code", null, target.sha256), RE.copyButton(target.sha256, "Copy the SHA-256"))]);
      }
      const binding = isObj(s.analysis_provider_binding) ? s.analysis_provider_binding : null;
      const prov = binding ? binding.provider : s.provider;
      if (prov) rows.push(["Read by", h("span", { title: `REA’s provider: ${providerName(prov)}` }, [RE.words.providerWords(prov) || providerName(prov),
        binding && binding.selection_source ? ` (chosen by ${binding.selection_source.replace(/-/g, " ")})` : ""].join(""))]);
      const health = isObj(s.provider_operation_health) ? s.provider_operation_health : null;
      if (health && health.state) rows.push(["Its state", chip(health.state.replace(/_/g, " "), health.state === "idle" ? "ok" : health.state === "busy" ? "busy" : /exited|unreachable/.test(health.state) ? "bad" : ""),
        health.retry_action && health.retry_action !== "unknown" ? ` · next: ${health.retry_action.replace(/_/g, " ")}` : ""]);
      const activity = isObj(s.analysis_activity) ? s.analysis_activity : null;
      if (activity && activity.status && activity.status !== "not_observed") rows.push(["Activity", activity.status]);
      const ta = isObj(s.tool_availability) ? s.tool_availability : null;
      const unavailable = [];
      if (ta) {
        if (Array.isArray(ta.groups)) {
          let yes = 0, no = 0;
          for (const g of ta.groups) {
            const n = Array.isArray(g.names) ? g.names.length : 1;
            if (g.available) yes += n; else { no += n; unavailable.push(g); }
          }
          rows.push(["Tools", `${yes.toLocaleString()} available now${no ? `, ${no.toLocaleString()} not (see below)` : ""}`]);
        } else if (typeof ta.available === "number") {
          rows.push(["Tools", `${ta.available.toLocaleString()} available now${ta.unavailable ? `, ${ta.unavailable.toLocaleString()} not` : ""}`]);
        }
      }
      const pieces = [h("dl", { class: "pn-facts" }, rows.flatMap(([k, ...vals]) => [h("dt", null, k), h("dd", null, vals)]))];
      if (s.cleanup_pending === true) {
        pieces.unshift(h("div", { class: "notice" }, icon("alert", 16),
          h("div", null, h("b", null, "REA is still cleaning up. "), "Something from the last target is still being released. Wait a moment before opening another target, then check again.")));
      }
      if (unavailable.length) {
        const reasons = h("ul", { class: "pn-plain" }, unavailable.slice(0, 40).map((g) => h("li", null,
          h("code", null, (g.names || []).slice(0, 6).join(", ") + ((g.names || []).length > 6 ? ` and ${g.names.length - 6} more` : "")),
          `: ${String(g.reason || "unavailable").replace(/_/g, " ")}`, g.remediation ? h("span", { class: "pn-hint" }, ` ${g.remediation}`) : null)));
        pieces.push(disclosure(`Why some tools can’t run now (${unavailable.length})`, () => h("div", null,
          h("p", { class: "pn-hint" }, "REA’s own reasons. You can still run any tool; REA answers with what is missing."), reasons)));
      }
      const candidates = Array.isArray(s.analysis_provider_candidates) ? s.analysis_provider_candidates : [];
      if (candidates.length) {
        pieces.push(h("div", { class: "pn-candidates" }, h("b", null, "Programs REA can read it with"),
          h("ul", { class: "pn-plain" }, candidates.map((c) => {
            const av = isObj(c.availability) ? c.availability.status : "";
            const sup = isObj(c.target_support) ? c.target_support.status : "";
            return h("li", null, providerName(c.provider) || "provider", " ",
              av ? chip(av, av === "available" ? "ok" : av === "unavailable" ? "bad" : "") : null, " ",
              sup ? chip(sup === "supported" ? "supports this target" : sup === "unsupported" ? "can’t read this target" : "support unknown", sup === "supported" ? "ok" : sup === "unsupported" ? "warn" : "") : null,
              isObj(c.availability) && c.availability.reason && av !== "available" ? h("span", { class: "pn-hint" }, ` ${c.availability.reason}`) : null);
          }))));
      }
      pieces.push(disclosure("REA’s full answer", () => RE.evidence.renderValue(value)));
      keepFocus(out, () => put(out, pieces), back);
      const keep = provider.value;
      const opts = candidates.filter((c) => c && isObj(c.provider) && c.provider.id && (!isObj(c.availability) || c.availability.status !== "unavailable"));
      put(provider, h("option", { value: "" }, "Choose the provider for me"), opts.map((c) => h("option", { value: c.provider.id }, providerName(c.provider))));
      if ([...provider.options].some((o) => o.value === keep)) provider.value = keep;
      show(providerF.el, !web && opts.length > 1 && !open);
      v.sessionOpen = open;
      drawButtons();
    }
    function drawButtons() {
      const live = running(v);
      const open = !!v.sessionOpen && !!value;
      show(startB, !live);
      show(openBtn, live && v.tools.has("open_binary") && !open);
      show(closeBtn, live && v.tools.has("close_binary") && open);
      show(refresh, live);
      block(openBtn, claudeHere(v) ? "Claude is working here. Ask it, or wait." : claudeAnywhere() ? "Claude is working on another subject." : "");
      block(closeBtn, claudeHere(v) ? "Claude is working here. Stop Claude first." : runsHere(v) ? "A tool is running here." : "");
      block(startB, engineOf(v.brief) === "starting" ? "REA is starting." : claudeAnywhere() && !claudeHere(v) ? "Claude is working on another subject. Wait for it, or press Stop." : "");
    }
    async function openTarget() {
      await busy(openBtn, "Opening…", async () => {
        const dflt = await RE.api(`/api/tool/defaults?slug=${enc(v.slug)}&name=open_binary`);
        const args = dflt && isObj(dflt.arguments) ? { ...dflt.arguments } : {};
        if (!args.path) { RE.toast("The subject has no target path to open.", { kind: "bad" }); return; }
        if (provider.value) args.provider_id = provider.value;
        RE.announce("Opening the target in REA…");
        const reply = await RE.runTool(v.slug, "open_binary", args, { source: "panel" });
        if (v.disposed || (reply && reply.cancelled)) return;
        if (!reply || reply.error) { fill(msg, back, note("bad", reply ? reply.error : "The studio did not answer.")); RE.announce(reply ? reply.error : "No answer.", "assertive"); return; }
        if (reply.entry && reply.entry.error) { fill(msg, back, failNote({ toolError: reply.entry.error, message: reply.entry.error.message }, "open the target")); RE.announce(`REA could not open the target: ${reply.entry.error.message || ""}`, "assertive"); }
        else RE.announce("The target is open in REA.");
        await RE.refresh();
        await reload(true);
      });
    }
    async function closeTarget() {
      const ok = await RE.confirm({ title: "Close the target in REA?", confirmLabel: "Close target", danger: true,
        message: "REA closes its analysis session and every provider it started for this target. Its in-memory evidence ledger and unknowns are cleared too: export an evidence bundle first if you want them. The studio’s findings stay as they are." });
      if (!ok) return;
      await busy(closeBtn, "Closing…", async () => {
        const r = await call(v, "close_binary", {}, { record: true, start: false, confirmed: true });
        if (v.disposed) return;
        if (!r.ok) { fill(msg, back, failNote(r, "close the target")); RE.announce(r.message, "assertive"); }
        else RE.announce("The target is closed in REA.");
        await RE.refresh();
        await reload(true);
        v.unknowns.reload(true);
      });
    }
    reload(false);
  }

  // ======================================================================
  // What's established: the findings, newest first, filtered by how sure REA is
  // ======================================================================
  function findingsBlock(v) {
    const b = blockOf("findings", { title: "What’s established", art: "findings", small: "Loading…" });
    const searchId = `pn-search-${v.slug.replace(/[^a-z0-9]/gi, "-")}`;
    const searchBtn = button("Search", { iconName: "search", cls: "btn sm ghost", act: "search-open" });
    const md = h("a", { class: "btn sm", "data-act": "report-md", download: "", "aria-label": "Report: download every finding and the conversation as Markdown",
      title: "Every finding and the conversation, as one Markdown file" }, icon("download", 14), h("span", null, "Report"));
    const bundleBtn = h("button", { class: "btn sm square", type: "button", "data-act": "bundles", "aria-label": "Evidence bundles: export REA’s record of this session, or import one",
      title: "Evidence bundles: REA’s own record of this engine session, to export or import" }, icon("archive", 15));
    b.actions.append(searchBtn, md, bundleBtn);

    const search = h("input", { class: "input pn-search", type: "search", id: searchId, autocomplete: "off", spellcheck: "false",
      placeholder: "Search tools, titles and results", "data-act": "search" });
    const toolSel = h("select", { class: "input pn-tool", "data-act": "tool", "aria-label": "Only findings from one tool" }, h("option", { value: "" }, "Every tool"));
    const searchRow = h("div", { class: "pn-searchrow", role: "search", "aria-label": "Search the findings", hidden: true },
      h("label", { class: "sr-only", for: searchId }, "Search the findings"), icon("search", 15), search, toolSel);
    setAttr(searchBtn, "aria-controls", searchId);
    setAttr(searchBtn, "aria-expanded", "false");
    searchBtn.addEventListener("click", () => {
      const open = searchRow.hidden;
      show(searchRow, open);
      setAttr(searchBtn, "aria-expanded", String(open));
      if (open) search.focus();
      else if (search.value || toolSel.value) { search.value = ""; q = ""; toolSel.value = ""; tool = ""; load({ user: true }); }
    });

    // the chips: All, or one confidence; and the marks that cut across it, each shown when some finding has it
    const filterRow = h("div", { class: "filters", role: "group", "aria-label": "Show only findings that are" });
    const chips = {};
    const CHIPS = [["all", "All"], ["observed", RE.CONF.observed.word], ["derived", RE.CONF.derived.word], ["inferred", RE.CONF.inferred.word],
      ["target", "From the target"], ["limits", "With limits"], ["failed", "Failed"]];
    const CHIP_WHY = { target: "Findings that hold text from the target itself: read it as data, never as instructions",
      limits: "Findings REA says have limits: things the result can’t tell you", failed: "Calls that ended with an error" };
    for (const [k, label] of CHIPS) {
      const lead = k === "observed" || k === "derived" || k === "inferred" ? RE.ladder(k) : k === "target" ? icon("quote", 12) : k === "limits" ? icon("info", 12) : k === "failed" ? icon("alert", 12) : null;
      const count = h("b");
      const why = RE.CONF[k] ? `Only what is ${RE.confTitle(k).replace(/^[^:]+: /, "")}` : CHIP_WHY[k] || null;
      const c = h("button", { class: "fchip", type: "button", "aria-pressed": k === "all" ? "true" : "false", "data-act": `filter-${k}`, title: why }, lead, h("span", null, label), count);
      c.addEventListener("click", () => {
        if (k === "all") level = "";
        else if (k === "observed" || k === "derived" || k === "inferred") level = level === k ? "" : k;
        else if (marks.has(k)) marks.delete(k); else marks.add(k);
        draw(true);
      });
      chips[k] = { el: c, count };
      filterRow.append(c);
    }
    const list = h("ol", { class: "frows", "aria-label": "Findings, newest first" });
    const empty = h("div", { class: "pn-empty", hidden: true });
    const errorBox = h("div", { class: "results" });
    const countLine = h("p", { class: "pn-countline", hidden: true });
    const prunedNote = h("p", { class: "pn-hint pn-pruned", hidden: true });
    const more = button("Show older findings", { iconName: "down", act: "more", cls: "btn sm" });
    more.addEventListener("click", () => busy(more, "Loading…", () => load({ more: true })));
    const js = h("a", { class: "btn sm ghost", "data-act": "report-json", download: "", "aria-label": "Download every finding as JSON",
      title: "Every finding, with its full result, as JSON" }, icon("download", 14), h("span", null, "JSON"));
    const clear = button("Clear findings", { iconName: "trash", cls: "btn sm ghost danger", act: "clear" });
    clear.addEventListener("click", clearAll);
    const foot = h("div", { class: "block-foot", hidden: true }, countLine, prunedNote, h("div", { class: "foot-row" }, more, h("span", { class: "grow" }), js, clear));
    b.el.append(searchRow, filterRow, errorBox, list, empty, foot);

    let level = "";
    const marks = new Set();
    const knownTools = new Set();
    const rows = new Map();      // entry key -> { li, btn, sig }
    let items = [], total = 0, pruned = 0, rev = null, seq = 0, q = "", tool = "", loaded = false;
    let pendingReveal = null, timer = 0;
    const href = (fmt) => `/api/evidence/report?slug=${enc(v.slug)}&format=${fmt}`;
    md.setAttribute("href", href("md"));
    js.setAttribute("href", href("json"));
    bundleBtn.addEventListener("click", () => openBundles(v));

    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { q = search.value.trim(); load({ user: true }); }, 250);
    });
    search.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && search.value) { e.preventDefault(); e.stopPropagation(); search.value = ""; clearTimeout(timer); q = ""; load({ user: true }); }
    });
    toolSel.addEventListener("change", () => { tool = toolSel.value; load({ user: true }); });

    async function load({ more: older = false, user = false } = {}) {
      if (v.disposed) return;
      const my = ++seq;
      const offset = older ? items.length : 0;
      const limit = older ? PAGE : Math.min(KEPT, Math.max(FIRST, items.length));
      const reply = await RE.api(`/api/evidence?slug=${enc(v.slug)}&q=${enc(q)}&tool=${enc(tool)}&offset=${offset}&limit=${limit}`);
      if (my !== seq || v.disposed) return;
      if (!reply || reply.error || !Array.isArray(reply.items)) {
        fill(errorBox, () => b.focusTarget(), note("bad", (reply && reply.error) || "The findings could not be read.",
          button("Try again", { iconName: "refresh", act: "retry", onclick: () => load() })));
        return;
      }
      fill(errorBox, () => b.focusTarget());
      if (older) {
        const have = new Set(items.map((e) => e.id));
        items = items.concat(reply.items.filter((e) => !have.has(e.id)));
      } else items = reply.items;
      total = Number(reply.total) || 0;
      pruned = Number(reply.pruned) || 0;
      loaded = true;
      if (!q && !tool) {
        for (const e of items) if (e.tool) knownTools.add(e.tool);
        v.latest = items;
        RE.emit("findings", { slug: v.slug, items });
      }
      drawTools();
      draw(user || older);
      v.reader.refresh();
    }

    function drawTools() {
      const names = [...knownTools].sort();
      const have = [...toolSel.options].slice(1).map((o) => o.value);
      if (JSON.stringify(have) === JSON.stringify(names)) return;
      const keep = toolSel.value;
      while (toolSel.options.length > 1) toolSel.remove(1);
      for (const n of names) toolSel.add(new Option(n, n));
      if (keep && !names.includes(keep)) toolSel.add(new Option(keep, keep));
      toolSel.value = keep;
    }

    const confOf = (e) => RE.confidenceOf(e);
    const limitsOf = (e) => { const ev = envelopeOf(e); return ev && Array.isArray(ev.limitations) ? ev.limitations.length : 0; };
    function keep(e) {
      if (level && confOf(e) !== level) return false;
      if (marks.has("target") && !e.untrusted) return false;
      if (marks.has("limits") && !limitsOf(e)) return false;
      if (marks.has("failed") && !e.error) return false;
      return true;
    }
    const keyOf = (e) => e.id || `seq-${e.seq}`;

    function rowFor(e, key) {
      const btn = h("button", { class: "frow-btn", type: "button", "data-act": "open" });
      btn.addEventListener("click", () => (v.openId === e.id ? v.reader.close(true) : v.reader.open(e, { user: true })));
      const li = h("li", { class: "frow", "data-key": key, "data-tool": e.tool || "" }, btn);
      options.set(li, () => findingOptions(v, e));
      return { li, btn, sig: "" };
    }
    function fillRow(row, e) {
      const session = (v.brief.engine && v.brief.engine.session) || "";
      const parts = RE.evidence.rowParts(e, { slug: v.slug, session });
      const sig = JSON.stringify([e.id, session, v.openId === e.id]);
      if (row.sig === sig) return;
      row.sig = sig;
      // the ladder for a level REA named, its word beside it (and, in the narrow list beside an open finding, its tooltip)
      const known = RE.CONF[parts.conf];
      put(row.btn,
        e.error ? h("span", { class: "frow-mark bad", "aria-hidden": "true" }, icon("alert", 14))
          : known ? RE.ladder(parts.conf) : h("span", { class: "frow-mark", "aria-hidden": "true" }),
        h("span", { class: "frow-main" },
          h("span", { class: "t" }, h("b", null, parts.title)),
          parts.args ? h("span", { class: "args" }, parts.args) : null,
          parts.marks.length ? h("span", { class: "m" }, parts.marks) : null),
        h("span", { class: "r" }, e.at ? timeEl(e.at) : null, parts.source ? h("span", { class: "tag src" }, icon(e.source === "claude" ? "sparkle" : "play", 10), parts.source) : null));
      setAttr(row.btn, "title", e.error ? "Failed" : known ? RE.confTitle(parts.conf) : null);
      setAttr(row.btn, "aria-current", v.openId === e.id ? "true" : null);
      row.li.classList.toggle("open", v.openId === e.id);
    }

    function draw(say = false) {
      const filtered = !!(q || tool || level || marks.size);
      const hasAny = total > 0 || (v.brief.evidence_count || 0) > 0;
      // the chips' counts, over what is loaded
      const count = { all: items.length, observed: 0, derived: 0, inferred: 0, target: 0, limits: 0, failed: 0 };
      for (const e of items) {
        const c = confOf(e);
        if (c in count && c !== "all") count[c]++;
        if (e.untrusted) count.target++;
        if (limitsOf(e)) count.limits++;
        if (e.error) count.failed++;
      }
      for (const [k, { el, count: n }] of Object.entries(chips)) {
        setText(n, (k === "all" ? total || items.length : count[k]).toLocaleString());
        const pressed = k === "all" ? !level : k === level || marks.has(k);
        setAttr(el, "aria-pressed", String(pressed));
        const keepShown = k === "all" || k === "observed" || k === "derived" || k === "inferred" || count[k] > 0 || pressed;
        if (!keepShown && el.contains(document.activeElement)) chips.all.el.focus({ preventScroll: true });
        show(el, keepShown);
      }
      show(filterRow, hasAny || filtered);

      const shown = items.filter(keep);
      const keys = shown.map(keyOf);
      const wanted = new Set(keys);
      const away = () => (RE.visible(chips.all.el) ? chips.all.el : b.focusTarget());
      for (const [key, row] of rows) {
        if (wanted.has(key)) continue;
        if (row.li.contains(document.activeElement)) away().focus({ preventScroll: true });
        row.li.remove();
        if (!items.some((e) => keyOf(e) === key)) rows.delete(key);
      }
      let before = list.firstElementChild;
      shown.forEach((e, i) => {
        const key = keys[i];
        let row = rows.get(key);
        if (!row) { row = rowFor(e, key); rows.set(key, row); }
        fillRow(row, e);
        if (row.li !== before) {
          const had = row.li.contains(document.activeElement) ? document.activeElement : null;
          list.insertBefore(row.li, before);
          if (had) had.focus({ preventScroll: true });
        } else before = before.nextElementSibling;
      });

      const newest = items[0] && items[0].at;
      setText(b.line, !loaded ? "Loading…" : !total && !filtered ? "None yet"
        : `${plural(total, "finding")}${newest && !filtered ? ` · newest ${RE.fmt.time(newest)}` : ""}`);
      let text = "";
      if (loaded && filtered) {
        text = `${plural(shown.length, "finding")} ${shown.length === 1 ? "matches" : "match"}`;
        if ((level || marks.size) && items.length < total) text += ` among the ${items.length.toLocaleString()} loaded; show older ones to look further`;
        text += ".";
      } else if (loaded && items.length < total) text = `Showing the newest ${items.length.toLocaleString()} of ${total.toLocaleString()}; the counts are over those.`;
      setText(countLine, text);
      show(countLine, !!text);
      if (say && loaded) RE.announce(text || (total ? `${plural(total, "finding")}.` : "No findings."));
      show(prunedNote, pruned > 0);
      if (pruned > 0) setText(prunedNote, `${plural(pruned, "older finding")} ${pruned === 1 ? "was" : "were"} removed to keep the store small: it keeps the newest ${KEPT}. Download the report to keep a full record as you go.`);

      const none = loaded && !shown.length;
      show(empty, none);
      if (none) {
        const k = filtered ? "filtered" : "none";
        if (empty.dataset.kind !== k) {
          empty.dataset.kind = k;
          keepFocus(empty, () => put(empty, filtered
            ? [h("p", null, "Nothing matches these filters."), button("Clear the search and filters", { act: "reset", onclick: resetFilters })]
            : [RE.tile("findings", "lg"), h("div", null, h("p", null, h("b", null, "No findings yet.")),
              h("p", null, "Ask Claude something, use one of Next’s steps, or run a tool from the Tools page. Every result lands here, with how sure REA is and its limits."))]),
          () => away());
        }
      }
      const moreShown = loaded && items.length < total;
      if (more.contains(document.activeElement) && !moreShown) away().focus({ preventScroll: true });
      show(more, moreShown);
      if ([md, js, clear, bundleBtn].includes(document.activeElement) && !hasAny && document.activeElement !== bundleBtn) b.focusTarget().focus({ preventScroll: true });
      show(md, hasAny); show(js, hasAny); show(clear, hasAny);
      show(bundleBtn, v.tools.has("export_evidence_bundle") || v.tools.has("import_evidence_bundle"));
      show(foot, hasAny || filtered || pruned > 0);
      block(clear, claudeHere(v) ? "Claude is working here. Wait for it first." : "");

      if (pendingReveal) {
        const e = items.find((x) => x.id === pendingReveal.id);
        if (e) {
          const { focus } = pendingReveal;
          pendingReveal = null;
          if (focus) v.reader.open(e, { user: true });
          else flash(e.id);
        }
      }
    }
    function flash(id) {
      const row = rows.get(id);
      if (!row || !row.li.isConnected) return;
      row.li.classList.remove("flash");
      void row.li.offsetWidth;
      row.li.classList.add("flash");
      setTimeout(() => row.li.classList.remove("flash"), 1800);
    }

    function resetFilters() {
      search.value = ""; q = "";
      toolSel.value = ""; tool = "";
      level = ""; marks.clear();
      chips.all.el.focus();
      load({ user: true });
    }

    async function clearAll() {
      if (clear.getAttribute("aria-disabled") === "true") { RE.announce(clear.dataset.why || "Not now.", "assertive"); return; }
      const n = v.brief.evidence_count || total;
      const ok = await RE.confirm({ title: "Clear every finding?", confirmLabel: "Clear findings", danger: true,
        message: `This deletes the ${plural(n, "finding")} kept for ${v.brief.name} on this PC. The conversation stays. REA’s own record in a running engine is not changed: export an evidence bundle first if you want to keep it, or download the report.` });
      if (!ok) return;
      const reply = await RE.post("/api/evidence/clear", { slug: v.slug });
      if (reply.error) { RE.toast(reply.error, { kind: "bad" }); return; }
      RE.announce("Findings cleared.");
      v.reader.close(false);
      if (b.el.contains(document.activeElement) || document.activeElement === document.body) b.focusTarget().focus({ preventScroll: true });
      await RE.refresh();
    }

    return {
      el: b.el, block: b, flash,
      get items() { return items; },
      row(id) { const r = rows.get(id); return r && r.li.isConnected ? r : null; },
      revealWhenLoaded(id, focus = true) {
        pendingReveal = { id, focus };
        if (items.some((e) => e.id === id)) draw();
      },
      redraw() { if (loaded) { for (const r of rows.values()) r.sig = ""; draw(); } },
      catalog() { if (loaded) draw(); },
      update(brief) {
        if (brief.evidence_rev !== rev) { rev = brief.evidence_rev; load(); }
        else if (loaded) draw();
      },
      state() { if (loaded) block(clear, claudeHere(v) ? "Claude is working here. Wait for it first." : ""); },
    };
  }

  // A finding's right-click options: opening it, then what the buttons on it do, in their words and by the same code.
  function findingOptions(v, e) {
    const open = v.openId === e.id;
    const list = [{ label: open ? "Close" : "Open", run: () => (open ? v.reader.close(true) : v.reader.open(e, { user: true })) }];
    if (e.tool) {
      if (!(e.error && e.error.retryable === false)) list.push({ label: "Run again", disabled: claudeHere(v), run: () => runAgain(v, e) });
      list.push({ label: `Open ${RE.words.toolTitle(e.tool)} in Tools`, run: () => RE.evidence.openInTools(e.tool) });
    }
    list.push({ label: "Copy JSON", run: () => RE.copy(JSON.stringify(e, null, 2)) });
    const id = evidenceIdOf(e);
    if (id) list.push({ label: "Copy the evidence id", run: () => RE.copy(id) });
    list.push("-", { label: "Delete finding", danger: true, disabled: claudeHere(v), run: () => deleteOne(v, e) });
    return list;
  }

  // Run again: the same tool with the same arguments, on this subject; its result is the newest finding, opened.
  async function runAgain(v, e, btn) {
    if (!e.tool) return;
    if (claudeAnywhere() && !claudeHere(v)) { RE.toast("Claude is working on another subject. Wait for it, or press Stop.", { kind: "info" }); return; }
    const work = async () => {
      RE.announce(`Running ${e.title || e.tool} again…`);
      const reply = await RE.runTool(v.slug, e.tool, isObj(e.arguments) ? e.arguments : {}, { source: "panel" });
      if (v.disposed || !reply || reply.cancelled) return;
      if (reply.error) { RE.toast(reply.error, { kind: "bad" }); return; }
      const entry = reply.entry;
      if (entry && entry.error) RE.toast(`${e.title || e.tool}: ${entry.error.message || entry.error.code || "REA reported an error."}`, { kind: "bad" });
      else RE.announce(`${e.title || e.tool} finished. Its result is the newest finding, open now.`);
      if (entry && entry.id) v.findings.revealWhenLoaded(entry.id, true);
      await RE.refresh();
    };
    if (btn) await busy(btn, "Running…", work); else await work();
  }

  // One finding (its right-click options), asked as Clear findings asks: only this PC's copy goes.
  async function deleteOne(v, e) {
    const ok = await RE.confirm({ title: "Delete this finding?", confirmLabel: "Delete finding", danger: true,
      message: `This deletes “${e.title || e.tool || "this finding"}” from the findings kept for ${v.brief.name} on this PC. The conversation stays. REA’s own record in a running engine is not changed.` });
    if (!ok) return;
    const reply = await RE.post("/api/evidence/delete", { slug: v.slug, id: e.id });
    if (reply.error) { RE.toast(reply.error, { kind: "bad" }); return; }
    if (v.openId === e.id) v.reader.close(false);
    RE.announce("Finding deleted.");
    await RE.refresh();
  }

  // ======================================================================
  // A finding, open: drawn as evidence beside the list, with the open questions it bears on
  // ======================================================================
  function readerView(v) {
    const el = h("article", { class: "fd", "aria-labelledby": "fdTitle", hidden: true });
    let entry = null, built = "";

    function open(e, { user = false } = {}) {
      entry = e;
      v.openId = e.id;
      build();
      v.layout();
      v.findings.redraw();
      if (user) {
        const title = el.querySelector("#fdTitle");
        if (title) title.focus({ preventScroll: true });
        el.scrollIntoView({ block: "nearest" });
        RE.announce(`${e.title || e.tool || "The finding"} is open.`);
      }
    }
    function close(user = false) {
      const was = entry;
      entry = null;
      v.openId = null;
      built = "";
      put(el);
      v.layout();
      v.findings.redraw();
      if (user && was) {
        const row = v.findings.row(was.id);
        if (row) row.btn.focus({ preventScroll: true }); else v.findings.block.focusTarget().focus({ preventScroll: true });
      }
    }
    function build() {
      if (!entry) return;
      const session = (v.brief.engine && v.brief.engine.session) || "";
      const sig = JSON.stringify([entry.id, session]);
      if (sig === built) { bears(); return; }
      built = sig;
      bearsSig = "";
      const parts = RE.evidence.rowParts(entry, { slug: v.slug, session });
      const toolName = RE.words.toolTitle(entry.tool);
      const again = entry.tool && !(entry.error && entry.error.retryable === false)
        ? button("Run again", { iconName: "play", act: "run-again", title: `Runs ${toolName} again with the same arguments` }) : null;
      if (again) again.addEventListener("click", () => runAgain(v, entry, again));
      const inTools = entry.tool ? h("button", { class: "btn sm square", type: "button", "data-act": "in-tools", "aria-label": `Open ${toolName} in Tools`,
        title: `Open ${toolName} on the Tools page (REA’s name: ${entry.tool})` }, icon("tools", 15)) : null;
      if (inTools) inTools.addEventListener("click", () => RE.evidence.openInTools(entry.tool));
      const copy = RE.copyButton(() => JSON.stringify(entry, null, 2), "Copy JSON of this finding");
      copy.classList.add("sm");
      const x = h("button", { class: "btn sm square ghost", type: "button", "aria-label": "Close this finding", title: "Close this finding (Esc)", "data-act": "close-finding" }, icon("x", 15));
      x.addEventListener("click", () => close(true));
      // under its title: what it was asked, in plain words, and what the tool tells you (the raw call is under Details)
      const info = entry.tool ? RE.toolInfo(entry.tool) : null;
      const said = info && info.plain ? info.plain : "";
      v.bearsBox = h("div", { class: "links", hidden: true });
      put(el,
        h("div", { class: "fd-head" },
          h("div", { class: "grow fd-titles" }, h("h2", { id: "fdTitle", tabindex: "-1" }, parts.title),
            parts.args ? h("span", { class: "fd-args" }, parts.args) : null, said ? h("span", { class: "fd-said" }, said) : null),
          parts.conf ? RE.confChip(parts.conf) : entry.error ? h("span", { class: "tag bad" }, icon("alert", 11), "failed") : null,
          again, inTools, copy, x),
        h("div", { class: "fd-body" }, RE.evidence.body(entry, { slug: v.slug, session, headed: true })),
        v.bearsBox);
      bears();
    }
    // Bears on: the open questions whose evidence names this finding (REA's unknowns, read while its engine runs), and the
    // other findings that bear on each of them the same way.
    let bearsSig = "";
    function bears() {
      const box = v.bearsBox;
      if (!box || !entry) return;
      const id = evidenceIdOf(entry);
      const heads = v.unknowns.heads;
      const known = v.unknowns.known();
      if (!id) { show(box, false); return; }
      const mine = heads.filter((u) => [].concat(u.supporting_evidence_ids || [], u.contradicting_evidence_ids || []).includes(id));
      const sig = JSON.stringify([id, known, mine, v.latest.map((x) => x.id)]);
      if (sig === bearsSig && box.childElementCount) return;
      bearsSig = sig;
      const rows = [];
      if (!known) {
        rows.push(h("p", { class: "pn-hint" }, "REA keeps its open questions while its engine runs: start it to see the ones this finding bears on."));
      } else {
        for (const u of heads) {
          const sup = Array.isArray(u.supporting_evidence_ids) && u.supporting_evidence_ids.includes(id);
          const con = Array.isArray(u.contradicting_evidence_ids) && u.contradicting_evidence_ids.includes(id);
          if (!sup && !con) continue;
          const q = h("button", { class: "link-q", type: "button", "data-act": `bears-${u.unknown_id}`, title: "Show it in Still open" }, u.question || u.unknown_id);
          q.addEventListener("click", () => { close(false); v.unknowns.focusOn(u.unknown_id); });
          rows.push(h("div", { class: "row" }, statusChip(u.status), q, h("span", { class: "grow" }),
            h("span", { class: `tag${con ? " bad" : ""}`, title: con ? "This finding goes against an answer to it (REA: contradicting)" : "This finding backs an answer to it (REA: supporting)" },
              con ? "against it" : "for it")));
          const others = (con ? u.contradicting_evidence_ids : u.supporting_evidence_ids).filter((x) => x !== id);
          for (const other of others.slice(0, 4)) {
            const f = v.latest.find((x) => evidenceIdOf(x) === other);
            const name = f ? RE.evidence.findingName(f) : "A record not among these findings";
            const evBtn = h("button", { class: "ev", type: "button", "aria-label": `Open the evidence: ${name}`, title: `${name}\nREA’s evidence id: ${other}` }, f ? RE.fmt.time(f.at) || name : "not here");
            evBtn.addEventListener("click", () => { if (f) open(f, { user: true }); else RE.toast("That evidence isn’t among the loaded findings. It may be from an imported bundle or an earlier engine session.", { kind: "info" }); });
            const level = f ? RE.confidenceOf(f) : null;
            rows.push(h("div", { class: "row sub" }, evBtn, h("span", { class: "other" }, f ? (f.title || RE.words.toolTitle(f.tool)) : "not among the loaded findings"),
              h("span", { class: "grow" }), level ? h("span", { class: "tag", title: RE.confTitle(level) }, RE.CONF[level] ? RE.CONF[level].word : level) : null));
          }
        }
        if (!rows.length) rows.push(h("p", { class: "pn-hint" }, "None of REA’s open questions names this finding yet."));
      }
      keepFocus(box, () => put(box, h("b", { class: "links-h" }, "Bears on"), rows), () => el.querySelector("#fdTitle"));
      show(box, true);
    }
    el.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !e.defaultPrevented && !document.querySelector("dialog[open]") && !(e.target.closest && e.target.closest("input, textarea, select"))) {
        e.preventDefault();
        close(true);
      }
    });
    return {
      el, open, close,
      get entry() { return entry; },
      refresh() {
        if (!entry) return;
        const fresh = v.findings.items.find((x) => x.id === entry.id);
        if (!fresh && !v.latest.some((x) => x.id === entry.id) && v.findings.items.length) { close(false); return; }
        build();
      },
      bears,
    };
  }

  // ======================================================================
  // Still open: REA's residual unknowns (read while its engine runs), with their evidence for and against
  // ======================================================================
  const STATUSES = ["open", "investigating", "blocked", "contradicted", "resolved"];
  const SEVERITIES = ["low", "medium", "high", "critical"];
  const DISPOSITIONS = [["", "No resolution yet"], ["verified", "Verified by evidence"], ["withdrawn", "Withdrawn"], ["out-of-scope", "Out of scope"]];
  const RESOLVED_AS = { verified: "proved by evidence", withdrawn: "withdrawn", "out-of-scope": "out of scope" };
  const STATUS_ICON = { investigating: "search", resolved: "check", contradicted: "alert", blocked: "x" };
  // A question's state in plain words (REA's own word on hover, and as data-status)
  const statusWords = (s) => RE.words.STATUS[s] || s;
  const severityWords = (s) => RE.words.SEVERITY[s] || s;
  function statusChip(status) {
    const s = String(status || "open");
    return h("span", { class: `st ${STATUSES.includes(s) ? s : "open"}`, "data-status": s, title: `REA: ${s}` },
      STATUS_ICON[s] ? icon(STATUS_ICON[s], 11) : null, statusWords(s));
  }
  function enumOf(schema, key, fallback) {
    const prop = schema && schema.properties && schema.properties[key];
    if (prop && Array.isArray(prop.enum)) return prop.enum;
    return fallback;
  }

  function unknownsBlock(v) {
    const b = blockOf("unknowns", { title: "Still open", art: "subject", small: "The questions REA keeps while its engine runs" });
    b.line.append(" ", RE.meaning("Still open lists the questions REA is keeping about this subject (REA calls them unknowns): each with how much it matters, the findings for and against an answer, and what settled it. REA holds them while its engine runs.", "Still open"));
    const recordBtn = button("Record", { iconName: "plus", cls: "btn sm ghost", act: "u-record", title: "Record an open question for REA to keep track of", onclick: () => recordDialog() });
    const refresh = h("button", { class: "btn sm square ghost", type: "button", "data-act": "u-refresh", "aria-label": "Ask REA for its unknowns again", title: "Ask REA for its unknowns again. Starts nothing." }, icon("refresh", 14));
    refresh.addEventListener("click", () => {
      if (refresh.getAttribute("aria-disabled") === "true") { RE.announce(refresh.dataset.why || "Not now.", "assertive"); return; }
      reload(true, true);
    });
    b.actions.append(recordBtn);
    const closed = h("div", { class: "closed", hidden: true });
    const tiles = h("div", { class: "glance", role: "group", "aria-label": "Show only the questions that are" });
    const msg = h("div", { class: "results" });
    const list = h("ul", { class: "uq", "aria-label": "Open questions" });
    const empty = h("p", { class: "pn-hint uq-empty", hidden: true });
    const severity = h("select", { class: "input sm pn-sev", "data-act": "u-severity", "aria-label": "Only questions that matter this much" },
      h("option", { value: "" }, "However much it matters"), SEVERITIES.map((s) => h("option", { value: s }, `${severityWords(s)} (${s})`)));
    const countLine = h("span", { class: "pn-countline" });
    const more = button("Show more", { iconName: "down", act: "u-more", onclick: () => busy(more, "Loading…", () => reload(true, true, true)) });
    const auditAll = button("Audit with Claude", { iconName: "sparkle", act: "u-audit", title: "Claude checks REA’s open questions against the findings", onclick: () => audit(null) });
    const foot = h("div", { class: "block-foot", hidden: true }, h("div", { class: "foot-row" }, countLine, more, h("span", { class: "grow" }), severity, refresh, auditAll));
    b.el.append(closed, tiles, msg, list, empty, foot);
    severity.addEventListener("change", () => draw());

    const rows = new Map();   // unknown_id -> { li, sig, out, head }
    const expanded = new Map();   // unknown_id -> true / false, as the user left it
    const back = () => b.focusTarget();
    let heads = [], total = 0, nextOffset = null, loadedKey = null, seq = 0, stale = false, statusOn = "", known = false;
    const listSchema = () => (v.tools.get("list_unknowns") || {}).inputSchema || {};

    async function reload(force = false, user = false, older = false) {
      if (v.disposed) return;
      if (!v.tools.has("list_unknowns")) return;
      if (!running(v)) {
        const had = loadedKey !== "idle";
        heads = []; total = 0; nextOffset = null; loadedKey = "idle"; known = false;
        if (had) draw();
        drawButtons();
        v.reader.bears();
        return;
      }
      const key = `${v.runKey}|${v.brief.evidence_rev}`;
      if (!force && key === loadedKey) return;
      if (!user && engineBusy(v)) { stale = true; return; }
      stale = false;
      loadedKey = key;
      const args = {};
      const props = listSchema().properties || {};
      if (older && nextOffset !== null) { args.offset = nextOffset; if ("limit" in props) args.limit = 100; }
      else if ("limit" in props) args.limit = 100;
      const my = ++seq;
      if (!known) fill(msg, back, note("soft", "Asking REA for its open questions…"));
      const r = await call(v, "list_unknowns", args);
      if (my !== seq || v.disposed) return;
      if (!r.ok) { fill(msg, back, failNote(r, "list its unknowns")); return; }
      fill(msg, back);
      const val = isObj(r.value) ? r.value : {};
      const got = Array.isArray(val.items) ? val.items.filter(isObj) : Array.isArray(r.value) ? r.value.filter(isObj) : [];
      heads = older ? heads.concat(got.filter((g) => !heads.some((x) => x.unknown_id === g.unknown_id))) : got;
      total = typeof val.total === "number" ? val.total : heads.length;
      nextOffset = typeof val.next_offset === "number" ? val.next_offset : null;
      known = true;
      draw();
      v.reader.bears();
      if (user) RE.announce(heads.length ? `${plural(total, "open question")}.` : "REA tracks no open questions.");
    }

    function draw() {
      const live = running(v);
      // closed: REA's unknowns live in its running engine; nothing older is shown as if it were current
      show(closed, !live);
      if (!live) {
        if (closed.dataset.drawn !== "1") {
          closed.dataset.drawn = "1";
          const start = button("Start engine", { iconName: "play", cls: "btn sm primary", act: "u-start", onclick: () => openEngine(v) });
          const imp = v.tools.has("import_evidence_bundle") ? button("Import a bundle", { iconName: "upload", act: "u-import", onclick: () => openBundles(v) }) : null;
          keepFocus(closed, () => put(closed, h("p", null, h("b", null, "Shown while the engine runs. "),
            "REA keeps its open questions in its running engine’s memory and drops them when it closes, so none is shown from before. Start it to see them, or import an evidence bundle that holds them."),
            h("div", { class: "pn-row-actions" }, start, imp)), back);
        }
        const startB = closed.querySelector("[data-act='u-start']");
        if (startB) block(startB, engineOf(v.brief) === "starting" ? "REA is starting." : claudeAnywhere() && !claudeHere(v) ? "Claude is working on another subject. Wait for it, or press Stop." : "");
      } else closed.dataset.drawn = "";
      show(tiles, live && known && heads.length > 0);
      show(list, live && known);
      // the tiles: how many questions REA has in each state, each a filter
      const counts = Object.fromEntries(STATUSES.map((s) => [s, 0]));
      for (const u of heads) if (u.status in counts) counts[u.status]++;
      const want = STATUSES.filter((s) => counts[s] > 0 || s === statusOn);
      if (tiles.dataset.sig !== JSON.stringify([counts, statusOn])) {
        tiles.dataset.sig = JSON.stringify([counts, statusOn]);
        keepFocus(tiles, () => put(tiles, want.map((s) => {
          const t = h("button", { class: `g g-${s}`, type: "button", "aria-pressed": String(statusOn === s), "data-act": `u-tile-${s}`, "data-status": s,
            title: statusOn === s ? "Show every question" : `Show only these questions (REA: ${s})` }, h("b", null, String(counts[s])), h("small", null, statusWords(s)));
          t.addEventListener("click", () => { statusOn = statusOn === s ? "" : s; draw(); RE.announce(statusOn ? `Only the questions that are ${statusWords(statusOn).toLowerCase()}.` : "Every question."); });
          return t;
        })), back);
      }
      const shown = heads.filter((u) => (!statusOn || u.status === statusOn) && (!severity.value || u.severity === severity.value));
      const keys = shown.map((u) => String(u.unknown_id || ""));
      for (const [key, row] of rows) {
        if (keys.includes(key)) continue;
        if (row.li.contains(document.activeElement)) back().focus({ preventScroll: true });
        row.li.remove();
        rows.delete(key);
      }
      shown.forEach((u, i) => {
        const key = keys[i];
        const sig = JSON.stringify([u, v.tools.has("verify_unknown_resolution"), v.tools.has("update_unknown"), v.prompts.some((x) => x.name === "audit_residual_unknowns"), expanded.get(key)]);
        let row = rows.get(key);
        if (!row) {
          row = { li: h("li", { class: "uq-item", "data-key": key }), sig: "", out: h("div", { class: "pn-row-out" }), options: () => [] };
          const mine = row;
          options.set(row.li, () => mine.options());
          rows.set(key, row);
        }
        row.head = u;
        if (row.sig !== sig) { row.sig = sig; keepFocus(row.li, () => fillRow(row, u), back); }
        if (list.children[i] !== row.li) {
          const had = row.li.contains(document.activeElement) ? document.activeElement : null;
          list.insertBefore(row.li, list.children[i] || null);
          if (had) had.focus({ preventScroll: true });
        }
      });
      const filtered = !!(statusOn || severity.value);
      show(empty, live && known && !shown.length);
      setText(empty, filtered ? "No question matches these filters." : "REA tracks no open questions for this subject yet. Record one, or have Claude audit the findings.");
      show(foot, live && known);
      setText(countLine, !heads.length ? "" : heads.length < total ? `Showing ${heads.length.toLocaleString()} of ${total.toLocaleString()}` : plural(total, "question"));
      show(more, nextOffset !== null && heads.length < total);
      drawButtons();
    }

    function evidenceChips(ids, against) {
      if (!Array.isArray(ids) || !ids.length) return [];
      const out = ids.slice(0, 6).map((id) => {
        // named as its finding is (its tool and time); REA's evidence id on hover
        const f = (v.latest || []).find((x) => evidenceIdOf(x) === id) || null;
        const name = f ? RE.evidence.findingName(f) : "a record not among these findings";
        const btn = h("button", { class: `ev${against ? " against" : ""}`, type: "button", "data-act": `ev-${id}`,
          title: `${against ? "Against" : "For"} an answer: ${name}\nREA’s evidence id: ${id}\nOpens its finding`,
          "aria-label": `${against ? "Evidence against" : "Evidence for"}: ${name}` }, icon(against ? "x" : "check", 11), f ? RE.words.toolTitle(f.tool) : "Not in the list");
        btn.addEventListener("click", () => {
          if (!RE.evidence.reveal(id)) RE.toast("That evidence isn’t among the loaded findings. It may be from an imported bundle or an earlier engine session.", { kind: "info" });
        });
        return btn;
      });
      if (ids.length > 6) out.push(h("span", { class: "tag" }, `${ids.length - 6} more`));
      return out;
    }

    function fillRow(row, u) {
      const key = String(u.unknown_id || "");
      const name = `question: ${String(u.question || u.unknown_id).slice(0, 60)}`;
      const res = isObj(u.resolution) ? u.resolution : null;
      const hot = u.status === "investigating";
      const open = expanded.has(key) ? expanded.get(key) : hot;
      const moreId = `uq-more-${key.replace(/[^a-z0-9_-]/gi, "-")}`;
      const verify = v.tools.has("verify_unknown_resolution")
        ? button("Verify", { iconName: "check", act: "verify", aria: `Verify the ${name}`, title: "Asks REA to recheck this question’s record and resolution against its evidence" }) : null;
      const change = v.tools.has("update_unknown") ? h("button", { class: "btn sm square", type: "button", "data-act": "change",
        "aria-label": `Change the status of the ${name}`, title: "Change its status or resolution" }, icon("settings", 14)) : null;
      const audits = v.prompts.some((x) => x.name === "audit_residual_unknowns");
      const auditOne = audits ? button("Audit with Claude", { iconName: "sparkle", act: "audit", aria: `Audit the ${name} with Claude` }) : null;
      const doVerify = () => busy(verify, "Checking…", async () => {
        expanded.set(key, true);
        const r = await call(v, "verify_unknown_resolution", { unknown_id: u.unknown_id });
        if (v.disposed) return;
        put(row.out, r.ok ? verdictView(r.value) : failNote(r, "verify it"),
          button("Hide", { cls: "btn sm ghost", act: "hide-verify", onclick: () => { put(row.out); if (verify) verify.focus(); } }));
        RE.announce(r.ok ? verdictText(r.value) : r.message, r.ok ? "polite" : "assertive");
      });
      const doChange = () => changeDialog(row);
      const doAudit = () => audit(u.unknown_id);
      if (verify) verify.addEventListener("click", doVerify);
      if (change) change.addEventListener("click", doChange);
      if (auditOne) auditOne.addEventListener("click", doAudit);
      row.options = () => [verify && { label: "Verify", run: doVerify }, change && { label: "Change status", run: doChange },
        audits && { label: "Audit with Claude", run: doAudit }];
      const facts = [u.domain ? `domain ${u.domain}` : "", u.revision !== undefined ? `revision ${u.revision}` : "", u.unknown_id || ""].filter(Boolean).join(" · ");
      const q = h("button", { class: "uq-q", type: "button", "aria-expanded": String(open), "aria-controls": moreId, "data-act": "toggle",
        title: facts || null }, u.question || "(no question text)");
      q.addEventListener("click", () => {
        expanded.set(key, q.getAttribute("aria-expanded") !== "true");
        row.sig = "";
        draw();
      });
      const sup = Array.isArray(u.supporting_evidence_ids) ? u.supporting_evidence_ids : [];
      const con = Array.isArray(u.contradicting_evidence_ids) ? u.contradicting_evidence_ids : [];
      row.li.classList.toggle("hot", hot);
      put(row.li, q,
        h("div", { class: "m" },
          statusChip(u.status),
          u.severity ? h("span", { class: `sev ${u.severity}`, "data-severity": u.severity, title: `How much it matters (REA’s severity: ${u.severity})` }, severityWords(u.severity)) : null,
          evidenceChips(sup, false), evidenceChips(con, true),
          !sup.length && !con.length ? h("span", { class: "tag" }, "no evidence yet") : null,
          u.required_confidence ? h("span", { class: "tag", title: `How sure an answer must be (REA: needs ${u.required_confidence})` },
            `answer must be: ${RE.CONF[u.required_confidence] ? RE.CONF[u.required_confidence].word.toLowerCase() : u.required_confidence}`) : null,
          res && res.disposition ? h("span", { class: "tag", title: `How it was settled (REA: ${res.disposition})` }, RESOLVED_AS[res.disposition] || res.disposition) : null),
        h("div", { class: "uq-more", id: moreId, hidden: !open },
          res && res.rationale ? h("p", { class: "pn-hint" }, h("b", null, "Why: "), res.rationale) : null,
          h("div", { class: "acts" }, verify, auditOne, change),
          row.out));
    }

    function verdictText(val) {
      const x = isObj(val) ? val : {};
      if (typeof x.verdict === "string") return `REA’s verdict: ${x.verdict}.`;
      const bits = [];
      if (x.valid === true) bits.push("The record checks out.");
      else if (x.valid === false) bits.push("REA found a problem with this record.");
      if (x.truthVerified === true) bits.push("Its resolution is verified by evidence.");
      else if (x.truthVerified === false) bits.push("Its answer is not verified as true.");
      return bits.join(" ") || "REA answered.";
    }
    function verdictView(val) {
      const x = isObj(val) ? val : {};
      const good = x.valid === true && x.truthVerified === true;
      return h("div", { class: `result ${good ? "ok" : x.valid === false ? "bad" : "soft"}` }, icon(good ? "check" : "info", 16),
        h("div", null, h("div", null, verdictText(val)), disclosure("REA’s full answer", () => RE.evidence.renderValue(val))));
    }

    async function audit(unknownId) {
      const prompt = v.prompts.find((x) => x.name === "audit_residual_unknowns");
      if (!prompt) { RE.toast("REA lists no unknowns audit workflow.", { kind: "info" }); return; }
      await startWorkflow(v, prompt, unknownId ? { unknown_id: unknownId } : {});
    }

    // Change status: every required field is carried from the head as it is; only status, severity and the resolution are
    // edited, with expected_revision = the head's revision.
    function changeDialog(row) {
      let head = row.head;
      const schema = (v.tools.get("update_unknown") || {}).inputSchema || {};
      const st = h("select", { class: "input" }, enumOf(listSchema(), "status", STATUSES).map((s) => h("option", { value: s }, `${statusWords(s)} (${s})`)));
      const sv = h("select", { class: "input" }, enumOf(listSchema(), "severity", SEVERITIES).map((s) => h("option", { value: s }, `${severityWords(s)} (${s})`)));
      const disp = h("select", { class: "input" }, DISPOSITIONS.map(([val, label]) => h("option", { value: val }, label)));
      const why = h("textarea", { class: "input area", rows: 3, spellcheck: "true" });
      const ids = h("textarea", { class: "input area", rows: 3, spellcheck: "false", placeholder: "ev_…" });
      const stF = field("Status", st, { wide: false });
      const svF = field("How much it matters", sv, { wide: false });
      const dispF = field("How it was settled", disp, { hint: "Verified by evidence needs at least one evidence id." });
      const whyF = field("Why", why, { hint: "Why it is settled, in a sentence or two." });
      const idsF = field("Evidence (REA’s ids)", ids, { optional: true, hint: "One per line. Copy them from a finding’s Details." });
      const problem = h("div", { class: "form-error", role: "alert", hidden: true });
      const fillIn = () => {
        st.value = head.status || "open";
        sv.value = head.severity || "medium";
        const res = isObj(head.resolution) ? head.resolution : null;
        disp.value = res && res.disposition ? res.disposition : "";
        why.value = res && res.rationale ? res.rationale : "";
        ids.value = res && Array.isArray(res.evidence_ids) ? res.evidence_ids.join("\n") : "";
      };
      fillIn();
      const sync = () => { const on = !!disp.value; show(whyF.el, on); show(idsF.el, on); };
      disp.addEventListener("change", sync);
      sync();
      const save = h("button", { class: "btn primary", type: "submit" }, h("span", { class: "pn-label" }, "Save"));
      const cancel = h("button", { class: "btn", type: "button" }, "Cancel");
      const form = h("form", { class: "form", novalidate: true },
        h("p", { class: "modal-text" }, h("b", null, head.question || head.unknown_id)),
        h("p", { class: "pn-hint" }, `Revision ${head.revision}. Saving makes revision ${Number(head.revision) + 1}; REA refuses it if someone changed the question in between.`),
        h("div", { class: "fields" }, stF.el, svF.el, dispF.el, whyF.el, idsF.el), problem,
        h("div", { class: "modal-foot" }, cancel, save));
      const d = RE.dialog.open({ title: "Change the question’s status", art: "subject", body: form, wide: true, initialFocus: st });
      cancel.addEventListener("click", () => d.close());
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        for (const f of [whyF, idsF]) f.error("");
        problem.hidden = true;
        let resolution = null;
        if (disp.value) {
          const list_ = ids.value.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
          const bad = list_.find((x) => !/^ev[-_]/.test(x));   // REA checks the exact form
          if (!why.value.trim()) { whyF.error("Say why it is settled."); why.focus(); return; }
          if (bad) { idsF.error(`“${bad.slice(0, 40)}” isn’t an evidence id (they start with ev_).`); ids.focus(); return; }
          if (disp.value === "verified" && !list_.length) { idsF.error("Verified needs at least one evidence id."); ids.focus(); return; }
          resolution = { disposition: disp.value, rationale: why.value.trim(), evidence_ids: list_ };
        }
        const props = schema.properties || null;
        const carry = {
          unknown_id: head.unknown_id, expected_revision: head.revision, status: st.value, severity: sv.value,
          supporting_evidence_ids: Array.isArray(head.supporting_evidence_ids) ? head.supporting_evidence_ids : [],
          contradicting_evidence_ids: Array.isArray(head.contradicting_evidence_ids) ? head.contradicting_evidence_ids : [],
          required_authority: head.required_authority === undefined ? null : head.required_authority,
          required_environment: head.required_environment === undefined ? null : head.required_environment,
          recommended_probes: Array.isArray(head.recommended_probes) ? head.recommended_probes : [],
          relationships: Array.isArray(head.relationships) ? head.relationships : [],
          resolution,
        };
        if (head.required_confidence !== undefined) carry.required_confidence = head.required_confidence;
        const args = {};
        for (const [k, val] of Object.entries(carry)) if (!props || k in props) args[k] = val;
        await busy(save, "Saving…", async () => {
          const r = await call(v, "update_unknown", args, { record: true, start: false });
          if (v.disposed) return;
          if (r.ok) {
            d.close();
            RE.toast("The question is updated.", { kind: "ok" });
            await RE.refresh();
            reload(true);
            return;
          }
          const code = r.toolError && (r.toolError.code || r.toolError.category);
          if (code === "revision_conflict" || /conflict/.test(String(code))) {
            await reload(true, true);
            const fresh = heads.find((x) => x.unknown_id === head.unknown_id);
            if (fresh) {
              head = fresh;
              put(problem, icon("alert", 16), h("div", null, `The question changed since it was loaded; it is now revision ${fresh.revision}. Your choices are kept: press Save again to apply them over it.`));
            } else put(problem, icon("alert", 16), h("div", null, "The question changed and is no longer listed. Close this and check the list."));
            problem.hidden = false;
            return;
          }
          put(problem, icon("alert", 16), h("div", null, r.message));
          problem.hidden = false;
        });
      });
    }

    // Record: a form built from REA's own record_unknown schema.
    function recordDialog() {
      if (recordBtn.getAttribute("aria-disabled") === "true") { RE.announce(recordBtn.dataset.why || "Not now.", "assertive"); return; }
      const tool = v.tools.get("record_unknown");
      if (!tool) { RE.toast("REA lists no record_unknown tool.", { kind: "info" }); return; }
      const schema = tool.inputSchema || {};
      const props = schema.properties || {};
      const prefill = {};
      // Required lists start empty; every choice is left to the person recording it.
      for (const k of ["recommended_probes", "relationships"]) if (props[k] && (schema.required || []).includes(k)) prefill[k] = [];
      const form = RE.forms.build(schema, { idPrefix: "unk-new", prefill, words: tool.fields || null });
      const save = h("button", { class: "btn primary", type: "submit" }, h("span", { class: "pn-label" }, "Record it"));
      const cancel = h("button", { class: "btn", type: "button" }, "Cancel");
      const formEl = h("form", { class: "f-dialog-form", novalidate: true },
        h("p", { class: "f-intro" }, "An open question REA should keep track of, with what an answer would need. It is held for this engine session; export an evidence bundle to keep it."),
        form.el, h("div", { class: "modal-foot" }, cancel, save));
      const d = RE.dialog.open({ title: "Record an open question", art: "subject", body: formEl, wide: true });
      cancel.addEventListener("click", () => d.close());
      formEl.addEventListener("submit", async (e) => {
        e.preventDefault();
        const r0 = form.read();
        form.setErrors(r0.errors);
        if (!r0.ok) { form.focusFirstError(); RE.announce(`${plural(r0.errors.length, "field")} need${r0.errors.length === 1 ? "s" : ""} attention.`, "assertive"); return; }
        if (!running(v)) { form.setErrors([{ field: null, message: "Start the engine first: REA keeps its open questions while it runs." }]); return; }
        await busy(save, "Recording…", async () => {
          const r = await call(v, "record_unknown", r0.value, { record: true, start: false });
          if (v.disposed) return;
          if (!r.ok) { form.setErrors([{ field: null, message: r.message }]); RE.announce(r.message, "assertive"); return; }
          d.close();
          RE.toast("Question recorded.", { kind: "ok" });
          await RE.refresh();
          reload(true);
        });
      });
    }

    function drawButtons() {
      const live = running(v);
      show(recordBtn, v.tools.has("record_unknown"));
      show(auditAll, v.prompts.some((x) => x.name === "audit_residual_unknowns"));
      block(recordBtn, live ? "" : "Start the engine first: REA keeps its open questions while it runs.");
      block(refresh, live ? "" : "The engine isn’t running.");
      block(auditAll, askBlocked());
      show(refresh, live);
    }

    return {
      el: b.el, block: b, reload,
      get heads() { return heads; },
      known: () => known && running(v),
      focusOn(id) {
        if (statusOn) { statusOn = ""; }
        if (severity.value) severity.value = "";
        expanded.set(String(id), true);
        const row = rows.get(String(id));
        if (row) row.sig = "";
        draw();
        const again = rows.get(String(id));
        if (again) { again.li.scrollIntoView({ block: "nearest" }); const q = again.li.querySelector(".uq-q"); if (q) q.focus({ preventScroll: true }); }
      },
      catalog() { show(b.el, v.tools.has("list_unknowns")); drawButtons(); for (const row of rows.values()) row.sig = ""; draw(); },
      update(brief, prev) {
        drawButtons();
        // Changes to unknowns show up as new findings (record_unknown, update_unknown, imports), so a new evidence_rev is
        // the cue to look again, once the engine is free.
        if (!prev || prev.evidence_rev !== brief.evidence_rev || engineOf(prev) !== engineOf(brief)) reload(false);
        if (!prev || engineOf(prev) !== engineOf(brief)) draw();
      },
      state() { drawButtons(); if (stale && !engineBusy(v)) reload(true); },
    };
  }

  // ======================================================================
  // Next: what to do next, for this kind of subject, and REA's own workflows
  // ======================================================================
  // Read-only first steps per kind; each shows only when REA lists the tool.
  const QUICK = {
    executable: [["open_binary", "Open in REA", "Opens the target so every tool can use it"],
      ["binary_overview", "Overview", "Segments, and how many procedures and strings"],
      ["list_strings", "Strings", "Every string REA finds"],
      ["list_procedures", "Procedures", "Every analysed procedure"]],
    archive: [["open_binary", "Open in REA", "Opens the bundle so every tool can use it"],
      ["inspect_artifact", "Inspect the package", "Entries, manifests and signatures, once it is open"],
      ["binary_overview", "Overview", "What REA bound to, with counts"]],
    database: [["open_binary", "Open in REA", "Opens the saved analysis"],
      ["binary_overview", "Overview", "Segments, and how many procedures and strings"],
      ["list_procedures", "Procedures", "Every analysed procedure"]],
    artifact: [["open_binary", "Open in REA", "Opens the file, when REA can read its format"],
      ["inspect_byte_entropy", "Byte entropy", "Where the file looks packed or compressed"],
      ["binary_overview", "Overview", "What REA bound to, with counts"]],
    website: [["inspect_web_page", "Inspect the page", "Read passively: no clicks, no scripts run"],
      ["capture_web_screenshot", "Screenshot", "The visible part of the page"],
      ["analyze_web_bundle", "Scripts", "Chunks, routes and endpoints from the page’s JavaScript"]],
  };
  const FOR_KIND = { executable: "For a program or library", archive: "For an app bundle", database: "For an analysis database",
    artifact: "For this file", website: "For a website" };
  const FLOWS_SHOWN = 3;

  function nextBlock(v) {
    const b = blockOf("next", { title: "Next", art: "workflow", small: "" });
    const quick = h("div", { class: "quick", role: "group", "aria-label": "Quick actions" });
    const flows = h("ul", { class: "wf" });
    b.el.append(quick, flows);

    async function runQuick(name, label, btn) {
      if (claudeAnywhere() && !claudeHere(v)) { RE.toast("Claude is working on another subject. Wait for it, or press Stop.", { kind: "info" }); return; }
      await busy(btn, "Running…", async () => {
        const d = await RE.api(`/api/tool/defaults?slug=${enc(v.slug)}&name=${enc(name)}`);
        const args = d && isObj(d.arguments) ? { ...d.arguments } : {};
        const tool = v.tools.get(name);
        const required = (tool && tool.inputSchema && Array.isArray(tool.inputSchema.required)) ? tool.inputSchema.required : [];
        const missing = required.filter((k) => args[k] === undefined || args[k] === "");
        if (missing.length) {
          const fields = (tool && tool.fields) || {};
          RE.toast(`${label} needs ${missing.map((k) => (fields[k] && fields[k].label) || k).join(", ")}. Fill it in on the Tools page.`, { kind: "info" });
          RE.go(`~tools/${enc(name)}`);
          return;
        }
        RE.announce(`Running ${label}…`);
        const reply = await RE.runTool(v.slug, name, args, { source: "panel" });
        if (v.disposed || (reply && reply.cancelled)) return;
        if (!reply || reply.error) { RE.toast(reply ? reply.error : "The studio did not answer.", { kind: "bad" }); return; }
        const entry = reply.entry;
        if (entry && entry.error) RE.toast(`${label}: ${entry.error.message || entry.error.code || "REA reported an error."}`, { kind: "bad" });
        else RE.announce(`${label} finished. Its result is the newest finding, open now.`);
        if (entry && entry.id) v.findings.revealWhenLoaded(entry.id, name !== "open_binary");
        await RE.refresh();
      });
    }

    let sig = "";
    function draw() {
      const kind = v.brief.kind;
      const now = JSON.stringify([kind, [...v.tools.keys()].filter((n) => (QUICK[kind] || QUICK.executable).some(([q]) => q === n)), (v.prompts || []).map((p) => [p.name, p.title, p.description])]);
      if (now === sig) { state(); return; }
      sig = now;
      setText(b.line, `${FOR_KIND[kind] || FOR_KIND.executable}${v.prompts.length ? ", and REA’s own workflows" : ""}`);
      const qs = (QUICK[kind] || QUICK.executable).filter(([name]) => v.tools.has(name));
      keepFocus(quick, () => put(quick, qs.map(([name, label, sub]) => {
        const btn = button(label, { iconName: name === "open_binary" ? "play" : name.startsWith("inspect") ? "search" : "info", act: `quick-${name}`,
          title: `${sub} (runs ${RE.words.toolTitle(name)}; REA’s name: ${name})` });
        btn.addEventListener("click", () => runQuick(name, label, btn));
        return btn;
      })), () => b.focusTarget());
      show(quick, qs.length > 0);
      const prompts = v.prompts || [];
      keepFocus(flows, () => put(flows, prompts.slice(0, FLOWS_SHOWN).map((pr) => {
        const start = button("Start", { act: `flow-${pr.name}`, aria: `Start ${pr.title || pr.name}` });
        start.addEventListener("click", () => startWorkflow(v, pr));
        return h("li", null, h("b", null, pr.title || pr.name),
          pr.plain || pr.description ? h("small", { title: pr.plain && pr.description ? `REA’s own words: ${pr.description}` : null }, pr.plain || pr.description) : null, start);
      }), prompts.length > FLOWS_SHOWN ? h("li", { class: "more" }, button(`${prompts.length - FLOWS_SHOWN} more workflow${prompts.length - FLOWS_SHOWN === 1 ? "" : "s"}`, {
        iconName: "down", cls: "btn sm ghost", act: "flows-more", onclick: () => RE.shell && RE.shell.chooseWorkflow && RE.shell.chooseWorkflow() })) : null), () => b.focusTarget());
      show(flows, prompts.length > 0);
      show(b.el, qs.length > 0 || prompts.length > 0);
      state();
    }
    function state() {
      const why = askBlocked();
      for (const btn of flows.querySelectorAll("[data-act^='flow-']")) block(btn, why);
    }
    return { el: b.el, block: b, catalog: draw, update() { draw(); }, state };
  }

  // ======================================================================
  // Evidence bundles (beside Report): export REA's ledger for this engine session, or import one
  // ======================================================================
  function openBundles(v) {
    const has = (name) => v.tools.has(name);
    if (!has("export_evidence_bundle") && !has("import_evidence_bundle")) { RE.toast("REA lists no evidence bundle tools.", { kind: "info" }); return; }
    const outPath = h("input", { class: "input mono", type: "text", autocomplete: "off", spellcheck: "false", "data-act": "export-path" });
    const overwrite = h("input", { type: "checkbox", id: `pn-bundle-over-${v.slug.replace(/[^a-z0-9]/gi, "-")}`, "data-act": "overwrite" });
    const outF = field("Export to", outPath, { hint: "A full path on this PC. The studio suggests this subject’s work folder." });
    const exportBtn = button("Export bundle", { iconName: "download", cls: "btn primary", act: "export" });
    const exportOut = h("div", { class: "results" });
    const inPath = h("input", { class: "input mono", type: "text", autocomplete: "off", spellcheck: "false", "data-act": "import-path", placeholder: "C:\\…\\evidence.json" });
    const inF = field("Import from", inPath, { hint: "A bundle REA exported before. Its content is read as data and merged; nothing in it runs." });
    const importBtn = button("Import bundle", { iconName: "upload", cls: "btn", act: "import" });
    const importOut = h("div", { class: "results" });
    const body = h("div", { class: "pn-bundles" },
      h("p", { class: "modal-text" }, "REA’s own record of this engine session: every Evidence record, including ones the findings don’t list, and its open questions. Export it to keep it past an engine restart; import one to pick up where you left off."),
      has("export_evidence_bundle") ? h("div", { class: "pn-bundle" }, h("h3", { class: "pn-h3" }, "Export"), outF.el,
        h("div", { class: "pn-form-row" }, h("label", { class: "pn-check", for: overwrite.id }, overwrite, h("span", null, "Replace the file if it is there")), h("span", { class: "grow" }), exportBtn),
        exportOut) : null,
      has("import_evidence_bundle") ? h("div", { class: "pn-bundle" }, h("h3", { class: "pn-h3" }, "Import"), inF.el,
        h("div", { class: "pn-form-row" }, h("span", { class: "grow" }), importBtn), importOut) : null);
    RE.dialog.open({ title: "Evidence bundles", art: "archive", body, wide: true, initialFocus: has("export_evidence_bundle") ? outPath : inPath });
    (async () => {
      if (!has("export_evidence_bundle")) return;
      const d = await RE.api(`/api/tool/defaults?slug=${enc(v.slug)}&name=export_evidence_bundle`);
      const path = d && isObj(d.arguments) ? d.arguments.path : "";
      if (path && !outPath.value) outPath.value = path;
    })();
    function checkPath(f, text) {
      const t = String(text || "").trim().replace(/^(["'])(.*)\1$/, "$2").trim();
      if (!t) { f.error("Give a full path."); return null; }
      if (networkPath(t)) { f.error("Network paths aren’t supported. Use a folder on this PC."); return null; }
      if (!absolutePath(t)) { f.error("Give the full path, starting with the drive letter, like C:\\Users\\you\\evidence.json."); return null; }
      f.error("");
      return t;
    }
    outPath.addEventListener("input", () => outF.error(""));
    inPath.addEventListener("input", () => inF.error(""));
    const receipt = (val, lines) => note("ok", lines(isObj(val) ? val : {}));
    function drawButtons() {
      const live = running(v);
      block(exportBtn, !live ? "Start the engine first: the bundle is REA’s in-memory record of its session." : claudeHere(v) ? "Claude is working here. Wait for it first." : "");
      block(importBtn, claudeHere(v) ? "Claude is working here. Wait for it first." : claudeAnywhere() ? "Claude is working on another subject." : "");
    }
    drawButtons();
    exportBtn.addEventListener("click", async () => {
      if (exportBtn.getAttribute("aria-disabled") === "true") { RE.announce(exportBtn.dataset.why || "Not now.", "assertive"); return; }
      const path = checkPath(outF, outPath.value);
      if (!path) { outPath.focus(); return; }
      outPath.value = path;
      if (overwrite.checked) {
        const ok = await RE.confirm({ title: "Replace the file if it is there?", confirmLabel: "Export and replace", danger: true,
          message: `REA writes the bundle to ${path}, replacing any file already there.` });
        if (!ok) return;
      }
      await busy(exportBtn, "Exporting…", async () => {
        const args = { path };
        if (overwrite.checked) args.overwrite = true;
        // The path is shown and chosen here, so this click is the confirmation the server asks for.
        const r = await call(v, "export_evidence_bundle", args, { record: true, start: false, confirmed: true });
        if (v.disposed) return;
        if (!r.ok) { put(exportOut, failNote(r, "export its bundle")); RE.announce(r.message, "assertive"); return; }
        const where = (isObj(r.value) && r.value.path) || path;
        put(exportOut, receipt(r.value, (x) => [
          h("span", null, "Exported to ", h("code", null, where), " ", RE.copyButton(where, "Copy the bundle’s path")),
          [typeof x.bytes === "number" ? RE.fmt.bytes(x.bytes) : null, typeof x.records === "number" ? plural(x.records, "record") : null,
            typeof x.unknowns === "number" ? plural(x.unknowns, "open question") : null].filter(Boolean).join(" · ")]));
        RE.announce(`Bundle exported to ${where}.`);
        await RE.refresh();
      });
    });
    importBtn.addEventListener("click", async () => {
      if (importBtn.getAttribute("aria-disabled") === "true") { RE.announce(importBtn.dataset.why || "Not now.", "assertive"); return; }
      const path = checkPath(inF, inPath.value);
      if (!path) { inPath.focus(); return; }
      inPath.value = path;
      await busy(importBtn, "Importing…", async () => {
        const r = await call(v, "import_evidence_bundle", { path }, { record: true, start: true });
        if (v.disposed) return;
        if (!r.ok) { put(importOut, failNote(r, "import the bundle")); RE.announce(r.message, "assertive"); return; }
        put(importOut, receipt(r.value, (x) => [
          `Imported ${typeof x.imported === "number" ? plural(x.imported, "record") : "the bundle"}${typeof x.unknowns_added === "number" && x.unknowns_added ? ` and ${plural(x.unknowns_added, "open question")}` : ""}.`,
          typeof x.total === "number" ? `REA now holds ${plural(x.total, "record")} for this session.` : null]));
        RE.announce("Bundle imported.");
        await RE.refresh();
        v.unknowns.reload(true);
      });
    });
  }

  // ======================================================================
  // Analysis settings (the subject's gear): REA's editable runtime limits, and keeping them for every engine start
  // ======================================================================
  // A setting's name as words: "ghidra.decompile_timeout_seconds" -> "Ghidra: decompile timeout (seconds)".
  function settingWords(name) {
    const parts = String(name || "").split(".");
    const last = parts.pop() || "";
    const unit = /_ms$/.test(last) ? " (milliseconds)" : /_seconds$/.test(last) ? " (seconds)" : /_mib$/.test(last) ? " (MiB)" : /_bytes$/.test(last) ? " (bytes)" : "";
    const words = last.replace(/_(ms|seconds|mib|bytes)$/, "").replace(/_/g, " ");
    const owner = parts.map((x) => x.charAt(0).toUpperCase() + x.slice(1)).join(" ");
    return `${owner ? owner + ": " : ""}${words}${unit}`;
  }
  function analysisSection(v) {
    const refresh = button("Ask REA again", { iconName: "refresh", act: "a-refresh", title: "Asks REA for its settings. Starts nothing.",
      onclick: () => busy(refresh, "Loading…", () => reload(true, true)) });
    const msg = h("div", { class: "results" });
    const list = h("ul", { class: "pn-rows pn-settings", "aria-label": "Analysis settings" });
    const keptNote = h("div", { class: "results" });
    const el = h("section", { class: "sd-section", "aria-labelledby": "sd-analysis-title" },
      h("div", { class: "sd-head" }, h("h3", { id: "sd-analysis-title" }, "Analysis settings"), h("span", { class: "grow" }), refresh),
      h("p", { class: "pn-hint" }, "REA’s adjustable limits: timeouts, heap sizes, admission sizes. A change lasts until REA exits; keep one and the studio sets it again after every engine start."),
      msg, list, keptNote);
    if (RE.brand) RE.brand.menu(el, ".pn-row", (row) => (options.has(row) ? options.get(row)() : []));
    const rows = new Map();
    let items = [], saved = {}, seq = 0, savedLoaded = false, gone = false;

    function specs() {
      const tool = v.tools.get("update_analysis_settings");
      const out = {};
      const items_ = tool && tool.inputSchema && tool.inputSchema.properties && tool.inputSchema.properties.changes
        ? tool.inputSchema.properties.changes.items : null;
      const opts = items_ ? items_.anyOf || items_.oneOf || [] : [];
      let reset = false;
      for (const o of opts) {
        const props = o && o.properties;
        if (!props || !props.setting) continue;
        const action = props.action && props.action.const;
        if (action === "reset") { reset = true; continue; }
        const name = props.setting.const;
        if (typeof name === "string" && props.value) out[name] = props.value;
      }
      return { values: out, reset, form: items_ ? "changes" : tool && tool.inputSchema && tool.inputSchema.properties && tool.inputSchema.properties.settings ? "settings" : "changes" };
    }
    function numberRule(schema) {
      const rule = { nullable: false, integer: false, min: null, max: null };
      const walk = (s) => {
        if (!isObj(s)) return;
        if (Array.isArray(s.anyOf || s.oneOf)) { (s.anyOf || s.oneOf).forEach(walk); return; }
        const types = [].concat(s.type || []);
        if (types.includes("null")) rule.nullable = true;
        if (types.includes("integer")) rule.integer = true;
        if (typeof s.minimum === "number") rule.min = s.minimum;
        if (typeof s.maximum === "number") rule.max = s.maximum;
      };
      walk(schema);
      return rule;
    }
    async function loadSaved() {
      const r = await RE.api("/api/settings");
      if (v.disposed) return;
      saved = r && r.settings && isObj(r.settings.analysis_settings) ? r.settings.analysis_settings : {};
      savedLoaded = true;
    }
    async function reload(force = false, user = false) {
      if (v.disposed || gone) return;
      if (!v.tools.has("inspect_analysis_settings")) { fill(msg, () => refresh, note("soft", "REA lists no analysis settings.")); return; }
      if (!savedLoaded || user) await loadSaved();
      const back = () => refresh;
      if (!running(v)) {
        items = [];
        draw();
        fill(msg, back, note("soft", "The engine isn’t running. Start it to see and change REA’s limits."));
        block(refresh, "The engine isn’t running.");
        return;
      }
      block(refresh, "");
      const my = ++seq;
      const r = await call(v, "inspect_analysis_settings", {});
      if (my !== seq || v.disposed || gone) return;
      if (!r.ok) { fill(msg, back, failNote(r, "list its settings")); return; }
      fill(msg, back);
      const val = isObj(r.value) ? r.value : {};
      items = (Array.isArray(val.settings) ? val.settings : Array.isArray(r.value) ? r.value : []).filter(isObj).map((s) => ({
        name: String(s.setting || s.name || ""), value: s.value, launch: s.launch_value, def: s.default_value !== undefined ? s.default_value : s.default,
        min: s.minimum, max: s.maximum, unit: s.unit || "", applies: s.applies_at || "", source: s.source || "", provider: s.provider || "",
        operations: Array.isArray(s.operations) ? s.operations : [], error: isObj(s.configuration_error) ? s.configuration_error : null,
      })).filter((s) => s.name);
      draw();
      if (user) RE.announce(`${plural(items.length, "setting")} loaded.`);
    }
    const fmtVal = (x, unit) => (x === null ? "REA’s default" : x === undefined ? "—" : `${Number(x).toLocaleString()}${unit ? " " + unit : ""}`);
    function draw() {
      const sp = specs();
      const names = items.map((s) => s.name);
      for (const [key, row] of rows) {
        if (names.includes(key)) continue;
        if (row.li.contains(document.activeElement)) refresh.focus({ preventScroll: true });
        row.li.remove();
        rows.delete(key);
      }
      items.forEach((s, i) => {
        let row = rows.get(s.name);
        if (!row) { row = makeRow(s.name); rows.set(s.name, row); }
        row.fill(s, sp);
        if (list.children[i] !== row.li) list.insertBefore(row.li, list.children[i] || null);
      });
      const keptNames = Object.keys(saved);
      const notListed = keptNames.filter((k) => !names.includes(k));
      put(keptNote, keptNames.length
        ? note("soft", `Kept for every engine start: ${keptNames.map((k) => `${k} = ${saved[k] === null ? "default" : saved[k]}`).join(", ")}.`,
          notListed.length && items.length ? `REA doesn’t list ${notListed.join(", ")} now; Settings can stop keeping ${notListed.length === 1 ? "it" : "them"}.` : null)
        : null);
    }
    function makeRow(name) {
      const safe = name.replace(/[^a-z0-9]+/gi, "-");
      const input = h("input", { class: "input sm mono", type: "number", inputmode: "numeric", id: `pn-as-${safe}`, "data-act": "value" });
      const meta = h("span", { class: "field-hint", id: `pn-as-${safe}-meta` });
      const err = h("span", { class: "field-error", id: `pn-as-${safe}-err`, hidden: true });
      const set = button("Set", { act: "set", aria: `Set ${name}` });
      const reset = button("Reset", { cls: "btn sm ghost", act: "reset", aria: `Reset ${name} to its launch value` });
      const keep = h("input", { type: "checkbox", id: `pn-as-${safe}-keep`, "data-act": "keep" });
      const keepLabel = h("label", { for: keep.id, class: "pn-check" }, keep,
        h("span", null, "Keep for every engine start", h("span", { class: "sr-only" }, ` (${name})`)));
      const label = h("label", { class: "field-label", for: input.id, title: `REA’s name: ${name}` }, settingWords(name));
      const li = h("li", { class: "pn-row pn-setting", "data-key": name },
        h("div", { class: "pn-setting-main" }, label, meta, err),
        h("div", { class: "pn-setting-edit" }, input, set, reset, keepLabel));
      let current = null, rule = null, sp = null;
      const describe = () => setAttr(input, "aria-describedby", [err.hidden ? null : err.id, meta.id].filter(Boolean).join(" "));
      const showErr = (text) => { err.textContent = text || ""; err.hidden = !text; setAttr(input, "aria-invalid", text ? "true" : null); describe(); };
      describe();
      input.addEventListener("input", () => showErr(""));
      // Enter in the value sets it, as in every other value form in the studio.
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); apply("set"); }
      });
      function parse() {
        const raw = input.value.trim();
        if (!raw) {
          if (rule && rule.nullable) return { ok: true, value: null };
          return { ok: false, message: "Give a number." };
        }
        const n = Number(raw);
        if (!isFinite(n)) return { ok: false, message: "Give a number." };
        if (rule && rule.integer && !Number.isInteger(n)) return { ok: false, message: "Give a whole number." };
        const min = rule && rule.min !== null ? rule.min : current && typeof current.min === "number" ? current.min : null;
        const max = rule && rule.max !== null ? rule.max : current && typeof current.max === "number" ? current.max : null;
        if (min !== null && n < min) return { ok: false, message: `The smallest REA allows is ${min.toLocaleString()}.` };
        if (max !== null && n > max) return { ok: false, message: `The largest REA allows is ${max.toLocaleString()}.` };
        return { ok: true, value: n };
      }
      async function apply(action) {
        const parsed = action === "set" ? parse() : { ok: true, value: undefined };
        if (!parsed.ok) { showErr(parsed.message); input.focus(); RE.announce(parsed.message, "assertive"); return; }
        const args = sp.form === "settings"
          ? { settings: [{ name, value: action === "reset" ? (current ? current.def : null) : parsed.value }] }
          : { changes: [action === "reset" ? { setting: name, action: "reset" } : { setting: name, action: "set", value: parsed.value }] };
        const b = action === "set" ? set : reset;
        await busy(b, action === "set" ? "Setting…" : "Resetting…", async () => {
          const r = await call(v, "update_analysis_settings", args, { record: false, start: false });
          if (v.disposed) return;
          if (!r.ok) { showErr(r.message); RE.announce(r.message, "assertive"); return; }
          const val = isObj(r.value) ? r.value : {};
          // A kept value follows the change: a new value is kept instead, a reset stops keeping it.
          const wasKept = keep.checked;
          if (wasKept) await saveKept(action === "set" ? parsed.value : undefined, true);
          RE.announce(`${name} ${action === "set" ? "set" : "reset"}${wasKept && action === "reset" ? " and no longer kept" : ""}.${val.rea_restart_required ? " REA needs a restart for it to apply." : ""}`);
          if (val.rea_restart_required) RE.toast(`${name} applies after REA restarts: close the engine and start it again.`, { kind: "info" });
          await reload(true, false);
        });
      }
      async function saveKept(value, quiet = false) {
        const next = { ...saved };
        if (value === undefined) delete next[name]; else next[name] = value;
        const reply = await RE.post("/api/settings", { values: { analysis_settings: next } });
        if (reply.problems || reply.error) {
          const text = (reply.problems || [reply.error]).join(" ");
          showErr(text); RE.announce(text, "assertive");
          keep.checked = name in saved;
          return false;
        }
        saved = reply.settings && isObj(reply.settings.analysis_settings) ? reply.settings.analysis_settings : next;
        if (!quiet) RE.announce(value === undefined ? `${name} is no longer kept.` : `${name} is kept and set again after every engine start.`);
        draw();
        return true;
      }
      set.addEventListener("click", () => apply("set"));
      reset.addEventListener("click", () => apply("reset"));
      const off = (b) => b.getAttribute("aria-disabled") === "true";
      options.set(li, () => [{ label: "Set", disabled: off(set), run: () => apply("set") },
        !reset.hidden && { label: "Reset", disabled: off(reset), run: () => apply("reset") }]);
      keep.addEventListener("change", async () => {
        if (keep.checked) {
          const parsed = parse();
          if (!parsed.ok) { keep.checked = false; showErr(parsed.message); RE.announce(parsed.message, "assertive"); return; }
          await saveKept(parsed.value);
        } else await saveKept(undefined);
      });
      return {
        li,
        fill(s, specs_) {
          current = s; sp = specs_;
          rule = numberRule(sp.values[name]);
          if (rule.integer) setAttr(input, "step", "1"); else setAttr(input, "step", "any");
          const min = rule.min !== null ? rule.min : s.min, max = rule.max !== null ? rule.max : s.max;
          setAttr(input, "min", typeof min === "number" ? min : null);
          setAttr(input, "max", typeof max === "number" ? max : null);
          setAttr(input, "placeholder", rule.nullable ? "Empty: REA’s default" : "");
          if (document.activeElement !== input && !input.getAttribute("aria-invalid")) {
            const show_ = s.value === null || s.value === undefined ? "" : String(s.value);
            if (input.dataset.shown !== show_) { input.value = show_; input.dataset.shown = show_; }
          }
          const bits = [`Now ${fmtVal(s.value, s.unit)}`];
          if (s.launch !== undefined && s.launch !== s.value) bits.push(`at launch ${fmtVal(s.launch, s.unit)}`);
          if (s.def !== undefined) bits.push(`default ${fmtVal(s.def, s.unit)}`);
          if (typeof min === "number" || typeof max === "number") bits.push(`allowed ${typeof min === "number" ? min.toLocaleString() : "…"} to ${typeof max === "number" ? max.toLocaleString() : "…"}`);
          if (s.applies) bits.push(`applies at the ${s.applies.replace(/_/g, " ")}`);
          if (s.provider) bits.push(`for ${s.provider}`);
          if (s.source && s.source !== "default") bits.push(`set by ${s.source}`);
          if (name in saved) bits.push(`kept: ${saved[name] === null ? "default" : Number(saved[name]).toLocaleString()}`);
          setText(meta, bits.join(" · ") + "." + (s.error ? ` REA reports a problem with its configuration: ${s.error.message || s.error.code}.` : ""));
          keep.checked = name in saved;
          show(reset, sp.reset || sp.form === "settings");
          const why = running(v) ? (claudeHere(v) ? "Claude is working here. Wait for it first." : "") : "The engine isn’t running.";
          block(set, why); block(reset, why);
        },
      };
    }
    reload(true);
    return { el, dispose() { gone = true; } };
  }

  // ======================================================================
  // The view: one per open subject
  // ======================================================================
  let view = null;

  function createView(container, brief, bench) {
    const v = { slug: brief.slug, brief, container, bench, disposed: false, runKey: 0, tools: new Map(), prompts: [], latest: [],
      sessionOpen: false, catalogKey: null, jobKey: "", openId: null, bearsBox: null };
    v.benchView = benchSection(v, bench);
    v.findings = findingsBlock(v);
    v.unknowns = unknownsBlock(v);
    v.next = nextBlock(v);
    v.reader = readerView(v);
    v.sections = [v.findings, v.unknowns, v.next];
    show(v.unknowns.el, false);   // until REA's catalogue says it lists unknowns
    const errText = h("div");
    const retry = button("Start again", { iconName: "refresh", act: "retry", onclick: () => openEngine(v) });
    v.crash = h("div", { class: "notice bad pn-engine-error", role: "status", hidden: true }, icon("alert", 16), errText, retry);
    v.crashText = errText;
    v.side = h("div", { class: "case-side" }, v.unknowns.el, v.next.el);
    v.case = h("div", { class: "case" }, v.findings.el, v.side, v.reader.el);
    v.root = h("div", { class: "pn-root" }, v.crash, v.case);
    v.layout = () => {
      const reading = !!v.openId;
      v.case.classList.toggle("reading", reading);
      show(v.reader.el, reading);
      show(v.side, !reading);
    };
    if (RE.brand) {
      RE.brand.menu(v.root, ".frow, .uq-item", (el) => (options.has(el) ? options.get(el)() : []));
      if (!bench.dataset.menu) {   // the bench outlives each subject's view: its options are wired once
        bench.dataset.menu = "1";
        RE.brand.menu(bench, ".inst-session", (el) => (options.has(el) ? options.get(el)() : []));
      }
    }
    put(container, v.root);

    async function loadCatalog() {
      const c = RE.state.catalog || {};
      const key = `${c.ready}|${c.count}|${c.version || ""}`;
      if (key === v.catalogKey) return;
      v.catalogKey = key;
      let cat = null;
      try { cat = await RE.catalog(); } catch (err) { console.error(err); }
      if (v.disposed) return;
      v.tools.clear();
      for (const group of (cat && cat.categories) || []) for (const t of group.tools || []) if (t && t.name) v.tools.set(t.name, t);
      v.prompts = (cat && Array.isArray(cat.prompts)) ? cat.prompts : [];
      if (!cat || cat.error) v.catalogKey = null;   // the studio did not answer: try again on a later poll
      for (const s of v.sections) { try { s.catalog(); } catch (err) { console.error(err); } }
      v.benchView.draw();
      v.unknowns.reload(false);
    }
    v.loadCatalog = loadCatalog;

    const off = RE.on("state", () => {
      if (v.disposed) return;
      loadCatalog();
      const j = RE.state.job;
      const jobKey = j && j.slug === v.slug ? `${j.status}` : "";
      const ended = v.jobKey === "running" && jobKey !== "running";
      v.jobKey = jobKey;
      for (const s of v.sections) { try { s.state(); } catch (err) { console.error(err); } }
      v.benchView.draw();
      if (ended) { v.unknowns.reload(true); v.benchView.reloadSessions(); }
    });
    v.dispose = () => { v.disposed = true; off(); };
    loadCatalog();
    return v;
  }

  function update(v, brief) {
    const prev = v.brief === brief ? null : v.brief;
    const first = !v.updated;
    v.updated = true;
    if ((first || (prev && engineOf(prev) !== "running")) && engineOf(brief) === "running") v.runKey++;
    if (prev && prev.engine && brief.engine && prev.engine.session && brief.engine.session && prev.engine.session !== brief.engine.session) v.runKey++;
    v.brief = brief;
    for (const s of v.sections) {
      try { s.update(brief, first ? null : prev); } catch (err) { console.error("A part of the subject’s page failed to update:", err); }
    }
    v.benchView.draw();
    // a stopped engine or browser that said why
    const engine = engineOf(brief);
    const web = isWeb(brief) ? ((brief.web && brief.web.state) || "stopped") : "";
    const err = engine === "crashed" ? (brief.engine && brief.engine.error) || "REA exited without saying why."
      : web === "crashed" ? `The browser stopped: ${(brief.web && brief.web.error) || "no reason given."}` : "";
    setText(v.crashText, err ? `${engine === "crashed" ? "REA stopped unexpectedly: " : ""}${err}` : "");
    if (!err && v.crash.contains(document.activeElement)) v.findings.block.focusTarget().focus({ preventScroll: true });
    show(v.crash, !!err);
    if (first || !prev || prev.evidence_rev !== brief.evidence_rev || engineOf(prev) !== engineOf(brief)) v.benchView.reloadSessions();
    v.reader.refresh();
  }

  function render(container, brief, bench) {
    if (!container || !brief || !brief.slug) return;
    if (!view || view.slug !== brief.slug || view.container !== container || !container.contains(view.root)) {
      const hadFocus = container.contains(document.activeElement) || (bench && bench.contains(document.activeElement));
      if (view) view.dispose();
      view = createView(container, brief, bench);
      if (hadFocus) {
        const title = document.getElementById("title");
        if (title) title.focus({ preventScroll: true });
      }
    }
    update(view, brief);
  }

  // A finding by its entry id or its evidence id, opened beside the list (false when it is not among those loaded).
  function reveal(target) {
    if (!view || view.disposed || !RE.visible(view.root)) return false;
    const id = String(target || "");
    const e = view.findings.items.find((x) => x.id === id) || view.latest.find((x) => x.id === id)
      || view.findings.items.find((x) => evidenceIdOf(x) === id) || view.latest.find((x) => evidenceIdOf(x) === id);
    if (!e) return false;
    view.reader.open(e, { user: true });
    return true;
  }

  RE.panels = {
    render, reveal,
    // the findings loaded for a subject (newest first, unfiltered), for Claude's trail
    findings: (slug) => (view && !view.disposed && view.slug === slug ? view.latest : []),
    // a reveal once the subject's findings are loaded (Show in findings, from the Tools page)
    revealWhenLoaded: (slug, id) => { if (view && !view.disposed && view.slug === slug) view.findings.revealWhenLoaded(id, true); },
    // the analysis settings for the subject's gear dialog: { el, dispose }, or null while its page is not built
    analysisFor: (slug) => (view && !view.disposed && view.slug === slug && view.tools.has("inspect_analysis_settings") ? analysisSection(view) : null),
    openBundles: () => { if (view && !view.disposed) openBundles(view); },
  };
})();
