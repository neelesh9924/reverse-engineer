"""A stand-in for `rea mcp`: an MCP server over stdio that answers the handshake, lists tools and
prompts, and returns canned results shaped like REA's (Evidence envelopes, `{"result": …}`
objects, and REA's error contract). It lets the tests and the demo drive the whole studio
without Node or the real REA. Newline-delimited JSON-RPC, as the real engine uses.

Like the real server, it handles requests concurrently: a slow tool call runs on its own thread
while other requests (and notifications/cancelled) are answered. Every tool result carries
`content[0].text` = the JSON of its structured content, as REA's do.

Run as: python fake_rea.py [anything ...]   (extra args, e.g. a path and "mcp", are ignored, save one.)
With --demo (dev/demo_server.py only) it also lists a few Android tools and answers them, and the tools the demo's
findings use, with made-up results about a made-up app's release build ("Pocket Ledger"), and starts with a few open
questions in its unknowns, as REA keeps them; find_xrefs_to_name then takes a while (until cancelled), so a picture can
show Claude on a step.
FAKE_REA_BEHAVIOUR:
  slow           each tool call waits 2 s first
  crash          exit on the first tool call
  noisy-crash    write ~50 KB to stderr, then a last line, then exit (code 3) on the first tool call
  silent-cancel  a cancelled decompile_all stops without replying (as REA's SDK does)
"""
import json
import os
import sys
import threading
import time

BEHAVIOUR = os.environ.get("FAKE_REA_BEHAVIOUR", "")
# The smallest valid PNG: one transparent pixel.
TINY_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
UNTRUSTED = {"provenance": {"untrusted_content": True, "source": "analysis_target"}}

_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_CHANGES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}
_DESTRUCTIVE = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True}
_WEB = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}


def _tool(name, properties=None, required=None, annotations=None, description=""):
    schema = {"type": "object", "properties": properties or {}}
    if required:
        schema["required"] = required
    return {"name": name, "title": name.replace("_", " ").title(), "description": description or f"Fake {name}.",
            "inputSchema": schema, "annotations": annotations or _READ_ONLY}


_S = {"type": "string"}
_I = {"type": "integer"}
_WEB_PROPS = {"cdp_endpoint": _S, "target_id": _S, "allowed_origins": {"type": "array", "items": _S}}
TOOLS = [
    _tool("open_binary", {"path": _S}, ["path"], _CHANGES, "Open a target."),
    _tool("binary_overview", description="Summarise the open target."),
    _tool("list_strings", {"detail": {"type": "string", "enum": ["complete", "summary"]}},
          description="List strings in the target."),
    _tool("procedure_pseudo_code", {"procedure": _S}, ["procedure"], description="Decompile one procedure."),
    _tool("inspect_web_page", _WEB_PROPS, ["cdp_endpoint", "target_id"], _WEB, "Observe a page over CDP."),
    _tool("capture_web_screenshot", {k: _WEB_PROPS[k] for k in ("cdp_endpoint", "target_id")},
          ["cdp_endpoint", "target_id"], _WEB, "Screenshot a page."),
    _tool("list_javascript_runtime_targets", {"inspector_endpoint": _S}, ["inspector_endpoint"], _WEB,
          "List V8 Inspector targets."),
    _tool("observe_javascript_runtime", {"inspector_endpoint": _S, "target_id": _S},
          ["inspector_endpoint", "target_id"], _WEB, "Observe one V8 Inspector target."),
    _tool("inspect_electron_page", {"cdp_endpoint": _S, "target_id": _S}, ["cdp_endpoint", "target_id"], _WEB,
          "Inspect one Electron page."),
    _tool("read_bytes", {"address": _S, "length": _I}, ["address"], description="Read bytes."),
    _tool("get_call_graph", {"address": _S}, description="A call graph."),
    _tool("decompile_all", {"output_directory": _S}, ["output_directory"], _CHANGES, "Decompile everything (slow)."),
    _tool("inspect_kernel_module", {"path": _S}, ["path"], description="Inspect a kernel module."),
    _tool("install_adb_package", {"path": _S}, ["path"], _DESTRUCTIVE, "Install an APK on a device."),
    _tool("start_frida_session", annotations=_DESTRUCTIVE, description="Instrument a process."),
    _tool("frida_session_status", {"session_id": _S}, ["session_id"]),
    _tool("close_frida_session", {"session_id": _S}, ["session_id"], _CHANGES),
    _tool("list_unknowns", {"status": _S, "severity": _S, "offset": _I, "limit": _I}),
    _tool("record_unknown", {"question": _S, "severity": _S, "domain": _S}, ["question", "severity", "domain"], _CHANGES),
    _tool("update_unknown", {"unknown_id": _S, "expected_revision": _I, "status": _S},
          ["unknown_id", "expected_revision", "status"], _CHANGES),
    _tool("verify_unknown_resolution", {"unknown_id": _S}, ["unknown_id"]),
    _tool("binary_session", {"detail": _S}),
    _tool("inspect_analysis_settings"),
    _tool("update_analysis_settings", {"settings": {"type": "array", "items": {"type": "object"}}}, ["settings"], _CHANGES),
    _tool("export_evidence_bundle", {"path": _S}, ["path"], _CHANGES),
    _tool("import_evidence_bundle", {"path": _S}, ["path"], _CHANGES),
]
PROMPTS = [
    {"name": "investigate_feature", "title": "Investigate a feature",
     "description": "Trace a feature from the surface to the code.",
     "arguments": [{"name": "feature", "description": "The feature to trace.", "required": True}]},
    {"name": "trace_crash", "title": "Trace a crash", "description": "Find where and why a crash happens.",
     "arguments": [{"name": "crash_signal", "description": "The crash signal or message.", "required": True}]},
]

