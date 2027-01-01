"""Sweet Spot on the comma's screen, and the lower speed while it looks.
Every hook calls StarPilot's own code once and hands its answer on. Without a search nothing changes."""
import math
from pathlib import Path
import struct
import sys
import time

MANIFEST = Path(__file__).parent.name
CEILING = struct.Struct("<Qf")                   # the service's message: monotonic ns, m/s
OLDEST = 1_200_000_000                           # ns: a message older than this is no reason to slow down
LOWEST, HIGHEST = 4., 13.4                       # m/s it may ask for
STOPPED = ("Worker stopped", "Worker error", "Timed out", "CPU limit", "Memory limit")       # StarPilot switched our search off for this drive
GREEN, INK = (77, 240, 168), (4, 23, 15)
ROUND = {"right": (414, 177, 54, 54), "left": (84, 177, 54, 54)}      # the round button's own corners on a comma four
CARD = None
SPEED = {"planner": None, "sock": None, "last": None, "broken": False}


# ---- the card
def words(data, metric):
  """(first line, second line) of the card, or None."""
  mood = data.get("mood")
  if mood == "found":
    ahead = data.get("ahead", 0)
    near = "" if ahead < 2 else f", {round(ahead)} m" if metric else f", {5 * round(ahead * 3.28 / 5)} ft"
    return f"{str(data['size']).capitalize()} spot", ("On the right" if data["side"] == "right" else "On the left") + near if ahead > 0 else "Right here"
  if mood == "looking":
    return "Looking", ("Slowing" if data.get("slowing") else "Both sides" if max(data.get("left") or [-1]) >= 0 else "Right side") if data.get("sees") else "Can't see yet"
  if mood == "idle":
    return "Find a spot", "Tap to look"
  if mood == "broken":
    return "Sweet Spot", "Stopped. Restart"
  return None


class Asked(dict):
  """StarPilot goes through a module's road cards only when nothing more important is on the screen. This notes that it did."""
  asked = False

  def items(self):
    self.asked = True
    return super().items()


def cards(settings):
  """Our card for StarPilot's own code to place: where it was dragged in Galaxy's Colors & Layout. The other modules' cards come along,
  so that StarPilot's rule for two cards on one spot holds. On a StarPilot without movable cards it is ours alone, on the side from the settings."""
  try:
    from openpilot.starpilot.software import zerog_extensions as ext
    from openpilot.starpilot.zerog import ROOT, read_state
    found = [(item["manifest"], dict(view, layoutId=ext.road_card_id(item, view)))
             for item in read_state(ROOT)["installed"] if item["enabled"] and ext.spec(item)
             for view in ext.spec(item).get("views", []) if view["surface"] == "road" and ext.enabled(view, item.get("settingValues", {}))]
    if MANIFEST in dict(found):
      return found
  except (ImportError, AttributeError, OSError, ValueError, KeyError, TypeError):
    pass
  return [(MANIFEST, {"id": "spot", "surface": "road", "title": "Sweet Spot", "position": settings.get("side", "right")})]


def apart(a, b):
  return a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]


def quiet(Renderer):
  """module.json lists the card, so that Galaxy knows it. StarPilot would draw a plain one for that, ours takes its place."""
  plain = Renderer.paint
  if getattr(plain, "sweet_spot", False):
    return

  def paint(self, owner, key, *args, **kwargs):
    return None if type(self) is Renderer and key == (MANIFEST, "spot") else plain(self, owner, key, *args, **kwargs)
  paint.sweet_spot = True
  Renderer.paint = paint


