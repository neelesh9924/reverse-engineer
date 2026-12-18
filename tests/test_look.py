"""Reverse Engineer's own look (static/app.css and css/; the owner's word on its sample, 17 Dec 2026: "Build it"), read
from its files and asked of its server, so it runs wherever the tests do (no browser): the page names its studio and
loads its own look, never the studios' shared stylesheet (kept here byte for byte as the six studios' one copy); every
colour is plain hex in one table, the same names in both themes; the words read at AA and the marks at 3:1 in both
themes; a finding's confidence keeps its three colours and red stays for what is against it; every sticker the page asks
for is in static/art and every one there is used; a sticker sits in its tile, flat, taking no pointer; the Tools page
and Settings share one head; the type keeps its scale; no decorative motion runs on past five seconds (WCAG 2.2.2): only
a status (a busy dot, a spinner) runs as long as its work; the fonts come with their licence; and the server sends the
stickers, the fonts and the shared script as what they are."""
import re
import tempfile
import unittest
from pathlib import Path

import support

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "static"
OWN_SHEETS = sorted(p for p in list(STATIC.glob("*.css")) + list((STATIC / "css").glob("*.css")) if p.name not in ("brand.css", "attach.css"))
HEX = re.compile(r"#[0-9a-f]{6}([0-9a-f]{2})?")


def tokens(css, selector):
    """The custom properties set by every rule with exactly this selector."""
    found = {}
    for body in re.findall(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", css):
        found.update((name, value.strip()) for name, value in re.findall(r"(--[\w-]+):\s*([^;]+);", body))
    return found


def rules(css, wanted):
    """(selector, body) of every rule whose selector is wanted, comments left out."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(selector.strip(), body) for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if wanted(selector.strip())]


def everywhere(css):
    """The stylesheet without its @media, @container and @supports blocks: the rules that hold at every width."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, at = [], 0
    nested = re.compile(r"@(media|container|supports)[^{]*\{")
    while True:
        m = nested.search(css, at)
        if not m:
            out.append(css[at:])
            return "".join(out)
        out.append(css[at:m.start()])
        depth, j = 1, m.end()
        while j < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[j], 0)
            j += 1
        at = j