DEMO = "--demo" in sys.argv[1:]

# ---- the demo's made-up app: Pocket Ledger, a developer's own budgeting app, checked in its release build ----
_ANDROID = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_APKTOOL = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True}
DEMO_TOOLS = [
    _tool("inspect_android_package", {"target_path": _S}, annotations=_ANDROID, description="The package's manifest, flavours and permissions."),
    _tool("inspect_apk_signature", {"target_path": _S}, annotations=_ANDROID, description="The APK's signing schemes and certificates."),
    _tool("search_strings", {"pattern": _S, "mode": {"type": "string", "enum": ["literal", "regex"]}}, ["pattern"], _ANDROID,
          "Every string the provider reports, matched literally or by a pattern."),
    _tool("search_android_classes", {"query": _S}, ["query"], _ANDROID, "Classes whose names match."),
    _tool("inspect_android_class", {"class": _S}, ["class"], _ANDROID, "One class: its fields, methods and where it is used."),
    _tool("trace_android_references", {"name": _S}, ["name"], _ANDROID, "Where a field or method is read or called."),
    _tool("find_xrefs_to_name", {"name": _S}, ["name"], _ANDROID, "Cross-references to a name."),
    _tool("decode_android_resources", {"target_path": _S}, annotations=_APKTOOL, description="The app's resources, decoded through apktool."),
]
# REA's workflow for its open questions (the demo's Still open offers Audit with Claude with it)
DEMO_PROMPTS = [
    {"name": "audit_residual_unknowns", "title": "Audit residual unknowns",
     "description": "Review the open questions against the retained evidence, without closing any that are unanswered.",
     "arguments": [{"name": "audit_scope", "description": "The decision or risk the audit must support.", "required": True},
                   {"name": "unknown_id", "description": "One open question to audit; omit for all.", "required": False}]},
]
if DEMO:
    TOOLS = TOOLS + DEMO_TOOLS
    PROMPTS = PROMPTS + DEMO_PROMPTS

