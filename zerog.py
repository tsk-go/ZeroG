#!/usr/bin/env python3
"""ZeroG developer tools. Run from your copy of the example repo with Python 3.11 or newer."""
import argparse
import ast
import contextlib
import hashlib
import importlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULE_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}")
CATALOG = ROOT / "catalog.py"
KINDS = ("widget", "dashboard", "service", "workers", "library", "hook", "controller", "planner", "starport", "theme", "models", "radar", "system")
ADDONS = ("home", "road", "dashboard", "service", "workers", "hook")
TARGETS = {"controller": "lateral.controller", "planner": "planner.longitudinal", "starport": "starport.distance"}
SERVICE = '''def handle(event, data, context):
  if event == "action":
    context.state.clear()
  count = context.state.get("count", 0) + int(event == "tick")
  context.state["count"] = count
  return {"value": count, "history": list(range(max(0, count - 15), count + 1))}
'''
HOOK = '''def apply(next_call, settings, *args, **kwargs):
  return next_call(*args, **kwargs)
'''
RADAR = '''class Radar:
  def __init__(self, platform, settings):
    self.platform = platform
    self.settings = settings

  def update(self, packets, speed):
    # No complete scan yet. Never report an empty road without a verified scan.
    return None
'''
RADAR2 = '''class Radar:
  def __init__(self, platform, settings, fingerprint):
    self.platform = platform
    self.settings = settings
    self.fingerprint = fingerprint  # bus -> CAN ID -> length in bytes. Empty during the build check.

  def update(self, packets, speed):
    # Return a list only for a completed scan. Use None between scans.
    return {"status": "searching", "reason": "Waiting for the first scan"}
'''
UPLOAD = """set -eu
parked() {
  test "$(cat /data/params/d/IsOffroad)" = 1 && test "$(cat /data/params/d/IsEngaged)" = 0
}
parked
umask 077
dir=/data/starpilot/zerog
mkdir -p "$dir"
file=$(mktemp "$dir/.upload.XXXXXX")
trap 'rm -f "$file"' EXIT
cat > "$file"
test "$(sha256sum "$file" | cut -d' ' -f1)" = EXPECTED_DIGEST
parked
mv "$file" "$dir/inbox.zip"
"""


def require(condition, why):
  if not condition:
    raise ValueError(why)


def dumps(data):
  return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def folder(key):
  require(MODULE_ID.fullmatch(key), "Use a short module ID with letters, numbers, underscores or dashes")
  dest = ROOT / "modules" / key
  require(not dest.parent.is_symlink() and not dest.is_symlink(), "Refusing a linked module directory")
  return dest


EVENT_ACCESS = {
  "navigation": "navigation", "route": "navigation", "externalgps": "location", "location": "location", "model": "models",
  "sensors": "sensors", "rotation": "sensors", "vehicle": "vehicle", "controls": "vehicle", "engage": "vehicle",
  "disengage": "vehicle", "radar": "vehicle", "action": "actions", "shortcut": "actions",
}


def signal_service(event, field):
  return f'''def handle(event, data, context):
  if event == "action":
    context.state.clear()
    return {{"value": "—", "history": []}}
  if event != {event!r} or {field!r} not in data:
    return None
  value = data[{field!r}]
  if type(value) not in (int, float):
    return {{"value": str(value)[:64]}}
  history = context.state.setdefault("history", [])
  history.append(round(value, 2))
  del history[:-32]
  return {{"value": history[-1], "history": history}}
'''


