"""Sweet Spot: looks at the parked cars on both sides of the street, measures the gaps and tells you about one that fits your car.
Pictures are only looked at in memory. No picture and no place is saved or sent."""
import json
import math
from pathlib import Path
import struct
import subprocess
import time

np = None                                        # loaded with the first look: a module has 2 s to start
NARROW = 0                                       # StarPilot's VisionStreamType of the road camera that looks far
AHEAD = tuple(range(6, 20))                      # meters ahead where a look asks "car or empty?"
SIDE, CAMERA, MIDDLE = 3.1, 1.22, .75            # meters: to the parked cars, height of the camera, of what we look at
SHAPE, FINE = (32, 40), 16                       # pixels of one cut, pixels per meter in it
CELL = .5                                        # meters, one piece of curb
SURE, LIMIT = 1.2, 4.                            # log odds: when a piece counts as car or empty, and how sure it can get
SIZES = ((.8, "tight"), (1.35, "medium"), (2.2, "large"))  # room beyond the car's own length, meters
LOOK, NEAR, EASE, FAST = 6.7, 4.5, .6, 13.4      # m/s while looking, close to a spot; m/s2; no slowing above this speed
FRESH = 1.                                       # seconds: an older picture is no reason to slow down
TAP, SLOW = "sweetSpotTap", "sweetSpotSlow"
CEILING = struct.Struct("<Qf")                   # monotonic ns, m/s


# ---- the gaps
def car_length(fingerprint, wheelbase, known):
  """This car's length in meters: from the list, or worked out from its wheelbase. None for something that isn't a car."""
  if fingerprint in known:
    return known[fingerprint]
  return round(wheelbase * 1.7, 2) if 2. < wheelbase < 4.5 else None


def size(gap, length):
  """None when the car doesn't fit."""
  return next((name for room, name in reversed(SIZES) if gap - length >= room), None)