_SYNC_CLIENT = """package com.example.pocketledger.sync;

public final class SyncClient {
  static final String PROD = "https://api.example.com/v2";
  static final String STAGING = "https://staging.example.com/v2";

  public static String baseUrl() {
    if (BuildConfig.FLAVOR.equals("qa")) return STAGING;
    return PROD;
  }

  public Response push(Ledger ledger) {
    return http.post(baseUrl() + "/ledgers", ledger.toJson());
  }
}
"""
# tool -> (its evidence id, its confidence, its limitations, whether it holds text from the target, its result)
DEMO_RESULTS = {
    "inspect_apk_signature": ("ev_e4b2d8a0", "observed", [], False, {
        "schemes": {"v1": False, "v2": True, "v3": True},
        "signer": {"subject": "CN=Pocket Ledger Release, O=Example", "sha256": "4f1c9e07b2d84a6c15e39f0a7d2c8b61e5f40a3d97c2b18e6f05a4d3c2b1a07b"}}),
    "list_strings": ("ev_5e2a91c0", "observed", ["A summary: the first 6 of 4,812 strings. Ask for detail complete to see them all."], True, {
        "total": 4812, "strings": [
            {"value": "https://api.example.com/v2", "where": "classes.dex"},
            {"value": "https://staging.example.com/v2", "where": "classes.dex"},
            {"value": "Pocket Ledger", "where": "resources.arsc"},
            {"value": "Export this month as CSV", "where": "resources.arsc"},
            {"value": "ledger.db", "where": "classes.dex"},
            {"value": "Debug menu", "where": "resources.arsc"}]}),
    "inspect_android_package": ("ev_3b71d04e", "observed", [], False, {
        "package": "com.example.pocketledger", "version_name": "1.4.2", "version_code": 142, "min_sdk": 26, "target_sdk": 34,
        "build_flavors_seen": ["release", "qa"], "permissions": ["android.permission.INTERNET", "android.permission.ACCESS_NETWORK_STATE"],
        "debuggable": False}),
    "search_strings": ("ev_a41c7f92", "observed", ["It matches text as stored. A string the app builds while it runs would not show."], True, {
        "matches": [{"value": "https://staging.example.com/v2", "where": "classes.dex", "offset": "0x0004a1f0"}]}),
    "trace_android_references": ("ev_9d03be17", "inferred", [
        "Reflection and resources are not followed.",
        "Which flavour a build was made with is set by its Gradle files, which are not in the APK."], False, {
        "name": "BuildConfig.FLAVOR", "references": [
            {"from": "com.example.pocketledger.sync.SyncClient.baseUrl()", "kind": "read"},
            {"from": "com.example.pocketledger.ui.DebugMenu.isEnabled()", "kind": "read"}]}),
    "procedure_pseudo_code": ("ev_77d0e6a4", "derived", ["Decompiled code can differ from the source; names come from the build’s own symbols."], True, {
        "procedure": "SyncClient.baseUrl", "language": "java", "pseudo_code": _SYNC_CLIENT}),
    "get_call_graph": ("ev_c08f5531", "derived", [], False, {
        "root": "SyncWorker.doWork", "edges": [["SyncWorker.doWork", "SyncClient.push"], ["SyncClient.push", "SyncClient.baseUrl"],
                                               ["SyncClient.baseUrl", "BuildConfig.FLAVOR"]]}),
    "inspect_android_class": ("ev_19be20c3", "observed", [], True, {
        "class": "com.example.pocketledger.data.LedgerStore", "methods": ["openDatabase()", "rotateKey()", "close()"],
        "reads": ["AndroidKeyStore: ledger_key"]}),
    "search_android_classes": ("ev_c3f21a07", "observed", [], False, {
        "classes": ["com.example.pocketledger.ui.DebugMenu", "com.example.pocketledger.ui.DebugMenuActivity"]}),
    "decode_android_resources": ("ev_6a0d33f9", "observed", [], True, {
        "strings": {"app_name": "Pocket Ledger", "export_csv": "Export this month as CSV", "debug_menu": "Debug menu"}}),
}
# REA's residual unknowns, as the demo's engine starts with them (record_unknown's shape, list_unknowns' items)
DEMO_UNKNOWNS = [
    {"question": "Can the release flavour reach the staging URL?", "status": "investigating", "severity": "high", "domain": "network",
     "required_confidence": "observed", "supporting_evidence_ids": ["ev_a41c7f92", "ev_77d0e6a4"], "contradicting_evidence_ids": []},
    {"question": "Is analytics started before the user agrees?", "status": "open", "severity": "medium", "domain": "privacy",
     "supporting_evidence_ids": [], "contradicting_evidence_ids": []},
    {"question": "Does the release build log request bodies?", "status": "open", "severity": "low", "domain": "privacy",
     "supporting_evidence_ids": [], "contradicting_evidence_ids": []},
    {"question": "Which class writes the local database key?", "status": "resolved", "severity": "medium", "domain": "storage",
     "supporting_evidence_ids": ["ev_19be20c3"], "contradicting_evidence_ids": [],
     "resolution": {"disposition": "verified", "rationale": "LedgerStore.openDatabase() writes it, with a key it reads from the Android keystore.",
                    "evidence_ids": ["ev_19be20c3"]}},
    {"question": "Is the debug menu removed from release?", "status": "contradicted", "severity": "medium", "domain": "build",
     "supporting_evidence_ids": ["ev_c3f21a07"], "contradicting_evidence_ids": ["ev_0b9e44d2"]},
]