def scaffold(args):
  key, kind = args.id, args.kind
  require(type(args.experimental) is bool, "Choose whether this module is experimental")
  require(kind == "radar" or args.radar_api is None, "Use --radar-api with --kind radar")
  signal = getattr(args, "signal", None)
  if signal:
    event, _, field = signal.partition(".")
    streams = api(args.starpilot).get("streams", {})
    require(kind == "dashboard" and event in streams and field in streams[event][1], "Choose an available dashboard signal")
  include = set(args.include)
  head_pose = getattr(args, "head_pose", False)
  if head_pose:
    require((kind == "hook" or "hook" in include) and args.target == "road.render", "Use --head-pose with a road.render hook")
    require(api(args.starpilot)["versions"].get("HeadPose") == 1, "This checkout does not support head pose")
  if "workers" in include or kind == "workers":
    require(api(args.starpilot)["versions"].get("Workers") == 1, "This checkout does not support background workers")
  require(not include or kind in {"widget", "dashboard", "service", "workers", "hook", *TARGETS}, "Choose an extension starter to combine components")
  dest = folder(key)
  require(not dest.exists(), f"{dest} already exists")
  if kind == "system":
    require(args.source, "Supply --from FEATURE_REF. Add --platform for vehicle changes.")
    flags = [flag for platform in args.platform for flag in ("--platform", platform)]
    run_catalog(args.starpilot, "--draft", "--system", key, "--from", args.source,
                "--experimental", str(args.experimental).lower(), *flags, *(["--dashcam"] if args.dashcam else []))
    return {"created": str(dest), "next": "Review the imported files and module.json, then run test."}
  title = args.name or key.replace("-", " ").replace("_", " ").title()
  item = {"id": key, "name": title, "version": "0.1.0", "author": args.author, "description": title, "experimental": args.experimental}
  files = {}
  if kind == "theme":
    style = {"palette": {"text": "#FFFFFFFF", "cardFill": "#191631E6", "cardBorder": "#BB95FFFF"}}
    item["starboard"] = {"version": 1, "styles": [dict(style, name=title[:32])]}
    files["theme.json"] = dumps(style)
  elif kind == "models":
    require(args.repository, "Specify --repository with a model repository URL")
    files["models.json"] = dumps({"repository": args.repository})
  elif kind == "radar":
    require(args.platform, "Specify the real --platform for this decoder")
    item["port"] = {"platforms": args.platform, "radar": args.radar_api or 1, "dashcam": args.dashcam, "firmware": {}}
    files["radar.py"] = RADAR2 if args.radar_api == 2 else RADAR
  else:
    ext = item["extension"] = {"version": 1, "access": []}
    if kind == "library":
      ext.update(access=["python"], exports=["transform"])
      files["extension/library.py"] = "def transform(value):\n  return value\n"
    else:
      item["settings"] = []
      primary = "hook" if kind in TARGETS else "home" if kind == "widget" else kind
      include.add(primary)
      if "dashboard" in include:
        include.add("service")

      def switch(part, label):
        if primary == "dashboard" and part == "service" and not args.include:
          return "active"
        key = "active" if part == primary else part
        item["settings"].append({"id": key, "type": "toggle", "label": label, "default": True})
        return key

      if "hook" in include:
        target = args.target or TARGETS.get(kind)
        require(target, "Choose --target using the api command")
        checkout = Path(args.starpilot).resolve() if args.starpilot else None
        check = None
        if checkout and (checkout / "openpilot/starpilot/software/zerog_extensions.py").is_file():
          check = getattr(release_module(checkout, "software.zerog_extensions"), "driving_binding", None)
        # Older checkouts require the original disclosure for all non-display hooks.
        driving = check(target) if check else target not in ("audio.load", "road.render") and not target.startswith((
          "starport.", "home.", "openpilot.starpilot.ui.", "openpilot.selfdrive.ui.", "openpilot.starpilot.system.starport."))
        ext["access"] += ["python", "driving"] if driving else ["python"]
        ext["bindings"] = {target: {"handler": "apply", "when": switch("hook", "Enable " + title[:32])}}
        files["extension/hooks.py"] = ("async " + HOOK.replace("return next_call", "return await next_call")
                                       if target.endswith("@async") else HOOK)
      if head_pose:
        ext["access"].extend(["display", "head_pose"])
        files["extension/hooks.py"] = """def apply(next_call, settings, *args, **kwargs):
  pose = next_call.head_pose
  _offset = (pose.x, pose.y) if pose is not None else (0.0, 0.0)
  result = next_call(*args, **kwargs)
  # Apply _offset to your own layer here. Leave the road view and alerts in place.
  return result
"""
      if "workers" in include:
        ext["access"].extend(["python", "storage"])
        ext["workers"] = {
          "capture": {"mode": "driving", "when": switch("capture", "Collect samples"), "intervalMs": 100, "outputs": ["samples"]},
          "process": {"mode": "parked", "when": switch("process", "Process while parked"), "intervalMs": 1000, "outputs": ["result"]},
        }
        files["extension/worker_capture.py"] = """import json
import time


def step(context):
  now = time.monotonic()
  if hasattr(context, "previous"):
    samples = context.state.setdefault("samples", [])
    samples.append(round((now - context.previous) * 1000, 2))
    del samples[:-100]
    if len(samples) == 100:
      context.snapshots.publish("samples", json.dumps(samples).encode())
      samples.clear()
  context.previous = now
"""
        files["extension/worker_process.py"] = """import json


def step(context):
  raw = context.snapshots.read("samples")
  if raw and raw != getattr(context, "processed", None):
    samples = json.loads(raw)
    result = {"meanIntervalMs": sum(samples) / len(samples)}
    context.snapshots.publish("result", json.dumps(result).encode())
    context.processed = raw
"""
      if "service" in include:
        ext["access"].append("python")
        events = ["startup", "tick"]
        ext["service"] = {"events": events, "mode": "parked", "period": 5, "when": switch("service", "Run while parked")}
        files["extension/service.py"] = SERVICE
        if signal:
          events[:] = ["startup", event]
          if event in EVENT_ACCESS:
            ext["access"].append(EVENT_ACCESS[event])
          files["extension/service.py"] = signal_service(event, field)
      views = []
      if "home" in include:
        when = switch("home", "Show on home screen")
        views.extend([{"id": "tile", "surface": "home", "title": title, "text": "Tap to open", "animation": "orbit", "open": "details", "when": when},
                      {"id": "details", "surface": "galaxy", "title": title, "text": "Ready", "when": when}])
        files["extension/content.json"] = "{}\n"
      if "road" in include:
        views.append({"id": "road", "surface": "road", "title": title, "text": "Ready", "when": switch("road", "Show on road")})
      if "dashboard" in include:
        ext["access"].append("actions")
        events.append("action")
        when = switch("dashboard", "Show in Galaxy")
        views.extend([{"id": "summary", "surface": "galaxy.home", "title": title, "key": "value", "chart": "history", "open": "detail", "when": when},
                      {"id": "detail", "surface": "galaxy.home", "title": title, "page": "detail", "key": "value", "action": "reset", "when": when}])
      if views:
        ext["views"] = views
        ext["access"].append("display")
      ext["access"] = sorted(set(ext["access"]))
  dest.parent.mkdir(exist_ok=True)
  with tempfile.TemporaryDirectory(dir=ROOT) as temp:
    draft = Path(temp) / key
    for path, code in files.items():
      p = draft / "files" / path
      p.parent.mkdir(parents=True, exist_ok=True)
      p.write_text(code)
    (draft / "module.json").write_text(dumps(item))
    draft.rename(dest)
  return {"created": str(dest), "files": list(files), "next": "Edit module.json and the generated files, then run test."}


