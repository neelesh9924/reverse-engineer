"""REA's tool surface, read from the checkout's built catalogue (dist/mcp-catalog.json).

That file is REA's own generated manifest: every tool with its title, description, input
and output schema, and MCP hints (read-only, destructive, …), plus REA's prompts and the
server instructions. The studio reads it so the Tools page can show and run all of them,
and so the Ask Claude system prompt carries REA's own guidance verbatim.

The manifest's top-level "version" is its format (1); REA's own version is info.version.

Categories are derived here, in one place, from each tool's name — REA groups nothing for
us, and 229 tools need grouping to be browsable. The first matching rule wins, so order
matters; anything unmatched lands in "Other".

The studio's plain words (app/plain_words.json) are joined to each tool here: its plain line, REA's contract group and
kind, the subject kinds REA's metadata says it fits, and a plain label and help line for each field. A tool that file
does not know (a newer REA) keeps REA's own words, and fits no subject until the file names it: it shows under "Show
all" and in a search's "more in all tools". Of the tools that fit a subject, those whose REA contract kind is a provider
of that kind of target (the file's "providers") are "made for" it: the Tools page lists them first, the rest folded.
"""
import json
import re
import threading
from pathlib import Path, PurePath

from . import config

WORDS_FILE = Path(__file__).with_name("plain_words.json")
KINDS = ("executable", "database", "archive", "artifact", "website")
# An app bundle's platform, told by its file's extension. A tool that fits only one platform's bundles
# (archive/<platform> in plain_words.json) shows for those, and for a bundle whose extension tells no platform.
PLATFORMS = {"android": (".apk", ".apks", ".xapk", ".aab"), "apple": (".ipa", ".app", ".dmg", ".pkg"),
             "harmony": (".hap", ".hsp"), "electron": (".asar",)}
# How the Tools page names a subject it fits the tools to ("Tools that fit this APK").
_FIT_NAMES = {"executable": "this program", "database": "this analysis database", "artifact": "this file",
              "website": "this website", "archive": "this app bundle", "archive/android": "this APK",
              "archive/apple": "this Apple app", "archive/harmony": "this HarmonyOS app", "archive/electron": "this Electron app"}

# (category label, the substrings that place a tool in it). Checked in order.
_RULES = [
    ("Session & targets", ("open_binary", "close_binary", "binary_overview", "binary_session",
                           "extract_artifact", "inspect_artifact", "compare_artifacts", "list_architectures",
                           "extract_firmware", "firmware", "export_environment_bundle", "evidence_bundle", "compare_bundles",
                           "open_bundle_resources")),
    ("Android & ADB", ("adb", "android", "apk", "apktool", "flutter", "dart", "harmony")),
    ("Web, JS & Electron", ("javascript", "web", "browser", "electron", "bundle", "webmcp", "source")),
    ("Runtime & debug", ("frida", "gdb", "rizin", "cutter", "observe_native", "trace_native", "trace_dylib")),
    ("Captures & crashes", ("capture", "packet", "pcap", "signal", "recorded_crash", "apple_ips",
                            "bugreport", "network_capture")),
    ("Managed & languages", ("managed", "il2cpp", "go_binary", "rust_binary", "python_pyc", "erlang",
                             "wasm", "evm", "swift", "objc", "model_artifact", "gpu_code")),
    ("Files & formats", ("sqlite", "plist", "keyed_archive", "asset_catalog", "interface_builder",
                         "devicetree", "elf_notes", "pe_", "macho", "kernel_module", "byte_entropy",
                         "binary_layout", "signature")),
    ("Reconstruction & evidence", ("reconstruction", "evidence", "unknown", "obligation", "coverage",
                                   "correlate", "changed_behavior", "residual", "verify_")),
    ("Trace & features", ("trace_", "feature")),
    ("Functions & disassembly", ("procedure", "decompile", "function", "call_graph", "call_path", "xref",
                                 "assembly", "instruction", "pseudo", "annotate", "objdump", "demangle")),
    ("Navigation & notes", ("address", "goto", "current_", "next_", "prev_", "document", "segment",
                            "bookmark", "comment", "names", "strings", "bytes", "navigation", "list_",
                            "search_")),
    ("Settings", ("analysis_settings",)),
]

