import json
import re
import tempfile
import unittest
from pathlib import Path

import support

# Tools with known hints, written by the tests that check hints (support's catalogue may change).
HINTED = [
    {"name": "open_binary", "title": "Open Binary",
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}},
    {"name": "binary_overview", "title": "Binary Overview",
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}},
    {"name": "start_frida_session", "title": "Start Frida Session",
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True}},
]


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        support.configure(Path(self.tmp.name))
        from app import catalog
        self.catalog = catalog
        self.file = Path(self.tmp.name) / "rea" / "dist" / "mcp-catalog.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, raw):
        self.file.write_text(json.dumps(raw), encoding="utf-8")

    def test_loads_and_counts(self):
        parsed = self.catalog.load()
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["count"], len(support.CATALOG["tools"]))
        self.assertEqual(parsed["instructions"], support.CATALOG["instructions"])

    def test_version_is_reas_not_the_manifest_format(self):
        # REA's manifest: top-level "version" is the format (1); REA's own version is info.version.
        self.write({**support.CATALOG, "version": 1, "info": {"name": "rea", "version": "6.8.0-test"}})
        self.assertEqual(self.catalog.load()["version"], "6.8.0-test")
        self.assertEqual(self.catalog.catalogue()["version"], "6.8.0-test")

    def test_categories_are_derived(self):
        by_name = {t["name"]: t["category"] for t in self.catalog.load()["tools"]}
        self.assertEqual(by_name["open_binary"], "Session & targets")
        self.assertEqual(by_name["inspect_adb_device"], "Android & ADB")
        self.assertEqual(by_name["analyze_javascript_application"], "Web, JS & Electron")
        self.assertEqual(by_name["start_frida_session"], "Runtime & debug")
        self.assertEqual(by_name["inspect_sqlite_database"], "Files & formats")
        self.assertEqual(by_name["verify_reconstruction"], "Reconstruction & evidence")
        self.assertEqual(by_name["procedure_pseudo_code"], "Functions & disassembly")
        self.assertEqual(by_name["update_analysis_settings"], "Settings")

    def test_catalogue_groups_and_prompts(self):
        cat = self.catalog.catalogue()
        self.assertTrue(cat["ready"])
        names = [c["name"] for c in cat["categories"]]
        self.assertEqual(names, list(dict.fromkeys(names)))  # no duplicate groups
        self.assertTrue(all(c["tools"] for c in cat["categories"]))
        self.assertEqual(cat["prompts"][0]["name"], "investigate_feature")
        tool = cat["categories"][0]["tools"][0]
        for key in ("name", "title", "description", "category", "inputSchema", "annotations",
                    "read_only", "destructive", "open_world"):
            self.assertIn(key, tool)

    def test_tool_and_hints(self):
        self.write({**support.CATALOG, "tools": HINTED})
        self.assertEqual(self.catalog.tool("binary_overview")["title"], "Binary Overview")
        self.assertIsNone(self.catalog.tool("rm_minus_rf"))
        self.assertIsNone(self.catalog.tool(None))
        overview = self.catalog.tool("binary_overview")
        self.assertEqual((overview["read_only"], overview["destructive"], overview["open_world"]), (True, False, False))
        self.assertTrue(self.catalog.is_destructive("start_frida_session"))
        self.assertTrue(self.catalog.tool("start_frida_session")["open_world"])
        self.assertFalse(self.catalog.is_destructive("open_binary"))
        self.assertFalse(self.catalog.is_destructive("binary_overview"))
        self.assertFalse(self.catalog.is_destructive("no_such_tool"))

    def test_missing_hints_follow_the_mcp_defaults(self):
        self.write({**support.CATALOG, "tools": [
            {"name": "mystery_tool", "inputSchema": {"type": "object", "properties": {}}},
            {"name": "reader", "annotations": {"readOnlyHint": True}},
        ]})
        mystery = self.catalog.tool("mystery_tool")
        self.assertEqual((mystery["read_only"], mystery["destructive"], mystery["open_world"]), (False, True, True))
        self.assertFalse(self.catalog.is_destructive("reader"))
        self.assertEqual(self.catalog.tool("reader")["inputSchema"], {"type": "object", "properties": {}})

    def test_prompt(self):
        self.write({**support.CATALOG, "prompts": [
            {"name": "investigate_feature", "title": "Investigate a feature", "description": "Trace it.",
             "arguments": [{"name": "feature", "description": "What to trace", "required": True},
                           {"name": "procedure"}, {"bad": "argument"}]}]})
        prompt = self.catalog.prompt("investigate_feature")
        # each argument as REA gives it, with its plain label (app/plain_words.json's reading of its name)
        self.assertEqual(prompt["arguments"], [{"name": "feature", "description": "What to trace", "required": True, "label": "Feature"},
                                               {"name": "procedure", "description": "", "required": False, "label": "Function"}])
        self.assertIsNone(self.catalog.prompt("nope"))

    def test_analysis_setting_specs(self):
        self.write({**support.CATALOG, "tools": HINTED})
        self.assertEqual(self.catalog.analysis_setting_specs(), {})   # no update_analysis_settings
        schema = {"type": "object", "properties": {"changes": {"type": "array", "items": {"anyOf": [
            {"type": "object", "properties": {"setting": {"const": "jadx.operation_timeout_ms"},
                                              "value": {"type": "integer", "minimum": 1}}}]}}}}
        self.write({**support.CATALOG, "tools": [{"name": "update_analysis_settings", "inputSchema": schema}]})
        self.assertEqual(self.catalog.analysis_setting_specs(),
                         {"jadx.operation_timeout_ms": {"type": "integer", "minimum": 1}})

    def test_has_tool(self):
        self.assertTrue(self.catalog.has_tool("binary_overview"))
        self.assertFalse(self.catalog.has_tool("rm_minus_rf"))

    def test_unreadable_catalogue(self):
        self.file.write_text("[1, 2", encoding="utf-8")
        self.assertIsNone(self.catalog.load())
        self.write(["not", "an", "object"])
        self.assertIsNone(self.catalog.load())

    def test_absent_when_not_built(self):
        from app import config
        # point at a dir with no dist
        empty = Path(self.tmp.name) / "empty"
        (empty / "scripts").mkdir(parents=True)
        (empty / "scripts" / "rea.mjs").write_text("", encoding="utf-8")
        config.apply({**config.current(), "rea_dir": str(empty)})
        self.assertIsNone(self.catalog.load())
        self.assertFalse(self.catalog.catalogue()["ready"])
        self.assertEqual(self.catalog.catalogue()["version"], "")