def run_catalog(checkout, *flags, draft=None):
  result = subprocess.run([sys.executable, "-B", CATALOG, "--starpilot", checkout, *flags], cwd=ROOT, input=draft,
                          capture_output=True, timeout=180, check=False)
  require(result.returncode == 0, result.stderr.decode(errors="replace").strip().split("error: ")[-1][-2000:])
  return result


def emit_catalog(checkout, ids):
  return run_catalog(checkout, "--emit", *(f"--only={key}" for key in ids))


def flat_catalog(raw):
  data = json.loads(raw)
  for edition in data.pop("editions", []):
    data["format"] = max(edition["format"], data["format"])
    data["modules"].extend(edition["modules"])
  data["modules"].sort(key=lambda item: item["id"])
  return data


def diagnose(checkouts, ids=()):
  reports = []
  for checkout in checkouts:
    report = {"release": str(checkout)}
    try:
      result = emit_catalog(checkout, ids)
      catalog = flat_catalog(result.stdout)
      report.update(ok=True, format=catalog["format"], packages=[p["id"] for p in catalog["modules"]],
                    notes=result.stderr.decode().splitlines())
      if not ids:
        path = ROOT / "zerog.json"
        report["current"] = path.exists() and path.read_bytes() == result.stdout
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
      report.update(ok=False, error=str(error))
    reports.append(report)
  return {"ok": all(r["ok"] for r in reports), "results": reports}


def bundle(checkout, ids):
  raw = emit_catalog(checkout, ids).stdout
  contents = io.BytesIO()
  with zipfile.ZipFile(contents, "w") as archive:
    archive.writestr(zipfile.ZipInfo("zerog.json"), raw)
    for item in flat_catalog(raw)["modules"]:
      for f in item["files"]:
        file = folder(item["id"]) / "files" / f["path"]
        require(file.resolve().is_relative_to(ROOT) and file.stat().st_size <= 40 * 1024**2, "Unexpected upload file")
        data = file.read_bytes()
        require(hashlib.sha256(data).hexdigest() == f["sha256"], "Files changed while building. Retry.")
        archive.writestr(zipfile.ZipInfo(file.relative_to(ROOT).as_posix()), data)
        require(contents.tell() <= 40 * 1024**2 and len(archive.filelist) <= 512, "Use a smaller development catalog")
  require(contents.tell() <= 40 * 1024**2, "Development catalog exceeds 40 MiB")
  return contents.getvalue()


def release_module(checkout, name):
  if sys.path[0] != str(checkout):
    sys.path.insert(0, str(checkout))
  module = importlib.import_module("openpilot.starpilot." + name)
  require(Path(module.__file__).resolve().is_relative_to(checkout), "Use a trusted StarPilot checkout")
  return module