class Curb:
  """One side of the street, added up from many quick looks. All distances count from where the search began."""
  def __init__(self):
    self.odds, self.told = {}, -1e9

  def see(self, travelled, cells):
    """cells: (meters ahead, chance that a car is there)"""
    for ahead, p in cells:
      i = int((travelled + ahead) // CELL)
      p = min(.95, max(.05, p))
      self.odds[i] = min(LIMIT, max(-LIMIT, self.odds.get(i, 0.) + .5 * math.log(p / (1 - p))))
    for i in [i for i in self.odds if i * CELL < travelled - 15]:
      del self.odds[i]

  def gaps(self):
    """(start, length) of every empty stretch with a car at both ends. Mostly unsure stretches are left out."""
    out, last, cars, empty = [], None, 0, 0
    for i in range(min(self.odds, default=0), max(self.odds, default=-1) + 1):
      o = self.odds.get(i, 0.)
      if o > SURE:
        cars += 1
        if cars == 2:                            # two pieces in a row: that is a car
          first = i - 1
          if last is not None and first - last > 1 and empty >= .7 * (first - last - 1):
            out.append(((last + 1) * CELL, (first - last - 1) * CELL))
        if cars >= 2:
          last, empty = i, 0
      else:
        cars = 0
        empty += o < -SURE
    return out

  def find(self, travelled, length, smallest):
    """A spot that fits and wasn't told yet: (where it begins, its length, its size). Very long gaps are crossings or no-parking zones."""
    names = [name for _, name in SIZES]
    for start, gap in self.gaps():
      s = size(gap, length)
      if s and names.index(s) >= names.index(smallest) and gap < 2 * length + 3 and start > self.told and start + gap > travelled:
        self.told = start + gap
        return start, gap, s
    return None


class Finder:
  """The search. Any one of these ends it: a tap, Reverse or Park. Gas and brake only pause the slowing."""
  def __init__(self, settings, length):
    self.settings, self.length = settings, length
    self.stop()

  def stop(self):
    self.looking, self.found, self.ceiling, self.say = False, None, None, None
    self.curbs, self.travelled, self.seen, self.last = {1: Curb(), -1: Curb()}, 0., -1e9, None

  def tap(self):
    was = self.looking
    self.stop()
    self.looking = not was and self.length is not None
    return self.looking

  def step(self, now, speed, gear, free, cells):
    """free: StarPilot controls the speed and nobody touches the pedals. cells: {side: [(meters ahead, chance of a car)]} or None."""
    if not self.looking:
      return
    if gear in ("park", "reverse"):
      return self.stop()
    dt, self.last = (now - self.last if self.last is not None else 0.), now
    if dt > 1.5 or dt < 0:                       # lost count of the way: what it saw before is worth nothing
      self.curbs, self.found, dt = {1: Curb(), -1: Curb()}, None, 0.
    self.travelled += speed * dt
    if self.found and self.travelled > self.found["end"] + self.length + 4:
      self.found = None
    if cells:
      self.seen = now
      for side, seen in cells.items():
        self.curbs[side].see(self.travelled, seen)
        spot = self.curbs[side].find(self.travelled, self.length, self.settings.get("smallest", "tight"))
        if spot:
          start, gap, name = spot
          self.found = {"side": side, "size": name, "start": start, "end": start + gap, "gap": gap}
          self.say = f"{name}-{'right' if side > 0 else 'left'}"
    self.slow(now, speed, free, dt)

  def slow(self, now, speed, free, dt):
    """The highest speed it asks for right now, or None. It comes down gently from the speed the car has and never reaches zero."""
    if not (self.settings.get("slow") and free and now - self.seen < FRESH and .5 < speed < FAST):
      self.ceiling = None
      return
    near = self.found and self.travelled < self.found["end"]
    self.ceiling = max(NEAR if near else LOOK, (self.ceiling if self.ceiling is not None else speed) - EASE * dt)


# ---- the eyes
class Net:
  """Car or empty? Trained on comma's public road pictures (comma10k, MIT license)."""
  def __init__(self, file):
    import base64
    raw = json.loads(Path(file).read_text())
    w = {k: np.frombuffer(base64.b64decode(data), "<f2").astype(np.float32).reshape(shape) for k, (shape, data) in raw.items()}
    self.layers = [(w[f"c{i}.weight"].reshape(w[f"c{i}.weight"].shape[0], -1).T, w[f"c{i}.bias"]) for i in (1, 2, 3)]
    self.out, self.bias = w["o.weight"][0], w["o.bias"][0]

  def __call__(self, cuts):
    """cuts: (n, 32, 40) brightness. The chance of a car for each."""
    x = cuts.astype(np.float32) / 255
    x = (x - x.mean((1, 2), keepdims=True)) / (x.std((1, 2), keepdims=True) + .06)
    x = x[:, None]
    for weights, bias in self.layers:
      v = np.lib.stride_tricks.sliding_window_view(x, (3, 3), (2, 3))[:, :, ::2, ::2]   # n, in, h, w, 3, 3
      n, c, h, wide = v.shape[:4]
      x = np.maximum(v.transpose(0, 2, 3, 1, 4, 5).reshape(n * h * wide, c * 9) @ weights + bias, 0)
      x = x.reshape(n, h, wide, -1).transpose(0, 3, 1, 2)
    rows = np.concatenate([x[:, :, i].max(-1) for i in range(3)] + [x[:, :, i].mean(-1) for i in range(3)], 1)
    return 1 / (1 + np.exp(-(rows @ self.out + self.bias)))


def aim(size, focal, rpy, height, ahead, side, above):
  """Where a point beside the road lies in the picture."""
  roll, pitch, yaw = rpy
  cr, sr, cp, sp, cy, sy = math.cos(roll), math.sin(roll), math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
  x, y, z = ahead, side, height - above          # forward, right, down
  x, y, z = (cy * cp * x + (cy * sp * sr - sy * cr) * y + (cy * sp * cr + sy * sr) * z,
             sy * cp * x + (sy * sp * sr + cy * cr) * y + (sy * sp * cr - cy * sr) * z,
             -sp * x + cp * sr * y + cp * cr * z)
  return size[0] / 2 + focal * y / x, size[1] / 2 + focal * z / x


def cut(picture, u, v, scale, mirror):
  """One piece of the picture, 2.5 m wide and 2 m high, made small. None when too little of it is in view."""
  step = max(1, round(scale / 2))                # two looks per small pixel and direction
  n = 2 if scale >= 2 else 1
  h, w = SHAPE[0] * n * step, SHAPE[1] * n * step
  top, left = int(v - h / 2), int(u - w / 2)
  rows, columns = picture.shape
  if top < 0 or top + h > rows or left < -.3 * w or left + w > columns + .3 * w:
    return None
  lines = picture[top:top + h:step]
  piece = lines[:, np.clip(np.arange(left, left + w, step), 0, columns - 1)]
  if n == 2:
    piece = piece.astype(np.uint16)
    piece = (piece[::2, ::2] + piece[1::2, ::2] + piece[::2, 1::2] + piece[1::2, 1::2]) // 4
  return piece[:, ::-1] if mirror else piece


class Eye:
  """The newest picture of the road camera. Opened once per search: readers are shared with the driving model."""
  def __init__(self, net):
    from msgq.visionipc import VisionIpcClient
    self.client, self.net = VisionIpcClient("camerad", NARROW, True), net

  def look(self, sides, rpy, height):
    """{side: [(meters ahead, chance of a car)]} or None without a fresh picture."""
    if not self.client.is_connected() and not self.client.connect(False):
      return None
    frame = self.client.recv(20)
    if frame is None:
      return None
    clock = getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)
    if not -.05 < (time.clock_gettime_ns(clock) - self.client.timestamp_eof) / 1e9 < .5:
      return None
    data = np.frombuffer(frame.data, np.uint8, frame.height * frame.stride).reshape(frame.height, frame.stride)[:, :frame.width]
    data.flags.writeable = False
    return read(data, self.net, sides, rpy, height)