_lock = threading.Lock()
_cache = None   # (mtime, parsed catalogue)
_words = None   # app/plain_words.json, read once


def words():
    """The studio's plain words: {"groups", "providers", "tools", "fields", "names", "prompts"} (empty parts when the
    file is unreadable)."""
    global _words
    if _words is None:
        try:
            raw = json.loads(WORDS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        _words = {key: raw.get(key) if isinstance(raw.get(key), dict) else {}
                  for key in ("groups", "providers", "tools", "fields", "names", "prompts")}
        _words["rea"] = raw.get("rea") if isinstance(raw.get("rea"), dict) else {}
    return _words


# ---- which subjects a tool fits ----

def platform_of(path):
    """The platform an app bundle's file is for, by its extension ("android", "apple", …), or "" when it tells none."""
    suffix = PurePath(str(path or "").rstrip("\\/")).suffix.lower()
    return next((name for name, exts in PLATFORMS.items() if suffix in exts), "")


def fit_keys(kind, path=""):
    """The fit keys a subject of this kind accepts: its kind, and for an app bundle its platform's (every platform's
    when its extension tells none, so nothing that may fit is hidden)."""
    if kind == "archive":
        platform = platform_of(path)
        return ["archive", f"archive/{platform}"] if platform else ["archive"] + [f"archive/{p}" for p in PLATFORMS]
    return [kind] if kind in KINDS else []


def fit_name(kind, path=""):
    """How the Tools page names the subject ("this website", "this APK")."""
    platform = platform_of(path) if kind == "archive" else ""
    return _FIT_NAMES.get(f"archive/{platform}" if platform else kind, "this subject")


def tool_fits(name):
    """The fit keys REA's metadata gives this tool (its own, else its contract group's), or None when the studio's
    words do not know the tool."""
    w = words()
    entry = w["tools"].get(name)
    if not isinstance(entry, dict):
        return None
    own = entry.get("fits")
    group = w["groups"].get(entry.get("group")) or {}
    found = own if isinstance(own, list) else group.get("fits")
    return [str(k) for k in found] if isinstance(found, list) else None


def fits(name, keys):
    found = tool_fits(name)
    return found is not None and ("any" in found or bool(set(found) & set(keys)))


def fitting(kind, path=""):
    """The names of the catalogue's tools that fit a subject of this kind (and file), in the Tools page's order."""
    keys = fit_keys(kind, path)
    return [name for name in tool_names() if fits(name, keys)]


def own_key(kind, path=""):
    """A subject's own fit key: its kind, or for an app bundle whose file names its platform, archive/<platform>."""
    platform = platform_of(path) if kind == "archive" else ""
    return f"archive/{platform}" if platform else kind


def made_for(kind, path=""):
    """The REA contract kinds of the providers that read this kind of target (plain_words.json "providers")."""
    entry = words()["providers"].get(own_key(kind, path)) or {}
    return [str(k) for k in entry.get("kinds") or []]


def made(kind, path=""):
    """The fitting tools made for this subject: those whose REA contract kind is one of its providers' (not the ones
    that fit every subject), in the Tools page's order. The Tools page lists them first and folds the rest."""
    kinds = set(made_for(kind, path))
    tools = words()["tools"]
    return [name for name in fitting(kind, path)
            if (tools.get(name) or {}).get("kind") in kinds and "any" not in (tool_fits(name) or [])]


# ---- plain words for a tool's fields ----

_ABBREVIATIONS = {"ms": "in milliseconds", "id": "ID", "ids": "IDs", "max": "maximum", "min": "minimum", "dir": "folder",
                  "url": "URL", "urls": "URLs", "cdp": "browser debugging", "pid": "process ID", "apk": "APK", "abi": "ABI",
                  "objc": "Objective-C", "json": "JSON", "html": "HTML", "http": "HTTP", "sha256": "SHA-256", "ui": "UI",
                  "tls": "TLS", "dns": "DNS", "os": "OS", "tty": "terminal", "argv": "arguments", "args": "arguments"}


def readable(name):
    """A field's raw name as words: its parts in sentence case, known short forms spelled out
    ("max_file_bytes" -> "Maximum file bytes", "observation_ms" -> "Observation, in milliseconds")."""
    parts = [p for p in re.split(r"[_\-\s]+|(?<=[a-z])(?=[A-Z])", str(name or "")) if p]
    if not parts:
        return ""
    words_ = []
    for p in parts:
        low = p.lower()
        spelled = _ABBREVIATIONS.get(low, low)
        words_.append((", " if spelled.startswith("in ") and words_ else "") + spelled)
    text = " ".join(words_).replace(" , ", ", ")
    return text[:1].upper() + text[1:]


def field_description(spec):
    """A field's own description, as the Tools page's form reads it (static/js/forms.js shape): its own, else the one
    branch of an anyOf/oneOf that is not null."""
    spec = spec if isinstance(spec, dict) else {}
    own = spec.get("description") if isinstance(spec.get("description"), str) else ""
    branches = spec.get("anyOf") if isinstance(spec.get("anyOf"), list) else spec.get("oneOf") if isinstance(spec.get("oneOf"), list) else None
    if branches is not None and not own:
        live = [b for b in branches if isinstance(b, dict) and not (b.get("type") == "null" or b.get("type") == ["null"])]
        if len(live) == 1 and not all("enum" in b or "const" in b for b in live):
            return field_description(live[0])
    return own


def field_words(tool_name, key, description):
    """{"label", "help", "plain"} for one field: the plain words written from REA's description when they were written
    from this very description; else the plain reading of a field REA describes not at all; else its name as words,
    with REA's description as its help (plain: false)."""
    w = words()
    for entry in w["fields"].get(key) or []:
        if isinstance(entry, dict) and description and entry.get("from") == description:
            return {"label": str(entry.get("label") or readable(key)), "help": str(entry.get("help") or ""), "plain": True}
    if not description:
        label = w["names"].get(f"{tool_name}.{key}") or w["names"].get(key)
        return {"label": str(label or readable(key)), "help": "", "plain": bool(label)}
    return {"label": readable(key), "help": description, "plain": False}


def _fields(name, schema):
    props = schema.get("properties") if isinstance(schema, dict) and isinstance(schema.get("properties"), dict) else {}
    return {key: field_words(name, key, field_description(spec)) for key, spec in props.items()}


def _category(name):
    for label, needles in _RULES:
        if any(n in name for n in needles):
            return label
    return "Other"


def order():
    """Category labels in the order the Tools page shows them."""
    return [label for label, _ in _RULES] + ["Other"]


def _hints(annotations):
    """(read_only, destructive, open_world) by the MCP defaults: a tool that does not say it is
    read-only may change state, and one that does not say otherwise may be destructive and reach
    beyond the target."""
    read_only = annotations.get("readOnlyHint") is True
    destructive = not read_only and annotations.get("destructiveHint", True) is not False
    open_world = annotations.get("openWorldHint", True) is not False
    return read_only, destructive, open_world


def _prompt(raw):
    args = []
    for arg in raw.get("arguments") or []:
        if isinstance(arg, dict) and isinstance(arg.get("name"), str) and arg["name"]:
            # a workflow's argument: its name as words for its label, REA's description as its help
            args.append({"name": arg["name"], "description": str(arg.get("description") or ""),
                         "required": arg.get("required") is True,
                         "label": str(words()["names"].get(arg["name"]) or readable(arg["name"]))})
    # its plain line ("" for a workflow the studio's words do not know: the page shows REA's own description)
    return {"name": raw["name"], "title": raw.get("title") or raw["name"],
            "description": raw.get("description") or "", "arguments": args,
            "plain": str(words()["prompts"].get(raw["name"]) or "")}


def load():
    """The parsed catalogue, cached by the file's mtime and size. None when REA is not built yet."""
    global _cache
    path = config.rea_catalog_file()
    if path is None:
        return None
    try:
        st = path.stat()
        mtime = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    with _lock:
        if _cache and _cache[0] == (str(path), mtime):
            return _cache[1]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    tools = []
    known = words()["tools"]
    for tool in raw.get("tools") or []:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"]:
            continue
        annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
        read_only, destructive, open_world = _hints(annotations)
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        own = known.get(tool["name"]) if isinstance(known.get(tool["name"]), dict) else {}
        tools.append({
            "name": tool["name"],
            "title": tool.get("title") or tool["name"],
            "description": tool.get("description") or "",
            # the studio's plain line ("" for a tool its words do not know: the page shows REA's text, marked as such),
            # REA's contract group and kind, and the fit keys REA's metadata gives it (None: not known to the studio)
            "plain": str(own.get("plain") or ""),
            "group": str(own.get("group") or ""),
            "contract_kind": str(own.get("kind") or ""),
            "fits": tool_fits(tool["name"]),
            "fields": _fields(tool["name"], schema),
            "category": _category(tool["name"]),
            "inputSchema": schema,
            "annotations": annotations,
            "read_only": read_only,
            "destructive": destructive,
            "open_world": open_world,
        })
    tools.sort(key=lambda t: (order().index(t["category"]), t["title"]))
    info = raw.get("info") if isinstance(raw.get("info"), dict) else {}
    parsed = {
        "tools": tools,
        "by_name": {t["name"]: t for t in tools},
        "prompts": [_prompt(p) for p in (raw.get("prompts") or [])
                    if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"]],
        "instructions": raw.get("instructions") or "",
        "version": str(info.get("version") or ""),
        "count": len(tools),
    }
    with _lock:
        _cache = ((str(path), mtime), parsed)
    return parsed


def instructions():
    parsed = load()
    return parsed["instructions"] if parsed else ""


def tool_names():
    parsed = load()
    return [t["name"] for t in parsed["tools"]] if parsed else []


def tool(name):
    """One tool as the Tools page shows it, or None."""
    parsed = load()
    return parsed["by_name"].get(name) if parsed and isinstance(name, str) else None


def has_tool(name):
    return tool(name) is not None


def is_destructive(name):
    """Whether REA marks this tool as one that may change or destroy state (MCP destructiveHint)."""
    found = tool(name)
    return bool(found and found["destructive"])


def prompt(name):
    """One of REA's prompts ({name, title, description, arguments}), or None."""
    parsed = load()
    if not parsed or not isinstance(name, str):
        return None
    return next((p for p in parsed["prompts"] if p["name"] == name), None)


def analysis_setting_specs():
    """{setting name: schema of its value}, read from update_analysis_settings' input schema.
    Empty when REA is not built or the tool's schema has an unexpected shape."""
    found = tool("update_analysis_settings")
    if not found:
        return {}
    items = (((found["inputSchema"].get("properties") or {}).get("changes") or {}).get("items") or {})
    specs = {}
    for option in items.get("anyOf") or items.get("oneOf") or []:
        props = option.get("properties") if isinstance(option, dict) else None
        if not isinstance(props, dict):
            continue
        name = (props.get("setting") or {}).get("const")
        if isinstance(name, str) and isinstance(props.get("value"), dict):
            specs[name] = props["value"]
    return specs


def catalogue():
    """What the Tools page shows: tools grouped by category, the prompts, counts."""
    parsed = load()
    if parsed is None:
        return {"ready": False, "categories": [], "prompts": [], "count": 0, "version": ""}
    groups = {}
    for item in parsed["tools"]:
        groups.setdefault(item["category"], []).append(item)
    categories = [{"name": label, "tools": groups[label]} for label in order() if label in groups]
    return {"ready": True, "categories": categories, "prompts": parsed["prompts"],
            "count": parsed["count"], "version": parsed["version"]}
