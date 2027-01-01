"""Local workbench. All authoring and validation use the command line SDK."""
import base64
import hashlib
import json
import re
import secrets
import subprocess
import sys
import tempfile
import time
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def manifest(sdk, key):
  path = sdk.folder(key) / "module.json"
  sdk.require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 256 * 1024, "Check module.json")
  raw = path.read_bytes()
  item = json.loads(raw)
  sdk.require(item["id"] == key, "Match the folder and module ID")
  return item, hashlib.sha256(raw).hexdigest()


def assets(folder):
  files = folder / "files"
  result = {"paths": []}
  if files.is_symlink():
    return result
  for file in files.rglob("*"):
    if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(files):
      continue
    path = file.relative_to(files).as_posix()
    result["paths"].append(path)
    if len(result["paths"]) >= 256:
      break
    if file.stat().st_size > 1024 * 1024:
      continue
    if path in ("extension/service.py", "extension/hooks.py", "hooks.py") or re.fullmatch(r"extension/worker_[a-z][a-z0-9_]*[.]py", path):
      result[path] = file.read_text(errors="replace")
    if path.startswith("pictures/") and file.suffix.lower() in (".jpg", ".jpeg", ".png") and "image" not in result:
      mime = "png" if file.suffix.lower() == ".png" else "jpeg"
      result["image"] = "data:image/" + mime + ";base64," + base64.b64encode(file.read_bytes()).decode()
    if file.suffix.lower() == ".wav" and "audio" not in result:
      result["audio"] = "data:audio/wav;base64," + base64.b64encode(file.read_bytes()).decode()
      result["track"] = path
  result["paths"].sort()
  return result


def edit_manifest(sdk, item, changes, drive_events=()):
  fields = {"name", "version", "minZeroG", "author", "discord", "issues", "description", "notes", "testedOn", "vehicles", "categories", "channel", "experimental"}
  sdk.require(isinstance(changes, dict) and changes.keys() <= fields | {"toggles", "service", "views"}, "Unsupported manifest change")
  for key in sorted(changes.keys() & fields):
    value = changes[key]
    expected = list if key in ("testedOn", "vehicles", "categories") else bool if key in ("experimental", "issues") else str
    sdk.require(type(value) is expected, "Check " + key)
    if not value and key in ("minZeroG", "testedOn", "vehicles", "categories", "channel", "notes", "discord", "issues"):
      item.pop(key, None)
    else:
      item[key] = value
  if "version" in changes:
    sdk.require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", item["version"]), "Use three version numbers, such as 1.0.0.")
  if "toggles" in changes:
    sdk.require(len({s["id"] for s in changes["toggles"]}) == len(changes["toggles"]), "Choose a different ID for each switch")
    settings = item.setdefault("settings", [])
    for row in changes["toggles"]:
      sdk.require(set(row) == {"id", "label", "default"} and type(row["default"]) is bool, "Check the switch and its default")
      old = next((s for s in settings if s["id"] == row["id"]), None)
      if old is None:
        settings.append(dict(row, type="toggle"))
      else:
        sdk.require(old["type"] == "toggle", "That ID is already used by another setting")
        old.update(row)
  ext = item.get("extension", item.get("port", {}).get("extension", {}))
  if "service" in changes:
    config = changes["service"]
    service = ext["service"]
    sdk.require(config.keys() <= {"mode", "period", "events", "shortcuts"}, "Check the service settings")
    if "events" in config:
      events = set(config["events"])
      sdk.require(events & {"message", "can"} == set(service["events"]) & {"message", "can"}, "Keep the message and CAN filters in your editor")
      extra = {sdk.EVENT_ACCESS[name] for name in events if name in sdk.EVENT_ACCESS}
      if events.intersection(drive_events):
        extra.add("vehicle")
      ext["access"] = sorted(set(ext["access"]) | extra)
      if "shortcut" not in events:
        service.pop("shortcuts", None)
    service.update(config)
  for key, options in changes.get("views", {}).items():
    view = next(v for v in ext["views"] if v["id"] == key)
    fields = {"title", "accent", "key", "chart", "unit", "text", "when"}
    if view["surface"] == "road":
      fields.update(("shape", "size", "width", "height"))
    sdk.require(options.keys() <= fields, "Unknown view setting")
    for field, value in options.items():
      if field in ("width", "height", "size") and value is not None:
        sdk.require(type(value) is int and value > 0, "Enter a whole number of pixels")
      if value:
        view[field] = value
      else:
        view.pop(field, None)


def save(sdk, checkout, key, body):
  path = sdk.folder(key) / "module.json"

  def read_current():
    current, revision = manifest(sdk, key)
    sdk.require(revision == body.get("revision"), "module.json changed on disk. Reload files before saving.")
    return current

  item = read_current()
  # Reject duplicate fields before reserializing a hand-edited file.
  sdk.release_module(checkout, "galaxy.zerog").decode(path.read_bytes())
  edit_manifest(sdk, item, body["changes"], sdk.api(checkout).get("driveEvents", ()))
  raw = sdk.dumps(item).encode()
  sdk.require(len(raw) <= 256 * 1024, "Keep module.json under 256 KiB")
  sdk.run_catalog(checkout, "--check", "--check-manifest", "--only=" + key, draft=raw)
  with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
    staged = Path(tmp) / path.name
    staged.write_bytes(raw)
    staged.chmod(path.stat().st_mode & 0o777)
    read_current()
    staged.replace(path)
  return {"saved": key}