def demo_result(name, args, meta):
    """A made-up result for the demo's app, shaped as REA's Evidence envelope."""
    evidence_id, confidence, limits, untrusted, result = DEMO_RESULTS[name]
    provider = "jadx" if name in ("procedure_pseudo_code", "inspect_android_class", "search_android_classes", "get_call_graph",
                                  "trace_android_references") else "apktool" if name == "decode_android_resources" else "rea-android"
    structured = {"evidence_id": evidence_id, "operation": name, "predicate_type": f"android.{name}", "provider": {"name": provider},
                  "parameters": args, "raw_result": {"echo": args}, "normalized_result": result, "confidence": confidence,
                  "authority": "shipped-artifact", "limitations": limits}
    return result_of(structured, UNTRUSTED if untrusted else None)


_out = threading.Lock()
_cancels = {}            # request id -> Event
_cancels_lock = threading.Lock()
_state = {"target": None, "frida": 0, "frida_open": set(), "unknowns": {},
          "settings": {"ghidra.decompile_timeout_seconds": 60}}
if DEMO:
    for _n, _u in enumerate(DEMO_UNKNOWNS, 1):
        _state["unknowns"][f"unk_{_n}"] = {"unknown_id": f"unk_{_n}", "revision": 1, **_u}
_state_lock = threading.Lock()


def send(message):
    with _out:
        sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
        sys.stdout.flush()


def result_of(structured, meta=None):
    result = {"content": [{"type": "text", "text": json.dumps(structured)}], "structuredContent": structured}
    if meta:
        result["_meta"] = meta
    return result


def error_result(code, category, message, retryable=False, **extra):
    error = {"code": code, "category": category, "message": message, "retryable": retryable, **extra}
    return {"content": [{"type": "text", "text": json.dumps({"error": error})}], "isError": True}


def evidence(name, arguments, normalized=None, meta=None):
    # Echo a few environment variables so tests can see the active backends reach the engine.
    env_echo = {k: os.environ.get(k) for k in ("REA_ADB_PATH", "GHIDRA_INSTALL_DIR", "REA_ANALYSIS_PROVIDER")}
    return {
        "evidence_id": f"ev-{name}",
        "operation": name,
        "predicate_type": "fake.result",
        "provider": {"name": "fake-rea"},
        "parameters": arguments,
        "raw_result": {"echo": arguments, "env": env_echo, "meta": meta or {}},
        "normalized_result": normalized or {"summary": f"ran {name}", "strings": ["hello", "world"]},
        # REA's own vocabulary (src/domain/evidence.ts): what was read straight from the target is
        # observed, what a decompiler or graph walk worked out is derived, a reading is inferred.
        "confidence": CONFIDENCE.get(name, "observed"),
        "authority": "controlled-replay" if "web" in name else "shipped-artifact",
        "limitations": ["This is a stand-in engine for tests."],
    }


CONFIDENCE = {"procedure_pseudo_code": "derived", "decompile_all": "derived", "get_call_graph": "derived",
              "binary_overview": "derived", "verify_unknown_resolution": "inferred"}


def decompile_all(mid, args, meta):
    """Up to `seconds` (default 10) in 0.2 s steps; progress when asked; stops on a cancel."""
    token = meta.get("progressToken")
    steps = max(1, int(float(args.get("seconds", 10)) / 0.2))
    with _cancels_lock:
        cancel = _cancels.setdefault(mid, threading.Event())
    try:
        for step in range(1, steps + 1):
            if cancel.wait(0.2):
                if BEHAVIOUR == "silent-cancel":
                    return None
                return error_result("cancelled", "cancelled", "Cancelled.", True)
            if token is not None:
                params = {"progressToken": token, "progress": step, "message": f"decompile: {step} of {steps} steps"}
                if DEMO:
                    params["total"] = steps   # the demo's long run shows how far it is
                send({"jsonrpc": "2.0", "method": "notifications/progress", "params": params})
        return result_of(evidence("decompile_all", args, {"summary": "decompiled", "functions": 3}, meta))
    finally:
        with _cancels_lock:
            _cancels.pop(mid, None)


