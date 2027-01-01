"""Sweet Spot: looks at the parked cars on both sides of the street, measures the gaps and tells you about one that fits your car.
Pictures are only looked at in memory. No picture and no place is saved or sent."""
import json
import math
from pathlib import Path
import struct
import subprocess
import threading
import time

np = None                                        # loaded later, see Loader
NARROW = 0                                       # StarPilot's VisionStreamType of the road camera that looks far
AHEAD = tuple(range(6, 21)) + tuple(range(22, 42, 2))      # meters ahead where a look can ask "car or street?"
LINES = (2., 2.4, 2.8, 3.2, 3.6, 4.)             # meters beside our middle: cars don't all stand equally close to the lane
CAMERA, MIDDLE = 1.22, .75                       # meters: height of the camera, of the middle of a cut
SHAPE, FINE = (32, 40), 16                       # pixels of one cut, pixels per meter in it
PORTION = 12                                     # cuts at a time
CELL, BEHIND, BEFORE = .5, 62, 44                # meters: one piece of curb, how much of the street is kept
SIZES = ((.8, "tight"), (1.35, "medium"), (2.2, "large"))  # room beyond the car's own length, meters
LOOK, NEAR, EASE, FAST = 6.7, 4.5, .6, 13.4      # m/s while looking, close to a spot; m/s2; no slowing and no spots above this speed
FRESH = 1.                                       # seconds: an older picture is no reason to slow down
STILL = ("park", "reverse")
SLOW = "sweetSpotSlow"
WINDOW, MOST, SHARE = 10.5, .88, .082             # StarPilot stops a module at 1 s of work in 10 s: what we allow ourselves, and how much all the time
CEILING = struct.Struct("<Qf")                   # monotonic ns, m/s
RULES = json.loads((Path(__file__).parent / "rules.json").read_text())      # set with recorded drives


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
  def __init__(self, rules=None):
    self.r, n = rules or RULES, int((BEHIND + BEFORE) / CELL)
    self.car, self.street = np.zeros((len(LINES), n)), np.zeros((len(LINES), n))
    self.looks, self.hits = np.zeros(n), np.zeros(n)               # per piece: looks at it, looks with something there
    self.first = -int(BEHIND / CELL)                               # number of the first piece that is kept
    self.row, self.turn, self.old, self.told = None, 0, [], -1e9   # row: where the parked cars begin, meters beside our middle
    self.lines, self.ahead = np.array(LINES), np.array(AHEAD, float)
    self.last, self.part = None, 1.

  def wanted(self):
    """What the next look should ask: two lines just inside the row of cars, another line in turn, and far ones every second time."""
    w = np.zeros((len(LINES), len(AHEAD)), bool)
    i = int(np.clip(round(((self.row if self.row is not None else 2.8) - LINES[0]) / .4 + .1), 0, len(LINES) - 2))
    w[i:i + 2, self.ahead <= 17] = True
    if self.turn % 2 == 0:
      w[i, self.ahead >= 18] = True
    others = [k for k in range(len(LINES)) if k not in (i, i + 1)]
    w[others[self.turn % len(others)], np.isin(self.ahead, (8, 10, 12, 14))] = True
    self.turn += 1
    return w

  def see(self, travelled, seen):
    """seen: the chance of a car for every line and distance, nan where nothing was asked"""
    self.move(travelled)
    r, self.part = self.r, min(1.5, max(.04, (travelled - self.last) / 2.8)) if self.last is not None else 1.      # meters count, not looks
    self.last, fade = travelled, r["fade"] ** self.part
    asked = np.isfinite(seen)
    for j in np.flatnonzero(asked.any(0)).tolist():
      p, k, x = seen[:, j], asked[:, j], AHEAD[j]
      weight = self.part * min(1., (r["knee"] / x) ** r["pw"]) * (1 if x <= 20 else r["farw"])       # a far look counts less
      wide = 2. if x > 20 else r["wide"] if self.part > 1.1 else CELL             # looks further apart: each stands for more of the curb
      a, b = self.at(travelled + x - wide / 2), self.at(travelled + x + wide / 2) + 1
      self.car[k, a:b] = self.car[k, a:b] * fade + (weight * p[k])[:, None]
      self.street[k, a:b] = self.street[k, a:b] * fade + (weight * (1 - p[k]))[:, None]
      if x <= 16:
        i = self.at(travelled + x)
        self.looks[i - 1:i + 1] += 1
        self.hits[i - 1:i + 1] += np.nanmax(p[:5] if k[:5].any() else p) > .5

  def move(self, travelled):
    """The street moves on. What is far behind is forgotten."""
    n = int((travelled - BEHIND) // CELL) - self.first
    if n > 0:
      for a in (self.car, self.street, self.looks, self.hits):
        a[..., :-n] = a[..., n:].copy() if n < a.shape[-1] else 0
        a[..., -n:] = 0
      self.first += n

  def at(self, meters):
    return int(meters // CELL) - self.first

  def share(self, a, b):
    """For every line and piece of curb from a to b: how much speaks for a car, nan without a look."""
    c, t = self.car[:, a:b], self.car[:, a:b] + self.street[:, a:b]
    return np.where(t > .05, c / np.maximum(t, 1e-6), np.nan)

  def deep(self):
    """The lines that count. Further in, the street is hidden behind parked cars."""
    k = self.lines <= (self.row if self.row is not None else 2.8) + self.r["side"] + .02
    k[0] |= not k.any()
    return k

  def occupied(self, travelled, learn=False):
    """(number of the first piece, how much speaks for a car on each from 14 m behind to 40 m ahead). learn: where the row of cars begins"""
    self.move(travelled)
    a, b = self.at(travelled - 14), self.at(travelled + 40)
    o = self.share(a, b)
    begin = np.full(b - a, np.nan)
    for i in range(len(LINES) - 1, -1, -1):
      begin[np.convolve(np.nan_to_num(o[i]) > .55, np.ones(4), "same") >= 3] = LINES[i]
    begin = begin[np.isfinite(begin)]
    if learn and len(begin) >= 5:
      row = float(np.percentile(begin, self.r["pct"]))
      self.row = row if self.row is None else self.row + (1 - (1 - self.r["calm"]) ** self.part) * (row - self.row)
    if self.row is None:
      return a, None
    o = o[self.deep()]
    o = np.where(np.isfinite(o), o, -1).max(0)
    return a, np.where(o < 0, np.nan, o)

  def gaps(self, travelled):
    """(start, length, share of it that was seen, how sure the cars before and after are, their lengths) of every gap between two cars"""
    first, o = self.occupied(travelled, True)
    if o is None:
      return []
    car, known, cars, i, n = np.nan_to_num(o) > self.r["car"], np.isfinite(o), [], 0, len(o)
    while i < n:
      if car[i]:
        e = i
        while e < n and car[e:e + 3].any():
          e += 1
        while not car[e - 1]:
          e -= 1
        if (e - i) * CELL >= self.r["least"]:
          cars.append((i, e, float(np.nanmean(o[i:e]))))
        i = e
      i += 1
    return [((first + b + self.first) * CELL, (c - b) * CELL, float(known[b:c].mean()), p, q, (b - a) * CELL, (d - c) * CELL)
            for (a, b, p), (c, d, q) in zip(cars, cars[1:]) if c > b]

  def parking(self, travelled):
    """Is this a street with parked cars? (meters of cars around here, share of things on this side that come and go)"""
    o = self.share(self.at(travelled - 45), self.at(travelled + 28))[self.deep()]
    end = self.at(travelled + 6)
    n, k = self.looks[max(0, end - 120):end], self.hits[max(0, end - 120):end]
    m = (n >= self.r["views"]) & (k >= 1)
    return float((np.nan_to_num(o).max(0) > .6).sum() * CELL), float((k[m] / n[m] < .55).mean()) if m.sum() >= 8 else 0.

  def find(self, travelled, speed, length, smallest, bend=0., line=0.):
    """A spot that fits and wasn't told yet: (where it begins, its length, its size). Asked after every look.
    Parked cars keep their place on the street from look to look. Cars that drive don't, so a gap between those never counts."""
    r, old, self.old, out = self.r, self.old, [], None
    need = length + next(room for room, name in SIZES if name == smallest)
    for start, gap, seen, p, q, before, after in self.gaps(travelled):
      if gap < r["small"]:
        continue
      far = r["still"] + r["stillx"] * max(0, start + gap - travelled - 10)
      same = max((o for o in old if abs(o[0] - start) < far and abs(o[1] - start - gap) < far), key=lambda o: o[2], default=None)
      a, b, times, since = (start, start + gap, 1, travelled) if same is None else (same[0] + .4 * (start - same[0]), same[1] + .4 * (start + gap - same[1]), same[2] + 1, same[3])
      self.old.append((a, b, times, since))
      if (out or not 1. < speed < FAST or times < r["hold"] or travelled - since < r["moved"] or abs(bend) > r["bendy"] or b - a < need or a <= self.told or
          b - max(a, travelled) < need * .6 or seen < r["sure"] or before < r["lb"] or after < r["la"] or p < r["eb"] or q < r["ea"] or line > r["line"]):
        continue
      cars, moving = self.parking(travelled)
      if cars < r["street"] or moving > r["ghostmax"]:
        continue
      self.told, out = b, (a, b - a, size(b - a, length))
    return out

  def strip(self, travelled):
    """What it has seen from 4 m behind to 18 m ahead, a number per meter: 1 car, 0 street, -1 not sure."""
    first, o = self.occupied(travelled)
    if o is None:
      return [-1] * 22
    o = o[20:64].reshape(22, 2)
    o = np.where(np.isfinite(o), o, .5).mean(1)
    return [1 if v > .6 else 0 if v < .4 else -1 for v in o]


class Finder:
  """The search. Any one of these ends it: a tap, Reverse or Park. Gas and brake only pause the slowing.
  A tap while the car is still parked isn't lost: it waits, also while you back out, and begins when you drive."""
  def __init__(self, settings, length):
    self.settings, self.length = settings, length
    self.stop()

  def stop(self):
    self.looking, self.drove, self.found, self.ceiling, self.say = False, False, None, None, None
    self.curbs, self.travelled, self.seen, self.last = {}, 0., -1e9, None

  def tap(self):
    was = self.looking
    self.stop()
    self.looking = not was
    return self.looking

  def ask(self, sides):
    """{side: what the next look should ask}"""
    return {side: self.curbs.setdefault(side, Curb()).wanted() for side in sides}

  def step(self, now, speed, gear, free, seen, bend=0., line=0., age=0.):
    """free: StarPilot controls the speed and nobody touches the pedals. seen: {side: chances of a car} or None.
    age: seconds since that picture was taken, the car has rolled on since. bend: where our way is 15 m ahead, meters to the right, None while turning a corner. line: chance of a lane line on our left."""
    if not self.looking:
      return
    if gear in STILL:
      if self.drove:
        self.stop()
      return
    self.drove = self.drove or gear not in ("neutral", "unknown")
    dt, self.last = (now - self.last if self.last is not None else 0.), now
    if dt > 1.5 or dt < 0:                       # lost count of the way: what it saw before is worth nothing
      self.curbs, self.found, dt = {}, None, 0.
    self.travelled += speed * dt
    if self.found and self.travelled > self.found["end"] + self.length + 4:
      self.found = None
    if seen:
      self.seen = now
      for side, chances in seen.items():
        curb = self.curbs.setdefault(side, Curb())
        if bend is None:                         # around the corner is another street
          curb.old = []
          continue
        curb.see(self.travelled - speed * age, chances)
        spot = curb.find(self.travelled, speed, self.length, self.settings.get("smallest", "tight"), bend, line if side < 0 else 0.)
        if spot and not self.say:                # both sides at once: the right one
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
  """Does a car cover the street here, or is the ground free? Trained on comma's public road pictures (comma10k, MIT license), day and night."""
  def __init__(self, file):
    import base64
    raw = json.loads(Path(file).read_text())
    w = {k: np.frombuffer(base64.b64decode(data), "<f2").astype(np.float32).reshape(shape) for k, (shape, data) in raw.items()}
    self.layers = [(w[f"c{i}.weight"].transpose(2, 3, 1, 0).reshape(-1, w[f"c{i}.weight"].shape[0]), w[f"c{i}.bias"]) for i in (1, 2, 3)]
    h, w_, c, self.room = *SHAPE, 1, []            # always the same memory: asking for new costs a comma more than the sums
    for weights, _ in self.layers:
      h, w_ = (h - 1) // 2, (w_ - 1) // 2
      self.room.append((np.empty((PORTION, h, w_, 9, c), np.float32), np.empty((PORTION * h * w_, weights.shape[1]), np.float32)))
      c = weights.shape[1]
    self.out, self.bias = w["o.weight"][0].reshape(c, h, w_).transpose(1, 2, 0).reshape(-1).copy(), w["o.bias"][0]

  def __call__(self, cuts):
    """cuts: (n, 32, 40) brightness. The chance of a car for each."""
    return 1 / (1 + np.exp(-np.concatenate([self.some(cuts[i:i + PORTION]) for i in range(0, len(cuts), PORTION)])))

  def some(self, cuts):
    n = len(cuts)
    x = cuts.reshape(n, -1).astype(np.float32)
    x /= 255
    x -= x.mean(1, keepdims=True)
    x /= np.sqrt((x * x).mean(1, keepdims=True)) + np.float32(.06)
    x = x.reshape(*cuts.shape, 1)
    for (weights, bias), (near, out) in zip(self.layers, self.room, strict=True):      # 3 x 3 pixels at a time, every second one
      _, h, w, _, c = near.shape
      near, y = near[:n], out[:n * h * w]
      for k in range(9):
        near[:, :, :, k] = x[:, k // 3:k // 3 + 2 * h:2, k % 3:k % 3 + 2 * w:2]
      np.dot(near.reshape(-1, 9 * c), weights, out=y)
      y += bias
      x = np.maximum(y, 0, out=y).reshape(n, h, w, -1)
    return x.reshape(n, -1) @ self.out + self.bias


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
  if left >= 0 and left + w <= columns:
    piece = picture[top:top + h:step, left:left + w:step]
  else:
    piece = picture[top:top + h:step][:, np.clip(np.arange(left, left + w, step), 0, columns - 1)]
  if n == 2:
    total = piece[::2, ::2].astype(np.uint16)
    total += piece[1::2, ::2]
    total += piece[::2, 1::2]
    total += piece[1::2, 1::2]
    piece = total >> 2
  return piece[:, ::-1] if mirror else piece


class Eye:
  """The newest picture of the road camera. Opened once per search: readers are shared with the driving model."""
  def __init__(self, net):
    from msgq.visionipc import VisionIpcClient
    self.client, self.net, self.taken = VisionIpcClient("camerad", NARROW, True), net, 0

  def age(self):
    """Seconds since the picture was taken."""
    return (time.clock_gettime_ns(getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)) - self.taken) / 1e9

  def look(self, asked, rpy, height, way):
    """{side: chances of a car} for what was asked, or None without a fresh picture."""
    if not self.client.is_connected() and not self.client.connect(False):
      return None
    frame = self.client.recv(20)
    if frame is None:
      return None
    self.taken = self.client.timestamp_eof
    if not -.05 < self.age() < .5:
      return None
    data = np.frombuffer(frame.data, np.uint8, frame.height * frame.stride).reshape(frame.height, frame.stride)[:, :frame.width]
    data.flags.writeable = False
    return read(data, self.net, asked, rpy, height, way)


def focal_length(width):
  """The comma four's camera gives a smaller and much wider picture than the one before it."""
  return 1141.5 if width < 1600 else 2648.


def read(data, net, asked, rpy, height, way=None):
  """asked: {side: which lines and distances}. way: (meters ahead, meters to the right) of the road's bends."""
  size, focal = (data.shape[1], data.shape[0]), focal_length(data.shape[1])
  shift = np.interp(AHEAD, *way) if way is not None else np.zeros(len(AHEAD))
  cuts, where, out = [], [], {side: np.full(mask.shape, np.nan) for side, mask in asked.items()}
  for side, mask in asked.items():
    lines, points = np.nonzero(mask)
    ahead = np.array(AHEAD, float)[points]
    places = aim(size, focal, rpy, height, ahead, side * np.array(LINES)[lines] + shift[points], MIDDLE)
    for i, j, x, u, v in zip(lines.tolist(), points.tolist(), ahead.tolist(), *(p.tolist() for p in places), strict=True):
      piece = cut(data, u, v, focal / x / FINE, side < 0)            # the left side is mirrored: one net reads both
      if piece is not None:
        cuts.append(piece)
        where.append((side, i, j))
  if cuts:
    for (side, i, j), p in zip(where, net(np.stack(cuts)), strict=True):
      out[side][i, j] = p
  return out


# ---- the glue
class Messages:
  """What the comma already knows: speed, gear, pedals, who controls the speed, and how the camera is mounted."""
  def __init__(self):
    from openpilot.cereal import messaging
    self.m = messaging
    self.socks = {name: messaging.sub_sock(name, conflate=True) for name in ("carState", "carControl", "extrinsicsCalibration", "drivingModelData")}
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

  def road(self):
    """The driving model's own way: (its points, where it is 15 m ahead or None while turning a corner, chance of a lane line on our left)"""
    model = self.get("drivingModelData", 1.)
    if model is None:
      return None, 0., 1.                        # no model, no left side
    line, way = float(model.laneLineMeta.leftProb), model.path
    time_ahead = np.linspace(0, 10, 21)          # the way is given as two curves over the next ten seconds
    x, y = (np.polynomial.polynomial.polyval(time_ahead, np.array(c)) if len(c) else np.zeros(1) for c in (way.xCoefficients, way.yCoefficients))
    if len(x) < 5 or len(x) != len(y) or not np.isfinite(x).all() or not np.isfinite(y).all() or x[-1] < 12 or (np.diff(x) < 0).any():
      return None, 0., line
    return (x, y), None if abs(np.interp(12, x, y)) > 2.5 else float(np.interp(15, x, y)) if x[-1] > 15 else 0., line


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


class Budget:
  """StarPilot switches a module off that works more than a tenth of a core's time. A comma is many times slower than a PC, so this keeps count."""
  def __init__(self):
    self.marks, self.credit = [(time.monotonic(), time.process_time())], 0.

  def note(self):
    now, work = time.monotonic(), time.process_time()
    at, before = self.marks[-1]
    self.credit = min(.06, self.credit + (now - at) * SHARE - (work - before))
    self.marks.append((now, work))
    while len(self.marks) > 2 and self.marks[1][0] < now - WINDOW:
      self.marks.pop(0)

  def used(self):
    """Seconds of work in the last ten seconds."""
    return self.marks[-1][1] - self.marks[0][1]

  def room(self, work):
    return self.used() + work <= MOST


class Loader:
  """What the search needs takes a comma a second or two to load, and StarPilot gives a module 2 s for an answer. So it is loaded in pieces,
  beside the answers and well apart, long before the first tap."""
  PIECES = (("numbers", .5), ("library", .2), ("messages", .5), ("car", .3))              # and about how many seconds of work each is on a comma

  def __init__(self):
    self.left, self.thread, self.error, self.pace = list(self.PIECES), None, None, 1.
    self.due = time.monotonic() + 5              # not in the first seconds: everything else on the comma starts then, too

  def numbers(self):
    global np
    import numpy
    np = numpy

  def library(self):
    import capnp  # noqa: F401

  def messages(self):
    from openpilot.cereal import messaging  # noqa: F401

  def car(self):
    from openpilot.common.params import Params  # noqa: F401
    from opendbc.car.structs import car  # noqa: F401
    from msgq.visionipc import VisionIpcClient  # noqa: F401

  def run(self, name, guess):
    before = time.thread_time()
    try:
      getattr(self, name)()
    except Exception as error:
      self.error = error
    self.pace = min(2., max(.02, (time.thread_time() - before) / guess))

  def done(self, budget):
    """Loads the next piece when there is room for it. True when everything is there."""
    if self.thread is not None:
      if self.thread.is_alive():
        return False
      self.thread, self.due = None, time.monotonic()
      if self.error is not None:
        raise self.error
    if not self.left:
      return True
    name, guess = self.left[0]
    late = time.monotonic() - self.due
    if late >= 0 and budget.room(guess * self.pace) or late > WINDOW:
      self.left.pop(0)
      self.thread = threading.Thread(target=self.run, args=(name, guess), daemon=True)
      self.thread.start()
    return False


class Module:
  def __init__(self, context):
    self.files, self.settings = context.files, context.settings
    self.messages, self.eye, self.asked = None, None, -1e9
    self.finder, self.budget, self.loader = Finder(self.settings, None), Budget(), Loader()
    self.cost, self.looks, self.began, self.pace, self.presses = None, 0, 0., 0., 0

  def toggle(self):
    """The button on the screen or the driver's own on the steering wheel: start looking, or stop."""
    looking = self.finder.tap()
    self.presses += 1
    self.looks = 0
    if self.settings.get("voice", True):
      play("looking" if looking else "over", self.files)

  def ready(self):
    """Is everything loaded, and has the car told its name? A tap before that isn't lost: it looks as soon as it can."""
    if not self.loader.done(self.budget):
      return False
    if self.messages is None:
      self.messages = Messages()                 # here and not beside: StarPilot's message queues remember the thread
    if self.finder.length is None and time.monotonic() - self.asked > 5:
      self.asked = time.monotonic()
      self.finder.length = own_car(self.files)
    return self.finder.length is not None

  def vehicle(self):
    self.budget.note()
    f = self.finder
    if not self.ready() or not f.looking:
      self.eye = None                            # let go of the camera
      return
    m = self.messages
    m.update()
    car, control, mount = m.get("carState", .5), m.get("carControl", .5), m.get("extrinsicsCalibration", 30.)
    if car is None:
      f.ceiling = None
      return
    seen, bend, line, age = None, 0., 0., 0.
    # as often as it can: four times a second, or less on a slow comma
    if str(car.gearShifter) not in STILL and self.budget.credit > 0 and self.budget.room(self.cost or .05) and mount is not None and str(mount.calStatus) == "calibrated" and len(mount.rpyCalib) == 3:
      before = time.process_time()
      if self.eye is None:
        self.eye = Eye(Net(Path(self.files) / "net.json"))
      way, bend, line = m.road()
      sides = (1, -1) if self.settings.get("left", True) and line <= RULES["line"] else (1,)
      seen = self.eye.look(f.ask(sides), tuple(mount.rpyCalib), mount.height[0] if len(mount.height) else CAMERA, way)
      age = max(0., self.eye.age()) if seen else 0.
      spent = time.process_time() - before
      if not self.looks:
        self.began = time.monotonic()
      self.cost, self.looks = spent if self.cost is None else .8 * self.cost + .2 * spent, self.looks + 1
    free = control is not None and control.longActive and not car.gasPressed and not car.brakePressed
    f.step(time.monotonic(), car.vEgo, str(car.gearShifter), free, seen, bend, line, age)
    if f.say:
      if self.settings.get("voice", True):
        play(f.say, self.files)
      f.say = None
    if f.ceiling is not None:
      m.ceiling.send(CEILING.pack(time.monotonic_ns(), f.ceiling))

  def output(self):
    f = self.finder
    out = {"mood": "looking" if f.looking else "idle", "length": round(f.length or 0, 2), "presses": self.presses}
    if self.cost is not None:                    # how fast this comma is: milliseconds of work per look, looks a second in this search
      out["work"] = round(1000 * self.cost)
      if f.looking and time.monotonic() - self.began > 3:
        self.pace = round(self.looks / (time.monotonic() - self.began), 1)
      out["pace"] = self.pace
    if not f.looking:
      return out
    out["waiting"] = not f.drove
    out.update(sees=time.monotonic() - f.seen < FRESH, slowing=f.ceiling is not None)
    if self.settings.get("shape", "round") != "round":               # only the wide card draws the street
      out.update({name: f.curbs[side].strip(f.travelled) if side in f.curbs else [] for name, side in (("right", 1), ("left", -1))})
    if f.found:
      out.update(mood="found", size=f.found["size"], side="right" if f.found["side"] > 0 else "left",
                 gap=round(f.found["gap"], 1), ahead=round(f.found["start"] - f.travelled, 1))
    return out


MODULE, TROUBLE = None, []


def handle(event, data, context):
  """One event from StarPilot. An error of ours must not end the module: StarPilot would never start it again. It starts over, three times at most.
  What went wrong goes to StarPilot, which shows it in Galaxy: ZeroG, Installed, Sweet Spot, Module activity."""
  global MODULE
  if TROUBLE and time.monotonic() - TROUBLE[-1][0] < 10:
    return {"mood": "broken", "error": TROUBLE[-1][1]}
  try:
    if MODULE is None or event == "offroad":
      MODULE = Module(context)                   # StarPilot waits 2 s for the first answer, while the whole comma starts: nothing big here
    if event == "shortcut" and data.get("id") == "look":
      MODULE.toggle()
    elif event == "vehicle":
      MODULE.vehicle()
    return MODULE.output()
  except Exception as error:
    MODULE = None
    TROUBLE.append((time.monotonic(), f"{type(error).__name__}: {error}"[:160]))
    if len(TROUBLE) > 3:
      raise
    return {"mood": "broken", "error": TROUBLE[-1][1]}
