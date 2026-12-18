"""The Guide inside the studio (app/guide.py, /api/guide, static/js/guide.js): its eight lessons with their pictures, its
recipes for a website and an Android app, and its glossary. Every tool a recipe names is a real REA tool (in the studio's
words, and in REA's built catalogue when one sits beside this checkout) that fits that kind of subject; the numbers it
gives come from the catalogue; and each lesson's picture is there in both themes, as WebP."""
import json
import tempfile
import unittest
from pathlib import Path

import support
from test_catalog import REAL, WORDS, every_tool_catalogue

REPO = Path(__file__).resolve().parent.parent

LESSONS = ["What the studio and REA are for", "Your first website", "Reading a finding", "Still open", "Workflows, and when to use one",
           "The Tools page", "What leaves this PC", "Use it responsibly"]
# every term the studio still shows, in its plain words, as the glossary must name it
TERMS = ["Subject", "Target", "REA", "Engine", "Bench", "Backend", "Tool", "Finding", "Evidence", "Evidence id", "Seen directly",
         "Worked out", "Likely", "What it can't tell you", "Read by", "Source", "What REA checked", "Text from the target",
         "Open question", "How much it matters", "Workflow", "Read-only, May reach outside, Changes state", "Evidence bundle",
         "Browser debugging address", "Origin", "JavaScript bundle", "Decompile", "Pseudocode", "Function", "Ask Claude",
         "What Claude ran"]


class GuideTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.httpd, self.client = support.start_server(Path(self.tmp.name))
        # a catalogue that names every tool the studio's words know, so the fit is REA's whole catalogue's
        (Path(self.tmp.name) / "rea" / "dist" / "mcp-catalog.json").write_text(json.dumps(every_tool_catalogue()), encoding="utf-8")
        from app import catalog, guide
        self.catalog, self.guide = catalog, guide

    def tearDown(self):
        support.stop_server(self.httpd)
        self.tmp.cleanup()

    def content(self):
        status, reply = self.client.get("/api/guide")
        self.assertEqual(status, 200)
        return reply

    def test_the_lessons_in_order_each_a_few_sentences(self):
        lessons = self.content()["lessons"]
        self.assertEqual([lesson["title"] for lesson in lessons], LESSONS)
        for lesson in lessons:
            self.assertTrue(2 <= len(lesson["words"]) <= 4, lesson["title"])
            self.assertTrue(all(w.strip().endswith((".", ")")) for w in lesson["words"]), lesson["title"])
        # where a lesson's button goes is a page of the studio
        self.assertEqual([(lesson["href"], lesson["button"]) for lesson in lessons if lesson["href"]],
                         [("~new", "New subject"), ("~tools", "Tools"), ("~settings/notice", "Responsible use")])

    def test_the_guides_numbers_come_from_the_catalogue(self):
        lessons = {lesson["id"]: lesson for lesson in self.content()["lessons"]}
        web, apk = len(self.catalog.made("website")), len(self.catalog.made("archive", "app.apk"))
        said = " ".join(lessons["tools"]["words"])
        self.assertIn(f"first, open, the tools made for it: {web} for a website (its browser tools), {apk} for an APK (its Android ones). "
                      "Then, folded under Also works here, the others that work there too. Show all lists all 229.", said)
        self.assertEqual((web, apk), (11, 37))
        self.assertIn("an open-source engine of 229 tools", lessons["what"]["words"][0])
        # with a smaller catalogue the numbers follow it (open_binary fits the APK's file, not the website)
        small = every_tool_catalogue()
        small["tools"] = [t for t in small["tools"] if t["name"] in ("inspect_web_page", "analyze_web_bundle", "inspect_android_package", "open_binary")]
        (Path(self.tmp.name) / "rea" / "dist" / "mcp-catalog.json").write_text(json.dumps(small), encoding="utf-8")
        lessons = {lesson["id"]: lesson for lesson in self.content()["lessons"]}
        self.assertIn("2 for a website (its browser tools), 1 for an APK (its Android ones).", " ".join(lessons["tools"]["words"]))
        self.assertIn("Show all lists all 4.", " ".join(lessons["tools"]["words"]))
        self.assertIn("an open-source engine of 4 tools", lessons["what"]["words"][0])

    def test_every_recipe_names_real_tools_that_fit_its_subject(self):
        recipes = self.content()["recipes"]
        self.assertEqual([(g["kind"], g["heading"], g["fit"], len(g["recipes"])) for g in recipes],
                         [("website", "A website", "this website", 4), ("archive", "An Android app (APK)", "this APK", 4)])
        wrong = []
        for group in recipes:
            for recipe in group["recipes"]:
                self.assertTrue(recipe["question"] and recipe["ask"] and recipe["look"], recipe)
                for tool in recipe["tools"]:
                    if tool["name"] not in WORDS["tools"] or not tool["here"] or not tool["fits"]:
                        wrong.append(f"{group['heading']}: {recipe['question']}: {tool['name']}")
                    if tool["plain"] != WORDS["tools"].get(tool["name"], {}).get("plain"):
                        wrong.append(f"{tool['name']}: not its plain line")
        self.assertEqual(wrong, [])
        # the same tools against the rule itself
        for kind, path, name in self.guide.recipe_tools():
            self.assertTrue(self.catalog.fits(name, self.catalog.fit_keys(kind, path)), f"{name} does not fit {kind} {path}")

    def test_every_recipe_tool_is_in_reas_built_catalogue(self):
        if not REAL.is_file():
            self.skipTest("REA's built catalogue is not beside this checkout")
        named = {t["name"] for t in json.loads(REAL.read_text(encoding="utf-8"))["tools"]}
        self.assertEqual(sorted({name for _, _, name in self.guide.recipe_tools()} - named), [])

    def test_the_glossary_says_every_term_the_studio_shows(self):
        glossary = self.content()["glossary"]
        terms = [g["term"] for g in glossary]
        self.assertEqual(sorted(set(TERMS) - set(terms)), [])
        self.assertEqual(len(terms), len(set(terms)), "a term twice")
        for g in glossary:
            self.assertTrue(g["means"].endswith(".") and g["rea"], g)
        # the confidence words are REA's three, as REA names them
        rea = {g["term"]: g["rea"] for g in glossary}
        self.assertEqual([rea["Seen directly"], rea["Worked out"], rea["Likely"]], ["observed", "derived", "inferred"])

    def test_every_lesson_has_its_picture_in_both_themes(self):
        lessons = self.content()["lessons"]
        for lesson in lessons:
            self.assertIsNotNone(lesson["shot"], f"{lesson['title']}: no picture (run dev/guide_shots.py)")
            for theme in ("light", "dark"):
                status, headers, body = self.client.fetch(lesson["shot"][theme])
                self.assertEqual((status, headers.get("Content-Type")), (200, "image/webp"), lesson["shot"][theme])
                self.assertEqual((body[:4], body[8:12]), (b"RIFF", b"WEBP"), lesson["shot"][theme])
        folder = REPO / "static" / "guide"
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         sorted(f"{lesson['shot']['light'].rsplit('/', 1)[1][:-len('-light.webp')]}-{t}.webp" for lesson in lessons for t in ("light", "dark")),
                         "a picture in static/guide that no lesson shows")


if __name__ == "__main__":
    unittest.main()