def api(checkout, query=""):
  path = checkout / "openpilot/starpilot/zerog_api.json"
  require(path.is_file(), "This checkout has no ZeroG API. Choose a release with ZeroG support.")
  contract = json.loads(path.read_bytes())
  require(type(contract) is dict and all(type(v) is int for v in contract.values()), "Invalid ZeroG API list in this checkout")
  ext = release_module(checkout, "software.zerog_extensions") if contract.get("Extensions") == 1 else None
  bindings = ext.BINDINGS if ext else {}
  if not query:
    needs = {"workers": "Workers", "theme": "StarBoard", "models": "Models", "radar": "Radar", "system": "System"}
    available = [kind for kind in KINDS if contract.get(needs.get(kind, "Extensions")) == 1]
    result = {"versions": contract, "templates": available, "bindings": bindings}
    if (path.parent / "software/zerog_plan.py").is_file():
      plan = release_module(checkout, "software.zerog_plan")
      result["categories"] = getattr(plan, "CATEGORIES", ())
      result["level"] = getattr(plan, "FORMAT", None)
      if hasattr(plan, "framework_version"):
        result["zeroGVersion"] = plan.framework_version(contract)
    if ext:
      if contract.get("DriveEvents") == 1:
        result.update(driveEvents=ext.DRIVE_EVENTS, audioEvents=ext.AUDIO_EVENTS)
      result.update(fields=sorted(ext.ROOT_KEYS), access=ext.ACCESS, events=ext.EVENTS, streams=ext.STREAMS, surfaces=ext.SURFACES)
    return result
  require(contract.get("Hooks") == 1, "This release doesn't support runtime hooks")
  hooks = release_module(checkout, "software.zerog_hooks")
  query = query.casefold()
  matches = []
  aliases = {value: key for key, value in bindings.items()}
  for root in ("openpilot", "opendbc_repo/opendbc/car"):
    for file in sorted((checkout / root).rglob("*.py")):
      if file.is_symlink() or file.stat().st_size > 2_000_000:
        continue
      module = ".".join(file.relative_to(checkout).with_suffix("").parts).removeprefix("opendbc_repo.")
      try:
        hooks.source_path(module + ":check")
        code = file.read_bytes()
        if query not in module.casefold() and query.encode() not in code.lower() and not any(
            query in k and v.startswith(module + ":") for k, v in bindings.items()):
          continue
        tree = ast.parse(code)
      except (OSError, SyntaxError, ValueError):
        continue
      for owner in [tree, *(n for n in tree.body if isinstance(n, ast.ClassDef))]:
        for node in owner.body:
          if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
          attr = ("" if owner is tree else owner.name + ".") + node.name
          kind = "async" if isinstance(node, ast.AsyncFunctionDef) else ""
          if any(isinstance(d, ast.Name) and d.id == "property" for d in node.decorator_list):
            kind = "get"
          if any(isinstance(d, ast.Attribute) and d.attr == "setter" for d in node.decorator_list):
            kind = "set"
          target = module + ":" + attr + ("@" + kind if kind else "")
          alias = aliases.get(target)
          if query not in target.casefold() and query not in (alias or ""):
            continue
          try:
            hooks.source_path(target)
            if contract.get("Hooks2") == 1:
              hooks.definition(code, attr, target, kind)
            else:
              if kind:
                continue
              hooks.definition(code, attr, target)
          except ValueError:
            continue
          matches.append({"target": target, "alias": alias, "line": node.lineno, "signature": ast.unparse(node.args)})
          if len(matches) == 50:
            return {"targets": matches, "truncated": True}
  return {"targets": matches, "truncated": False}


def settings_for(item, path):
  from openpilot.starpilot.galaxy import zerog
  rows = zerog.settings_schema(item.get("settings", []))
  values = {row["id"]: row["default"] for row in rows if row["type"] != "secret"}
  if path:
    selected = json.loads(path.read_bytes())
    require(isinstance(selected, dict), "Use a JSON object keyed by setting ID")
    for key, value in selected.items():
      row = next((r for r in rows if r["id"] == key), None)
      require(row is not None and row["type"] != "secret" and zerog.valid_setting(row, value), f"Unknown setting or invalid value for {key}")
    values.update(selected)
  return values


def samples(path, binding, service):
  if not path:
    require(not binding, "Pass --events with args, kwargs and stock for each sample")
    rows = [{"event": name, "data": {"time": 1.0} if name == "tick" else {}} for name in ("startup", "tick") if name in service["events"]]
    return rows or [{"event": "shortcut", "data": {"id": key}} for key in service.get("shortcuts", {})]

  require(path.stat().st_size <= 4 * 1024**2, "Use up to 4 MiB of JSON lines")
  rows = []
  for number, line in enumerate(path.read_text().splitlines(), 1):
    if not line.strip():
      continue
    where = f"{path.name} line {number}"
    try:
      row = json.loads(line)
    except json.JSONDecodeError as error:
      raise ValueError(f"{where}: {error.msg}") from error
    require(isinstance(row, dict), f"{where}: expected a JSON object")
    if binding:
      require("stock" in row and isinstance(row.get("args", []), list) and isinstance(row.get("kwargs", {}), dict),
              f"{where}: provide stock, an optional args list and an optional kwargs object")
    else:
      require(row.get("event") in service["events"], f"{where}: expected one of {', '.join(service['events'])}")
      if row["event"] == "shortcut":
        require(isinstance(row.get("data"), dict) and row["data"].get("id") in service.get("shortcuts", {}), f"{where}: unknown shortcut ID")
    rows.append(row)
    require(len(rows) <= 10000, "Supply at most 10000 events")
  return rows


def replay_hook(callback, binding, settings, row, geometry=None):
  import asyncio
  import copy
  called = False

  def next_call(*a, **kw):
    nonlocal called
    require(not called, "A hook can call next_call only once per sample")
    called = True
    return copy.deepcopy(row["stock"])

  async def async_next(*a, **kw):
    return next_call(*a, **kw)

  if geometry:
    pose = row.get("head_pose")
    if pose is not None:
      require(type(pose) is dict and set(pose) == {"x", "y", "pitch", "yaw", "roll"}, "Supply x, y, pitch, yaw, roll or null for head_pose")
      pose = geometry(**pose)
      require(pose is not None, "Invalid head pose coordinates or angles")
    next_call.head_pose = pose
  call = async_next if binding.endswith("@async") else next_call
  result = callback(call, settings, *row.get("args", []), **row.get("kwargs", {}))
  if asyncio.iscoroutine(result):
    result = asyncio.run(result)
  output = {"stock": row["stock"], "result": copy.deepcopy(result), "changed": result != row["stock"]}
  if geometry:
    output["head_pose"] = pose._asdict() if pose else None
  return output