def slow_xrefs(mid, name, args, meta):
    """The demo's find_xrefs_to_name: it takes a while (up to two minutes), so a picture can show Claude on it."""
    with _cancels_lock:
        cancel = _cancels.setdefault(mid, threading.Event())
    try:
        if cancel.wait(120):
            return error_result("cancelled", "cancelled", "Cancelled.", True)
        return result_of(evidence(name, args, {"references": []}, meta))
    finally:
        with _cancels_lock:
            _cancels.pop(mid, None)


def tool_result(mid, name, args, meta):
    if DEMO and name == "find_xrefs_to_name":
        return slow_xrefs(mid, name, args, meta)
    if DEMO and name in DEMO_RESULTS:
        return demo_result(name, args, meta)
    if name == "decompile_all":
        return decompile_all(mid, args, meta)
    if name == "open_binary":
        with _state_lock:
            _state["target"] = {"path": args.get("path")}
        return result_of({"result": {"path": args.get("path"), "kind": "executable"}})
    if name == "list_strings":
        return result_of(evidence(name, args, meta=meta), UNTRUSTED)
    if name == "procedure_pseudo_code":
        return result_of(evidence(name, args, {"pseudo_code": "int main(void) {\n  return 0;\n}"}, meta), UNTRUSTED)
    if name == "capture_web_screenshot":
        return result_of(evidence(name, args, {"image": TINY_PNG, "mime": "image/png"}, meta))
    if name == "read_bytes":
        length = max(0, min(int(args.get("length") or 64), 4096))
        return result_of(evidence(name, args, {"address": args.get("address"), "bytes": [i % 256 for i in range(length)]}, meta))
    if name == "get_call_graph":
        return result_of(evidence(name, args, {"root": "main", "edges": [["main", "init"], ["main", "run"], ["run", "helper"]]}, meta))
    if name == "inspect_kernel_module":
        return error_result("provider_unavailable", "provider", "No kernel module provider.", False,
                            remediation={"action": "Install the provider."})
    if name == "start_frida_session":
        with _state_lock:
            _state["frida"] += 1
            session = f"frida-{_state['frida']}"
            _state["frida_open"].add(session)
        return result_of({"result": {"session_id": session}})
    if name == "frida_session_status":
        with _state_lock:
            running = args.get("session_id") in _state["frida_open"]
        return result_of({"result": {"session_id": args.get("session_id"), "state": "running" if running else "closed"}})
    if name == "close_frida_session":
        with _state_lock:
            _state["frida_open"].discard(args.get("session_id"))
        return result_of({"result": {"closed": True}})
    if name == "record_unknown":
        with _state_lock:
            unknown_id = f"unk_{len(_state['unknowns']) + 1}"
            _state["unknowns"][unknown_id] = {"unknown_id": unknown_id, "revision": 1, "status": "open",
                                              **{k: v for k, v in args.items() if k != "unknown_id"}}
        return result_of({"result": {"unknown_id": unknown_id, "revision": 1}})
    if name == "list_unknowns":
        with _state_lock:
            items = [dict(u) for u in _state["unknowns"].values()
                     if (not args.get("status") or u.get("status") == args["status"])
                     and (not args.get("severity") or u.get("severity") == args["severity"])]
        offset = max(0, int(args.get("offset") or 0))
        limit = max(1, int(args.get("limit") or 50))
        page = items[offset:offset + limit]
        more = offset + limit < len(items)
        return result_of({"result": {"items": page, "total": len(items), "next_offset": offset + limit if more else None}})
    if name == "update_unknown":
        with _state_lock:
            unknown = _state["unknowns"].get(args.get("unknown_id"))
            if unknown is None:
                return error_result("not_found", "input", "No such unknown.")
            if args.get("expected_revision") != unknown["revision"]:
                return error_result("revision_conflict", "conflict", "The unknown changed since you read it.", True,
                                    details={"current_revision": unknown["revision"]})
            unknown.update({k: v for k, v in args.items() if k not in ("unknown_id", "expected_revision")})
            unknown["revision"] += 1
            revision = unknown["revision"]
        return result_of({"result": {"unknown_id": args.get("unknown_id"), "revision": revision}})
    if name == "verify_unknown_resolution":
        return result_of({"result": {"verdict": "unresolved"}})
    if name == "binary_session":
        with _state_lock:
            target = _state["target"]
        return result_of({"result": {"target": target, "provider": {"name": "fake"},
                                     "tool_availability": {"available": 12, "unavailable": 3},
                                     "cleanup_pending": False}})
    if name == "inspect_analysis_settings":
        with _state_lock:
            value = _state["settings"]["ghidra.decompile_timeout_seconds"]
        return result_of({"result": {"settings": [{"name": "ghidra.decompile_timeout_seconds", "value": value,
                                                   "default": 60, "minimum": 1, "maximum": 3600}]}})
    if name == "update_analysis_settings":
        settings = args.get("settings") or []
        pairs = settings.items() if isinstance(settings, dict) else (
            (s.get("name"), s.get("value")) for s in settings if isinstance(s, dict))
        updated = []
        with _state_lock:
            for key, value in pairs:
                if key:
                    _state["settings"][key] = value
                    updated.append(key)
        return result_of({"result": {"updated": updated}})
    if name == "export_evidence_bundle":
        with open(args.get("path"), "w", encoding="utf-8") as handle:
            json.dump({"bundle": True}, handle)
        return result_of({"result": {"path": args.get("path")}})
    if name == "import_evidence_bundle":
        return result_of({"result": {"imported": 1}})
    if name == "fake_environment":   # unlisted: what the engine's environment holds (names only)
        return result_of({"result": {"names": sorted(os.environ)}})
    return result_of(evidence(name, args, meta=meta))


