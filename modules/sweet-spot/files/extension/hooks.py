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
GREEN, INK = (77, 240, 168), (4, 23, 15)
CARD = None
SPEED = {"planner": None, "sock": None, "last": None, "broken": False}


# ---- the card
def words(data, metric):
  """(first line, second line) of the card, or None."""
  mood = data.get("mood")
  if mood == "found":
    return f"{str(data['size']).capitalize()} spot", ("On the right" if data["side"] == "right" else "On the left") if data.get("ahead", 0) > 0 else "Right here"
  if mood == "looking":
    return "Looking", ("Slowing" if data.get("slowing") else "Both sides" if max(data.get("left") or [-1]) >= 0 else "Right side") if data.get("sees") else "Can't see yet"
  if mood == "idle":
    return "Find a spot", "Tap to look"
  return None


def card(settings):
  from openpilot.starpilot.software import zerog_services as services
  from openpilot.starpilot.software.zerog_views import Renderer
  from openpilot.starpilot.ui.presentation import FontRole

  class Card(Renderer):
    seen, refresh, state, bounds, drawn, down, sock, broken = {}, 0., None, None, 0., False, None, False

    def road(self, next_call, settings, owner, state):
      self.state, self.bounds = state, None      # no card, no button
      try:
        listen(self, owner)
      except AttributeError:                     # another StarPilot release: a card to look at, without the tap
        pass
      return super().road(next_call, settings, owner, state)

    def paint(self, owner, key, bounds, now, *, road=False, arrow=0):
      if now >= self.refresh:
        self.refresh = now + .2
        directory = services.current()
        status = services.read(directory / (MANIFEST + ".status"))
        at = status.get("updated")
        running = status.get("status") == "Running" and isinstance(at, (int, float)) and -.01 <= now - at <= 10
        self.seen = services.read(directory / MANIFEST) if running else {}
      lines = words(self.seen, bool(getattr(self.state, "metric", False)))
      if lines:
        self.bounds, self.drawn = bounds, time.monotonic()
        draw(owner, self.seen, lines, bounds, FontRole)

    def touched(self, x, y):
      if self.bounds is None or time.monotonic() - self.drawn > 1:      # not on the screen now: the touch isn't for us
        return False
      left, top, width, height = self.bounds
      edge = height * .35                        # a finger is wider than the card's rim
      return left - edge <= x < left + width + edge and top - edge <= y < top + height + edge

    def connect(self):
      """Long before the first tap: what is sent right after opening gets lost."""
      if self.sock is None:
        from openpilot.cereal import messaging
        self.sock = messaging.pub_sock("sweetSpotTap")

    def tap(self):
      self.sock.send(struct.pack("<Q", time.monotonic_ns()))

  return Card([(MANIFEST, {"id": "spot", "surface": "road", "title": "Sweet Spot", "position": settings.get("side", "right")})])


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
  fonts, found, idle = owner.fonts, data["mood"] == "found", data["mood"] == "idle"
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
