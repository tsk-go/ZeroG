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
GREEN, INK, AMBER, WHITE, GRAY = (77, 240, 168), (4, 23, 15), (255, 190, 90), (255, 255, 255), (168, 176, 208)
PARTS, SHEET = ("off", "look", "blind", "found", "glow", "ring", "light", "bars", "middle", "arrow", "disc"), None      # see train/button.py
ROUND = {"right": (414, 177, 54, 54), "left": (84, 177, 54, 54)}      # the round button's own corners on a comma four
CARD = None
PLAIN = {"off": (26, 31, 52), "look": (10, 70, 54), "blind": (80, 54, 16), "found": GREEN}
SPEED = {"planner": None, "sock": None, "last": None, "broken": False}


# ---- the card
def words(data, metric):
  """(first line, second line) of the card, or None."""
  mood = data.get("mood")
  if mood == "found":
    ahead = data.get("ahead", 0)
    near = "" if ahead < 2 else f", {round(ahead)} m" if metric else f", {5 * round(ahead * 3.28 / 5)} ft"
    return f"{str(data['size']).capitalize()} spot", ("On the right" if data["side"] == "right" else "On the left") + near if ahead > 0 else "Right here"
  if mood == "looking" and data.get("waiting"):
    return "Looking", "When you drive"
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
    seen, refresh, state, bounds, drawn, down, broken, what, since = {}, 0., None, None, 0., False, False, None, 0.
    presses = 0
    others, rim, measured, touch = (), None, None, 0.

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
      if self.broken:                              # the touch part failed: say so instead of a button that does nothing
        self.seen = {"mood": "broken"}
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
        flash(bounds, self.drawn - self.touch)

    def touched(self, x, y):
      if self.bounds is None or time.monotonic() - self.drawn > 1:      # not on the screen now: the touch isn't for us
        return False
      left, top, width, height = self.bounds
      before, above, after, below = self.rim or [0] * 4
      return left - before <= x < left + width + after and top - above <= y < top + height + below

    def tap(self):
      """The same as a press of the steering wheel button people can assign: StarPilot itself hands it to the search."""
      from openpilot.starpilot.favorites.zerog_shortcuts import shortcuts
      path = services.current() / MANIFEST
      drive = services.read(path.with_suffix(".status")).get("shortcutDrive") or 0
      action = next((a for a in shortcuts(drive, lambda: True).values() if a.token == f"{MANIFEST}:{drive}"), None)
      if action is not None and action.invoke is not None:
        sent = action.invoke()
      else:                                      # right after an update StarPilot doesn't offer it yet, but takes it
        sent = bool(drive)
        if sent:
          services.write(path.with_suffix(".shortcut"), services.encode({"id": "look", "time": time.monotonic(), "drive": drive}))
      self.presses += 1
      self.note({"presses": self.presses, "sent": sent})

    def note(self, what):
      """For finding out what went wrong: the last press, in memory only."""
      services.write((services.current() / MANIFEST).with_suffix(".button"), services.encode(what))

    def trouble(self, error):
      self.broken = True
      try:
        self.note({"error": f"{type(error).__name__}: {error}"[:200]})
      except Exception:
        pass

  return Card(cards(settings))


def listen(own, owner):
  """Take a tap on the card the way StarPilot's navigation card takes its own, so that it opens nothing else."""
  navigation = getattr(owner, "navigation", None)
  if navigation is None or getattr(navigation, "sweet_spot", None) is own:
    return
  press, release = navigation.press, navigation.release

  # These run inside StarPilot's own touch code, where an error would take the whole screen down. So none may get out.
  def pressed(x, y, state):
    try:
      own.down = not own.broken and bool(own.touched(x, y))
      if own.down:
        own.touch = time.monotonic()
    except Exception as error:
      own.down = False
      own.trouble(error)
    return True if own.down else press(x, y, state)

  def released(x, y, state):
    if not own.down:
      return release(x, y, state)
    own.down = False
    try:
      if own.touched(x, y):
        own.tap()
    except Exception as error:
      own.trouble(error)
    return None

  # Its cancel is left alone: without directions StarPilot calls that with every picture, also while a finger is down.
  navigation.press, navigation.release, navigation.sweet_spot = pressed, released, own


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