def simulate(args, catalog):
  """Explicit, local execution in a disposable process. Never run code you haven't reviewed."""
  import copy
  import shutil
  zerog = release_module(args.starpilot, "galaxy.zerog")
  entry = next(m for m in catalog["modules"] if m["id"] == args.id)
  item = zerog.package({"host": "github", "project": "local", "branch": "main", "commit": "0" * 40}, entry)
  item.update(source="local", settingValues=settings_for(item, args.settings))
  port = item.get("port", {})
  spec = port.get("extension", {})
  direct = args.binding in port.get("targets", {})
  if args.binding:
    binding = port["targets"][args.binding] if direct else spec.get("bindings", {}).get(args.binding)
    component = {"handler": binding} if isinstance(binding, str) else binding
  else:
    component = spec.get("service")
  require(component, "Choose a declared --binding or a module with a service")
  settings = item["settingValues"]
  if "when" in component and settings.get(component["when"]) is not True:
    return {"skipped": "Disabled by " + component["when"], "results": []}
  if args.binding and component.get("optional"):
    def source(path):
      return (args.starpilot / path).read_bytes()

    if direct:
      hooks = release_module(args.starpilot, "software.zerog_hooks")
      skipped = hooks.check(port["targets"], (folder(args.id) / "files/hooks.py").read_bytes(), source)
    else:
      _, skipped = release_module(args.starpilot, "software.zerog_extensions").resolve(item, source)
    if args.binding in skipped:
      return {"skipped": f"{args.binding} is unavailable on this release", "results": []}
  require(not spec.get("imports"), "Replay cross-source dependencies on a dedicated bench with those versions installed")
  rows = samples(args.events, args.binding, spec.get("service"))
  require(rows, "Supply at least one matching sample with --events")
  with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    if direct:
      hooks = release_module(args.starpilot, "software.zerog_hooks")
      sha = next(f["sha256"] for f in item["files"] if f["path"] == "hooks.py")
      module = hooks.load(folder(args.id) / "files/hooks.py", sha)
      callback = getattr(module, component["handler"])
    else:
      ext = release_module(args.starpilot, "software.zerog_extensions")
      shutil.copytree(folder(args.id) / "files/extension", base / ext.location(item["manifest"]))
      if args.binding:
        callback = getattr(ext.code_module(base, item, [item], "hooks"), component["handler"])
    if args.binding:
      geometry = None
      if not direct and args.binding == "road.render" and "head_pose" in spec["access"]:
        geometry = release_module(args.starpilot, "software.zerog_pose").geometry
      return measured(rows, lambda row: replay_hook(callback, args.binding, settings, row, geometry))

    services = release_module(args.starpilot, "software.zerog_services")
    context = services.Context(base, base, item, [item])
    handle = ext.code_module(base, item, [item], "service").handle
    last = {}

    def run(row):
      nonlocal last
      if hasattr(context, "outbox"):
        context.outbox.clear()
      value = handle(row["event"], row.get("data", {}), context)
      if value is not None:
        last = copy.deepcopy(services.output(value))
      result = {"event": row["event"], "data": last}
      if getattr(context, "outbox", None):
        result["messages"] = copy.deepcopy(context.outbox)
      return result
    return measured(rows, run)


def measured(rows, callback):
  results = []
  longest = 0
  cpu = time.process_time_ns()
  for row in rows:
    start = time.perf_counter_ns()
    results.append(callback(row))
    longest = max(longest, time.perf_counter_ns() - start)
  return {"results": results, "metrics": {"cpuMs": round((time.process_time_ns() - cpu) / 1e6, 3), "maxCallUs": round(longest / 1000)}}