def run_tool(mid, params):
    if BEHAVIOUR == "slow":
        time.sleep(2)
    name = params.get("name", "")
    args = params.get("arguments") or {}
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    try:
        result = tool_result(mid, name, args, meta)
    except Exception as exc:
        result = error_result("internal", "internal", f"The fake failed: {exc}")
    if result is not None:
        send({"jsonrpc": "2.0", "id": mid, "result": result})


def die(code):
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def handle(message):
    method = message.get("method")
    mid = message.get("id")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": "2025-06-18", "capabilities": {"tools": {}, "prompts": {}, "completions": {}},
            "serverInfo": {"name": "fake-rea", "version": "0.0.0"}, "instructions": "FAKE REA INSTRUCTIONS"}})
    elif method == "notifications/cancelled":
        with _cancels_lock:
            event = _cancels.setdefault(params.get("requestId"), threading.Event())
        event.set()
    elif method and mid is None:
        return   # other notifications
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "prompts/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"prompts": PROMPTS}})
    elif method == "prompts/get":
        args = params.get("arguments") or {}
        texts = {"investigate_feature": f"Investigate the feature: {args.get('feature', '')}",
                 "trace_crash": f"Trace the crash: {args.get('crash_signal', '')}"}
        if DEMO:
            texts["audit_residual_unknowns"] = f"Audit the open questions for: {args.get('audit_scope', '')}"

        if params.get("name") not in texts:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "No such prompt."}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "result": {"messages": [
                {"role": "user", "content": {"type": "text", "text": texts[params["name"]]}}]}})
    elif method == "completion/complete":
        send({"jsonrpc": "2.0", "id": mid, "result": {
            "completion": {"values": ["main", "sub_401000"], "total": 2, "hasMore": False}}})
    elif method == "tools/call":
        if BEHAVIOUR == "crash":
            die(1)
        if BEHAVIOUR == "noisy-crash":
            for i in range(500):
                sys.stderr.write(f"[startup noise {i:03d}] " + "x" * 90 + "\n")
            sys.stderr.write("FATAL: the real reason REA stopped\n")
            die(3)
        threading.Thread(target=run_tool, args=(mid, params), daemon=True).start()
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no such method {method}"}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict):
            handle(message)
    die(0)


if __name__ == "__main__":
    main()