def luminance(colour):
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one, other):
    lighter, darker = sorted((luminance(one), luminance(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def top_level_parts(value):
    """An animation shorthand's comma-separated animations (commas inside cubic-bezier(...) are not separators)."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(value):
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            parts.append(value[start:i])
            start = i + 1
    return parts + [value[start:]]


def seconds(token):
    return float(token[:-2]) / 1000 if token.endswith("ms") else float(token[:-1])


def themes(css):
    """{"light": colours, "dark": colours}: the colour tokens of app.css's two tables, each var() alias resolved."""
    light = tokens(css, ":root")
    dark = {**light, **tokens(css, ':root[data-theme="dark"]')}
    out = {}
    for name, table in (("light", light), ("dark", dark)):
        resolved = {}
        for key, value in table.items():
            seen = value
            for _ in range(5):
                m = re.fullmatch(r"var\((--[\w-]+)\)", seen)
                if not m:
                    break
                seen = table.get(m.group(1), seen)
            resolved[key] = seen
        out[name] = {key: value for key, value in resolved.items() if HEX.fullmatch(value)}
    return out


# The pairs that carry words (4.5:1) and the marks, rings and a field's edge (3:1), as the sample's own checker had them.
GROUNDS = ["app", "panel", "card", "chip", "tile", "hover-card", "well", "code"]
WORDS = [(fg, bg) for fg in ("ink", "ink-2", "muted") for bg in GROUNDS + ["accent-tint"]]
WORDS += [("accent-ink", bg) for bg in ("card", "panel", "app", "accent-tint", "accent-tint-2", "hover-card", "chip", "well")]
WORDS += [("on-accent", "accent-fill"), ("on-accent", "accent-fill-top"), ("on-accent", "accent-fill-hover"), ("on-nav", "nav-on"), ("on-nav-2", "nav-on")]
for _state in ("obs", "der", "inf", "bad", "off"):
    WORDS += [(f"{_state}-ink", f"{_state}-tint"), (f"{_state}-ink", "card"), (f"{_state}-ink", "code"), (f"{_state}-ink", "well")]
WORDS += [("warn-ink", "warn-tint"), ("accent-ink", "accent-tint-2"), ("on-toast", "toast"), ("ink", "field"), ("muted", "field")]
MARKS = [(mark, bg) for mark in ("accent", "obs", "der", "inf", "bad", "off", "edge", "live") for bg in ("card", "panel", "app", "well")]
MARKS += [("edge", "field"), ("accent", "field"), ("on-toast-ok", "toast"), ("on-toast-bad", "toast")]


class LookFilesTest(unittest.TestCase):
    def setUp(self):
        self.app = (STATIC / "app.css").read_text(encoding="utf-8")
        self.base = everywhere(self.app)
        self.sheets = {p.name: p.read_text(encoding="utf-8") for p in OWN_SHEETS}

    def test_the_page_names_its_studio_and_loads_its_own_look(self):
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en" data-choice="auto" data-studio="reverse">', page)
        loaded = re.findall(r'<link rel="stylesheet" href="([^"]+)">', page)
        self.assertEqual(loaded, ["/static/app.css", "/static/css/render.css", "/static/css/tools.css", "/static/css/panels.css", "/static/attach.css"])
        # the studios' shared stylesheet stays here as their one copy, but this page no longer loads it
        self.assertTrue((STATIC / "brand.css").is_file())
        self.assertNotIn("brand.css", page)
        self.assertIn('<link rel="preload" href="/static/fonts/plus-jakarta-sans-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>', page)
        # its own layout: not the shared look's pull-out menu or its panes that scroll
        self.assertEqual([word for word in ("data-narrow", "data-scroll") if word in page], [])

    def test_every_colour_is_plain_hex_in_one_table_the_same_names_in_both_themes(self):
        light = tokens(self.app, ":root")
        dark = tokens(self.app, ':root[data-theme="dark"]')
        colours = {name for name, value in light.items() if HEX.fullmatch(value)}
        self.assertGreaterEqual(len(colours), 50)
        self.assertEqual(sorted(name for name in colours if name not in dark), [], "a colour without its dark one")
        self.assertEqual(sorted(name for name, value in dark.items() if not HEX.fullmatch(value) and not value.startswith(("0 ", "inset"))), [],
                         "a dark colour that is not plain hex")
        # the names the shared attachments and forms read are aliases of these, never colours of their own
        for alias in ("--surface", "--surface-2", "--text", "--text-2", "--accent-soft", "--focus"):
            self.assertRegex(light.get(alias, ""), r"^var\(--[\w-]+\)$", alias)
        # no other stylesheet of the page sets a colour of its own: they read this table
        for name, css in self.sheets.items():
            if name == "app.css":
                continue
            self.assertEqual(re.findall(r"[{;]\s*(--[\w-]+)\s*:", re.sub(r"/\*.*?\*/", "", css, flags=re.S)), [], f"{name} sets a token")

    def low_pairs(self, pairs, least):
        low = []
        for theme, table in themes(self.app).items():
            for ink, ground in pairs:
                self.assertIn(f"--{ink}", table, f"{theme}: --{ink}")
                self.assertIn(f"--{ground}", table, f"{theme}: --{ground}")
                ratio = contrast(table[f"--{ink}"][:7], table[f"--{ground}"][:7])
                if ratio < least:
                    low.append(f"{theme} --{ink} on --{ground}: {ratio:.2f}")
        return low

    def test_the_words_read_at_aa_in_both_themes(self):
        """Words at 4.5:1 or more (WCAG 1.4.3), in both themes, for every pair the look sets words in: the words and the
        small grey ones on every ground, the accent's words, white on the main action and where you are, each confidence's
        and each state's words on its tint, a toast's."""
        self.assertEqual(self.low_pairs(WORDS, 4.5), [])

    def test_the_marks_dots_and_a_fields_edge_read_at_three_to_one_in_both_themes(self):
        """A mark (the focus ring, a confidence's bars, a status dot, a ring that says off) and a field's edge at 3:1 or more
        (WCAG 1.4.11) on every ground they sit on, in both themes."""
        self.assertEqual(self.low_pairs(MARKS, 3), [])
        dots = dict(rules(self.base, lambda s: s.startswith(".dot")))
        self.assertIn("var(--live)", dots[".dot.ok"])
        self.assertIn("var(--accent)", dots[".dot.busy"])
        self.assertIn("var(--bad)", dots[".dot.bad"])
        self.assertIn("var(--off)", dots[".dot"])

    def test_a_findings_confidence_keeps_its_colours_and_red_stays_for_what_is_against_it(self):
        """The accent is amber; observed green, derived blue, inferred violet, each its ladder's shape (three bars, two, one);
        red (--bad) only on text from the target, blocked, contradicted, failed and Delete, never on a severity or a step."""
        light = tokens(self.app, ":root")
        dark = tokens(self.app, ':root[data-theme="dark"]')
        self.assertEqual((light["--accent"], dark["--accent"]), ("#b4530a", "#f2a14a"))
        self.assertEqual([light[f"--{k}"] for k in ("obs", "der", "inf", "bad")], ["#15803d", "#2563eb", "#7c3aed", "#be2b2b"])
        bars = dict(rules(self.base, lambda s: s.startswith(".ladder")))
        self.assertIn("var(--obs)", bars[".ladder.obs b"])
        self.assertIn("var(--der)", bars[".ladder.der b:nth-child(-n+2)"])
        self.assertIn("var(--inf)", bars[".ladder.inf b:nth-child(1)"])
        self.assertEqual([bars[f".ladder b:nth-child({n})"].strip() for n in (1, 2, 3)], ["height: 6px;", "height: 10px;", "height: 14px;"])
        reds = [s for name, css in self.sheets.items() for s, body in rules(css, lambda s: True) if re.search(r"var\(--bad(-ink|-tint)?\)", body)]
        stray = [s for s in reds if re.search(r"\.sev\b|\.trail-row\b|\.st\.open\b|\.st\.investigating\b|\.st\.resolved\b|\.conf\b|\.g-open\b", s)]
        self.assertEqual(stray, [], "red on something that is not against a finding")

    def test_every_sticker_asked_for_is_there_and_every_one_there_is_used(self):
        scripts = "".join(p.read_text(encoding="utf-8") for p in sorted(STATIC.rglob("*.js")) if p.name != "brand.js")
        asked = set(re.findall(r"\b(?:art|tile)(?:\(|:\s*)\"([a-z]+)\"", scripts))
        here = {p.stem for p in (STATIC / "art").glob("*.webp")}
        self.assertGreaterEqual(len(asked), 8)   # art("name"), tile("name"), and a dialog's or a kind's art: "name"
        self.assertEqual(sorted(asked - here), [], "asked for, but not in static/art")
        # ...and every one there is named by a script (some through a table: a kind's)
        self.assertEqual(sorted(name for name in here if f'"{name}"' not in scripts), [], "in static/art, but never shown")
        self.assertEqual(len(here), 13)   # the twelve of the case, and the Guide's (a map and compass, LinkedIn Studio's own)

    def test_a_sticker_sits_flat_in_its_tile_and_takes_no_pointer(self):
        """A sticker never covers anything and never tilts: it takes no pointer, no rule turns it or pushes it out of its
        place (no negative offset or margin), and in each tile it is drawn smaller than the tile itself."""
        sticker = dict(rules(self.base, lambda s: s == ".sticker"))[".sticker"]
        self.assertIn("pointer-events: none", sticker)
        placed = [(s, body) for css in self.sheets.values() for s, body in rules(everywhere(css), lambda s: "sticker" in s or re.search(r"\.(tile|head-tile|modal-tile)\b", s))]
        self.assertGreaterEqual(len(placed), 8)
        self.assertEqual([s for s, body in placed if re.search(r"rotate|skew|filter:", body)], [], "a sticker or tile that tilts or glows")
        self.assertEqual([s for s, body in placed if re.search(r"(?<![-\w])(top|bottom|left|right|margin(-\w+)?)\s*:[^;]*-\d", body)], [])
        sizes = {s: body for s, body in placed}

        def px(selector, prop="width"):
            m = re.search(prop + r":\s*([\d.]+)px", sizes[selector])
            return float(m.group(1))

        for tile, sticker_rule in ((".tile", ".tile .sticker"), (".tile.lg", ".tile.lg .sticker"), (".head > .head-tile", ".head > .head-tile .sticker"),
                                   (".kind .tile", ".kind .tile .sticker"), (".modal-tile", ".modal-tile .sticker")):
            self.assertLess(px(sticker_rule), px(tile), f"{sticker_rule} is not inside {tile}")

    def test_the_tools_page_and_settings_share_one_head(self):
        """A page's head is one definition (.head): the Tools page and Settings take it as a subject's page does, so the
        two never drift apart; nothing shapes one page's head without the other's."""
        heads = [s for css in self.sheets.values() for s, _ in rules(css, lambda s: re.search(r"on-(tools|settings)", s) and re.search(r"head|title|t1|t2|tile", s))]
        self.assertEqual(heads, [])
        head = dict(rules(self.base, lambda s: s in (".head", ".head h1", ".head.head-page .t2")))
        self.assertIn("grid-template-columns: 48px", head[".head"])
        self.assertIn("font-size: 24px", head[".head h1"])

    def test_the_type_keeps_its_scale(self):
        """Sized for the owner's window (1536 × 830 at Windows' 125%; the owner, 15 Dec 2026: "wtf is this font scale?"):
        words 14 px, page titles 24, buttons and fields 36 px tall (30 small), chips 24, tags 20; no rule sets words under 11 px
        or over 30."""
        css = "\n".join(self.sheets.values())
        found = dict(rules(self.base, lambda s: s in ("body", ".head h1", ".btn", ".btn.sm, .btn.small", ".input", ".chip", ".tag", ".first-top h1")))
        self.assertIn("500 14px/1.45 var(--font)", found["body"])
        self.assertIn("font-size: 24px", found[".head h1"])
        self.assertIn("font-size: 24px", found[".first-top h1"])
        self.assertIn("height: 36px", found[".btn"])
        self.assertIn("font: 650 14px/1 var(--font)", found[".btn"])
        self.assertIn("height: 30px", found[".btn.sm, .btn.small"])
        self.assertIn("height: 36px", found[".input"])
        self.assertIn("height: 24px", found[".chip"])
        self.assertIn("height: 20px", found[".tag"])
        sizes = [float(n) for n in re.findall(r"font(?:-size)?:[^;]*?\b(\d+(?:\.\d+)?)px", re.sub(r"/\*.*?\*/", "", css, flags=re.S))]
        self.assertTrue(sizes)
        self.assertEqual([n for n in sizes if n < 10.5 or n > 30], [], "words under 11 px or over 30 px")

    def test_no_decorative_motion_runs_on_past_five_seconds(self):
        too_long = []
        for path in OWN_SHEETS:
            css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
            for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
                if "animation-timeline" in body:
                    continue   # driven by the reader's scroll
                for value in re.findall(r"(?<![-\w])animation:\s*([^;]+)", body):
                    for part in top_level_parts(value.replace("!important", "")):
                        words = re.sub(r"\w[\w-]*\([^)]*\)", "", part).split()
                        if not words or words == ["none"]:
                            continue
                        times = [seconds(w) for w in words if re.fullmatch(r"[\d.]+m?s", w)]
                        counts = [w for w in words if w == "infinite" or re.fullmatch(r"\d+(\.\d+)?", w)]
                        name = next((w for w in words if w not in counts and not re.fullmatch(r"[\d.]+m?s", w)
                                     and w not in ("linear", "ease", "ease-in", "ease-out", "ease-in-out", "both", "forwards", "backwards",
                                                   "alternate", "reverse", "normal", "running", "paused")), "")
                        if name in ("pulse", "spin", "re-spin", "tl-pulse"):
                            continue   # a status: a busy dot, a button at work, a tool running; each runs as long as its work
                        if "infinite" in counts:
                            too_long.append(f"{path.name}: {selector.strip()}: {name} endless")
                            continue
                        duration, delay = (times + [0, 0])[:2]
                        total = delay + duration * (float(counts[0]) if counts else 1)
                        if total > 5:
                            too_long.append(f"{path.name}: {selector.strip()}: {name} {total:g} s")
        self.assertEqual(too_long, [])

    def test_the_fonts_come_with_their_licence_and_the_notice_names_them(self):
        fonts = sorted(p.name for p in (STATIC / "fonts").iterdir())
        self.assertEqual([name for name in fonts if name.endswith(".woff2")],
                         ["bricolage-grotesque-latin-ext-wght-normal.woff2", "bricolage-grotesque-latin-wght-normal.woff2", "caveat-latin-wght-normal.woff2",
                          "plus-jakarta-sans-latin-ext-wght-normal.woff2", "plus-jakarta-sans-latin-wght-normal.woff2"])
        self.assertEqual([name for name in fonts if name.endswith(".txt")], ["bricolage-grotesque-OFL.txt", "caveat-OFL.txt", "plus-jakarta-sans-OFL.txt"])
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", (STATIC / "fonts" / "plus-jakarta-sans-OFL.txt").read_text(encoding="utf-8"))
        notice = (REPO / "NOTICE.md").read_text(encoding="utf-8")
        for word in ("Plus Jakarta Sans", "static/fonts/plus-jakarta-sans-OFL.txt", "Bricolage Grotesque", "Caveat", "SIL Open Font License",
                     "static/fonts/bricolage-grotesque-OFL.txt", "static/fonts/caveat-OFL.txt"):
            self.assertIn(word, notice)
        # the page's face is Plus Jakarta Sans, from this PC's files
        self.assertIn('src: url("fonts/plus-jakarta-sans-latin-wght-normal.woff2")', self.app)
        self.assertRegex(dict(rules(self.base, lambda s: s == ":root"))[":root"], r'--font: "Plus Jakarta Sans"')
        # nothing of the look is fetched from anywhere else: no address in a stylesheet or the shared script but its own files
        for path in OWN_SHEETS + [STATIC / "brand.css", STATIC / "brand.js"]:
            self.assertEqual(re.findall(r"https?://(?!www\.w3\.org/2000/svg)[^\s\"')]+", path.read_text(encoding="utf-8")), [], path.name)


class LookServedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.httpd, self.client = support.start_server(Path(self.tmp.name))

    def tearDown(self):
        support.stop_server(self.httpd)
        self.tmp.cleanup()

    def test_the_server_sends_the_stickers_the_fonts_and_the_looks_script_as_what_they_are(self):
        sent = {}
        for path in ("/static/art/subject.webp", "/static/fonts/plus-jakarta-sans-latin-wght-normal.woff2", "/static/app.css", "/static/brand.js"):
            status, headers, body = self.client.fetch(path)
            sent[path] = (status, headers.get("Content-Type"), len(body) > 500)
        self.assertEqual(sent, {
            "/static/art/subject.webp": (200, "image/webp", True),
            "/static/fonts/plus-jakarta-sans-latin-wght-normal.woff2": (200, "font/woff2", True),
            "/static/app.css": (200, "text/css; charset=utf-8", True),
            "/static/brand.js": (200, "text/javascript; charset=utf-8", True),
        })


if __name__ == "__main__":
    unittest.main()