def preview(args, inline=False):
  import html
  ext_api = release_module(args.starpilot, "software.zerog_extensions")
  from openpilot.starpilot.software.zerog_services import output
  from openpilot.starpilot.software.zerog_views import layout
  def render():
    item = json.loads((folder(args.id) / "module.json").read_bytes())
    ext = item.get("extension", item.get("port", {}).get("extension", {}))
    settings = settings_for(item, args.settings)
    values = json.loads(args.data.read_bytes()) if args.data else {}
    require(isinstance(values, dict), "Use a JSON object or the result of a service replay")
    samples = values.get("results")
    if isinstance(samples, list) and samples and isinstance(samples[-1], dict):
      require("event" in samples[-1], "Use a service replay for --data")
      values = samples[-1]["data"]
    values = output(values)
    result = {}
    for device, width, height in (("C3", 2160, 1080), ("C3X", 2160, 1080), ("C4", 536, 240), ("Galaxy", 390, 844)):
      offsets = {}
      body = []
      top = 18
      for view in ext.get("views", []):
        if not ext_api.enabled(view, settings):
          continue
        surface = view["surface"]
        if surface.startswith("galaxy") != (device == "Galaxy"):
          continue
        side = view.get("position", "left")
        pos = (surface, side) if device != "Galaxy" else "phone"
        index = offsets.get(pos, 0)
        offsets[pos] = index + 1
        if device == "Galaxy":
          chart = values.get(view.get("chart"))
          plot = isinstance(chart, list) and len(chart) > 1
          link = "Opens " + view["open"] if view.get("open") else ""
          action = "Action · " + view["action"].replace("_", " ") if view.get("action") else ""
          caption = "    /    ".join(s for s in (link, action) if s)
          label = view["id"] + "  ·  " + ("Detail page" if view.get("page") else surface)
          x, y, w = 16, top, width - 32
          h = 118 + (76 if plot else 0) + (28 if caption else 0)
          top += h + 16
          height = max(height, top)
        else:
          if height <= 300 and surface == "home" and any(v > 0 for k, v in offsets.items() if k != pos and k[0] == "home"):
            continue
          if height <= 300 and surface == "home" and index:
            continue
          if surface == "road" and view.keys() & {"shape", "size", "width", "height"}:
            require(api(args.starpilot)["versions"].get("RoadCardSize") == 1, "Update StarPilot to preview custom road cards")
            x, y, w, h = layout(width, height, side, index, road=True, view=view)
            require(type(w) is int and type(h) is int and 24 <= w <= 476 and 24 <= h <= 240, "Invalid road card size")
          else:
            x, y, w, h = layout(width, height, side, index, surface == "road")
        color = view.get("accent", "#AB82FF")
        require(re.fullmatch(r"#[a-fA-F0-9]{6}", color), "Invalid accent")
        title = html.escape(view["title"][:24])
        raw = values.get(view["key"], "—") if view.get("key") else view.get("text", "")
        value = html.escape((str(raw) + view.get("unit", ""))[:24])
        if device == "Galaxy":
          body.extend([f'<svg x="{x}" y="{y}" width="{w}" height="{h}" fill="#FAF7FF">',
                       f'<rect width="{w}" height="{h}" rx="22" fill="#19182C" stroke="#39364F"/>',
                       f'<text x="21" y="30" font-size="14" fill="{color}">{html.escape(label[:40])}</text>',
                       f'<text x="21" y="60" font-weight="bold" font-size="20">{title}</text>',
                       f'<text x="21" y="98" font-size="24">{value}</text>'])
          if plot:
            lo, span = min(chart), max(chart) - min(chart) or 1
            points = " ".join(f"{21 + n * (w-42) / (len(chart)-1):.1f},{171 - 54 * (v-lo)/span:.1f}" for n, v in enumerate(chart))
            body.append(f'<polyline points="{points}" stroke="{color}" fill="none" stroke-width="3"/>')
          if caption:
            body.append(f'<text x="21" y="{h-19}" font-size="15" fill="{color}">{html.escape(caption[:38])}</text>')
          body.append("</svg>")
          continue
        if surface == "road" and view.get("shape") == "round":
          text = (str(raw) + view.get("unit", "") if raw != "" else view["title"])[:6]
          body.extend([f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="0 0 100 100">',
                       f'<circle cx="50" cy="50" r="48" fill="#19182C" stroke="{color}" stroke-width="4"/>',
                       f'<text x="50" y="50" text-anchor="middle" dominant-baseline="central" fill="white" '
                       f'font-size="{19 if len(text) > 4 else 32}">{html.escape(text)}</text></svg>'])
          continue
        size = min(26, int(h * .30))
        body.extend([f'<svg x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}">',
                     f'<rect width="{w}" height="{h}" rx="{h//5}" fill="#19182C"/>',
                     f'<circle cx="{h//2}" cy="{h//2}" r="{h//7}"/>',
                     f'<text x="{h}" y="{h*.42}" font-size="{size}">{title}</text>',
                     f'<text x="{h}" y="{h*.83}" font-size="{size}" fill="white">{value}</text></svg>'])
      if body:
        if inline and device == "Galaxy":
          height = top
        result[device] = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" font-family="sans-serif">' +
                          '<rect width="100%" height="100%" fill="#090914"/>' + "".join(body) + "</svg>")
    require(result, "No enabled views to preview with these settings")
    return result
  frames = render()
  if inline:
    return frames
  if not args.live:
    args.output.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, svg in frames.items():
      file = args.output / (name + ".svg")
      require(not file.is_symlink(), "Refusing a linked preview file")
      file.write_text(svg)
      paths.append(str(file))
    return {"previews": paths}
  from http.server import BaseHTTPRequestHandler, HTTPServer
  class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
      if self.path != "/" or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
        self.send_error(404)
        return
      try:
        panels = "".join(f"<h2>{name}</h2>{svg}" for name, svg in render().items())
      except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        panels = "<p>" + html.escape(str(error)) + "</p>"
      body = ('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="2">' +
              '<meta name="viewport" content="width=device-width, initial-scale=1"><title>ZeroG preview</title>' +
              '<style>body{background:#090914;color:#FAF7FF;font:16px system-ui;margin:0 auto;max-width:1040px;padding:20px}' +
              'h1{font-size:24px}h2{color:#C2A0FF;font-size:17px}body>svg{display:block;max-width:100%;max-height:78vh;margin:auto}</style>' +
              '<h1>ZeroG preview</h1>' + panels)
      self.send_response(200)
      self.send_header("Content-Type", "text/html; charset=utf-8")
      self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
      self.end_headers()
      self.wfile.write(body.encode())
  with HTTPServer(("127.0.0.1", 0), Preview) as server:
    print(f"http://127.0.0.1:{server.server_port}/", flush=True)
    server.serve_forever()