REPO = Path(__file__).resolve().parent.parent
WORDS = json.loads((REPO / "app" / "plain_words.json").read_text(encoding="utf-8"))
# REA's built catalogue, when a built checkout sits beside this one (as dev/demo_server.py looks for it)
REAL = REPO.parent / "rea" / "dist" / "mcp-catalog.json"
KINDS = ("website", "executable", "artifact", "database", "archive")
FIT_KEYS = set(KINDS) | {"any", "archive/android", "archive/apple", "archive/harmony", "archive/electron"}


def every_tool_catalogue():
    """A stand-in catalogue naming every tool the studio's words know (no REA needed), each with a field."""
    tools = [{"name": name, "title": name.replace("_", " ").title(), "description": f"REA's own words for {name}.",
              "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}},
              "annotations": {"readOnlyHint": True}} for name in WORDS["tools"]]
    return {**support.CATALOG, "tools": tools}


class PlainWordsTest(unittest.TestCase):
    """The studio's plain words (app/plain_words.json): a plain line for every tool REA's catalogue names, REA's own
    contract group and kind beside it, and the subjects each tool fits (CLAUDE.md, "Plain words")."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        support.configure(Path(self.tmp.name))
        from app import catalog
        self.catalog = catalog
        self.file = Path(self.tmp.name) / "rea" / "dist" / "mcp-catalog.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, raw):
        self.file.write_text(json.dumps(raw), encoding="utf-8")

    def test_the_words_give_every_tool_of_their_rea_a_plain_line_its_group_and_its_fit(self):
        self.assertEqual(WORDS["rea"], {"version": "6.8.0", "tools": 229})
        self.assertEqual(len(WORDS["tools"]), 229)
        bad = []
        for name, entry in WORDS["tools"].items():
            line = entry.get("plain", "")
            if not (line.endswith(".") and 6 <= len(line.split()) <= 34):
                bad.append(f"{name}: not one plain sentence: {line!r}")
            if re.search(r"\b(MCP|CDP)\b", line):
                bad.append(f"{name}: says MCP or CDP")
            if entry.get("group") not in WORDS["groups"]:
                bad.append(f"{name}: no such group {entry.get('group')}")
            if not entry.get("kind"):
                bad.append(f"{name}: no contract kind")
            if "fits" in entry and (not entry["fits"] or set(entry["fits"]) - FIT_KEYS or not entry.get("why")):
                bad.append(f"{name}: a fit of its own without its reason, or with unknown keys")
        for group, entry in WORDS["groups"].items():
            if not entry.get("fits") or set(entry["fits"]) - FIT_KEYS or not entry.get("family") or not entry.get("why"):
                bad.append(f"group {group}: fits, family or reason missing")
        self.assertEqual(bad, [])

    def test_every_tool_the_real_catalogue_names_has_its_plain_line_and_fit(self):
        """Read REA's own built catalogue: every tool it names has a plain line and a fit, and every field REA describes
        has plain words written from that very description."""
        if not REAL.is_file():
            self.skipTest("REA's built catalogue is not beside this checkout")
        from app import config
        config.apply({**config.current(), "rea_dir": str(REAL.parent.parent)})
        parsed = self.catalog.load()
        self.assertIsNotNone(parsed)
        names = [t["name"] for t in parsed["tools"]]
        self.assertEqual(sorted(set(names) - set(WORDS["tools"])), [], "tools REA names that have no plain line")
        self.assertEqual([t["name"] for t in parsed["tools"] if not t["plain"] or t["fits"] is None], [])
        unplain = [(t["name"], key) for t in parsed["tools"] for key, said in t["fields"].items()
                   if not said["plain"] and said["help"]]
        self.assertEqual(unplain, [], "fields REA describes that have no plain words")

    def test_the_stand_ins_tools_have_their_plain_lines(self):
        import fake_rea
        names = {t["name"] for t in support.CATALOG["tools"]} | {t["name"] for t in fake_rea.DEMO_TOOLS}
        self.assertEqual(sorted(names - set(WORDS["tools"])), [])
        for tool in self.catalog.load()["tools"]:
            self.assertEqual(tool["plain"], WORDS["tools"][tool["name"]]["plain"], tool["name"])
            self.assertEqual(tool["group"], WORDS["tools"][tool["name"]]["group"], tool["name"])

    def test_a_tool_the_words_do_not_know_keeps_reas_words_and_fits_no_subject(self):
        self.write({**support.CATALOG, "tools": [{"name": "mystery_tool", "description": "Newer than the studio's words."},
                                                 {"name": "inspect_web_page", "description": "Passively inspect one page."}]})
        mystery = self.catalog.tool("mystery_tool")
        self.assertEqual((mystery["plain"], mystery["fits"], mystery["description"]), ("", None, "Newer than the studio's words."))
        for kind in KINDS:
            self.assertNotIn("mystery_tool", self.catalog.fitting(kind, "x.apk"))
        self.assertEqual(self.catalog.fitting("website"), ["inspect_web_page"])

    def test_fit_keys_follow_the_kind_and_an_app_bundles_platform(self):
        fit = self.catalog.fit_keys
        self.assertEqual(fit("website"), ["website"])
        self.assertEqual(fit("executable", r"C:\x\tool.exe"), ["executable"])
        self.assertEqual(fit("archive", r"C:\x\Pocket Ledger.APK"), ["archive", "archive/android"])
        self.assertEqual(fit("archive", r"C:\x\App.ipa"), ["archive", "archive/apple"])
        self.assertEqual(fit("archive", "C:\\x\\Mail.app\\"), ["archive", "archive/apple"])
        self.assertEqual(fit("archive", r"C:\x\app.asar"), ["archive", "archive/electron"])
        # an app bundle whose file tells no platform accepts every platform's tools: nothing that may fit is hidden
        self.assertEqual(fit("archive", r"C:\x\bundle.zip"), ["archive", "archive/android", "archive/apple", "archive/harmony", "archive/electron"])
        self.assertEqual(fit("nonsense"), [])
        names = [self.catalog.fit_name(k, p) for k, p in (("website", ""), ("archive", "a.apk"), ("archive", "a.zip"), ("executable", ""),
                                                          ("artifact", ""), ("database", ""))]
        self.assertEqual(names, ["this website", "this APK", "this app bundle", "this program", "this file", "this analysis database"])

    def test_the_tools_that_fit_each_kind_of_subject(self):
        """REA's metadata decides: a website gets the browser family and the tools that work on what it saves, an APK
        the Android family's, a program the native ones; the session tools that keep REA's state, evidence and open
        questions, evidence views and analysis settings fit every kind; and no tool of another kind's family slips in."""
        self.write(every_tool_catalogue())
        fits = lambda kind, path="": set(self.catalog.fitting(kind, path))  # noqa: E731
        web, apk, ipa, other, program, file, db = (fits("website"), fits("archive", "a.apk"), fits("archive", "a.ipa"), fits("archive", "a.zip"),
                                                   fits("executable", "a.exe"), fits("artifact", "a.pcap"), fits("database", "a.hop"))
        self.assertEqual([len(s) for s in (web, apk, ipa, other, program, file, db)], [39, 70, 45, 100, 143, 44, 83])
        everywhere = {"binary_session", "list_unknowns", "record_unknown", "update_unknown", "verify_unknown_resolution", "export_evidence_bundle",
                      "import_evidence_bundle", "get_evidence_bundle", "compare_bundles", "verify_reconstruction", "inspect_analysis_view",
                      "inspect_analysis_settings", "update_analysis_settings"}
        for name, listed in (("website", web), ("APK", apk), ("IPA", ipa), ("zip", other), ("program", program), ("file", file), ("database", db)):
            self.assertEqual(sorted(everywhere - listed), [], f"{name}: the tools that fit every subject")
        # opening and closing a target: every kind of file, never a website (a live page is no local file)
        for name, listed in (("APK", apk), ("IPA", ipa), ("zip", other), ("program", program), ("file", file), ("database", db)):
            self.assertEqual(sorted({"open_binary", "close_binary"} - listed), [], f"{name}: opening and closing its file")
        self.assertEqual(sorted(web & {"open_binary", "close_binary"}), [])
        self.assertEqual(sorted({"inspect_web_page", "analyze_web_bundle", "observe_web_session", "capture_web_screenshot",
                                 "compare_web_captures", "discover_webmcp_tools", "list_browser_targets", "compare_web_screenshots",
                                 "capture_browser_scenario", "export_web_scripts"} - web), [])
        self.assertEqual(sorted(web & {"inspect_android_package", "list_adb_devices", "procedure_pseudo_code", "list_strings",
                                       "inspect_macho", "inspect_pe_imports", "start_frida_session"}), [])
        self.assertEqual(sorted({"inspect_android_package", "search_android_classes", "inspect_android_class", "inspect_android_method",
                                 "trace_android_references", "decode_android_resources", "inspect_apk_signature", "list_adb_devices",
                                 "read_adb_logcat", "identify_flutter_build", "open_jeb_project", "start_frida_session",
                                 "inspect_artifact", "extract_artifact", "project_android_application_graph"} - apk), [])
        self.assertEqual(sorted(apk & {"inspect_web_page", "inspect_macho", "decode_interface_builder", "project_apple_application_graph",
                                       "procedure_pseudo_code", "inspect_pe_imports", "inspect_pcap_capture"}), [])
        self.assertEqual(sorted({"inspect_macho", "inspect_signature", "decode_interface_builder", "project_apple_application_graph"} - ipa), [])
        self.assertNotIn("inspect_android_package", ipa)
        self.assertTrue({"inspect_android_package", "inspect_macho"} <= other, "an app bundle that tells no platform loses nothing")
        self.assertEqual(sorted({"procedure_pseudo_code", "list_strings", "search_strings", "decompile_all", "inspect_pe_imports",
                                 "inspect_go_binary", "start_gdb_session"} - program), [])
        self.assertEqual(sorted(program & {"inspect_web_page", "inspect_android_package", "inspect_pcap_capture"}), [])
        self.assertEqual(sorted({"inspect_pcap_capture", "extract_firmware", "inspect_model_artifact", "inspect_apple_ips"} - file), [])
        self.assertNotIn("procedure_pseudo_code", file)
        self.assertEqual(sorted({"procedure_pseudo_code", "list_strings", "inspect_sqlite_database"} - db), [])
        self.assertNotIn("inspect_web_page", db)
        # a website's tools, as REA's browser family is: every browser-provider contract fits a website
        browser = {n for n, e in WORDS["tools"].items() if e["kind"] == "browser-provider"}
        self.assertEqual(sorted(browser - web), [])

    # What fits a website beyond its browser tools: the tools REA says work on what those save (a page's exported
    # scripts, a HAR, a recorded scenario, recovered sources and the application graph built from them) and the ones that
    # fit every subject.
    WEBSITE_ALSO = {
        "export_web_scripts", "trace_web_module_imports", "trace_web_source_location", "inspect_web_network_capture", "export_environment_bundle",
        "recover_javascript_sources", "analyze_javascript_application", "reconcile_javascript_runtime", "trace_application_feature",
        "trace_javascript_semantics", "compare_application_versions", "compare_source_to_bundle", "compare_javascript_export_shapes",
        "binary_session", "export_evidence_bundle", "import_evidence_bundle", "get_evidence_bundle", "compare_bundles", "verify_reconstruction",
        "list_unknowns", "record_unknown", "update_unknown", "verify_unknown_resolution", "inspect_analysis_view", "inspect_analysis_settings",
        "update_analysis_settings", "build_reconstruction_obligation_ledger", "evaluate_reconstruction_coverage"}

    def test_a_website_gets_its_browser_tools_first_then_what_works_on_what_they_save(self):
        """As the owner was told: "for a website, its browser tools plus a few general ones". Made for a website: its
        browser tools only (REA's browser-provider contracts). Also works there: what REA says works on what those save,
        and the tools that fit every subject. Nothing else."""
        self.write(every_tool_catalogue())
        browser = sorted(n for n, e in WORDS["tools"].items() if e["kind"] == "browser-provider")
        self.assertEqual(len(browser), 11)
        made = self.catalog.made("website")
        self.assertEqual(sorted(made), browser)
        self.assertEqual(sorted(set(self.catalog.fitting("website")) - set(made)), sorted(self.WEBSITE_ALSO))
        self.assertEqual(self.catalog.made_for("website"), ["browser-provider"])

    def test_no_program_only_tool_fits_a_website(self):
        """A tool whose inputs name a program address, a function, a native binary, a process to launch, an app bundle, a
        saved packet capture or a Node or Electron process does not fit a website, nor does any tool of REA's program
        providers (its native, proxied, enhanced and .NET ones)."""
        self.write(every_tool_catalogue())
        web = set(self.catalog.fitting("website"))
        not_web = {"open_binary", "close_binary", "open_bundle_resources", "build_call_path", "compare_functions", "match_native_functions",
                   "inspect_address_context", "get_navigation_context", "capture_process_scenario", "compare_process_captures", "compare_artifacts",
                   "find_changed_behavior", "correlate_static_and_runtime", "inspect_pcap_capture", "inspect_pcap_client",
                   "list_javascript_runtime_targets", "observe_javascript_runtime"}
        self.assertEqual(sorted(web & not_web), [])
        program_kinds = {"official-proxy", "enhanced", "native-provider", "managed-provider"}
        self.assertEqual(sorted(n for n in web if WORDS["tools"][n]["kind"] in program_kinds), [])
        # and those session tools still fit what they work on
        fits = lambda kind, path="": set(self.catalog.fitting(kind, path))  # noqa: E731
        program, db, apk, ipa = fits("executable", "a.exe"), fits("database", "a.hop"), fits("archive", "a.apk"), fits("archive", "a.ipa")
        self.assertEqual(sorted({"build_call_path", "compare_functions", "match_native_functions", "inspect_address_context",
                                 "get_navigation_context", "capture_process_scenario", "compare_process_captures",
                                 "correlate_static_and_runtime"} - program), [])
        self.assertEqual(sorted({"build_call_path", "compare_functions", "match_native_functions", "inspect_address_context"} - db), [])
        self.assertEqual(sorted({"compare_artifacts", "find_changed_behavior"} - apk), [])
        self.assertIn("open_bundle_resources", ipa)
        self.assertNotIn("open_bundle_resources", apk)

    def test_each_kind_lists_its_own_providers_tools_first(self):
        """The first tier, "Made for" the subject: the fitting tools whose own REA contract kind is a provider of that kind
        of target (for an app bundle, of its platform); the rest that fit are folded. A HarmonyOS package, which no REA
        provider reads itself, has no first tier."""
        self.write(every_tool_catalogue())
        counts = []
        for kind, path in (("website", ""), ("archive", "a.apk"), ("archive", "a.ipa"), ("archive", "a.zip"), ("executable", "a.exe"),
                           ("artifact", "a.pcap"), ("database", "a.hop"), ("archive", "a.hap")):
            made, fitting = self.catalog.made(kind, path), self.catalog.fitting(kind, path)
            kinds = self.catalog.made_for(kind, path)
            self.assertEqual(sorted(set(made) - set(fitting)), [], f"{kind} {path}: made for it but not fitting it")
            self.assertTrue(all(WORDS["tools"][n]["kind"] in kinds for n in made), f"{kind} {path}")
            self.assertEqual([n for n in fitting if n not in made and WORDS["tools"][n]["kind"] in kinds and "any" not in self.catalog.tool_fits(n)],
                             [], f"{kind} {path}: a tool of its providers left out of the first tier")
            counts.append((len(made), len(fitting) - len(made)))
        self.assertEqual(counts, [(11, 28), (37, 33), (17, 28), (9, 91), (106, 37), (18, 26), (59, 24), (0, 23)])
        self.assertEqual(self.catalog.made_for("archive", "a.apk"), ["android-provider", "apktool-provider", "adb-provider", "jeb-provider", "flutter-provider"])
        self.assertTrue(all(WORDS["providers"][key]["why"] for key in WORDS["providers"]))
        self.assertEqual(sorted(WORDS["providers"]), sorted(FIT_KEYS - {"any"}))

    def test_a_fields_plain_words(self):
        """From REA's own description when the words were written from it; from the plain reading of its name when REA
        describes it not at all; else its name as words, REA's description its help, marked as not plain."""
        self.write({**support.CATALOG, "tools": [
            {"name": "search_strings", "inputSchema": {"type": "object", "properties": {
                "pattern": {"type": "string"}, "case_sensitive": {"type": "boolean"}, "max_file_bytes": {"type": "integer"}}}},
            {"name": "search_bytes", "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}}}},
            {"name": "inspect_adb_device", "inputSchema": {"type": "object", "properties": {
                "serial": {"type": "string", "description": "ADB device serial. Use list_adb_devices to find it."},
                "action": {"type": "string", "description": "Intent action to start"},
                "observation_ms": {"anyOf": [{"type": "integer", "description": "How long to keep watching"}, {"type": "null"}]}}}}]})
        strings = self.catalog.tool("search_strings")["fields"]
        self.assertEqual(strings["pattern"], {"label": "Text to search for", "help": "", "plain": True})
        self.assertEqual(strings["case_sensitive"]["label"], "Match upper and lower case exactly")
        self.assertEqual(strings["max_file_bytes"]["label"], "Largest file to read, in bytes")
        self.assertEqual(self.catalog.tool("search_bytes")["fields"]["pattern"]["label"], "Bytes to search for")
        device = self.catalog.tool("inspect_adb_device")["fields"]
        self.assertEqual(device["action"], {"label": "Intent action", "help": "The Android intent action to start.", "plain": True})
        # REA describes it, but not in words the studio has: its name as words, and REA's own description as its help
        self.assertEqual(device["serial"], {"label": "Serial", "help": "ADB device serial. Use list_adb_devices to find it.", "plain": False})
        self.assertEqual(device["observation_ms"], {"label": "Observation, in milliseconds", "help": "How long to keep watching", "plain": False})
        self.assertEqual([self.catalog.readable(n) for n in ("max_file_bytes", "include_script_sources", "cdp_endpoint", "unit_path", "")],
                         ["Maximum file bytes", "Include script sources", "Browser debugging endpoint", "Unit path", ""])


if __name__ == "__main__":
    unittest.main()
