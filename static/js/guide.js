/* The Guide (RE.guide): how to use the studio and REA, from /api/guide (app/guide.py). Three blocks, in the case's own
   look: Lessons (a few sentences each, with a picture from the demo that follows the theme and opens larger), What to ask
   (recipes for a website and an Android app: what to ask Claude, the REA tools it runs, what to look at; each can be asked
   on a subject of that kind, and each tool opens on the Tools page), and The words it uses (each term in plain words,
   with REA's own word). Route: #~guide, and #~guide/<lessons|recipes|words> to a block.

   RE.guide.render(container, anchor)
*/
(() => {
  "use strict";
  const RE = (window.RE = window.RE || {});
  const h = (...args) => RE.h(...args);
  const icon = (name, size) => RE.icon(name, size);

  let data = null;
  let built = null;   // { root, blocks: {lessons, recipes, words} }

  // A block of the page: its sticker in a tile, its title and line, as the subject's case draws its blocks.
  function block(key, art, title, line, ...body) {
    const titleId = `guide-${key}-title`;
    return h("section", { class: "block guide-block", id: `guide-${key}`, "aria-labelledby": titleId },
      h("div", { class: "block-head" }, RE.tile(art), h("div", { class: "grow block-titles" },
        h("h2", { id: titleId, tabindex: "-1" }, title), h("small", { class: "block-line" }, line))),
      body);
  }

  // A lesson's picture in the current theme (both are in the page; the theme shows one), as a button that shows it larger.
  function picture(shot, alt) {
    const frame = h("button", { class: "shot-frame", type: "button", "aria-label": `${alt}. Show it larger` },
      h("img", { class: "when-light", src: shot.light, alt: "", loading: "lazy", width: 960, height: 520 }),
      h("img", { class: "when-dark", src: shot.dark, alt: "", loading: "lazy", width: 960, height: 520 }));
    frame.addEventListener("click", () => {
      const done = h("button", { class: "btn", type: "button" }, "Close");
      const d = RE.dialog.open({ title: alt, className: "shot-modal", wide: true, art: "guide", actions: [done],
        body: h("div", { class: "shot-big" }, h("img", { class: "when-light", src: shot.light, alt }), h("img", { class: "when-dark", src: shot.dark, alt })) });
      done.addEventListener("click", () => d.close());
    });
    return frame;
  }

  function lessonsBlock() {
    return block("lessons", "guide", "Lessons", `${data.lessons.length} short lessons, a minute or two each`,
      h("ol", { class: "lessons" }, data.lessons.map((l, i) => h("li", { class: "lesson", "data-lesson": l.id },
        l.shot ? picture(l.shot, l.alt) : null,
        h("div", { class: "lesson-words" },
          h("h3", null, h("span", { class: "lesson-n", "aria-hidden": "true" }, String(i + 1)), l.title),
          l.words.map((w) => h("p", null, w)),
          l.href ? h("div", { class: "lesson-foot" }, h("button", { class: "btn sm", type: "button", onclick: () => RE.go(l.href) },
            `Open ${l.button}`, icon("caret", 13))) : null)))));
  }

  // A subject a recipe can be asked on: the open one when it is of that kind, else the first such.
  function subjectFor(group) {
    const list = (RE.state && RE.state.subjects) || [];
    // a website for the website's recipes; an APK (an app bundle whose file says Android) for the app's
    const ok = (s) => !!s && (group.kind === "website" ? s.kind === "website"
      : s.kind === "archive" && Array.isArray(s.fit) && s.fit.length === 2 && s.fit[1] === "archive/android");
    const open = list.find((s) => s.slug === RE.state.slug);
    return ok(open) ? open : list.find(ok) || null;
  }

  function recipe(r, group) {
    const tools = h("ul", { class: "recipe-tools", "aria-label": "What it runs" }, r.tools.map((t) => h("li", null,
      h("button", { class: "chip-btn", type: "button", title: `${t.plain || t.title}\nREA’s name: ${t.name}\nOpens it on the Tools page`,
        "aria-label": `${t.title}: open it on the Tools page`, onclick: () => (RE.tools && RE.tools.openTool ? RE.tools.openTool(t.name) : RE.go(`~tools/${encodeURIComponent(t.name)}`)) },
        icon("tools", 12), t.title))));
    const on = subjectFor(group);
    const ask = on && RE.shell && RE.shell.askOn
      ? h("button", { class: "btn sm", type: "button", title: `Puts the question in the Ask box of ${on.name}; you send it`,
        onclick: () => RE.shell.askOn(on.slug, r.ask) }, icon("sparkle", 13), `Ask about ${on.name}`) : null;
    return h("li", { class: "recipe" },
      h("h4", null, r.question),
      h("div", { class: "recipe-part" }, h("span", { class: "recipe-label" }, "Ask Claude"),
        h("p", { class: "recipe-ask" }, h("q", null, r.ask)), h("div", { class: "recipe-acts" }, ask, RE.copyButton(r.ask, "Copy the question"))),
      h("div", { class: "recipe-part" }, h("span", { class: "recipe-label" }, "What it runs"), tools),
      h("div", { class: "recipe-part" }, h("span", { class: "recipe-label" }, "What to look at"), h("p", null, r.look)),
      RE.rawDetails([["REA’s names", r.tools.map((t) => t.name).join(", ")]], { summary: "Details: REA’s names for these tools" }));
  }

  function recipesBlock() {
    return block("recipes", "chat", "What to ask", "What to ask Claude about a website or an Android app, the tools it runs, and what to look at",
      h("div", { class: "recipe-cols" }, data.recipes.map((g) => h("div", { class: "recipe-col", "data-kind": g.kind },
        h("h3", { class: "recipe-head" }, RE.tile(g.kind === "website" ? "website" : "archive"), h("span", null, g.heading)),
        h("ul", { class: "recipes" }, g.recipes.map((r) => recipe(r, g)))))));
  }

  function wordsBlock() {
    return block("words", "findings", "The words it uses", `${data.glossary.length} terms, each with REA’s own word`,
      h("dl", { class: "glossary" }, data.glossary.map((g) => h("div", { class: "gloss" },
        h("dt", null, g.term), h("dd", null, g.means, " ", h("span", { class: "gloss-rea" },
          /^the studio/.test(g.rea) ? `(${g.rea})` : ["REA: ", h("code", null, g.rea)]))))));
  }

  function jump(to) {
    const el = built && built.blocks[to];
    if (!el) return;
    el.scrollIntoView({ block: "start" });
    const heading = el.querySelector("h2");
    if (heading) heading.focus({ preventScroll: true });
  }

  async function render(container, anchor) {
    if (!data) {
      RE.put(container, h("p", { class: "lede guide-loading", role: "status" }, "Loading the Guide…"));
      const reply = await RE.api("/api/guide");
      if (!reply || reply.error || !Array.isArray(reply.lessons)) {
        RE.put(container, h("p", { class: "lede guide-loading" }, (reply && reply.error) || "The Guide could not be read. Reload the window to try again."));
        return;
      }
      data = reply;
    }
    if (!built || !container.contains(built.root)) {
      const lessons = lessonsBlock(), recipes = recipesBlock(), words = wordsBlock();
      const nav = h("nav", { class: "guide-jump", "aria-label": "On this page" },
        [["lessons", "Lessons"], ["recipes", "What to ask"], ["words", "The words it uses"]].map(([key, label]) =>
          h("button", { class: "btn sm ghost", type: "button", onclick: () => jump(key) }, label)));
      const root = h("div", { class: "guide" }, nav, lessons, recipes, words);
      built = { root, blocks: { lessons, recipes, words } };
      RE.put(container, root);
    } else {
      // the subjects may have changed: the recipes' Ask buttons follow them
      const fresh = recipesBlock();
      built.blocks.recipes.replaceWith(fresh);
      built.blocks.recipes = fresh;
    }
    if (anchor) setTimeout(() => jump(anchor), 0);
  }

  RE.guide = { render };
})();