def mcp(checkout, against=()):
  """Read-only stdio tools. The caller fixes the checkout before startup."""
  tools = [{"name": name, "description": desc, "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": props, "additionalProperties": False}}
           for name, desc, props in (
             ("api", "List ZeroG capabilities or search supported Python targets", {"query": {"type": "string", "maxLength": 120}}),
             ("validate", "Check all packages or selected IDs and their dependencies without executing package code",
              {"ids": {"type": "array", "items": {"type": "string", "maxLength": 80}, "maxItems": 64}}),
             ("templates", "List available starter types", {}))]
  for line in sys.stdin:
    request = {}
    try:
      request = json.loads(line)
      require(isinstance(request, dict) and request.get("jsonrpc") == "2.0", "Invalid request")
      method = request.get("method")
      if "id" not in request:
        continue
      if method == "initialize":
        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "zerog", "version": "1.0.0"}}
      elif method == "ping":
        result = {}
      elif method == "tools/list":
        result = {"tools": tools}
      elif method == "tools/call":
        params = request["params"]
        name = params["name"]
        args = params.get("arguments", {})
        require(name in ("api", "validate", "templates") and type(args) is dict and
                set(args) <= {"api": {"query"}, "validate": {"ids"}, "templates": set()}[name], "Invalid tool or arguments")
        query = args.get("query", "")
        require(isinstance(query, str) and len(query) <= 120, "Invalid query")
        ids = args.get("ids", [])
        require(type(ids) is list and len(ids) <= 64 and all(type(key) is str and MODULE_ID.fullmatch(key) for key in ids), "Invalid module IDs")
        if name == "validate":
          data = diagnose([checkout, *against], ids)
        elif name == "templates":
          data = {"templates": api(checkout)["templates"], "components": ADDONS}
        else:
          data = api(checkout, query)
        result = {"content": [{"type": "text", "text": dumps(data)}], "isError": data.get("ok") is False}
      else:
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32601, "message": "Method not found"}}), flush=True)
        continue
      response = {"result": result}
    except (KeyError, ValueError, TypeError, AttributeError, OSError, ImportError) as error:
      response = {"error": {"code": -32602, "message": str(error)}}
    print(json.dumps({"jsonrpc": "2.0", "id": request.get("id") if isinstance(request, dict) else None, **response}), flush=True)