def art(part, bounds, tint, alpha=255., scale=1., turn=0., mirror=False):
  """One part of the round button, from a picture with smooth edges: the comma's screen doesn't smooth what is drawn from lines."""
  global SHEET
  from openpilot.starpilot.ui.raylib import rl
  if SHEET is None:
    SHEET = rl.load_texture(str(Path(__file__).with_name("button.png")))
    if SHEET.id:
      rl.gen_texture_mipmaps(SHEET)
      rl.set_texture_filter(SHEET, rl.TextureFilter.TEXTURE_FILTER_TRILINEAR)
  x, y, w, h = bounds
  if not SHEET.id:                               # the picture couldn't be loaded: a plain circle
    if part in PLAIN:
      rl.draw_circle_v(rl.Vector2(x + w / 2, y + h / 2), w * .46, rl.Color(*PLAIN[part], 255))
    return
  column, row, wide = PARTS.index(part) % 4, PARTS.index(part) // 4, 1.25 * w * scale
  if alpha >= 1:
    rl.draw_texture_pro(SHEET, rl.Rectangle(192 * column, 192 * row, -192 if mirror else 192, 192), rl.Rectangle(x + w / 2, y + h / 2, wide, wide),
                        rl.Vector2(wide / 2, wide / 2), turn, rl.Color(*tint, int(min(alpha, 255))))


def flash(bounds, age):
  """The button answers a finger right away. The search itself needs up to half a second to say what it does."""
  if 0 <= age < .4:
    from openpilot.starpilot.ui.raylib import rl
    alpha = 150 * (1 - age / .4)
    if bounds[2] == bounds[3]:
      art("disc", bounds, WHITE, alpha)
    else:
      rl.draw_rectangle_rounded(rl.Rectangle(*bounds), .36, 16, rl.Color(*WHITE, int(alpha)))


def small(owner, data, bounds, roles, now, age, moving):
  """The round button. Gray glass = off. A light going around = looking. A ring that breathes = waiting until you drive.
  Bright = a spot, with its size and side. Gray with a "!" = stopped. age: seconds since this began."""
  from openpilot.starpilot.ui.raylib import rl
  x, y, size, _ = bounds
  r, fonts, mood = size / 2, owner.fonts, data["mood"]
  beat = .5 - .5 * math.cos(now * 2 * math.pi / 1.8) if moving else .6

  def sign(text, tall, tint, aside=0.):
    fonts.draw(text, roles.BOLD, int(tall), x + r - fonts.measure(text, roles.BOLD, int(tall)).width / 2 + aside, y + r - tall * .52, rl.Color(*tint, 255))

  if mood == "found":
    art("glow", bounds, GREEN, 150 + 80 * beat)
    art("found", bounds, WHITE)
    if moving and age < 1.5:                     # two ripples, once
      for late in (0., .35):
        part = (age - late) / .9
        if 0 < part < 1:
          art("ring", bounds, WHITE, 220 * (1 - part), 1 + .22 * part)
    pop = 1 + .38 * math.exp(-age * 7) * math.cos(age * 16) if moving and age < 1. else 1.
    side = 0 if data.get("ahead", 0) <= 0 else 1 if data["side"] == "right" else -1
    sign({"tight": "S", "medium": "M", "large": "L"}.get(data["size"], ""), r * 1.05 * pop, INK, -side * r * .2)
    if side:
      art("arrow", bounds, INK, scale=1 + .06 * beat if moving else 1., mirror=side < 0)
    return
  if mood in ("idle", "broken"):
    art("off", bounds, WHITE)
    if mood == "broken":
      sign("!", r * 1.05, AMBER)
    else:
      art("bars", bounds, GRAY)
      art("middle", bounds, GRAY)
    return
  waiting = bool(data.get("waiting"))
  blind = not waiting and not data.get("sees")
  light = AMBER if blind else GREEN
  art("glow", bounds, light, 110 + 110 * beat)
  art("blind" if blind else "look", bounds, WHITE)
  art("ring", bounds, light, 50 + 190 * beat if waiting else 255 if blind or not moving else 105)
  if moving and not blind and not waiting:       # the light going around, with a tail
    art("light", bounds, (205, 255, 246), turn=now * 200 % 360)
  art("bars", bounds, WHITE)
  art("middle", bounds, light)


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
