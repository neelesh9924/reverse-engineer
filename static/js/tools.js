/* The Tools page (RE.tools): REA's tools that fit the subject they run on (its kind, and an app bundle's platform, as
   REA's own metadata ties each tool to a kind of target: app/plain_words.json, app/catalog.py), those made for it first
   (its own REA providers' tools: a website's browser tools, an APK's Android ones) and the rest that fit folded under
   "Also works here", with a switch to Show
   all; grouped and searchable, each said in a plain line (REA's own description under its Details) and marked by how far
   it reaches (read-only, may reach outside, changes state); the one chosen opens its form beside the list, built from its
   own input schema with plain field labels (RE.forms.build), with its results under it; the runs on the subject sit
   under the list, a long one with its progress and Cancel. Built once and kept, so filled-in forms and results survive
   leaving the page and coming back. Routes: #~tools, and #~tools/<name> to open a tool.

   RE.tools.render(container, slot)  build on first call (slot: the page head's place for the subject picker), then sync
                                     the subject picker and the route
   RE.tools.openTool(name)           go to the Tools page with that tool open
*/
(() => {
  "use strict";
  const RE = (window.RE = window.RE || {});
  const h = (...args) => RE.h(...args);

  const KEEP_RESULTS = 5;          // per tool
  const RUNS_SHOWN = 6;            // the runs listed under the tools
  const RECENT_MAX = 12;
  const STORE = { fav: "tools.favourites", recent: "tools.recent", view: "tools.view", filters: "tools.filters", all: "tools.all" };

  // Examples for compact-profile object inputs whose schema names no properties. From REA's
  // docs (mcp-contracts.md): a retained Evidence reference and the summary view.
  const RETAINED = { kind: "retained-evidence", evidence_id: "" };
  const TEMPLATES = {
    inspect_analysis_view: { source: RETAINED, view: { kind: "summary" } },
    compare_functions: { left: RETAINED, right: RETAINED },
    match_native_functions: { left: RETAINED, right: RETAINED },
  };

  const T = {
    container: null, slot: null, root: null, loading: null, ready: false, selected: null,
    items: new Map(), groups: [], view: "all", viewBeforeSearch: null, searching: false, query: "", showAll: false, alsoOpen: false,
    filters: { safe: false, closed: false }, slug: null, lastGlobal: undefined, subjectsSig: "", runs: [], history: [], historyKey: "",
    els: {},
  };

  RE.addIcons && RE.addIcons({
    star: ["M12 3.6l2.5 5.2 5.7.8-4.1 4 1 5.7L12 16.6l-5.1 2.7 1-5.7-4.1-4 5.7-.8z"],
  });

  // ---------- small helpers ----------
  const store = (key, fallback) => { try { return RE.store.get(key, fallback); } catch { return fallback; } };
  const save = (key, value) => { try { RE.store.set(key, value); } catch { /* per-viewer convenience only */ } };
  const subjects = () => (RE.state && Array.isArray(RE.state.subjects) ? RE.state.subjects : []);
  const subjectOf = (slug) => subjects().find((s) => s.slug === slug) || null;
  const icon = (name, size) => (RE.icon ? RE.icon(name, size) : null);
  const safeId = (text) => String(text).replace(/[^A-Za-z0-9_-]/g, "_");
  const flag = (tool, key, hint) => (typeof tool[key] === "boolean" ? tool[key] : !!(tool.annotations && tool.annotations[hint]));
  const isReadOnly = (t) => flag(t, "read_only", "readOnlyHint");
  const isDestructive = (t) => flag(t, "destructive", "destructiveHint");
  const isOpenWorld = (t) => flag(t, "open_world", "openWorldHint");
  function seconds(ms) {
    const s = Math.max(0, Math.round(ms / 1000));
    if (RE.fmt && RE.fmt.duration) return RE.fmt.duration(s);
    return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
  }
  function onToolsPage() { return !!(T.container && !T.container.hidden && T.root && T.container.contains(T.root)); }
  let announceTimer = 0;
  function announceSoon(text) {
    clearTimeout(announceTimer);
    announceTimer = setTimeout(() => RE.announce && RE.announce(text, "polite"), 700);
  }

  // ---------- the tools that fit the subject they run on ----------
  // A tool fits when its fit keys (app/catalog.py: REA's own metadata) meet the subject's (its brief's `fit`); "any" fits
  // every subject. A tool the studio's words do not know (fits null: a newer REA) fits no subject until they name it, so it
  // shows under Show all and in a search's "more in all tools". With no subject, or Show all on, every tool shows.
  function fitsSubject(tool, s) {
    if (!s || !Array.isArray(s.fit)) return true;
    const keys = Array.isArray(tool.fits) ? tool.fits : null;
    return !!keys && (keys.includes("any") || keys.some((k) => s.fit.includes(k)));
  }
  const fitting = () => !T.showAll && !!subjectOf(T.slug);
  const fitsNow = (it) => !fitting() || fitsSubject(it.tool, subjectOf(T.slug));
  const fittedCount = () => { const s = subjectOf(T.slug); return [...T.items.values()].filter((it) => fitsSubject(it.tool, s)).length; };
  // Made for the subject: a fitting tool whose REA contract kind is one of the providers that read this kind of target (its
  // brief's made_for, from app/plain_words.json), not one that fits every subject. While the list is fitted, the "All
  // that fit" view lists these first and folds the rest that fit under "Also works here".
  function madeFor(tool, s) {
    return !!s && Array.isArray(s.made_for) && s.made_for.includes(tool.contract_kind) && fitsSubject(tool, s)
      && !(Array.isArray(tool.fits) && tool.fits.includes("any"));
  }
  function tiering() {
    const s = fitting() && T.view === "all" && !T.query.trim() ? subjectOf(T.slug) : null;
    if (!s) return false;
    const fit = [...T.items.values()].filter((it) => fitsSubject(it.tool, s));
    const made = fit.filter((it) => madeFor(it.tool, s)).length;
    return made > 0 && made < fit.length;
  }
  // The groups in their order: while the list is fitted, the groups with the most tools made for the subject come first,
  // then those with the most tools made for its kind of target (not counting the ones that fit every subject), so a
  // website's browser tools and an APK's Android tools lead.
  function groupOrder() {
    const s = fitting() ? subjectOf(T.slug) : null;
    if (!s) return T.groups;
    const own = (g) => g.items.filter((it) => Array.isArray(it.tool.fits) && !it.tool.fits.includes("any") && fitsSubject(it.tool, s)).length;
    const made = (g) => g.items.filter((it) => madeFor(it.tool, s)).length;
    const counts = new Map(T.groups.map((g) => [g, [made(g), own(g)]]));
    // a stable sort: ties keep the catalogue's order
    return [...T.groups].sort((a, b) => counts.get(b)[0] - counts.get(a)[0] || counts.get(b)[1] - counts.get(a)[1]);
  }
  function placeGroups() {
    const order = groupOrder();
    const want = order.map((g) => g.el), wantAlso = order.map((g) => g.alsoEl);
    const have = [...T.els.list.children].filter((el) => el.classList.contains("tl-group"));
    const haveAlso = [...T.els.also.children];
    if (want.every((el, i) => el === have[i]) && wantAlso.every((el, i) => el === haveAlso[i])) return;
    const active = document.activeElement;
    for (const el of want) T.els.list.insertBefore(el, T.els.alsoHead);
    T.els.also.append(...wantAlso);
    if (active && active !== document.activeElement && document.contains(active)) active.focus({ preventScroll: true });
  }
  const FIT_WHY = "REA’s own metadata says which kind of target each tool works on: its tool families, the table of targets in its README, "
    + "and the inputs each tool reads. The list shows the tools that fit the subject they run on (for an app bundle, its platform too): "
    + "first those made for it, the tools of the REA providers that read this kind of target (a website’s browser tools, an APK’s Android ones), "
    + "then, folded under Also works here, the others that work there too. Show all lists every tool in REA’s catalogue.";

  // ---------- how far a tool reaches, as REA marks it ----------
  const REACH = {
    read: ["read-only", "lock", "REA marks this tool read-only: it changes nothing."],
    world: ["may reach outside", "globe", "REA marks this tool open-world: it may talk to things outside the opened file, such as a device, a process or a website."],
    write: ["changes state", "alert", "REA marks this tool destructive: it may change the target, a device or files on this PC. You are asked to confirm before it runs."],
  };
  function reachMarks(tool) {
    const out = [];
    if (isDestructive(tool)) out.push(reach("write"));
    if (isOpenWorld(tool)) out.push(reach("world"));
    if (!out.length && isReadOnly(tool)) out.push(reach("read", true));
    return out;
  }
  function reach(kind, quiet = false) {
    const [text, iconName, why] = REACH[kind];
    return h("span", { class: `reach ${kind}${quiet ? " quiet" : ""}`, title: why }, icon(iconName, 11), quiet ? h("span", { class: "sr-only" }, text) : text);
  }

  // ---------- render ----------
  async function render(container, slot) {
    T.container = container;
    if (slot) T.slot = slot;
    if (T.ready && T.root && container.contains(T.root)) { syncSubject(); applyRoute(); return; }
    if (!T.loading) T.loading = load(container).finally(() => { T.loading = null; });
    await T.loading;
    if (T.ready) { syncSubject(); applyRoute(); }
  }

  async function load(container) {
    if (!T.root || !container.contains(T.root)) {
      RE.put(container, h("p", { class: "lede tl-loading", role: "status" }, "Loading tools…"));
    }
    let cat;
    try { cat = await RE.catalog(); } catch { cat = null; }
    if (!cat || !cat.ready || !Array.isArray(cat.categories)) {
      const notBuilt = cat && !cat.error;
      RE.put(container, h("div", { class: "tl-not-ready block" },
        RE.tile("tools", "lg"),
        h("div", null, h("h2", null, notBuilt ? "REA isn’t built yet" : "The tool list didn’t load"),
          h("p", null, notBuilt
            ? "Build REA once in its own checkout (npm ci, then npm run build:cached with Node 24), then come back here. Settings shows where the studio looks for it."
            : "The studio did not answer. Check that it is still running, then open this page again."),
          h("button", { class: "btn", type: "button", onclick: () => RE.go("#~settings") }, "Open Settings"))));
      T.root = null;
      return;
    }
    build(container, cat);
    T.ready = true;
  }

  function build(container, cat) {
    T.view = store(STORE.view, "all");
    const f = store(STORE.filters, {});
    T.filters = { safe: !!(f && f.safe), closed: !!(f && f.closed) };
    const total = cat.categories.reduce((n, c) => n + (c.tools || []).length, 0);

    // the subject it runs on, in the page's head
    const picker = h("select", { class: "input tl-picker", id: "tlSubject", "aria-label": "Run the tools on", title: "The subject the tools run on" });
    picker.addEventListener("change", () => setSubject(picker.value || null));
    const subjectChip = h("span", { class: "chip tl-on" });
    const addSubject = h("button", { class: "btn sm", type: "button", hidden: true, onclick: () => RE.go("#~new") }, "New subject");
    if (T.slot) RE.put(T.slot, subjectChip, picker, addSubject);

    // the groups, and what to hide
    const catList = h("ul", { class: "tl-cats-list" });
    catList.addEventListener("keydown", (e) => {
      const buttons = [...catList.querySelectorAll("button")];
      const i = buttons.indexOf(document.activeElement);
      if (i < 0) return;
      let j = -1;
      if (e.key === "ArrowDown") j = Math.min(buttons.length - 1, i + 1);
      else if (e.key === "ArrowUp") j = Math.max(0, i - 1);
      else if (e.key === "Home") j = 0;
      else if (e.key === "End") j = buttons.length - 1;
      if (j >= 0) { e.preventDefault(); buttons[j].focus(); }
    });
    const filterBox = h("fieldset", { class: "tl-filters" }, h("legend", { class: "tl-side-label" }, "Hide"),
      filterToggle("safe", "Tools that change state", "REA marks these destructive: they may change the target, a device or files on this PC. You are asked to confirm before one runs."),
      filterToggle("closed", "Tools that may reach outside", "REA marks these open-world: they may interact with things outside the opened file, such as a device, a process or a website."));
    const side = h("nav", { class: "tl-side groups", "aria-label": "Tool groups" }, catList, filterBox);

    // the list: search, the marks' legend, the tools, the runs under them
    const search = h("input", { class: "tl-search-input", id: "tlSearch", type: "search", autocomplete: "off",
      spellcheck: "false", placeholder: `Search ${total} tools`, "aria-describedby": "tlSearchHelp", "aria-controls": "tlList" });
    search.addEventListener("input", () => setQuery(search.value));
    search.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || (e.key === "Enter" && !e.isComposing)) {
        const first = visibleToggles()[0];
        if (first) { e.preventDefault(); if (e.key === "Enter") select(T.items.get(first.dataset.name), { focus: "form" }); else first.focus(); }
      } else if (e.key === "Escape" && search.value) {
        e.preventDefault(); e.stopPropagation(); search.value = ""; setQuery("");
      }
    });
    const count = h("span", { class: "chip tl-count", id: "tlCount" });
    const searchBox = h("div", { class: "tl-search", role: "search" },
      h("label", { for: "tlSearch", class: "sr-only" }, "Search tools"),
      icon("search", 16), search, count, h("kbd", { class: "tl-kbd", "aria-hidden": "true" }, "/"));
    const help = h("p", { id: "tlSearchHelp", class: "sr-only" },
      "Filters by name, title and description as you type. Press Enter to open the best match, or Down arrow to move into the list; press slash from anywhere on this page to come back here.");
    // which tools are listed: those that fit the subject, or all of them
    const fitText = h("span", { class: "tl-fit-text", id: "tlFitText" });
    const allBtn = h("button", { class: "btn sm tl-all", type: "button", id: "tlAll", "aria-pressed": "false", "aria-describedby": "tlFitText" },
      h("span", { class: "tl-all-box", "aria-hidden": "true" }), h("span", null, `Show all ${total} tools`));
    allBtn.addEventListener("click", () => setShowAll(!T.showAll));
    const fitBar = h("div", { class: "tl-fit" }, h("span", { class: "tl-fit-said" }, fitText, RE.meaning(FIT_WHY, "Which tools fit")), allBtn);
    const moreFit = h("div", { class: "tl-more-fit", hidden: true });
    const legend = h("div", { class: "reach-legend", "aria-label": "What the marks mean" },
      h("span", { class: "reach read" }, icon("lock", 11), "read-only"),
      h("span", { class: "reach world" }, icon("globe", 11), "may reach outside: a device, a browser"),
      h("span", { class: "reach write" }, icon("alert", 11), "changes state: asks first"));
    const viewTitle = h("h2", { class: "tl-view-title sr-only", id: "tlViewTitle" });
    const empty = h("div", { class: "tl-empty", hidden: true });
    const recentBox = h("div", { class: "tl-items tl-recent-box" });
    // The fitted list in two tiers: the tools made for the subject, open, then the rest that fit, folded.
    const madeTitle = h("h3", { class: "tl-tier made", id: "tlMadeTitle", hidden: true },
      h("span", { class: "tl-tier-name" }), h("span", { class: "tl-tier-n" }));
    const alsoBtn = h("button", { class: "tl-tier-btn", type: "button", id: "tlAlsoBtn", "aria-expanded": "false", "aria-controls": "tlAlso",
      title: "The other tools that fit this subject: they work here too, but are not REA’s own tools for this kind of target" },
    icon("caret", 13), h("span", { class: "tl-tier-name" }));
    alsoBtn.addEventListener("click", () => {
      T.alsoOpen = !T.alsoOpen;
      apply();
      announceSoon(T.alsoOpen ? "The other tools that fit are shown." : "The other tools that fit are folded.");
    });
    const alsoHead = h("h3", { class: "tl-tier also", hidden: true }, alsoBtn);
    const also = h("div", { class: "tl-also", id: "tlAlso", hidden: true });
    const list = h("div", { class: "tl-list", id: "tlList", "aria-labelledby": "tlViewTitle" }, recentBox, madeTitle);
    T.items.clear();
    T.groups = cat.categories.map((c) => {
      const items = (c.tools || []).map((tool) => makeItem(tool, c.name));
      const box = h("div", { class: "tl-items" }, items.map((it) => it.el));
      // A plain div with a heading: twelve named sections would be twelve landmarks.
      const el = h("div", { class: "tl-group" }, h("h3", { class: "tl-group-title" }, c.name), box);
      // its tools that fit but are not made for the subject, in the folded tier
      const alsoBox = h("div", { class: "tl-items" });
      const alsoEl = h("div", { class: "tl-group", hidden: true }, h("h3", { class: "tl-group-title" }, c.name), alsoBox);
      return { name: c.name, items, box, el, alsoBox, alsoEl };
    });
    for (const g of T.groups) { list.append(g.el); also.append(g.alsoEl); }
    list.append(alsoHead, also);
    list.addEventListener("keydown", onListKey);
    const runsList = h("div", { class: "tl-runs-list" });
    const runsTitle = h("span", { class: "runs-h-name" });
    const runs = h("section", { class: "runs", id: "tlRuns", "aria-labelledby": "tlRunsTitle", hidden: true },
      h("h3", { class: "runs-h", id: "tlRunsTitle" }, icon("play", 12), runsTitle), runsList);
    const main = h("section", { class: "tl-main tl-card", "aria-label": "Tools found" }, searchBox, help, fitBar, legend, viewTitle, empty, list, moreFit, runs);

    // the chosen tool's form, beside the list
    const formIdle = h("div", { class: "tl-form-idle" }, RE.tile("tools", "lg"),
      h("p", null, h("b", null, "Pick a tool"), h("br"), "Its form opens here in plain words, built from REA’s own schema for it. A result goes to the subject’s findings, as Claude’s do."));
    const formCol = h("section", { class: "tl-form-card tl-card", id: "tlForm", "aria-label": "The tool’s form" }, formIdle);

    T.root = h("div", { class: "tl tools-wrap" }, side, main, formCol);
    if (RE.brand) RE.brand.menu(T.root, ".tl-run, .tl-tool, .run", menuOptions);
    RE.put(container, T.root);
    // The runs are held at the foot of the view: a tool reached by the keyboard is scrolled clear of them, not under them.
    if (window.ResizeObserver) {
      new ResizeObserver(() => {
        container.style.scrollPaddingBottom = runs.hidden || !runs.offsetHeight ? "" : `${runs.offsetHeight + 24}px`;
      }).observe(runs);
    }
    T.showAll = !!store(STORE.all, false);
    Object.assign(T.els, { picker, subjectChip, addSubject, search, catList, viewTitle, count, empty, recentBox, list, formCol, formIdle, runs, runsList, runsTitle,
      fitText, allBtn, fitBar, moreFit, madeTitle, alsoHead, alsoBtn, also });
    const views = ["all", "fav", "recent", ...T.groups.map((g) => g.name)];
    if (!views.includes(T.view)) T.view = "all";
    syncFit();
    drawCats();
    apply();
  }

  // The fit bar's words and the switch, as the subject and Show all stand.
  function syncFit() {
    if (!T.els.allBtn) return;
    placeGroups();
    const s = subjectOf(T.slug);
    const total = T.items.size;
    const fitted = s ? fittedCount() : total;
    T.els.allBtn.hidden = !s;
    T.els.allBtn.setAttribute("aria-pressed", String(!!T.showAll && !!s));
    const text = !s ? `No subject yet, so every tool shows: ${total}.`
      : T.showAll ? `All ${total} of REA’s tools, whatever they work on.`
        : `The ${fitted} tools that fit ${s.fit_name || "this subject"}, ${s.name}.`;
    if (T.els.fitText.textContent !== text) T.els.fitText.textContent = text;
    const ph = fitting() ? `Search the ${fitted} tools that fit` : `Search ${total} tools`;
    if (T.els.search.placeholder !== ph) T.els.search.placeholder = ph;
  }
  function setShowAll(on) {
    T.showAll = !!on;
    save(STORE.all, T.showAll);
    syncFit();
    drawCats();
    apply(true);
    const s = subjectOf(T.slug);
    if (RE.announce && s) RE.announce(T.showAll ? "Showing every tool." : `Showing the tools that fit ${s.fit_name || "this subject"}.`, "polite");
  }

  function filterToggle(key, label, why) {
    const id = `tlFilter-${key}`;
    const cb = h("input", { type: "checkbox", id, "aria-describedby": `${id}-why` });
    cb.checked = T.filters[key];
    cb.addEventListener("change", () => { T.filters[key] = cb.checked; save(STORE.filters, T.filters); drawCats(); apply(true); });
    return h("div", { class: "tl-filter" }, cb, h("label", { for: id }, label), h("span", { class: "sr-only", id: `${id}-why` }, why));
  }

  // ---------- one tool: its row in the list, and its form beside it once chosen ----------
  function makeItem(tool, category) {
    const base = `tool-${safeId(tool.name)}`;
    const it = { tool, category, base, form: null, defaults: {}, running: null, results: null, built: false,
      hay: `${tool.name} ${tool.name.replace(/_/g, " ")} ${tool.title} ${tool.plain || ""} ${tool.description} ${category}`.toLowerCase() };
    const said = tool.plain || tool.description || "No description.";
    const reaWords = !tool.plain && !!tool.description
      ? h("span", { class: "tag rea-words", title: "The studio has no plain line for this tool yet (a newer REA): this is REA’s own description" }, "REA’s words") : null;
    const marks = reachMarks(tool);
    const descId = `${base}-desc`, marksId = `${base}-marks`;
    it.runTag = h("span", { class: "tl-run-tag", hidden: true }, h("i", { class: "tl-pulse", "aria-hidden": "true" }), "running");
    it.toggle = h("button", { class: "tl-toggle", type: "button", id: `${base}-btn`, "aria-expanded": "false",
      "aria-controls": `${base}-body`, "aria-describedby": [descId, marks.length ? marksId : null].filter(Boolean).join(" "),
      "data-name": tool.name, title: `REA’s name: ${tool.name}` },
      h("span", { class: "tl-titles" }, h("b", { class: "tl-title" }, tool.title), reaWords),
      h("span", { class: "tl-desc", id: descId }, said));
    it.toggle.addEventListener("click", () => select(it.toggle.getAttribute("aria-expanded") === "true" ? null : it, { focus: "form" }));
    it.star = h("button", { class: "tl-star", type: "button", "aria-pressed": "false", "aria-label": `Favourite: ${tool.title}` }, icon("star", 15));
    it.star.addEventListener("click", () => toggleFavourite(it));
    it.body = h("div", { class: "tl-body", id: `${base}-body`, hidden: true });
    it.el = h("article", { class: "tl-tool", id: base, "data-name": tool.name },
      it.toggle, h("span", { class: "tl-row-end" }, it.runTag, marks.length ? h("span", { class: "tl-badges", id: marksId }, marks) : null, it.star));
    T.items.set(tool.name, it);
    syncStar(it);
    return it;
  }

  // A tool's right-click options: opening it, its star, and once it is open the buttons under its form, in their words
  // and by the same functions. A right-click on a finished run gives the run's own (runOptions).
  function menuOptions(el) {
    if ((el.classList.contains("tl-run") || el.classList.contains("run")) && runOptions.has(el)) return runOptions.get(el)();
    const box = el.closest(".tl-tool");
    const it = box && T.items.get(box.dataset.name);
    if (!it) return [];
    const open = T.selected === it;
    const fav = favourites().includes(it.tool.name);
    const ready = open && it.built;
    const going = it.running && !it.running.pending;
    return [
      { label: open ? "Close" : "Open", run: () => select(open ? null : it, { focus: "form" }) },
      ready && (going ? { label: "Cancel", disabled: !!it.running.cancelled, run: () => cancel(it) } : { label: "Run", disabled: !!it.running, run: () => run(it) }),
      { label: fav ? "Remove from favourites" : "Add to favourites", run: () => toggleFavourite(it) },
      ready && { label: "Reset", run: () => resetFields(it) },
      ready && { label: "Copy arguments", run: () => copyArguments(it) },
      ready && { label: "Paste arguments…", run: () => pasteArguments(it) },
    ];
  }

  // The chosen tool's form opens beside the list (one at a time); null closes it. focus "form" moves focus to its title.
  function select(it, opts = {}) {
    const was = T.selected;
    if (was && was !== it) {
      was.toggle.setAttribute("aria-expanded", "false");
      was.el.classList.remove("open");
      was.body.hidden = true;
    }
    T.selected = it || null;
    T.els.formIdle.hidden = !!it;
    if (it) {
      it.toggle.setAttribute("aria-expanded", "true");
      it.el.classList.add("open");
      if (!it.body.isConnected) T.els.formCol.append(it.body);
      it.body.hidden = false;
      if (!it.built) buildBody(it);
      if (opts.focus === "form") {
        const title = it.body.querySelector(".tl-form-title");
        if (title) title.focus({ preventScroll: true });
        if (T.els.formCol.getBoundingClientRect().top < 0) T.els.formCol.scrollIntoView({ block: "nearest" });
      }
    } else if (was && opts.focus === "form") was.toggle.focus({ preventScroll: true });
    if (opts.route === false || !onToolsPage()) return;
    // Keep the address a deep link to the open tool, without a hashchange (so the shell does not re-route and move focus).
    if (it) {
      const mark = `#~tools/${encodeURIComponent(it.tool.name)}`;
      T.routed = it.tool.name;
      if (location.hash !== mark) history.replaceState(null, "", mark);
    } else if (/^#~tools\//.test(location.hash)) { T.routed = null; history.replaceState(null, "", "#~tools"); }
  }
  // kept for the right-click options and the routes: open or close one tool
  function setOpen(it, open, opts = {}) { select(open ? it : T.selected === it ? null : T.selected, opts); }

  function buildBody(it) {
    it.built = true;
    const tool = it.tool;
    const notes = [];
    if (isDestructive(tool)) notes.push(h("p", { class: "tl-note warn" }, icon("alert", 15),
      h("span", null, "This tool can change state: the target, a device or files on this PC. The studio asks you to confirm before it runs.")));
    if (isOpenWorld(tool)) notes.push(h("p", { class: "tl-note" }, icon("globe", 15),
      h("span", null, "This tool may reach outside the opened file, for example a device, a process or a website.")));
    it.prefillNote = h("div", { class: "tl-prefill", hidden: true });
    it.form = RE.forms.build(tool.inputSchema || {}, { idPrefix: it.base, templates: TEMPLATES[tool.name], words: tool.fields || null });
    it.runBtn = h("button", { class: "btn primary", type: "button", "aria-label": `Run ${tool.title}`,
      "aria-describedby": `${it.base}-where` }, icon("play", 14), h("span", null, "Run"));
    it.runBtn.addEventListener("click", () => run(it));
    it.cancelBtn = h("button", { class: "btn danger", type: "button", hidden: true, "aria-label": `Cancel ${tool.title}` },
      icon("stop", 14), h("span", null, "Cancel"));
    it.cancelBtn.addEventListener("click", () => cancel(it));
    const reset = h("button", { class: "btn", type: "button", "aria-label": `Reset the ${tool.title} fields` }, "Reset");
    reset.addEventListener("click", () => resetFields(it));
    const fav = h("button", { class: "btn ghost", type: "button", "aria-label": `Favourite: ${tool.title}`, "aria-pressed": "false" }, icon("star", 15), h("span", null, "Favourite"));
    fav.addEventListener("click", () => toggleFavourite(it));
    it.favBtn = fav;
    const copy = h("button", { class: "btn sm ghost", type: "button", "aria-label": `Copy the ${tool.title} arguments as JSON` },
      icon("copy", 14), h("span", null, "Copy arguments"));
    it.copyBtn = copy;
    copy.addEventListener("click", () => copyArguments(it));
    const paste = h("button", { class: "btn sm ghost", type: "button", "aria-label": `Fill the ${tool.title} fields from JSON`,
      "aria-haspopup": "dialog" }, h("span", null, "Paste arguments…"));
    paste.addEventListener("click", () => pasteArguments(it));
    it.where = h("p", { class: "tl-where run-on", id: `${it.base}-where` });
    it.unfitNote = h("p", { class: "tl-note unfit", hidden: true });
    it.progress = h("div", { class: "tl-progress", hidden: true },
      h("progress", { "aria-label": `${tool.title} progress` }), h("span", { class: "tl-progress-text" }));
    it.results = h("div", { class: "tl-results", "aria-label": `${tool.title} results` });
    const form = h("form", { class: "tl-form", novalidate: true, "aria-label": `${tool.title} arguments` }, it.form.el);
    // Enter in a one-line field runs the tool (implicit submission does nothing once a form
    // has two text fields and no submit button, so it is done here).
    form.addEventListener("submit", (e) => e.preventDefault());
    form.addEventListener("keydown", (e) => {
      const t = e.target;
      if (e.key !== "Enter" || e.isComposing || e.shiftKey || t.tagName !== "INPUT" || t.type === "checkbox") return;
      e.preventDefault();
      if (!it.running) run(it);
    });
    const close = h("button", { class: "btn sm square ghost", type: "button", "aria-label": `Close ${tool.title}`, title: "Close this tool" }, icon("x", 15));
    close.addEventListener("click", () => select(null, { focus: "form" }));
    // REA's own words for it, under Details: its name, its description, and the group and kind its contract gives it
    const said = h("p", { class: "tl-said" }, tool.plain || tool.description || "No description.");
    const own = RE.rawDetails([["REA’s name", tool.name],
      ["What REA says it does", tool.description ? h("span", { class: "raw-text" }, tool.description) : ""],
      ["Its group in REA", tool.group], ["Its kind in REA", tool.contract_kind]], { summary: "Details: REA’s own words for this tool", className: "tl-raw" });
    RE.put(it.body,
      h("div", { class: "tl-form-head" }, h("div", { class: "grow" }, h("h3", { class: "tl-form-title", tabindex: "-1", title: `REA’s name: ${tool.name}` }, tool.title),
        said, !tool.plain && tool.description ? h("p", { class: "lede" }, "REA’s own words: the studio has no plain line for this tool yet.") : null), close),
      own, it.unfitNote,
      reachMarks(tool).length ? h("div", { class: "tl-form-marks" }, reachMarks(tool)) : null,
      notes, it.prefillNote, form, it.where,
      h("div", { class: "tl-foot" }, it.runBtn, it.cancelBtn, reset, h("span", { class: "grow" }), fav),
      h("div", { class: "tl-foot tl-foot-2" }, copy, paste),
      it.progress, it.results);
    syncStar(it);
    syncWhere(it);
    fillDefaults(it, false);
  }

  function resetFields(it) { it.form.reset(); it.form.setErrors([]); fillDefaults(it, true); }
  function copyArguments(it) {
    const r = it.form.read();
    it.form.setErrors(r.errors);
    if (!r.ok) return void it.form.focusFirstError();
    RE.copy(JSON.stringify(r.value, null, 2), it.copyBtn);
  }

  // Fill a form from a JSON object of arguments (say, copied from a Claude transcript).
  function pasteArguments(it) {
    const id = `${it.base}-paste`;
    const area = h("textarea", { class: "input area mono", id, rows: 10, spellcheck: "false", "aria-describedby": `${id}-hint ${id}-err` });
    const err = h("p", { class: "f-error", id: `${id}-err`, hidden: true });
    const apply = h("button", { class: "btn primary", type: "submit" }, "Fill the fields");
    const cancel = h("button", { class: "btn", type: "button" }, "Cancel");
    const form = h("form", { class: "f-dialog-form", novalidate: true },
      h("div", { class: "f-field" }, h("label", { class: "f-label", for: id }, "Arguments as JSON"), area,
        h("p", { class: "f-hint", id: `${id}-hint` }, `One JSON object whose keys are ${it.tool.name}’s inputs. Fields it names are replaced; others are left as they are.`),
        err),
      h("div", { class: "modal-foot" }, cancel, apply));
    const fail = (message) => {
      err.textContent = message; err.hidden = false;
      area.setAttribute("aria-invalid", "true");
      area.focus();
    };
    let handle = null;
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      let value;
      try { value = JSON.parse(area.value); } catch { return fail("That isn’t valid JSON."); }
      if (!value || typeof value !== "object" || Array.isArray(value)) return fail("Paste one JSON object: { \"name\": value, … }.");
      const known = new Set(it.form.keys);
      const extra = Object.keys(value).filter((k) => !known.has(k));
      if (extra.length) return fail(`${it.tool.name} has no input named ${extra.map((k) => `“${k}”`).join(", ")}.`);
      it.form.fill(value, { touch: true });
      it.form.setErrors([]);
      if (handle) handle.close();
      RE.announce && RE.announce(`Filled ${Object.keys(value).length} field${Object.keys(value).length === 1 ? "" : "s"}.`, "polite");
    });
    area.addEventListener("input", () => { err.hidden = true; area.removeAttribute("aria-invalid"); });
    cancel.addEventListener("click", () => handle && handle.close());
    handle = RE.dialog.open({ title: `Paste arguments for ${it.tool.title}`, art: "tools", body: form });
    setTimeout(() => area.focus(), 0);
  }

  // ---------- prefill from the subject (/api/tool/defaults) ----------
  async function fillDefaults(it, force) {
    if (!it.form) return;
    const slug = T.slug;
    const stamp = (it.defaultsStamp = (it.defaultsStamp || 0) + 1);
    let reply = { arguments: {}, notes: [] };
    if (slug) {
      try {
        reply = await RE.api(`/api/tool/defaults?slug=${encodeURIComponent(slug)}&name=${encodeURIComponent(it.tool.name)}`);
      } catch { reply = { arguments: {}, notes: [] }; }
    }
    if (stamp !== it.defaultsStamp) return;   // a newer subject change won
    const next = reply && reply.arguments && typeof reply.arguments === "object" ? reply.arguments : {};
    const clear = {};
    for (const k of Object.keys(it.defaults)) if (!(k in next)) clear[k] = undefined;
    it.form.fill(clear, { onlyUntouched: !force });
    it.form.fill(next, { mark: "from subject", onlyUntouched: !force });
    it.defaults = next;
    it.defaultsSlug = slug;
    const lines = Array.isArray(reply && reply.notes) ? reply.notes.filter(Boolean) : [];
    const keys = Object.keys(next);
    if (!lines.length && keys.length) lines.push(`Filled in from the subject: ${keys.map((k) => (it.form.labels && it.form.labels[k]) || k).join(", ")}. You can change them.`);
    it.prefillNote.hidden = !lines.length;
    RE.put(it.prefillNote, lines.map((l) => h("p", null, l)));
  }

  // ---------- running ----------
  function newRunId() {
    const bytes = new Uint8Array(6);
    (window.crypto || {}).getRandomValues ? crypto.getRandomValues(bytes) : bytes.forEach((_, i) => { bytes[i] = Math.random() * 256; });
    return `tools-${[...bytes].map((b) => b.toString(16).padStart(2, "0")).join("")}`;
  }

  async function run(it) {
    if (it.running) return;
    const slug = T.slug;
    const brief = subjectOf(slug);
    if (!brief) {
      syncWhere(it, true);
      RE.announce && RE.announce("Add a subject first, then run this tool on it.", "assertive");
      if (!T.els.addSubject.hidden) T.els.addSubject.focus();
      return;
    }
    const r = it.form.read();
    it.form.setErrors(r.errors);
    if (!r.ok) {
      it.form.focusFirstError();
      RE.announce && RE.announce(`${r.errors.length} field${r.errors.length === 1 ? " needs" : "s need"} attention before ${it.tool.title} can run.`, "assertive");
      return;
    }
    // A tool that can change state is confirmed before anything shows it as running or used.
    let confirmed = false;
    if (isDestructive(it.tool)) {
      it.running = { pending: true };
      const ok = await RE.confirmRun(slug, it.tool.name);
      it.running = null;
      if (!ok) {
        RE.announce && RE.announce(`${it.tool.title} was not run.`, "polite");
        if (document.contains(it.runBtn)) it.runBtn.focus({ preventScroll: true });
        return;
      }
      confirmed = true;
    }
    const runRec = { id: newRunId(), slug, subjectName: brief.name, started: Date.now(), tool: it.tool.name, title: it.tool.title, args: r.value,
      status: "running", entry: null, it };
    it.running = runRec;
    pushRecent(it.tool.name);
    const block = runBlock(it, runRec);
    runRec.block = block;
    it.results.prepend(block.el);
    while (it.results.children.length > KEEP_RESULTS) it.results.lastElementChild.remove();
    T.runs.unshift(runRec);
    T.runs = T.runs.slice(0, 40);
    drawRuns();
    setRunning(it, true);
    runRec.timer = setInterval(() => tick(it), 1000);
    tick(it);

    let reply;
    try {
      reply = await RE.runTool(slug, it.tool.name, r.value, { source: "tools", runId: runRec.id, confirmed });
    } catch (e) {
      reply = { error: (e && e.message) || "The run failed." };
    }
    clearInterval(runRec.timer);
    it.running = null;
    setRunning(it, false);
    finish(it, runRec, block, reply);
    drawRuns();
    if (RE.refresh) RE.refresh();
  }

  function setRunning(it, on) {
    const hadFocus = document.activeElement === it.cancelBtn || document.activeElement === it.runBtn;
    it.runBtn.hidden = on;
    it.cancelBtn.hidden = !on;
    it.cancelBtn.removeAttribute("aria-disabled");
    it.cancelBtn.lastChild.textContent = "Cancel";
    it.runTag.hidden = !on;
    it.progress.hidden = !on;
    if (on) {
      const bar = it.progress.querySelector("progress");
      bar.removeAttribute("value");
      it.progress.querySelector(".tl-progress-text").textContent = "";
      if (hadFocus) it.cancelBtn.focus({ preventScroll: true });
    } else if (hadFocus) {
      it.runBtn.focus({ preventScroll: true });
    }
  }

  // REA's progress on a run, while it lasts: [fraction 0..1 or null, words]
  function progressOf(run) {
    const live = RE.state && RE.state.runs && RE.state.runs[run.id];
    const p = live && live.progress;
    const bits = [`Running for ${seconds(Date.now() - run.started)}`];
    let frac = null;
    if (p && typeof p.progress === "number") {
      if (typeof p.total === "number" && p.total > 0) {
        frac = Math.min(p.progress, p.total) / p.total;
        bits.push(`${Math.round(100 * frac)}%`);
      }
      if (p.message) bits.push(String(p.message));
    }
    return [frac, bits.join(" · "), p];
  }
  function tick(it) {
    const run = it.running;
    if (!run || run.pending) return;
    const [frac, words, p] = progressOf(run);
    const bar = it.progress.querySelector("progress");
    if (p && typeof p.total === "number" && p.total > 0) { bar.max = p.total; bar.value = Math.min(p.progress, p.total); }
    else bar.removeAttribute("value");
    it.progress.querySelector(".tl-progress-text").textContent = words;
    const row = T.els.runsList && T.els.runsList.querySelector(`[data-run="${run.id}"]`);
    if (row) {
      const fill = row.querySelector(".pbar > i");
      if (fill) fill.style.width = frac === null ? "" : `${Math.round(frac * 100)}%`;
      row.querySelector(".pbar").classList.toggle("unknown", frac === null);
      const small = row.querySelector("small");
      if (small) small.textContent = `running · ${seconds(Date.now() - run.started)}${p && p.message ? ` · ${p.message}` : ""}`;
    }
  }

  async function cancel(it) {
    const run = it.running;
    if (!run || run.pending || run.cancelled) return;
    // Not disabled: a disabled button loses focus, and keyboard users would land at the page top.
    it.cancelBtn.setAttribute("aria-disabled", "true");
    it.cancelBtn.lastChild.textContent = "Cancelling…";
    run.cancelled = true;
    drawRuns();
    try { await RE.cancelTool(run.slug, run.id); } catch { /* the run's own reply reports the outcome */ }
  }

  function runBlock(it, run) {
    const status = h("span", { class: "tl-run-status running" }, "Running");
    const iso = new Date(run.started).toISOString();
    const meta = h("span", { class: "tl-run-meta" },
      h("time", { datetime: iso, title: RE.fmt.full(iso) }, RE.fmt.time(iso)), ` · on ${run.subjectName}`);
    const actions = h("span", { class: "tl-run-actions" });
    const body = h("div", { class: "tl-run-body" });
    const el = h("section", { class: "tl-run", "data-run": run.id, "aria-label": `${it.tool.title} run at ${RE.fmt.full(iso)}` },
      h("header", { class: "tl-run-head" }, status, meta, actions), body);
    return { el, status, meta, actions, body };
  }

  function finish(it, run, block, reply) {
    const took = seconds(Date.now() - run.started);
    const title = it.tool.title;
    const dismiss = h("button", { class: "btn ghost sm square", type: "button", "aria-label": `Remove this ${title} result`, title: "Remove this result" }, icon("x", 14));
    const remove = () => {
      const next = block.el.nextElementSibling || block.el.previousElementSibling;
      block.el.remove();
      T.runs = T.runs.filter((x) => x !== run);
      drawRuns();
      (next ? next.querySelector("button") : it.runBtn).focus();
    };
    dismiss.addEventListener("click", remove);
    const removeOption = { label: "Remove this result", danger: true, run: remove };
    runOptions.set(block.el, () => ["-", removeOption]);
    run.remove = remove;

    // RE.runTool asks before a destructive tool; a "no" comes back as one of these.
    if (!reply || reply.declined || reply.cancelled || reply.needs_confirmation) {
      run.status = "muted"; run.said = "not run";
      setStatus(block, "muted", "Not run");
      RE.put(block.body, h("p", { class: "tl-msg" }, reply && reply.error ? reply.error : "You chose not to run it."));
      block.actions.append(dismiss);
      return;
    }
    if (reply.error) {
      run.status = "bad"; run.said = "didn’t run";
      setStatus(block, "bad", "Didn’t run");
      RE.put(block.body, h("p", { class: "tl-msg bad" }, icon("alert", 15), h("span", null, reply.error)));
      block.actions.append(dismiss);
      RE.announce && RE.announce(`${title} didn’t run: ${reply.error}`, "assertive");
      return;
    }
    const entry = reply.entry || null;
    run.entry = entry;
    const result = reply.result || {};
    const err = (entry && entry.error) || parseError(result);
    const cancelled = err && (err.code === "cancelled" || err.category === "cancelled");
    block.meta.append(` · ${took}`);
    run.took = took;
    if (cancelled) {
      run.status = "muted"; run.said = "cancelled";
      setStatus(block, "muted", "Cancelled");
      RE.put(block.body, h("p", { class: "tl-msg" }, run.cancelled ? "You cancelled this run." : "REA cancelled this run."));
      RE.announce && RE.announce(`${title} cancelled.`, "polite");
    } else if (err) {
      run.status = "bad"; run.said = "REA error";
      setStatus(block, "bad", "REA error");
      RE.put(block.body, resultView(entry, result, run, err));
      RE.announce && RE.announce(`${title} finished with an error: ${err.message || err.code || "see the result"}.`, "assertive");
    } else {
      run.status = "ok"; run.said = "done";
      setStatus(block, "ok", entry && entry.untrusted ? "Done · untrusted content" : "Done");
      RE.put(block.body, resultView(entry, result, run, null));
      RE.announce && RE.announce(`${title} finished in ${took}.`, "polite");
    }
    if (entry && entry.id) {
      const show = h("button", { class: "btn ghost sm", type: "button", "aria-label": `Show this ${title} result in the subject’s findings` }, "Show in findings");
      const toFindings = () => showInFindings(run.slug, entry.id);
      show.addEventListener("click", toFindings);
      run.toFindings = toFindings;
      block.actions.append(show);
      runOptions.set(block.el, () => [{ label: "Show in findings", run: toFindings }, "-", removeOption]);
    }
    block.actions.append(dismiss);
  }
  // A finished run's right-click options (brand.js menu, wired in build): what its own buttons do. A run still going has
  // none of its own, so it gives its tool's.
  const runOptions = new WeakMap();
  function setStatus(block, kind, text) { block.status.className = `tl-run-status ${kind}`; block.status.textContent = text; }

  // ---------- the runs on the subject, under the list: a long one with its progress and Cancel ----------
  // This visit's runs first, then the subject's earlier runs from this page, as its findings keep them (source "tools").
  async function loadHistory() {
    const s = subjectOf(T.slug);
    const key = s ? `${s.slug}|${s.evidence_rev}` : "";
    if (key === T.historyKey) return;
    T.historyKey = key;
    if (!s) { T.history = []; drawRuns(); return; }
    const reply = await RE.api(`/api/evidence?slug=${encodeURIComponent(s.slug)}&limit=60`);
    if (T.historyKey !== key) return;
    const items = reply && Array.isArray(reply.items) ? reply.items : [];
    T.history = items.filter((e) => e && e.source === "tools" && e.tool).slice(0, RUNS_SHOWN).map((e) => {
      const it = T.items.get(e.tool);
      const failed = !!e.error;
      return { id: `seen-${e.id}`, slug: s.slug, started: Date.parse(e.at) || Date.now(), tool: e.tool, title: it ? it.tool.title : e.title || e.tool,
        status: failed ? "bad" : "ok", said: failed ? "REA error" : "done", entry: e, it, past: true,
        toFindings: () => showInFindings(s.slug, e.id) };
    });
    drawRuns();
  }
  function drawRuns() {
    if (!T.els.runs) return;
    const s = subjectOf(T.slug);
    const now = T.runs.filter((r) => r.slug === T.slug);
    const seen = new Set(now.map((r) => r.entry && r.entry.id).filter(Boolean));
    const mine = now.concat(T.history.filter((r) => r.slug === T.slug && !seen.has(r.entry.id))).slice(0, RUNS_SHOWN);
    T.els.runs.hidden = !s || !mine.length;
    if (!s) return;
    T.els.runsTitle.textContent = `Runs on ${s.name}`;
    const had = T.els.runsList.contains(document.activeElement) ? [document.activeElement.closest("[data-run]")?.dataset.run, document.activeElement.dataset.act] : null;
    RE.put(T.els.runsList, mine.map((r) => {
      const it = r.it;
      const title = it ? it.tool.title : r.title;
      const going = r.status === "running";
      const conf = r.entry && !r.entry.error ? RE.confidenceOf(r.entry) : null;
      const mark = going ? h("span", { class: "spin", "aria-hidden": "true" })
        : RE.CONF[conf] ? RE.ladder(conf) : r.status === "bad" ? h("span", { class: "tl-run-x", "aria-hidden": "true" }, icon("x", 12)) : h("span", { class: "trail-none", "aria-hidden": "true" });
      const iso = new Date(r.started).toISOString();
      const words = going ? `running · ${seconds(Date.now() - r.started)}`
        : [RE.fmt.time(iso), r.said === "done" ? (RE.CONF[conf] ? RE.CONF[conf].word.toLowerCase() : conf || "done") : r.said,
          r.entry && r.entry.id ? "in What’s established" : ""].filter(Boolean).join(" · ");
      let act = null;
      if (going) {
        act = h("button", { class: "btn sm", type: "button", "data-act": "cancel", "aria-label": `Cancel the ${title} run` }, r.cancelled ? "Cancelling…" : "Cancel");
        if (r.cancelled) act.setAttribute("aria-disabled", "true");
        act.addEventListener("click", () => cancel(it));
      } else if (r.toFindings) {
        // its finding, open on the subject's page
        act = h("button", { class: "btn ghost sm", type: "button", "data-act": "open", "aria-label": `Open the ${title} result in the subject’s findings` }, "Open", icon("caret", 13));
        act.addEventListener("click", r.toFindings);
      } else if (it && r.block) {
        // a run that kept no finding: its result, under its form
        act = h("button", { class: "btn ghost sm", type: "button", "data-act": "open", "aria-label": `Show the ${title} result` }, "Show", icon("caret", 13));
        act.addEventListener("click", () => {
          select(it, { focus: "form" });
          if (r.block.el.isConnected) { r.block.el.scrollIntoView({ block: "nearest" }); const b = r.block.el.querySelector("button"); if (b) b.focus({ preventScroll: true }); }
        });
      }
      const row = h("div", { class: "run", "data-run": r.id }, mark,
        h("span", { class: "run-text" }, h("b", null, title), h("small", { title: !going && RE.CONF[conf] ? RE.confTitle(conf) : null }, words)),
        going ? h("span", { class: "pbar unknown", role: "presentation" }, h("i")) : h("span"), act);
      if (!going && r.toFindings) runOptions.set(row, () => [{ label: "Show in findings", run: r.toFindings }, ...(r.remove ? ["-", { label: "Remove this result", danger: true, run: r.remove }] : [])]);
      return row;
    }));
    if (had && had[0]) {
      const again = T.els.runsList.querySelector(`[data-run="${had[0]}"] [data-act="${had[1]}"]`) || T.els.runsList.querySelector(`[data-run="${had[0]}"] button`);
      if (again) again.focus({ preventScroll: true });
    }
    for (const r of mine) if (r.status === "running" && r.it) tick(r.it);
  }

  function parseError(result) {
    if (!result || !result.isError) return null;
    const text = (result.content || []).filter((c) => c && c.type === "text").map((c) => c.text).join("\n");
    try {
      const parsed = JSON.parse(text);
      if (parsed && parsed.error && typeof parsed.error === "object") return parsed.error;
    } catch { /* plain text error */ }
    return { code: "error", category: "unknown", message: text || "REA reported an error." };
  }
  // The same result view as a finding (RE.evidence.body), from the stored entry, or built from
  // the raw MCP result when no entry came back.
  function resultView(entry, result, run, err) {
    const ev = RE.evidence;
    if (ev && ev.body) {
      const e = entry || (ev.fromResult ? { ...ev.fromResult(run.tool, run.args, result), source: "tools" } : null);
      if (e) return ev.body(e, { slug: run.slug });
    }
    if (err) return h("pre", { class: "json" }, JSON.stringify(err, null, 2));
    const value = result.structuredContent !== undefined ? result.structuredContent : null;
    const text = (result.content || []).filter((c) => c && c.type === "text").map((c) => c.text).join("\n");
    return h("pre", { class: "json" }, value !== null ? JSON.stringify(value, null, 2) : text || JSON.stringify(result, null, 2));
  }

  // The subject's page with that finding open (its findings are fetched after the route; it opens once they are in).
  function showInFindings(slug, id) {
    RE.go(`#${encodeURIComponent(slug)}`);
    const started = Date.now();
    const look = () => {
      if (RE.evidence && RE.evidence.reveal && RE.evidence.reveal(id)) return;
      if (Date.now() - started < 4000) setTimeout(look, 150);
      else RE.toast && RE.toast("That result is not among the findings shown now.", { kind: "info" });
    };
    setTimeout(look, 50);
  }

  // ---------- the subject the tools run on ----------
  function syncSubject() {
    if (!T.ready || !T.els.picker) return;
    const list = subjects();
    const global = RE.state ? RE.state.slug : null;
    if (global !== T.lastGlobal) {
      T.lastGlobal = global;
      if (global && subjectOf(global)) T.slug = global;
    }
    if (!subjectOf(T.slug)) T.slug = (global && subjectOf(global) ? global : list[0] && list[0].slug) || null;

    const sig = list.map((s) => `${s.slug}\u0000${s.name}\u0000${s.kind}`).join("\u0001");
    const picker = T.els.picker;
    if (sig !== T.subjectsSig) {
      T.subjectsSig = sig;
      RE.put(picker, list.length
        ? list.map((s) => h("option", { value: s.slug }, s.name))
        : [h("option", { value: "" }, "No subjects yet")]);
    }
    picker.disabled = !list.length;
    picker.hidden = !list.length;
    T.els.addSubject.hidden = !!list.length;
    if (picker.value !== (T.slug || "")) picker.value = T.slug || "";
    if (T.formsSlug !== T.slug) {
      T.formsSlug = T.slug;
      for (const it of T.items.values()) if (it.built) { syncWhere(it); fillDefaults(it, false); }
      drawRuns();
    }
    const fitSig = (() => { const s = subjectOf(T.slug); return s ? `${s.slug}|${(s.fit || []).join(",")}|${(s.made_for || []).join(",")}|${s.name}` : ""; })();
    // another subject: its fitted list, the rest folded again
    if (T.fitSig !== fitSig) { T.fitSig = fitSig; T.alsoOpen = false; syncFit(); drawCats(); apply(); }
    syncSubjectState();
    loadHistory();
  }

  function setSubject(slug) {
    T.slug = slug;
    syncSubject();
  }

  function subjectState(s) {
    if (!s) return "Add a subject to run tools on it. You can browse every tool without one.";
    const eng = (s.engine && s.engine.state) || "stopped";
    const bits = [];
    if (eng === "running") bits.push(`On ${s.name}, its engine running.`);
    else if (eng === "starting") bits.push(`On ${s.name}, its engine starting…`);
    else if (eng === "crashed") bits.push(`On ${s.name}: its engine stopped with an error${s.engine.error ? ` (${s.engine.error})` : ""}. A run starts it again.`);
    else bits.push(`On ${s.name}: a run starts its engine.`);
    if (s.kind === "website") {
      const w = s.web && s.web.state;
      bits.push(w === "running" ? "Its observed browser is running." : "Web tools observe this site in a browser the studio controls, which loads it over the network.");
    } else if (s.exists === false) bits.push("The target file is not at its path now.");
    bits.push("The result is kept as a finding.");
    return bits.join(" ");
  }
  function syncSubjectState() {
    const s = subjectOf(T.slug);
    const chip = T.els.subjectChip;
    const eng = s ? (s.engine && s.engine.state) || "stopped" : "";
    const text = s ? "Runs on" : "No subject";
    if (chip.dataset.sig !== `${text}|${eng}`) {
      chip.dataset.sig = `${text}|${eng}`;
      RE.put(chip, h("i", { class: `dot${eng === "running" ? " ok" : eng === "starting" ? " busy" : eng === "crashed" ? " bad" : ""}`, "aria-hidden": "true" }), text);
      chip.className = `chip tl-on${eng === "running" ? " on" : ""}`;
      chip.title = s ? subjectState(s) : "";
    }
    for (const it of T.items.values()) if (it.built) syncWhere(it);
  }

  function syncWhere(it, flagIt) {
    if (!it.where) return;
    const s = subjectOf(T.slug);
    const text = subjectState(s);
    if (it.where.textContent !== text) RE.put(it.where, icon("folder", 14), h("span", null, text));
    it.where.classList.toggle("bad", !s && !!flagIt);
    // a tool the list leaves out for this subject says so, under its plain line (it can still run)
    const unfit = !!s && !fitsSubject(it.tool, s);
    const said = unfit ? `It doesn’t fit ${s.fit_name || "this subject"}: REA’s metadata ties it to other kinds of target, so the list leaves it out unless you Show all. You can still run it.` : "";
    if (it.unfitNote.textContent !== said) RE.put(it.unfitNote, unfit ? [icon("info", 15), h("span", null, said)] : []);
    it.unfitNote.hidden = !unfit;
  }

  // ---------- favourites and recent ----------
  function favourites() { const v = store(STORE.fav, []); return Array.isArray(v) ? v : []; }
  function recent() { const v = store(STORE.recent, []); return Array.isArray(v) ? v : []; }
  function syncStar(it) {
    const on = favourites().includes(it.tool.name);
    it.star.setAttribute("aria-pressed", String(on));
    it.star.title = on ? "Remove from favourites" : "Add to favourites";
    it.el.classList.toggle("fav", on);
    if (it.favBtn) { it.favBtn.setAttribute("aria-pressed", String(on)); it.favBtn.lastChild.textContent = on ? "Favourite" : "Favourite"; }
  }
  function toggleFavourite(it) {
    const list = favourites().filter((n) => n !== it.tool.name);
    const on = !favourites().includes(it.tool.name);
    if (on) list.unshift(it.tool.name);
    // In Favourites, un-starring hides the tool, star and all: focus moves to the next star first.
    let next = null;
    const hadFocus = it.el.contains(document.activeElement);
    if (T.view === "fav" && !on && hadFocus) {
      const shown = [...T.els.list.querySelectorAll(".tl-tool")].filter((el) => !el.hidden && el.offsetParent !== null);
      const i = shown.indexOf(it.el);
      const near = shown[i + 1] || shown[i - 1];
      next = near ? near.querySelector(".tl-star") : null;
    }
    save(STORE.fav, list);
    syncStar(it);
    drawCats();
    if (T.view === "fav") {
      apply(true);
      // (A hidden element can still be document.activeElement until the browser's next layout.)
      if (!on && it.el.hidden && hadFocus) {
        const target = next || T.els.empty.querySelector("button")
          || T.els.catList.querySelector('[data-view="fav"]');
        if (target) target.focus({ preventScroll: true });
      }
    }
    RE.announce && RE.announce(on ? `${it.tool.title} added to favourites.` : `${it.tool.title} removed from favourites.`, "polite");
  }
  function pushRecent(name) {
    const list = [name, ...recent().filter((n) => n !== name)].slice(0, RECENT_MAX);
    save(STORE.recent, list);
    drawCats();
    if (T.view === "recent") apply();
  }

  // ---------- search, views, filters ----------
  function terms() { return T.query.toLowerCase().split(/\s+/).filter(Boolean); }
  function matchesQuery(it, words) { return words.every((w) => it.hay.includes(w)); }
  function passesFilters(it) {
    if (T.filters.safe && isDestructive(it.tool)) return false;
    if (T.filters.closed && isOpenWorld(it.tool)) return false;
    return true;
  }
  function inView(it, view) {
    if (view === "all") return true;
    if (view === "fav") return favourites().includes(it.tool.name);
    if (view === "recent") return recent().includes(it.tool.name);
    return it.category === view;
  }

  function setQuery(text) {
    T.query = text;
    const has = !!text.trim();
    if (has && !T.searching) { T.searching = true; T.viewBeforeSearch = T.view; T.view = "all"; }
    if (!has && T.searching) { T.searching = false; T.view = T.viewBeforeSearch || T.view; }
    drawCats();
    apply(true);
  }

  function setView(view) {
    T.view = view;
    if (T.searching) T.viewBeforeSearch = view;
    save(STORE.view, view);
    drawCats();
    apply(true);
  }

  function drawCats() {
    const words = terms();
    const counted = (pred) => [...T.items.values()].filter((it) => pred(it) && passesFilters(it) && matchesQuery(it, words) && fitsNow(it)).length;
    const fitted = fitting();
    const groupRows = groupOrder().map((g) => [g.name, g.name, counted((it) => it.category === g.name)])
      .filter(([name, , n]) => !fitted || n > 0 || [...T.items.values()].some((it) => it.category === name && fitsNow(it)));
    // a group left out while the list is fitted: its view goes back to All tools
    if (fitted && T.groups.some((g) => g.name === T.view) && !groupRows.some(([v]) => v === T.view)) T.view = "all";
    const rows = [
      ["fav", "Favourites", counted((it) => inView(it, "fav"))],
      ["recent", "Recent", counted((it) => inView(it, "recent"))],
      ["all", fitted ? "All that fit" : "All tools", counted(() => true)],
      ...groupRows,
    ];
    const keepFocus = document.activeElement && T.els.catList.contains(document.activeElement) ? document.activeElement.dataset.view : null;
    RE.put(T.els.catList, rows.map(([view, label, n], i) => {
      const b = h("button", { class: "tl-cat", type: "button", "data-view": view, "aria-current": T.view === view ? "true" : null },
        h("span", { class: "tl-cat-name" }, label), h("span", { class: "tl-cat-n" }, h("span", { class: "sr-only" }, ", "), String(n),
          h("span", { class: "sr-only" }, n === 1 ? " tool" : " tools")));
      b.addEventListener("click", () => setView(view));
      return h("li", { class: i === 2 ? "tl-cat-sep" : null }, b);
    }));
    if (keepFocus) {
      const again = T.els.catList.querySelector(`[data-view="${CSS.escape(keepFocus)}"]`) || T.els.catList.querySelector('[data-view="all"]');
      if (again) again.focus();
    }
  }

  // Search results, best match first, ranked as the Ctrl+K palette ranks them (RE.matchScore).
  function searchOrder(words) {
    const query = T.query.trim().toLowerCase();
    return [...T.items.values()]
      .map((it, i) => ({ it, i, s: inView(it, T.view) && passesFilters(it) && fitsNow(it)
        ? RE.matchScore({ label: it.tool.title, name: it.tool.name, hay: it.hay }, words, query) : -1 }))
      .filter((x) => x.s >= 0)
      .sort((a, b) => a.s - b.s || a.i - b.i)
      .map((x) => x.it);
  }

  function apply(announce) {
    const words = terms();
    const view = T.view;
    let shown = 0;
    // Recent (by recency) and a search (by relevance) list their items in one box, in that order;
    // every other view keeps them in their groups. Moving a node blurs whatever inside it has
    // focus, so only move when the order changes, and put focus back after.
    const flat = view === "recent" ? recent().map((n) => T.items.get(n)).filter(Boolean)
      : T.query.trim() ? searchOrder(words) : null;
    const box = T.els.recentBox;
    const active = document.activeElement;
    if (flat) {
      const want = flat.map((it) => it.el);
      const have = [...box.children];
      if (want.length !== have.length || want.some((el, i) => el !== have[i])) box.append(...want);
    }
    // the rest in their groups: in the "All that fit" view, those made for the subject in the open tier, the others in
    // the folded one; elsewhere all in the open one
    const tiers = !flat && tiering();
    const s = subjectOf(T.slug);
    const keep = new Set((flat || []).map((it) => it.tool.name));
    const place = (container, items) => {
      const want = items.map((it) => it.el);
      const have = [...container.children];
      if (want.length !== have.length || want.some((el, i) => el !== have[i])) container.append(...want);
    };
    for (const g of T.groups) {
      const rest = g.items.filter((it) => !keep.has(it.tool.name));
      place(g.box, tiers ? rest.filter((it) => madeFor(it.tool, s)) : rest);
      place(g.alsoBox, tiers ? rest.filter((it) => !madeFor(it.tool, s)) : []);
    }
    if (active && active !== document.activeElement && document.contains(active)) active.focus({ preventScroll: true });
    let unfit = 0;   // tools the search and view would list that do not fit the subject
    for (const it of T.items.values()) {
      const wanted = inView(it, view) && passesFilters(it) && matchesQuery(it, words);
      const on = wanted && fitsNow(it);
      if (wanted && !on) unfit += 1;
      it.el.hidden = !on;
      if (on) shown += 1;
    }
    // a search (or Favourites, Recent) that matches tools the fit leaves out offers them, in all tools
    const offer = fitting() && unfit > 0 && (!!T.query.trim() || view === "fav" || view === "recent");
    T.els.moreFit.hidden = !offer;
    if (offer) {
      const n = `${unfit} more ${T.query.trim() ? "match" : "here"} in all tools`;
      if (T.els.moreFit.dataset.n !== n) {
        T.els.moreFit.dataset.n = n;
        const had = T.els.moreFit.contains(document.activeElement);
        RE.put(T.els.moreFit, h("button", { class: "btn sm ghost", type: "button", "data-act": "more-fit",
          title: "Turn on Show all: the tools that do not fit this subject are listed too", onclick: () => setShowAll(true) }, icon("down", 13), n));
        if (had) T.els.moreFit.querySelector("button").focus({ preventScroll: true });
      }
    } else T.els.moreFit.dataset.n = "";
    box.hidden = !flat;
    const shownIn = (container) => [...container.children].filter((el) => !el.hidden).length;
    let madeShown = 0, alsoShown = 0;
    for (const g of T.groups) {
      const open = shownIn(g.box), folded = tiers ? shownIn(g.alsoBox) : 0;
      g.el.hidden = !!flat || !open;
      g.alsoEl.hidden = !folded;
      madeShown += open;
      alsoShown += folded;
    }
    // the tiers' heads: "Made for this website" over the open tier, and the button that folds and unfolds the rest
    T.els.madeTitle.hidden = !tiers || !madeShown || !alsoShown;
    T.els.alsoHead.hidden = !tiers || !alsoShown;
    T.els.also.hidden = !tiers || !alsoShown || !T.alsoOpen;
    T.els.alsoBtn.setAttribute("aria-expanded", String(!!T.alsoOpen));
    if (tiers) {
      const name = `Made for ${(s && s.fit_name) || "this subject"}`;
      const [madeName, madeN] = T.els.madeTitle.children;
      if (madeName.textContent !== name) madeName.textContent = name;
      if (madeN.dataset.n !== String(madeShown)) {
        madeN.dataset.n = String(madeShown);
        RE.put(madeN, h("span", { class: "sr-only" }, ", "), String(madeShown), h("span", { class: "sr-only" }, madeShown === 1 ? " tool" : " tools"));
      }
      const alsoName = `Also works here (${alsoShown})`;
      const alsoLabel = T.els.alsoBtn.querySelector(".tl-tier-name");
      if (alsoLabel.textContent !== alsoName) alsoLabel.textContent = alsoName;
    }
    // A heading per group only where groups are mixed
    const single = view !== "all" && view !== "fav";
    for (const g of T.groups) g.el.classList.toggle("solo", single);

    const label = view === "all" ? (fitting() ? "All that fit" : "All tools") : view === "fav" ? "Favourites" : view === "recent" ? "Recent" : view;
    T.els.viewTitle.textContent = T.query.trim() ? `${label}: “${T.query.trim()}”` : label;
    const total = fitting() ? fittedCount() : T.items.size;
    T.els.count.textContent = shown === total ? `${shown} tool${shown === 1 ? "" : "s"}` : `${shown} of ${total}`;

    const emptyEl = T.els.empty;
    emptyEl.hidden = shown > 0;
    if (!shown) {
      const parts = [];
      if (view === "fav" && !favourites().length) parts.push(h("p", null, "No favourites yet. Use the star on any tool to keep it here."));
      else if (view === "recent" && !recent().length) parts.push(h("p", null, "Tools you run show up here, newest first."));
      else parts.push(h("p", null, "No tools match."));
      if (T.query.trim()) parts.push(h("button", { class: "btn sm", type: "button", onclick: () => { T.els.search.value = ""; setQuery(""); T.els.search.focus(); } }, "Clear the search"));
      if (T.filters.safe || T.filters.closed) parts.push(h("button", { class: "btn sm ghost", type: "button", onclick: clearFilters }, "Show hidden tools"));
      if (fitting() && unfit > 0) parts.push(h("button", { class: "btn sm ghost", type: "button", onclick: () => setShowAll(true) }, `Show the ${unfit} in all tools`));
      if (view !== "all") parts.push(h("button", { class: "btn sm ghost", type: "button", onclick: () => setView("all") }, "Show all tools"));
      RE.put(emptyEl, RE.tile("tools", "lg"), h("div", { class: "tl-empty-words" }, parts));
    }
    if (announce) announceSoon(shown ? `${shown} tool${shown === 1 ? "" : "s"} shown.` : "No tools match.");
  }

  function clearFilters() {
    T.filters = { safe: false, closed: false };
    save(STORE.filters, T.filters);
    for (const key of ["safe", "closed"]) { const cb = document.getElementById(`tlFilter-${key}`); if (cb) cb.checked = false; }
    drawCats();
    apply(true);
  }

  // ---------- keyboard ----------
  function visibleToggles() {
    return [...T.els.list.querySelectorAll(".tl-toggle")].filter((b) => b.offsetParent !== null);
  }
  function onListKey(e) {
    const t = e.target;
    if (!t.classList || !t.classList.contains("tl-toggle")) return;
    const all = visibleToggles();
    const i = all.indexOf(t);
    let j = -1;
    if (e.key === "ArrowDown") j = i + 1;
    else if (e.key === "ArrowUp") j = i - 1;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = all.length - 1;
    else return;
    e.preventDefault();
    if (j < 0) return void T.els.search.focus();
    if (all[j]) { all[j].focus(); all[j].scrollIntoView({ block: "nearest" }); }
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || !onToolsPage()) return;
    const a = document.activeElement;
    const typing = a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName));
    if (typing || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    T.els.search.focus();
    T.els.search.select();
  });

  // ---------- routes ----------
  function routeName() {
    const m = /^#~tools\/(.+)$/.exec(location.hash);
    if (!m) return null;
    try { return decodeURIComponent(m[1]); } catch { return null; }
  }
  function applyRoute() {
    const name = routeName();
    if (name && name !== T.routed) { T.routed = name; reveal(name); }
    if (!name) T.routed = null;
  }
  function reveal(name) {
    const it = T.items.get(name);
    if (!it) {
      RE.toast && RE.toast(`REA has no tool named ${name}.`, { kind: "bad" });
      history.replaceState(null, "", "#~tools");
      return;
    }
    if (it.el.hidden) {
      if (T.query) { T.els.search.value = ""; T.query = ""; T.searching = false; }
      if (!passesFilters(it)) clearFilters();

      T.view = inView(it, T.view) ? T.view : it.category;
      drawCats();
      apply();
    }
    // a tool in the folded tier: unfold it, so its row shows
    if (tiering() && !madeFor(it.tool, subjectOf(T.slug)) && !T.alsoOpen) { T.alsoOpen = true; apply(); }
    select(it, { route: false });
    // after the shell's own route focus: its row, or, for a tool the list leaves out (it does not fit the subject), its form
    setTimeout(() => {
      if (!it.el.hidden) {
        it.el.scrollIntoView({ block: "nearest" });
        it.toggle.focus({ preventScroll: true });
      } else {
        const title = it.body.querySelector(".tl-form-title");
        if (title) title.focus({ preventScroll: true });
      }
    }, 0);
  }

  function openTool(name) {
    const mark = `#~tools/${encodeURIComponent(name)}`;
    if (T.ready && (onToolsPage() || location.hash === mark)) {
      // Already here (or routed here): open it directly; pushState keeps Back working without re-routing.
      if (location.hash !== mark) history.pushState(null, "", mark);
      T.routed = name;
      reveal(name);
      return;
    }
    T.routed = null;
    RE.go(mark);
  }

  // ---------- live state ----------
  if (RE.on) {
    RE.on("state", () => {
      if (!T.ready) return;
      syncSubject();
      for (const it of T.items.values()) if (it.running) tick(it);
    });
    // The shell builds this page once; coming back to it follows the subject open now.
    RE.on("route", (r) => { if (T.ready && r && r.page === "tools") syncSubject(); });
  }

  RE.tools = { render, openTool, setOpen };
})();