def publish(args):
  def git(*flags):
    return subprocess.check_output(["git", "--no-optional-locks", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *flags],
                                   cwd=ROOT, text=True).strip()
  require(Path(git("rev-parse", "--show-toplevel")).resolve() == ROOT, "Use the package repository root")
  require(not git("status", "--porcelain"), "Commit the reviewed files and catalog first")
  raw = run_catalog(args.starpilot, "--emit").stdout
  require(raw == (ROOT / "zerog.json").read_bytes(), "Regenerate and commit zerog.json first")
  git("ls-files", "--error-unmatch", "zerog.json", *(f'modules/{m["id"]}/files/{f["path"]}'
                                                     for m in flat_catalog(raw)["modules"] for f in m["files"]))
  branch = git("symbolic-ref", "--short", "HEAD")
  require(git("rev-parse", "--abbrev-ref", "@{upstream}") == "origin/" + branch, "Use an existing same-name origin branch")
  remote = git("ls-remote", "--exit-code", "origin", "refs/heads/" + branch).split()[0]
  git("merge-base", "--is-ancestor", remote, "HEAD")
  head = git("rev-parse", "HEAD")
  if args.push:
    git("push", "origin", head + ":refs/heads/" + branch)
    require(git("ls-remote", "--exit-code", "origin", "refs/heads/" + branch).split()[0] == head, "Verify the remote revision")
  return {"branch": branch, "commit": head, "pushed": args.push}


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  sub = parser.add_subparsers(required=True, dest="command")
  for cmd in ("studio", "create", "api", "test", "preview", "simulate", "replay", "install", "publish", "mcp"):
    p = sub.add_parser(cmd)
    p.add_argument("--starpilot", type=Path, default=os.environ.get("STARPILOT"), help="Path to a trusted StarPilot release")
    if cmd in ("create", "preview", "simulate", "replay"):
      p.add_argument("id")
    if cmd == "create":
      p.add_argument("--kind", choices=KINDS, default="widget")
      p.add_argument("--experimental", choices=("true", "false"), required=True)
      p.add_argument("--radar-api", type=int, choices=(1, 2), help="Use 2 for startup CAN IDs and sensor status")
      p.add_argument("--signal", help="Subscribe a dashboard to a field from api, using event.field")
      p.add_argument("--name")
      p.add_argument("--author", default="Developer")
      p.add_argument("--target")
      p.add_argument("--head-pose", action="store_true", help="Read head position and rotation in a road.render hook")
      p.add_argument("--with", dest="include", action="append", default=[], choices=ADDONS, help="Add a component to an extension. Repeat as needed.")
      p.add_argument("--repository")
      p.add_argument("--from", dest="source")
      p.add_argument("--platform", action="append", default=[])
      p.add_argument("--dashcam", action="store_true")
    if cmd in ("test", "install"):
      p.add_argument("ids", metavar="ID", nargs="*", help="Limit to these modules and their dependencies. Defaults to the whole catalog.")
    if cmd == "studio":
      p.add_argument("--port", type=int, default=0)
      p.add_argument("--device", help="Configured SSH host for reviewing uploads while parked")
    if cmd in ("test", "studio", "mcp"):
      p.add_argument("--against", type=Path, action="append", default=[], help="Additional trusted release checkout. Repeat as needed.")
    if cmd == "api":
      p.add_argument("--search", default="")
    if cmd in ("preview", "simulate", "replay"):
      p.add_argument("--settings", type=Path, help="JSON setting IDs and values to try instead of their defaults")
    if cmd == "preview":
      p.add_argument("--output", type=Path, default=Path("previews"))
      p.add_argument("--data", type=Path)
      p.add_argument("--live", action="store_true")
    if cmd in ("simulate", "replay"):
      p.add_argument("--events", type=Path, required=cmd == "replay")
      p.add_argument("--binding", help="Compare a hook with recorded stock results")
      p.add_argument("--allow-code", action="store_true", help="Run the trusted module locally with your account's privileges")
    if cmd == "install":
      group = p.add_mutually_exclusive_group(required=True)
      group.add_argument("--output", type=Path)
      group.add_argument("--device", help="Already configured SSH host for your parked development device")
    if cmd == "publish":
      p.add_argument("--push", action="store_true", help="Push the reviewed HEAD to its existing upstream branch")
  args = parser.parse_args()
  if args.command != "create" or args.kind == "system":
    require(args.starpilot, "Set STARPILOT or pass --starpilot PATH to a trusted StarPilot checkout")
    args.starpilot = args.starpilot.resolve(strict=args.command != "test")
  if args.command == "create":
    args.experimental = args.experimental == "true"
    return scaffold(args)
  if args.command == "test":
    return diagnose([args.starpilot, *(p.resolve() for p in args.against)], args.ids)
  if args.command == "api":
    return api(args.starpilot, args.search)
  if args.command == "studio":
    from studio import serve
    return serve(args, sys.modules[__name__])
  if args.command == "mcp":
    return mcp(args.starpilot, [p.resolve() for p in args.against])
  if args.command == "preview":
    return preview(args)
  if args.command in ("simulate", "replay"):
    require(args.allow_code, "Review the module first. Local replay runs code with your privileges. Confirm with --allow-code.")
    if os.getenv("ZEROG_REPLAY_CHILD") == "1":
      with contextlib.redirect_stdout(sys.stderr):
        return simulate(args, flat_catalog(emit_catalog(args.starpilot, [args.id]).stdout))
    result = subprocess.run([sys.executable, "-B", *sys.argv], capture_output=True, check=False,
                            env=dict(os.environ, ZEROG_REPLAY_CHILD="1"), timeout=30)
    if result.returncode:
      message = result.stderr.decode(errors="replace")
      with contextlib.suppress(ValueError, KeyError, TypeError):
        message = json.loads(message)["error"]
      raise ValueError(message[-1200:])
    sys.stderr.buffer.write(result.stderr)
    return json.loads(result.stdout)
  if args.command == "install":
    data = bundle(args.starpilot, args.ids)
    if args.output:
      sha = hashlib.sha256(data).hexdigest()
      with args.output.open("xb") as stream:
        stream.write(data)
      return {"file": str(args.output), "sha256": sha}
    return upload(data, args.device)
  return publish(args)


def upload(data, device):
  sha = hashlib.sha256(data).hexdigest()
  require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]{0,190}", device), "Use a configured SSH host")
  subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "--", device,
                  UPLOAD.replace("EXPECTED_DIGEST", sha)], input=data, check=True, timeout=90)
  return {"sha256": sha, "next": "Open Galaxy → ZeroG → Sources → Review upload to inspect and install."}



if __name__ == "__main__":
  try:
    result = main()
    if result is not None:
      sys.stdout.write(dumps(result))
      sys.exit(int(result.get("ok") is False))
  except (ValueError, TypeError, KeyError, StopIteration, OSError, ImportError, subprocess.SubprocessError) as error:
    sys.stderr.write(dumps({"ok": False, "error": str(error) or "Check your module ID and files"}))
    sys.exit(1)