def focal_length(width):
  """The comma four's camera gives a smaller and much wider picture than the one before it."""
  return 1141.5 if width < 1600 else 2648.


def read(data, net, sides, rpy, height):
  size, focal = (data.shape[1], data.shape[0]), focal_length(data.shape[1])
  cuts, where = [], []
  for side in sides:
    for ahead in AHEAD:
      u, v = aim(size, focal, rpy, height, ahead, side * SIDE, MIDDLE)
      piece = cut(data, u, v, focal / ahead / FINE, side < 0)     # the left side is mirrored: one net reads both
      if piece is not None:
        cuts.append(piece)
        where.append((side, ahead))
  if not cuts:
    return None
  out = {side: [] for side in sides}
  chance = net(np.stack(cuts))
  for (side, ahead), p in zip(where, chance, strict=True):
    out[side].append((float(ahead), float(p)))
  for side, seen in out.items():                 # half meters in between
    out[side] = sorted(seen + [(a + .5, (p + q) / 2) for (a, p), (b, q) in zip(seen, seen[1:]) if b - a == 1])
  return out


# ---- the glue
class Messages:
  """What the comma already knows: speed, gear, pedals, who controls the speed, and how the camera is mounted."""
  def __init__(self):
    from openpilot.cereal import messaging
    self.m = messaging
    self.socks = {name: messaging.sub_sock(name, conflate=True) for name in ("carState", "carControl", "extrinsicsCalibration")}
    self.tap = messaging.sub_sock(TAP, conflate=True)
    self.ceiling = messaging.pub_sock(SLOW)
    self.now = {}

  def update(self):
    for name, sock in self.socks.items():
      message = self.m.recv_one_or_none(sock)
      if message is not None:
        self.now[name] = message, time.monotonic()

  def get(self, name, age):
    message, at = self.now.get(name, (None, -1e9))
    return getattr(message, name) if message is not None and message.valid and time.monotonic() - at < age else None

  def tapped(self):
    raw = self.tap.receive(non_blocking=True)
    return raw is not None and len(raw) == 8 and 0 <= time.monotonic_ns() - struct.unpack("<Q", raw)[0] < 1_500_000_000


def own_car(files):
  """This car's length in meters or None, from its fingerprint."""
  from openpilot.common.params import Params
  from openpilot.cereal import messaging
  from opendbc.car.structs import car
  raw = Params().get("CarParams") or Params().get("CarParamsPersistent")
  if not raw:
    return None
  cp = messaging.log_from_bytes(raw, car.CarParams)
  known = json.loads((Path(files) / "lengths.json").read_text())
  return car_length(str(cp.carFingerprint), float(cp.wheelbase), known)


PLAYER = None