def card(settings):
  from openpilot.starpilot.software import zerog_services as services
  from openpilot.starpilot.software.zerog_views import Renderer, layout, road_clear
  from openpilot.starpilot.ui.presentation import FontRole
  quiet(Renderer)

  class Card(Renderer):
    seen, refresh, state, bounds, drawn, down, sock, broken, what, since = {}, 0., None, None, 0., False, None, False, None, 0.
    others, rim, measured = (), None, None

    def __init__(self, views):
      super().__init__(views)
      self.road_views = Asked(self.road_views)
      self.ours = next(((side, key) for side, key in dict(self.road_views).items() if key[0] == MANIFEST), None)
      self.size = min(64, max(40, int(settings.get("size", 54))))
      self.round = self.ours is not None and settings.get("shape", "round") == "round"

    def road(self, next_call, settings, owner, state):
      self.state, self.bounds, self.others = state, None, []               # no card, no button
      self.road_views.asked = False
      try:
        listen(self, owner)
      except AttributeError:                     # another StarPilot release: a card to look at, without the tap
        pass
      result = super().road(next_call, settings, owner, state)
      profile = owner.fonts.profile
      if self.road_views.asked and self.bounds is None and self.ours and (self.round or state.navigation is not None and profile == "compact"):
        for place in self.places(state, profile):        # the wide card only needs this when directions cover it
          if road_clear(state, profile, place) and all(apart(place, other) for other in self.others):
            self.paint(owner, self.ours[1], place, time.monotonic(), road=True)
            break
      return result

    def places(self, state, profile):
      """Where the round button may go, the best first: where it was dragged, close by, and then its own place, on a comma four a corner.
      Galaxy only knows wide cards, so the button goes to the middle of the card that was dragged there."""
      side, key = self.ours
      four, (width, height) = profile == "compact", profile.size
      size, rim = (self.size, 9) if four else (round(self.size * 120 / 54), 30)
      if not four:
        width = int(state.viewport_width)
      x, y, w, h = layout(width, height, side, 0, road=True)
      corners = [[(x + 27 - wide // 2, 231 - wide, wide, wide) for x, _, _, _ in (ROUND["right"], ROUND["left"])] for wide in (size, 54)]
      own = [corner for pair in corners for corner in (pair if side == "right" else pair[::-1])] if four else [(x + w // 2 - size // 2, max(rim, y + h // 2 - size // 2), size, size)]
      moved = state.customization["layouts"][profile].get(self.views[key].get("layoutId"))
      if moved:
        if not moved["enabled"]:
          return []
        home, x, y = (x, y), round(moved["x"]), round(moved["y"])
        if four:
          moved = (x, y) != home                         # saving anything in Galaxy saves every place, also of what nobody touched
          if moved and x + w / 2 < width / 3:            # dragged to the left edge: then the left corner first
            own = [corner for pair in corners for corner in pair[::-1]]
        else:
          from openpilot.starpilot.ui.onroad_customization import ROAD_BASE_WIDTH
          x += (width - ROAD_BASE_WIDTH) // 2
      found = []
      if self.round and moved:
        for far in (0, .22, .44, .66):
          for turn in range(8 if far else 1):
            left = x + w / 2 - size / 2 + far * size * math.cos(turn * math.pi / 4)
            top = y + h / 2 - size / 2 + far * size * math.sin(turn * math.pi / 4)
            found.append((round(max(rim, min(left, width - rim - size))), round(max(rim, min(top, height - rim - size))), size, size))
      return found + own

    def paint(self, owner, key, bounds, now, *, road=False, arrow=0):
      if key[0] != MANIFEST:                       # another module's card: StarPilot draws it
        self.others.append(bounds)
        return
      if self.round and bounds[2] != bounds[3]:    # the wide card's place: see places()
        return
      if now >= self.refresh or bounds != self.measured:
        x, y, w, h = self.measured = bounds
        sides = (lambda e: (x - e, y, e, h)), (lambda e: (x, y - e, w, e)), (lambda e: (x + w, y, e, h)), (lambda e: (x, y + h, w, e))
        # a finger is wider than the button, but StarPilot's own buttons come first
        self.rim = [next((e for e in (h * .35, 6) if road_clear(self.state, owner.fonts.profile, side(e))), 0) for side in sides]
      if now >= self.refresh:
        self.refresh = now + .2
        directory = services.current()
        status = services.read(directory / (MANIFEST + ".status"))
        at = status.get("updated")
        running = status.get("status") == "Running" and isinstance(at, (int, float)) and -.01 <= now - at <= 10
        self.seen = services.read(directory / MANIFEST) if running else {"mood": "broken"} if status.get("status") in STOPPED else {}
      lines = words(self.seen, bool(getattr(self.state, "metric", False)))
      if lines:
        self.bounds, self.drawn = bounds, time.monotonic()
        what = self.seen["mood"], self.seen.get("size"), self.seen.get("side")
        if what != self.what:
          self.what, self.since = what, self.drawn
        if bounds[2] == bounds[3]:
          small(owner, self.seen, bounds, FontRole, self.drawn, self.drawn - self.since, settings.get("motion", True) is True)
        else:
          draw(owner, self.seen, lines, bounds, FontRole)

    def touched(self, x, y):
      if self.bounds is None or time.monotonic() - self.drawn > 1:      # not on the screen now: the touch isn't for us
        return False
      left, top, width, height = self.bounds
      before, above, after, below = self.rim or [0] * 4
      return left - before <= x < left + width + after and top - above <= y < top + height + below

    def connect(self):
      """Long before the first tap: what is sent right after opening gets lost."""
      if self.sock is None:
        from openpilot.cereal import messaging
        self.sock = messaging.pub_sock("sweetSpotTap")

    def tap(self):
      self.sock.send(struct.pack("<Q", time.monotonic_ns()))

  return Card(cards(settings))


def listen(own, owner):
  """Take a tap on the card the way StarPilot's navigation card takes its own, so that it opens nothing else."""
  navigation = getattr(owner, "navigation", None)
  if navigation is None or getattr(navigation, "sweet_spot", None) is own:
    return
  press, release, cancel = navigation.press, navigation.release, navigation.cancel
  try:
    own.connect()
  except Exception:
    own.broken = True

  # These run inside StarPilot's own touch code, where an error would take the whole screen down. So none may get out.
  def pressed(x, y, state):
    try:
      own.down = not own.broken and bool(own.touched(x, y))
    except Exception:
      own.down, own.broken = False, True
    return True if own.down else press(x, y, state)

  def released(x, y, state):
    if not own.down:
      return release(x, y, state)
    own.down = False
    try:
      if own.touched(x, y):
        own.tap()
    except Exception:
      own.broken = True
    return None

  def cancelled():
    own.down = False
    return cancel()

  navigation.press, navigation.release, navigation.cancel, navigation.sweet_spot = pressed, released, cancelled, own


def draw(owner, data, lines, bounds, roles):
  from openpilot.starpilot.ui.raylib import rl
  x, y, w, h = bounds
  fonts, found, idle = owner.fonts, data["mood"] == "found", data["mood"] in ("idle", "broken")
  green, ink = rl.Color(*GREEN, 255), rl.Color(*INK, 255)
  rl.draw_rectangle_rounded(rl.Rectangle(x, y, w, h), .36, 8, green if found else rl.Color(9, 12, 26, 232))

  def bar(left, top, width, height, tint):
    rl.draw_rectangle_rounded(rl.Rectangle(x + h * left, y + h * top, h * width, h * height), .5, 4, tint)

  if idle:                                       # the logo: a free place between two cars
    bar(.22, .26, .13, .48, rl.WHITE)
    bar(.42, .18, .17, .64, green)
    bar(.66, .26, .13, .48, rl.WHITE)
  else:                                          # the street from above: this car in the middle, what it has seen on both sides
    gray, free = rl.Color(*INK, 150) if found else rl.Color(170, 180, 214, 235), rl.WHITE if found else green
    step = .84 / 22
    for left, key in ((.12, "left"), (.7, "right")):
      cells = data.get(key) or []
      i = 0
      while i < len(cells):
        n = 0
        while i + n < len(cells) and cells[i + n] == 1:
          n += 1
        if n:
          bar(left, .92 - step * (i + n), .17, step * n - .012, gray)
        i += n + 1
      if found and data["side"] == key:
        a = max(0., 4 + data["ahead"])
        b = min(22., 4 + data["ahead"] + data["gap"])
        if b - a > .5:
          bar(left, .92 - step * b, .19, step * (b - a), free)
    bar(.43, .92 - step * 6.3, .15, step * 4.6, ink if found else rl.Color(255, 106, 85, 255))
  left = x + h * 1.02
  room = x + w - h * .12 - left

  def text(label, size, py, tint):
    size = int(size)
    wide = fonts.measure(label, roles.BOLD, size).width
    if wide > room:
      size = max(9, int(size * max(.6, room / wide)))
    fonts.draw(label, roles.BOLD, size, left, py, tint)

  text(lines[0], h * .36, y + h * .1, ink if found else rl.WHITE)
  text(lines[1], h * .3, y + h * .54, ink if found else rl.Color(190, 198, 222, 255))


def small(owner, data, bounds, roles, now, age, moving):
  """The round button. Gray glass = off. A light going around = looking. Bright = a spot, with its size and side. Gray with a "!" = stopped.
  age: seconds since this began. Everything stays inside 1.12 x the button, so it never reaches StarPilot's own icons."""
  from openpilot.starpilot.ui.raylib import rl
  x, y, size, _ = bounds
  r, fonts = size / 2, owner.fonts
  middle, mood = rl.Vector2(x + r, y + r), data["mood"]
  broken, found = mood == "broken", mood == "found"
  idle = mood == "idle" or broken
  blind = mood == "looking" and not data.get("sees")
  beat = .5 - .5 * math.cos(now * 2 * math.pi / 1.8) if moving else .6

  def mix(a, b, part):
    return tuple(int(p + (q - p) * part) for p, q in zip(a, b, strict=True))

  def disc(radius, tint, alpha=255):
    rl.draw_circle_v(middle, r * radius, rl.Color(*tint, int(alpha)))

  def ring(inner, outer, tint, alpha=255, start=0., end=360.):
    rl.draw_ring(middle, r * inner, r * outer, start, end, max(3, int((end - start) / 7)), rl.Color(*tint, int(alpha)))

  light = (255, 190, 90) if blind else GREEN
  if not idle:                                   # the glow
    for k in range(5):
      disc(1.12 - .045 * k, light, (16 + 20 * beat) * (1 + .25 * k))
  dark, bright = ((9, 12, 26), (46, 54, 86)) if idle else ((36, 212, 150), (200, 255, 230)) if found else ((40, 26, 8), (120, 82, 26)) if blind else ((4, 30, 26), (18, 104, 78))
  disc(.93, dark, 120)                           # a soft edge
  for k in range(9):                             # glass: brighter toward the top
    part = k / 8
    rl.draw_circle_v(rl.Vector2(x + r, y + r * (1 - .3 * part)), r * (.9 - .62 * part), rl.Color(*mix(dark, bright, part * .8), 244 if k == 0 else 70))

  if found:
    ring(.84, .9, (235, 255, 247), 235)
    if moving and age < 1.5:                     # two ripples, once
      for late in (0., .35):
        part = (age - late) / .9
        if 0 < part < 1:
          ring(.9 + .19 * part, .94 + .19 * part, (235, 255, 247), 230 * (1 - part))
    pop = 1 + .38 * math.exp(-age * 7) * math.cos(age * 16) if moving and age < 1. else 1.
    side = 0 if data.get("ahead", 0) <= 0 else 1 if data["side"] == "right" else -1
    letter, tall = {"tight": "S", "medium": "M", "large": "L"}.get(data["size"], ""), int(r * 1.05 * pop)
    wide = fonts.measure(letter, roles.BOLD, tall).width
    ink = rl.Color(*INK, 255)
    fonts.draw(letter, roles.BOLD, tall, x + r - wide / 2 - side * r * .2, y + r - tall * .52, ink)
    if side:
      push = .05 * beat if moving else 0.
      tip, back, h = x + r * (1 + side * (.68 + push)), x + r * (1 + side * (.34 + push)), r * .25
      a, b = rl.Vector2(back, y + r - h), rl.Vector2(back, y + r + h)
      rl.draw_triangle(rl.Vector2(tip, y + r), a if side > 0 else b, b if side > 0 else a, ink)
    return

  if idle:
    ring(.84, .9, (128, 138, 178), 255)
    ring(.84, .9, (214, 222, 250), 210, 215., 325.)
    if broken:
      tall = int(r * 1.05)
      fonts.draw("!", roles.BOLD, tall, x + r - fonts.measure("!", roles.BOLD, tall).width / 2, y + r - tall * .52, rl.Color(255, 190, 90, 255))
      return
  else:
    ring(.78, .9, light, 255 if blind or not moving else 130)
    if moving and not blind:                     # the light going around, with a tail
      head = now * 200 % 360
      for k in range(12):
        ring(.77, .92, mix((225, 255, 255), (70, 225, 255), k / 11), 255 * (1 - k / 12), head - 14 * (k + 1), head - 14 * k)
  gray = (150, 158, 190)
  for at, wide, high, tint in ((-.42, .2, .58, gray if idle else (255, 255, 255)), (0., .28, .84, gray if idle else light), (.42, .2, .58, gray if idle else (255, 255, 255))):
    w, h = max(2, round(r * wide)), round(r * high)
    left, top = round(x + r + r * at - w / 2), round(y + r - h / 2)
    if at == 0. and not idle:                    # the free place glows
      rl.draw_rectangle_rounded(rl.Rectangle(left - r * .07, top - r * .07, w + r * .14, h + r * .14), .8, 6, rl.Color(*light, int(50 + 80 * beat)))
    rl.draw_rectangle_rounded(rl.Rectangle(left, top, w, h), .8, 6, rl.Color(*tint, 255))


def spot(next_call, settings, *args, **kwargs):
  global CARD
  if CARD is None:
    CARD = card(settings)
  return CARD.road(next_call, settings, *args, **kwargs)


# ---- the lower speed
def ceiling(sm, cp, cruise):
  """The speed the service asks for, or None. Only for the planner, only while StarPilot controls the speed, only below the set speed."""
  if SPEED["planner"] is None:
    SPEED["planner"] = "openpilot.selfdrive.controls.plannerd" in sys.modules
  if not SPEED["planner"]:
    return None                                  # StarPilot's texts and maps ask the same question: leave them alone
  car, control = sm["carState"], sm["carControl"]
  if (not cp.openpilotLongitudinalControl or getattr(cp, "passive", False) or getattr(cp, "dashcamOnly", False) or
      not control.longActive or car.gasPressed or car.brakePressed or car.standstill):
    return None
  if SPEED["sock"] is None:
    from openpilot.cereal import messaging
    SPEED["sock"] = messaging.sub_sock("sweetSpotSlow", conflate=True)
  raw = SPEED["sock"].receive(non_blocking=True)
  if raw is not None and len(raw) == CEILING.size:
    SPEED["last"] = CEILING.unpack(raw)
  if SPEED["last"] is None:
    return None
  at, speed = SPEED["last"]
  if not 0 <= time.monotonic_ns() - at <= OLDEST:
    return None
  if not (math.isfinite(speed) and LOWEST <= speed <= HIGHEST and math.isfinite(cruise) and speed < cruise):
    return None
  return speed


def slow(next_call, settings, *args, **kwargs):
  stock = next_call(*args, **kwargs)
  if SPEED["broken"]:
    return stock
  try:
    given = list(args[:4]) + [kwargs[name] for name in ("sm", "CP", "now_ns", "cruise_mps")[len(args[:4]):]]
    limit = ceiling(given[0], given[1], given[3])
  except Exception:
    SPEED["broken"] = True                       # one error: no slowing for the rest of this drive
    return stock
  return stock if limit is None else limit if stock is None else min(stock, limit)