def dispatch(sdk, args, body):
  action = body["action"]
  checkout = args.starpilot
  if action == "workspace":
    modules = []
    for path in sorted((sdk.ROOT / "modules").glob("*/module.json")):
      try:
        item, _ = manifest(sdk, path.parent.name)
        modules.append({"id": item["id"], "name": item.get("name", item["id"]), "version": item.get("version", "")})
      except (OSError, KeyError, TypeError, ValueError):
        modules.append({"id": path.parent.name, "name": path.parent.name, "version": "Check manifest"})
    return {"modules": modules, "api": sdk.api(checkout), "device": args.device, "addons": sdk.ADDONS, "eventAccess": sdk.EVENT_ACCESS,
            "releases": [str(path) for path in (checkout, *args.against)]}
  if action == "search":
    query = body["query"].strip()
    sdk.require(2 <= len(query) <= 120, "Enter at least two characters")
    return sdk.api(checkout, query)
  key = body["id"]
  sdk.folder(key)
  if action == "create":
    kind = body["kind"]
    include = body.get("include", [])
    sdk.require(kind in sdk.KINDS and kind != "system" and set(include) <= set(sdk.ADDONS), "Choose a supported starter")
    return sdk.scaffold(Namespace(starpilot=checkout, kind=kind, id=key, include=include, name=body.get("name"),
                                  experimental=body.get("experimental"),
                                  author=body.get("author") or "Developer", target=body.get("target"), repository=body.get("repository"),
                                  head_pose=body.get("headPose") is True,
                                  signal=body.get("signal"), platform=body.get("platform", []), radar_api=2 if kind == "radar" else None, dashcam=False))
  if action == "save":
    return save(sdk, checkout, key, body)
  if action == "catalog":
    sdk.run_catalog(checkout)
    return {"saved": "zerog.json"}
  item, revision = manifest(sdk, key)
  if action == "inspect":
    return {"item": {**item, "settings": [r for r in item.get("settings", []) if r["type"] != "secret"]},
            "revision": revision, "assets": assets(sdk.folder(key))}
  if action == "check":
    return sdk.diagnose([checkout, *args.against], [key])
  if action in ("bundle", "upload"):
    sdk.require(args.device, "Start Studio with --device HOST to send a package")
    data = sdk.bundle(checkout, [key])
    sha = hashlib.sha256(data).hexdigest()
    if action == "bundle":
      return {"sha256": sha, "size": len(data), "device": args.device}
    sdk.require(sha == body.get("sha256"), "Files changed. Review the upload again.")
    return sdk.upload(data, args.device)
  with tempfile.TemporaryDirectory() as tmp:
    settings = Path(tmp) / "settings.json"
    settings.write_text(json.dumps(body.get("settings", {})))
    if action == "preview":
      data = Path(tmp) / "data.json"
      data.write_text(json.dumps(body.get("data", {})))
      return sdk.preview(Namespace(id=key, starpilot=checkout, settings=settings, data=data), inline=True)
    sdk.require(action == "replay" and body.get("allowCode") is True, "Review the code before running it locally")
    events = Path(tmp) / "events"
    events.write_text(body["events"])
    cmd = [sys.executable, "-B", str(sdk.ROOT / "zerog.py"), "replay", key, "--allow-code", "--events", str(events),
           "--starpilot", str(checkout), "--settings", str(settings)]
    if body.get("binding"):
      cmd.extend(["--binding", body["binding"]])
    start = time.monotonic()
    child = subprocess.run(cmd, capture_output=True, timeout=40)
    sdk.require(child.returncode == 0, child.stderr.decode(errors="replace")[-1200:])
    result = json.loads(child.stdout)
    rows = result["results"]
    return {**result, "results": rows[-20:], "samples": len(rows), "totalMs": round((time.monotonic() - start) * 1000)}


def server(args, sdk):
  token = secrets.token_urlsafe(32)
  page = Path(__file__).with_name("studio.html").read_text().replace("__SESSION__", token).encode()

  class Handler(BaseHTTPRequestHandler):
    def reply(self, code, data, mime="application/json"):
      self.send_response(code)
      self.send_header("Content-Type", mime + "; charset=utf-8")
      self.send_header("Cache-Control", "no-store")
      self.send_header("X-Content-Type-Options", "nosniff")
      self.send_header("Content-Security-Policy", f"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; "
                                                 f"script-src 'nonce-{token}'; style-src 'unsafe-inline'; img-src data:; media-src data:; connect-src 'self'")
      self.send_header("Content-Length", str(len(data)))
      self.end_headers()
      self.wfile.write(data)

    def do_GET(self):
      if self.path != "/" or self.headers.get("Host") != host:
        return self.reply(404, b"{}")
      self.reply(200, page, "text/html")

    def do_POST(self):
      if (self.path != "/api" or self.headers.get("Host") != host or self.headers.get("Origin") != "http://" + host
          or self.headers.get("Content-Type") != "application/json" or self.headers.get("X-Studio") != token):
        return self.reply(403, b"{}")
      try:
        size = int(self.headers.get("Content-Length", "0"))
        sdk.require(0 < size <= 1024 * 1024, "Keep the request under 1 MiB")
        data = sdk.dumps(dispatch(sdk, args, json.loads(self.rfile.read(size)))).encode()
      except (ValueError, TypeError, AttributeError, KeyError, StopIteration, ImportError, OSError, subprocess.SubprocessError) as error:
        return self.reply(400, json.dumps({"error": str(error) or "Check the selected module"}).encode())
      self.reply(200, data)

  http = HTTPServer(("127.0.0.1", args.port), Handler)
  host = f"127.0.0.1:{http.server_port}"
  return http


def serve(args, sdk):
  with server(args, sdk) as http:
    print(f"ZeroG Studio   http://127.0.0.1:{http.server_port}/", flush=True)
    try:
      http.serve_forever()
    except KeyboardInterrupt:
      pass