def play(name, folder):
  """The way ZeroG plays a module's clips. The newest message wins."""
  global PLAYER
  file = Path(folder) / f"{name}.wav"
  if file.is_file():
    if PLAYER is not None and PLAYER.poll() is None:
      PLAYER.terminate()
      PLAYER.wait(.3)
    try:
      PLAYER = subprocess.Popen(["aplay", "-q", str(file)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
      PLAYER = None


def strip(curb, travelled):
  """What it has seen from 4 m behind to 18 m ahead, a number per meter: 1 car, 0 empty, -1 not sure."""
  out = []
  for m in range(-4, 18):
    o = [curb.odds.get(int((travelled + m + k) // CELL), 0.) for k in (0, .5)]
    out.append(1 if sum(o) > SURE else 0 if sum(o) < -SURE else -1)
  return out


class Module:
  def __init__(self, context):
    self.files, self.settings = context.files, context.settings
    self.messages, self.finder, self.eye = None, None, None
    self.every, self.turn, self.meter = 1, 0, None

  def start(self):
    """At the very beginning, so that its cost isn't added to the first looks."""
    self.messages, self.finder = Messages(), Finder(self.settings, own_car(self.files))

  def toggle(self):
    """A tap on the card or the driver's own wheel button: start looking, or stop."""
    if self.messages is None:
      self.start()
    f = self.finder
    f.length = own_car(self.files) or f.length   # by now the car has told its name
    looking = f.tap()
    if self.settings.get("voice", True) and f.length:
      play("looking" if looking else "over", self.files)

  def busy(self, now):
    """ZeroG stops a module at 10 % of a core. On a slow comma it looks less often instead."""
    spent = time.process_time()
    if self.meter is None:
      self.meter = now, spent
    elif now - self.meter[0] >= 4:
      self.every = min(3, self.every + (100 * (spent - self.meter[1]) / (now - self.meter[0]) > 7))
      self.meter = now, spent

  def vehicle(self):
    global np
    if self.messages is None:
      return self.start()
    m, f = self.messages, self.finder
    m.update()
    if m.tapped():
      self.toggle()
    if not f.looking:
      self.eye, self.meter = None, None          # let go of the camera
      return
    if np is None:
      import numpy as np
      return
    car, control, mount = m.get("carState", .5), m.get("carControl", .5), m.get("extrinsicsCalibration", 30.)
    if car is None:
      f.ceiling = None
      return
    self.busy(time.monotonic())
    self.turn += 1
    cells = None
    if self.turn % self.every == 0 and mount is not None and str(mount.calStatus) == "calibrated" and len(mount.rpyCalib) == 3:
      if self.eye is None:
        self.eye = Eye(Net(Path(self.files) / "net.json"))
      sides = (1, -1) if self.settings.get("left", True) else (1,)
      cells = self.eye.look(sides, tuple(mount.rpyCalib), mount.height[0] if len(mount.height) else CAMERA)
    free = control is not None and control.longActive and not car.gasPressed and not car.brakePressed
    f.step(time.monotonic(), car.vEgo, str(car.gearShifter), free, cells)
    if f.say:
      if self.settings.get("voice", True):
        play(f.say, self.files)
      f.say = None
    if f.ceiling is not None:
      m.ceiling.send(CEILING.pack(time.monotonic_ns(), f.ceiling))

  def output(self):
    f = self.finder
    if f is None:
      return {"mood": "idle"}
    if not f.looking:
      return {"mood": "idle" if f.length else "unknown", "length": round(f.length or 0, 2)}
    out = {"mood": "looking", "length": round(f.length, 2), "sees": time.monotonic() - f.seen < FRESH, "slowing": f.ceiling is not None,
           "right": strip(f.curbs[1], f.travelled), "left": strip(f.curbs[-1], f.travelled)}
    if f.found:
      out.update(mood="found", size=f.found["size"], side="right" if f.found["side"] > 0 else "left",
                 gap=round(f.found["gap"], 1), ahead=round(f.found["start"] - f.travelled, 1))
    return out


MODULE = None


def handle(event, data, context):
  global MODULE
  if MODULE is None:
    MODULE = Module(context)
  if event == "startup":
    MODULE.start()
  elif event == "shortcut" and data.get("id") == "look":
    MODULE.toggle()
  elif event == "vehicle":
    MODULE.vehicle()
  elif event == "offroad":
    MODULE = Module(context)
  return MODULE.output()
