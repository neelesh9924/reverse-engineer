"""The studios' shared look on Reverse Engineer's page (static/brand.css, static/brand.js, docs/the-look.md), read from
its files and asked of its server, so it runs wherever the tests do (no browser): the page names its studio and loads
the shared look first; the page's own styles leave every shared colour to it, and the colours that are the studio's own
read on the grounds they sit on; every sticker the page asks for is in static/art, and every one there is used; a
sticker keeps to its band; the Tools page and Settings share one tall top; no decorative motion runs on past five
seconds (WCAG 2.2.2): only the busy pulse and spin, a status, run as long as their work, and motion the reader drives
with the scroll is the reader's own; the fonts come with their licence; and the server sends the stickers, the fonts
and the look's script as what they are."""
import re
import tempfile
import unittest
from pathlib import Path

import support

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "static"
OWN_SHEETS = sorted(p for p in list(STATIC.glob("*.css")) + list((STATIC / "css").glob("*.css")) if p.name != "brand.css")
HEX = re.compile(r"#[0-9a-f]{6}")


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


class LookFilesTest(unittest.TestCase):
    def setUp(self):
        self.brand = (STATIC / "brand.css").read_text(encoding="utf-8")
        self.app = (STATIC / "app.css").read_text(encoding="utf-8")

    def test_the_page_names_its_studio_and_loads_the_shared_look_first(self):
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en" data-choice="auto" data-studio="reverse">', page)
        self.assertLess(page.index('href="/static/brand.css"'), page.index('href="/static/app.css"'))
        # its own one-column layout, not the shared look's pull-out menu or its panes that scroll
        self.assertEqual([word for word in ("data-narrow", "data-scroll") if word in page], [])

    def test_the_pages_own_styles_leave_the_shared_colours_to_the_shared_look(self):
        every = tokens(self.brand, ':root[data-studio="reverse"]')   # the studio's amber, the colours made from it, and its edge
        dark = tokens(self.brand, ':root[data-theme="dark"][data-studio="reverse"]')
        light = {name: value for name, value in every.items() if name in dark}
        self.assertGreaterEqual(len(dark), 25)
        self.assertEqual(sorted(light), sorted(dark))
        colours = [light, dark, {name: every.get(name, "") for name in ("--brand", "--accent-dark", "--ground")}]
        self.assertEqual([name for table in colours for name, value in table.items() if not HEX.fullmatch(value)], [], "a colour that is not plain hex")
        shared = set(every) | set(tokens(self.brand, ":root"))
        set_again = {p.name: sorted(name for name in shared if re.search(re.escape(name) + r"\s*:", p.read_text(encoding="utf-8")))
                     for p in OWN_SHEETS}
        # the page's own width for the menu is its own to set; every colour, shadow, corner and face is the shared look's
        self.assertEqual({name: [t for t in found if t != "--sidebar-w"] for name, found in set_again.items()}, {p.name: [] for p in OWN_SHEETS})

    def test_the_studios_own_colours_read_on_the_grounds_they_sit_on(self):
        """A status dot is not text: 3:1 or more (WCAG 1.4.11) on the page's grounds in both themes, and on the menu's."""
        low = []
        for theme, selector, own in (("light", ':root[data-studio="reverse"]', ":root"),
                                     ("dark", ':root[data-theme="dark"][data-studio="reverse"]', ':root[data-theme="dark"]')):
            ground = tokens(self.brand, selector)
            mine = tokens(self.app, own)
            for dot in ("--ok-dot", "--bad-dot"):
                self.assertRegex(mine.get(dot, ""), HEX, f"{theme} {dot}")
                for name in ("--bg", "--surface", "--surface-2", "--surface-3"):
                    ratio = contrast(mine[dot], ground[name])
                    if ratio < 3:
                        low.append(f"{theme} {dot} on {name}: {ratio:.2f}")
        menu = tokens(self.brand, ':root[data-studio="reverse"]')
        dots = rules(self.app, lambda s: s.startswith(".sidebar .dot."))
        self.assertEqual(sorted(s for s, _ in dots), [".sidebar .dot.bad", ".sidebar .dot.busy", ".sidebar .dot.ok", ".sidebar .dot.warn"])
        for selector, body in dots:
            value = re.search(r"background:\s*([^;]+);", body).group(1).strip()
            colour = menu[value[4:-1]] if value.startswith("var(") else value
            for name in ("--menu", "--menu-2"):
                ratio = contrast(colour, menu[name])
                if ratio < 3:
                    low.append(f"{selector} on {name}: {ratio:.2f}")
        self.assertEqual(low, [])

    def test_the_pairs_this_studio_sets_words_in_read_at_aa_in_both_themes(self):
        """Words at 4.5:1 or more and a field's edge at 3:1 or more (WCAG 1.4.3, 1.4.11), for the pairs this studio's own
        styles use: the small grey words on every ground they sit on, a chip's and a note's words on their tints, the
        bar's and the menu's words on their grounds."""
        words = [("--text-3", ground) for ground in ("--bg", "--surface", "--surface-2", "--accent-soft", "--warn-soft")]
        words += [("--text-2", ground) for ground in ("--bg", "--surface", "--surface-2", "--surface-3", "--accent-soft")]
        words += [("--text", "--surface-2"), ("--on-accent", "--accent"), ("--accent-ink", "--accent-soft"), ("--accent-ink", "--accent-soft-2"),
                  ("--ok", "--ok-soft"), ("--warn-ink", "--warn-soft"), ("--bad", "--bad-soft"), ("--on-flood", "--flood"),
                  ("--on-flood-2", "--flood"), ("--on-menu", "--menu"), ("--on-menu-2", "--menu")]
        edges = [("--field-border", ground) for ground in ("--bg", "--surface", "--surface-2")]
        low = []
        for theme, selectors in (("light", (":root", ':root[data-studio="reverse"]')),
                                 ("dark", (":root", ':root[data-studio="reverse"]', ':root[data-theme="dark"]',
                                           ':root[data-theme="dark"][data-studio="reverse"]'))):
            table = {}
            for selector in selectors:
                table.update(tokens(self.brand, selector))
            for pairs, least in ((words, 4.5), (edges, 3)):
                for ink, ground in pairs:
                    ratio = contrast(table[ink], table[ground])
                    if ratio < least:
                        low.append(f"{theme} {ink} on {ground}: {ratio:.2f}")
        self.assertEqual(low, [])

    def test_every_sticker_asked_for_is_there_and_every_one_there_is_used(self):
        scripts = "".join(p.read_text(encoding="utf-8") for p in sorted(STATIC.rglob("*.js")) if p.name != "brand.js")
        asked = set(re.findall(r"\bart(?:\(|:\s*)\"([a-z]+)\"", scripts))
        here = {p.stem for p in (STATIC / "art").glob("*.webp")}
        self.assertGreaterEqual(len(asked), 8)   # art("name"), and a dialog's or a kind's art: "name"
        self.assertEqual(sorted(asked - here), [], "asked for, but not in static/art")
        # ...and every one there is named by a script (some through a table: a page's own, a running engine's gears)
        self.assertEqual(sorted(name for name in here if f'"{name}"' not in scripts), [], "in static/art, but never shown")
        self.assertEqual(len(here), 12)

    def test_a_sticker_keeps_to_its_band_and_takes_no_pointer(self):
        """A sticker never covers anything (docs/the-look.md): the shared look's sticker takes no pointer and a page top's
        art hangs nothing past its band; this studio's own places for a sticker sit inside their band (no negative offset
        or margin), the bar's above the edge's layer (brand.css draws the edge at z-index 3), the sticker fitting its
        place whole, so it shrinks with the band rather than reaching its edge."""
        self.assertIn("pointer-events: none", dict(rules(self.brand, lambda s: s == ".sticker"))[".sticker"])
        self.assertNotRegex(dict(rules(self.brand, lambda s: s == ".flood-art"))[".flood-art"], r"margin[^;]*-\d")
        placed = rules(self.app, lambda s: re.search(r"top-art|assist-mark|empty-mark|nav-mark|modal-art|state-art|welcome-top", s))
        self.assertGreaterEqual(len(placed), 8)
        self.assertEqual([s for s, body in placed if re.search(r"(?<![-\w])(top|bottom|left|right|margin(-\w+)?)\s*:[^;]*-\d", body)], [])
        place = dict(rules(self.app, lambda s: s == ".top-art"))[".top-art"]
        self.assertGreaterEqual(int(re.search(r"z-index:\s*(\d+)", place).group(1)), 4)
        self.assertRegex(place, r"(?<![-\w])top:\s*\d")
        self.assertRegex(place, r"(?<![-\w])bottom:\s*\d")
        self.assertIn("pointer-events: none", place)
        self.assertIn("max-height: 100%", dict(rules(self.app, lambda s: s == ".top-art .sticker"))[".top-art .sticker"])

    def test_the_tools_page_and_settings_open_with_one_tall_top(self):
        """Every page opens with a band of the studio's colour, its own sticker inside (docs/the-look.md). A subject's bar
        is compact, as a workspace's is; the Tools page and Settings, pages of their own, share one tall top: every rule
        that shapes Settings' top (its bar, its title, its sticker's place, its fold, a phone's) names the Tools page in
        the same selector, so the two never drift apart."""
        tops = rules(self.app, lambda s: "on-settings" in s and re.search(r"topbar|titles|top-art|title-mark", s))
        self.assertGreaterEqual(len(tops), 10)
        self.assertEqual([s for s, _ in tops if "on-tools" not in s], [])

    def test_no_decorative_motion_runs_on_past_five_seconds(self):
        too_long = []
        for path in [STATIC / "brand.css"] + OWN_SHEETS:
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
                         ["bricolage-grotesque-latin-ext-wght-normal.woff2", "bricolage-grotesque-latin-wght-normal.woff2", "caveat-latin-wght-normal.woff2"])
        self.assertEqual([name for name in fonts if name.endswith(".txt")], ["bricolage-grotesque-OFL.txt", "caveat-OFL.txt"])
        notice = (REPO / "NOTICE.md").read_text(encoding="utf-8")
        for word in ("Bricolage Grotesque", "Caveat", "SIL Open Font License", "static/fonts/bricolage-grotesque-OFL.txt", "static/fonts/caveat-OFL.txt"):
            self.assertIn(word, notice)
        # nothing of the look is fetched from anywhere else: no address in the shared stylesheet or script but its own files
        for name in ("brand.css", "brand.js"):
            self.assertEqual(re.findall(r"https?://(?!www\.w3\.org/2000/svg)[^\s\"')]+", (STATIC / name).read_text(encoding="utf-8")), [], name)


class LookServedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.httpd, self.client = support.start_server(Path(self.tmp.name))

    def tearDown(self):
        support.stop_server(self.httpd)
        self.tmp.cleanup()

    def test_the_server_sends_the_stickers_the_fonts_and_the_looks_script_as_what_they_are(self):
        sent = {}
        for path in ("/static/art/subject.webp", "/static/fonts/caveat-latin-wght-normal.woff2", "/static/brand.css", "/static/brand.js"):
            status, headers, body = self.client.fetch(path)
            sent[path] = (status, headers.get("Content-Type"), len(body) > 500)
        self.assertEqual(sent, {
            "/static/art/subject.webp": (200, "image/webp", True),
            "/static/fonts/caveat-latin-wght-normal.woff2": (200, "font/woff2", True),
            "/static/brand.css": (200, "text/css; charset=utf-8", True),
            "/static/brand.js": (200, "text/javascript; charset=utf-8", True),
        })


if __name__ == "__main__":
    unittest.main()
