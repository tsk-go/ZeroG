"""Sweet Spot on made-up streets: the gaps, the sizes, what starts and ends a search, and when it may slow down."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import numpy as np
import pytest

HERE = Path(__file__).parents[1] / "modules/sweet-spot/files/extension"


def load(name):
  spec = importlib.util.spec_from_file_location("sweet_" + name, HERE / f"{name}.py")
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


S = load("service")
S.np = np
CAR = 5.0


def street(*gaps, end=130, each=5.2, between=.9):
  """Parked cars, one behind the other, but not in the gaps: (start, length)"""
  cars, at = [], 0.
  for start, length in [*gaps, (end, 0)]:
    n = max(1, round((start - at) / (each + between)))
    step = (start - at) / n
    cars += [(at + k * step + (between if k else 0), at + (k + 1) * step) for k in range(n)]
    at = start + length
  return cars


def view(cars, at, t=0., row=2.7, moving=0., noise=None):
  """What good eyes see from here: a car on every line and distance where one covers the ground or hides it"""
  out = np.zeros((len(S.LINES), len(S.AHEAD)))
  for i, y in enumerate(S.LINES):
    for j, x in enumerate(S.AHEAD):
      near = x * min(1., row / y)                # from here on the way to that piece of ground runs through the row of cars
      hit = y >= row and any(a + moving * t - at < x and b + moving * t - at > near for a, b in cars)
      out[i, j] = (.9 if hit else .07) if noise is None else np.clip((.85 if hit else .12) + noise.normal(0, .22), .01, .99)
  return out


def drive(finder, cars, meters=80, speed=6., gear="drive", free=False, side=1, begin=0., blind=(), bend=0., line=0., every=.25, **look):
  """Four looks a second. Everything it said and every speed it asked for."""
  said, speeds = [], []
  for i in range(int(meters / speed / every)):
    at, t = i * speed * every, begin + i * every
    seen = None
    if i not in blind and finder.looking:
      mask = finder.ask((side,))[side]
      seen = {side: np.where(mask, view(cars, at, t, **look), np.nan)}
    finder.step(t, speed, gear, free, seen, bend, line)
    if finder.say:
      said.append((finder.say, finder.found["start"], finder.found["gap"], finder.found["start"] - finder.travelled))
      finder.say = None
    speeds.append(finder.ceiling)
  return said, speeds


def searching(**settings):
  finder = S.Finder(settings, CAR)
  assert finder.tap()
  return finder


ROW = street()


@pytest.mark.parametrize("speed", [3., 6., 10.])
@pytest.mark.parametrize("gap,names", [(4.5, ()), (6.6, ("tight", "medium")), (9, ("large",)), (20, ("large",))])
def test_sizes_are_for_this_car_at_any_speed(gap, names, speed):
  said, _ = drive(searching(), street((40, gap)), speed=speed)
  assert len(said) == bool(names)
  for name, start, length, _ in said:
    assert name.split("-")[0] in names and abs(start - 40) < 1.5 and abs(length - gap) < 1.5


def test_the_same_gap_is_smaller_for_a_longer_car():
  assert S.size(7, 4.2) == "large" and S.size(7, 5.0) == "medium" and S.size(7, 6.1) == "tight" and S.size(7, 6.5) is None


def test_every_spot_is_told_once():
  said, _ = drive(searching(), street((40, 9), (70, 8)), meters=100)
  assert [round(start / 10) for _, start, _, _ in said] == [4, 7]


def test_a_shaky_eye_is_enough():
  right = wrong = 0
  for seed in range(12):
    said, _ = drive(searching(), street((45, 9)), noise=np.random.default_rng(seed))
    right += any(abs(start - 45) < 3 for _, start, _, _ in said)
    wrong += sum(abs(start - 45) >= 3 for _, start, _, _ in said)
  assert right >= 10 and wrong <= 1


def test_left_side_only_without_a_lane_line():
  assert drive(searching(), street((40, 9)), side=-1)[0][0][0] == "large-left"
  assert drive(searching(), street((40, 9)), side=-1, line=.9)[0] == []


def test_smallest_spot():
  assert drive(searching(smallest="large"), street((40, 6.4)))[0] == []
  assert len(drive(searching(smallest="tight"), street((40, 6.6)))[0]) == 1


def test_an_open_end_is_no_spot():
  assert drive(searching(), street(end=40))[0] == []         # the row ends: nobody parks behind it, maybe a crossing
  assert drive(searching(), [(a + 40, b + 40) for a, b in street()])[0] == []


def test_no_spot_on_a_street_without_parked_cars():
  assert drive(searching(), [(30, 31.5), (40, 41.5)])[0] == []          # two trash cans


@pytest.mark.parametrize("moving", [-11., -6., 4., 9.])
def test_a_gap_between_driving_cars_is_no_spot(moving):
  cars = [(a, a + 4.8) for a in range(-400, 700, 14)]
  assert drive(searching(), cars, meters=150, moving=moving)[0] == []


def test_around_the_corner_it_starts_over():
  finder = searching()
  drive(finder, street((40, 9)), meters=30)
  mask = finder.ask((1,))
  finder.step(5.2, 6., "drive", False, {1: np.where(mask[1], .1, np.nan)}, None)
  assert finder.curbs[1].old == [] and finder.say is None
  for i in range(300):                           # a long way around the corner, and the card still gets its picture of the street
    finder.step(5.4 + i / 4, 6., "drive", False, {1: np.full(mask[1].shape, np.nan)}, None)
    assert len(finder.curbs[1].strip(finder.travelled)) == 22
  assert set(finder.curbs[1].strip(finder.travelled)) == {-1}


def test_a_long_search_keeps_its_size():
  finder = searching()
  drive(finder, [(a, a + 5.) for a in range(0, 3200, 6)], meters=3000, speed=12.)
  assert finder.looking and finder.curbs[1].car.shape == (len(S.LINES), 212) and finder.travelled > 2900


def test_only_a_tap_starts_it():
  finder = S.Finder({}, CAR)
  assert drive(finder, street((40, 9)))[0] == [] and not finder.looking


@pytest.mark.parametrize("gear", ["park", "reverse"])
def test_park_or_reverse_ends_it(gear):
  finder = searching()
  finder.step(0., 0., gear, False, None)
  assert finder.looking and not finder.drove                             # pressed while parked: it waits for the drive
  finder.step(.25, 2., "drive", False, None)
  finder.step(.5, 0., gear, False, None)
  assert not finder.looking


def test_an_old_picture_counts_where_it_was_taken():
  finder = searching()
  finder.step(0., 10., "drive", False, None)
  finder.step(1., 10., "drive", False, {1: np.full((len(S.LINES), len(S.AHEAD)), .9)}, age=.4)
  curb = finder.curbs[1]
  assert finder.travelled == 10. and curb.last == 6.                     # 0.4 s at 10 m/s ago


def test_a_tap_ends_it():
  finder = searching()
  assert finder.tap() is False and not finder.looking


def test_pedals_do_not_end_it_but_pause_the_slowing():
  finder = searching(slow=True)
  _, a = drive(finder, ROW, meters=12, free=True, speed=9.)
  _, b = drive(finder, ROW, meters=12, free=False, speed=9., begin=2.)
  _, c = drive(finder, ROW, meters=12, free=True, speed=9., begin=4.)
  assert finder.looking and a[-1] is not None and b == [None] * len(b) and c[-1] is not None


def test_slowing_is_off_until_turned_on():
  assert set(drive(searching(), street((40, 8)), free=True)[1]) == {None}


def test_slowing_is_gentle_and_never_a_stop():
  _, speeds = drive(searching(slow=True), street((60, 8)), meters=90, speed=11., free=True)
  asked = [v for v in speeds if v is not None]
  assert max(a - b for a, b in zip(asked, asked[1:])) <= S.EASE / 4 + 1e-9
  assert min(asked) >= S.NEAR > 4 and asked[0] <= 11


def test_no_slowing_on_a_fast_road():
  finder = searching(slow=True)
  assert set(drive(finder, ROW, meters=40, speed=16., free=True)[1]) == {None} and finder.looking


def test_no_slowing_without_a_fresh_picture():
  _, speeds = drive(searching(slow=True), ROW, meters=60, speed=6., free=True, blind=range(10, 30))
  assert speeds[9] is not None and set(speeds[15:30]) == {None} and speeds[32] is not None


def test_a_long_pause_forgets_the_street():
  finder = searching()
  drive(finder, street((40, 8)), meters=20)
  finder.step(100., 6., "drive", False, None)
  assert not finder.curbs and finder.looking


def test_length_from_the_list_or_the_wheelbase():
  known = json.loads((HERE / "lengths.json").read_text())
  assert 240 < len(known) and all(3 < v < 7 for v in known.values())
  assert S.car_length("SOMETHING_NEW", 2.7, known) == pytest.approx(4.59) and S.car_length("COMMA_BODY", .4, known) is None


# ---- the eyes
def test_a_point_lands_where_openpilot_puts_it():
  from openpilot.common.transformations.camera import view_frame_from_device_frame
  from openpilot.common.transformations.orientation import rot_from_euler
  for rpy in ((0, 0, 0), (.01, .03, -.02), (-.02, -.05, .04)):
    for side in (-3.1, 3.1):
      p = view_frame_from_device_frame @ rot_from_euler(rpy) @ np.array([12., side, 1.22 - .75])
      u, v = S.aim((1928, 1208), 2648., rpy, 1.22, 12., side, .75)
      assert u == pytest.approx(964 + 2648 * p[0] / p[2], abs=.01) and v == pytest.approx(604 + 2648 * p[1] / p[2], abs=.01)


@pytest.mark.parametrize("shape", [(1208, 1928), (760, 1344)])
def test_both_cameras_see_far_enough(shape):
  picture = np.random.default_rng(0).integers(0, 255, shape, np.uint8)
  asked = {side: S.Curb().wanted() for side in (1, -1)}
  assert all(20 < mask.sum() < 45 for mask in asked.values())           # a look has to stay cheap
  seen = S.read(picture, S.Net(HERE / "net.json"), asked, (0., 0., 0.), 1.22, (np.arange(0, 60, 2.), np.zeros(30)))
  for side, chances in seen.items():
    told = np.isfinite(chances)
    assert not (told & ~asked[side]).any() and told.sum() > .7 * asked[side].sum() and ((chances[told] >= 0) & (chances[told] <= 1)).all()
    assert told[:, [S.AHEAD.index(11), S.AHEAD.index(16)]].any(0).all()


def test_bends_of_the_road_move_the_looks():
  picture = np.tile(np.linspace(0, 255, 1928).astype(np.uint8), (1208, 1))
  net = lambda cuts: cuts.mean((1, 2)) / 255
  asked = {1: np.ones((len(S.LINES), len(S.AHEAD)), bool)}
  x = np.arange(0, 60, 2.)
  straight, bent = (S.read(picture, net, asked, (0., 0., 0.), 1.22, (x, x ** 2 * k))[1][2] for k in (0., .003))
  near, far = S.AHEAD.index(13), S.AHEAD.index(28)
  assert 0 < bent[near] - straight[near] < .07 < .1 < bent[far] - straight[far]


# ---- the lower speed
def hooks(monkeypatch, packet):
  H = load("hooks")
  monkeypatch.setitem(sys.modules, "openpilot.selfdrive.controls.plannerd", object())
  H.SPEED["sock"] = NS(receive=lambda non_blocking: packet() if packet else None)
  return H


def planner(**car):
  state = {"gasPressed": False, "brakePressed": False, "standstill": False, **car}
  return {"carState": NS(**state), "carControl": NS(longActive=car.get("longActive", True))}


CP = NS(openpilotLongitudinalControl=True, passive=False, dashcamOnly=False)


def ask(H, stock=None, cruise=11., cp=CP, **car):
  calls = []
  out = H.slow(lambda *a, **k: calls.append(1) or stock, {}, planner(**car), cp, 0, cruise)
  assert calls == [1]                            # StarPilot's own code runs once, always
  return out


def test_it_only_ever_lowers_the_speed(monkeypatch):
  H = hooks(monkeypatch, lambda: H.CEILING.pack(time.monotonic_ns(), 7.))
  assert ask(H) == 7. and ask(H, stock=5.) == 5. and ask(H, stock=9.) == 7. and ask(H, cruise=6.) is None


@pytest.mark.parametrize("car", [{"gasPressed": True}, {"brakePressed": True}, {"standstill": True}, {"longActive": False}])
def test_the_driver_comes_first(monkeypatch, car):
  H = hooks(monkeypatch, lambda: H.CEILING.pack(time.monotonic_ns(), 7.))
  assert ask(H, stock=10., **car) == 10. and ask(H, **car) is None


@pytest.mark.parametrize("age,speed", [(2e9, 7.), (-1e9, 7.), (0, 1.), (0, 0.), (0, float("nan")), (0, 30.)])
def test_old_or_odd_messages_change_nothing(monkeypatch, age, speed):
  H = hooks(monkeypatch, lambda: H.CEILING.pack(int(time.monotonic_ns() - age), speed))
  assert ask(H, cruise=40.) is None


def test_silence_changes_nothing(monkeypatch):
  assert ask(hooks(monkeypatch, None), stock=8.) == 8.


def test_one_error_turns_it_off(monkeypatch):
  def broken():
    raise OSError
  H = hooks(monkeypatch, broken)
  assert ask(H, stock=8.) == 8. and H.SPEED["broken"]
  H.SPEED["sock"] = NS(receive=lambda non_blocking: H.CEILING.pack(time.monotonic_ns(), 7.))
  assert ask(H, stock=8.) == 8.


def test_only_the_planner(monkeypatch):
  H = hooks(monkeypatch, lambda: H.CEILING.pack(time.monotonic_ns(), 7.))
  monkeypatch.delitem(sys.modules, "openpilot.selfdrive.controls.plannerd")
  assert ask(H) is None


# ---- the tap
def test_a_tap_on_the_card_opens_nothing_else():
  H, sent, passed = load("hooks"), [], []
  own = NS(down=False, broken=False, touched=lambda x, y: x < 100, tap=lambda: sent.append(1))
  navigation = NS(press=lambda *a: passed.append("press"), release=lambda *a: passed.append("release"), cancel=lambda: passed.append("cancel"))
  owner = NS(navigation=navigation)
  H.listen(own, owner)
  H.listen(own, owner)
  assert navigation.press(50, 0, None) is True and navigation.release(50, 0, None) is None and sent == [1] and passed == []
  navigation.press(500, 0, None), navigation.release(500, 0, None)
  assert sent == [1] and passed == ["press", "release"]
  navigation.press(50, 0, None), navigation.release(500, 0, None)
  assert sent == [1]                             # the finger slid off the card


class Navigation:
  """StarPilot's own card takes its touches like this."""
  def __init__(self):
    self.passed = []
  def press(self, x, y, state):
    self.cancel()
    self.passed.append("press")
    return False
  def release(self, x, y, state):
    self.passed.append("release")
  def cancel(self):
    pass


def real_card(monkeypatch):
  """The card as it really is on the comma: on top of StarPilot's own card class. Only the drawing is left out."""
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.presentation", NS(FontRole=NS(BOLD=0)))
  H = load("hooks")
  card, owner, sent = H.card({"side": "right"}), NS(navigation=Navigation()), []
  monkeypatch.setattr(type(card), "tap", lambda self: sent.append(1))
  card.drawn = time.monotonic()
  H.listen(card, owner)
  return card, owner.navigation, sent


def test_touches_with_starpilots_real_card_class(monkeypatch):
  card, navigation, sent = real_card(monkeypatch)
  assert navigation.press(50, 50, None) is False and navigation.release(50, 50, None) is None     # no card on the screen
  assert navigation.passed == ["press", "release"] and not sent
  card.bounds = (162, 102, 142, 42)
  assert navigation.press(5, 5, None) is False
  assert navigation.press(230, 120, None) is True and navigation.release(230, 120, None) is None and len(sent) == 1
  navigation.press(230, 120, None), navigation.release(230, 230, None), navigation.cancel()
  assert len(sent) == 1 and not card.broken
  card.drawn -= 2                                                        # the card isn't drawn any more: no button left behind
  assert navigation.press(230, 120, None) is False and navigation.release(230, 120, None) is None and len(sent) == 1


@pytest.mark.parametrize("pictures", [0, 1, 8])
def test_a_finger_stays_down_for_some_pictures(monkeypatch, pictures):
  """StarPilot's real navigation card. Without directions it cancels every touch each time it is drawn, and that must not reach our button."""
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.raylib", MagicMock())
  monkeypatch.delitem(sys.modules, "openpilot.starpilot.ui.onroad_navigation", raising=False)
  from openpilot.starpilot.ui.onroad_navigation import NavigationCard
  from openpilot.starpilot.ui.onroad_state import OnroadState, SpeedLimitObservation
  from openpilot.starpilot.ui.presentation import Profile
  card, _, sent = real_card(monkeypatch)
  navigation, state = NavigationCard(NS(profile=Profile.COMPACT)), OnroadState(True, True, 12., 60., SpeedLimitObservation())
  load("hooks").listen(card, NS(navigation=navigation))
  for times in (1, 2):
    card.bounds, card.drawn = (414, 177, 54, 54), time.monotonic()
    assert navigation.press(441, 204, state) is True
    for _ in range(pictures):
      navigation.render(state), navigation.move(441, 204, state)
    navigation.release(441, 204, state)
    assert len(sent) == times and not card.broken
  navigation.press(441, 204, state), navigation.render(state), navigation.release(300, 60, state)
  assert len(sent) == 2                                                  # the finger slid off


def test_our_own_mistake_never_reaches_starpilots_screen(monkeypatch):
  card, navigation, sent = real_card(monkeypatch)
  card.bounds = "nonsense"
  assert navigation.press(5, 5, None) is False and card.broken
  card.bounds = (162, 102, 142, 42)
  assert navigation.press(230, 120, None) is False and not sent          # switched off, StarPilot gets every touch
  card, navigation, _ = real_card(monkeypatch)
  card.bounds = (162, 102, 142, 42)
  monkeypatch.setattr(card, "tap", lambda: 1 / 0)
  assert navigation.press(230, 120, None) is True and navigation.release(230, 120, None) is None and card.broken


@pytest.mark.parametrize("offered", [True, False])
def test_a_press_goes_the_way_of_starpilots_wheel_buttons(monkeypatch, tmp_path, offered):
  from openpilot.starpilot.favorites import zerog_shortcuts
  from openpilot.starpilot.software import zerog_services as services
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.presentation", NS(FontRole=NS(BOLD=0)))
  monkeypatch.setattr(services, "current", lambda: tmp_path)
  H, asked = load("hooks"), []
  file = tmp_path / H.MANIFEST
  services.write(file.with_suffix(".status"), services.encode({"status": "Running", "shortcutDrive": 77}))

  def shortcuts(drive, authorized):
    asked.append((drive, authorized()))
    ours = NS(token=f"{H.MANIFEST}:77", invoke=lambda: asked.append("ours") or True)
    return {"a": NS(token="somebody:77", invoke=lambda: asked.append("theirs")), **({"b": ours} if offered else {})}
  monkeypatch.setattr(zerog_shortcuts, "shortcuts", shortcuts)
  card, owner = H.card({"side": "right"}), NS(navigation=Navigation())
  H.listen(card, owner)
  card.bounds, card.drawn = (414, 177, 54, 54), time.monotonic()
  assert owner.navigation.press(441, 204, None) is True and card.touch > 0
  owner.navigation.release(441, 204, None)
  assert not card.broken and asked == ([(77, True), "ours"] if offered else [(77, True)])
  request = services.read(file.with_suffix(".shortcut"))
  assert offered and not request or request["id"] == "look" and request["drive"] == 77
  assert services.read(file.with_suffix(".button")) == {"presses": 1, "sent": True}


def test_a_failed_touch_shows_on_the_button(monkeypatch, tmp_path):
  from openpilot.starpilot.software import zerog_services as services
  card, navigation, _ = real_card(monkeypatch)
  monkeypatch.setattr(services, "current", lambda: tmp_path)
  monkeypatch.setattr(type(card), "tap", lambda self: 1 / 0)
  card.bounds = (162, 102, 142, 42)
  navigation.press(230, 120, None), navigation.release(230, 120, None)
  assert card.broken and "ZeroDivisionError" in services.read(next(tmp_path.glob("*.button")))["error"]


def on_a_four(monkeypatch, side="right", shape="wide", **changes):
  """Where the card or the button is on a comma four, asked from StarPilot's own code. Only the drawing is left out."""
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.raylib", MagicMock())      # the drawing library, missing on most PCs
  from openpilot.starpilot.software import zerog_services as services
  from openpilot.starpilot.ui.onroad_customization import default_document
  from openpilot.starpilot.ui.onroad_state import AlertSize
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.presentation", NS(FontRole=NS(BOLD=0)))
  monkeypatch.setattr(services, "current", lambda: Path("/nowhere"))
  monkeypatch.setattr(services, "read", lambda path: {"status": "Running", "updated": time.monotonic()} if str(path).endswith(".status") else {"mood": "idle"})
  H, drawn = load("hooks"), []
  monkeypatch.setattr(H, "draw", lambda owner, data, lines, bounds, roles: drawn.append(("card", bounds)))
  monkeypatch.setattr(H, "small", lambda owner, data, bounds, *rest: drawn.append(("button", bounds)))

  class Four(str):
    size = 536, 240
  layout = default_document()
  layout["layouts"]["compact"]["speed_limit"].update(changes.pop("box", {}))
  state = NS(**{**dict(alert=NS(size=AlertSize.NONE, critical=False, user_prompt=False, visual_alert=False), border_signals=None, signal_prompt=None,
    customization=layout, quick_select_open=False, slc_prompt_open=False, reversing=False, reverse_driver_camera=False, metric=False, navigation=object(),
    appearance=NS(camera_view=None), viewport_width=536, speed_limit=NS(action_enabled=False), longitudinal_active=False, longitudinal_overridden=False), **changes})
  monkeypatch.setattr("openpilot.starpilot.ui.onroad_state.manual_slc_confirmation", lambda *a: False)
  owner = NS(fonts=NS(profile=Four("compact")), alert=NS(fading=False), projection_viewport=None, navigation=Navigation())
  card = H.card({"side": side, "shape": shape})
  assert card.road(lambda *a: "stock", {"side": side}, owner, state) == "stock"
  assert card.bounds == (drawn[0][1] if drawn else None)
  return drawn


def movable(monkeypatch, placed=None, others=(), order=None, size="compact", shape="wide", wide=54, **changes):
  """The card as Galaxy's Colors & Layout knows it, with StarPilot's own card code around ours. Returns what each of them drew."""
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.raylib", MagicMock())
  from openpilot.starpilot import zerog
  from openpilot.starpilot.software import zerog_extensions as ext, zerog_services as services, zerog_views
  from openpilot.starpilot.ui.onroad_customization import default_document
  from openpilot.starpilot.ui.onroad_state import AlertSize
  if not hasattr(ext, "road_card_id"):
    pytest.skip("this StarPilot has no movable cards")
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.presentation", NS(FontRole=NS(BOLD=0)))
  monkeypatch.setattr("openpilot.starpilot.ui.onroad_state.manual_slc_confirmation", lambda *a: False)
  monkeypatch.setattr(services, "current", lambda: Path("/nowhere"))
  monkeypatch.setattr(services, "read", lambda path: {"status": "Running", "updated": time.monotonic()} if str(path).endswith(".status") else {"mood": "idle"})
  H, drawn = load("hooks"), []
  monkeypatch.setattr(H, "draw", lambda owner, data, lines, bounds, roles: drawn.append(("card", bounds)))
  monkeypatch.setattr(H, "small", lambda owner, data, bounds, *rest: drawn.append(("button", bounds)))
  monkeypatch.setattr(zerog_views.Renderer, "paint", lambda self, owner, key, bounds, now, **k: drawn.append((key[1], bounds)))

  def installed(name, manifest, views, **settings):
    return dict(id=name, source="owner/repo", manifest=manifest, enabled=True, settingValues=settings, port={"extension": {"views": views}})
  ours = installed("sweet-spot", H.MANIFEST, json.loads((HERE.parents[1] / "module.json").read_text())["extension"]["views"], card=True)
  items = [ours, *(installed(*other) for other in others)]
  monkeypatch.setattr(zerog, "read_state", lambda root: {"installed": items})
  names = {item["id"]: ext.road_card_id(item, item["port"]["extension"]["views"][0]) for item in items}

  class Screen(str):
    pass
  Screen.size = (536, 240) if size == "compact" else (2160, 1080)
  layout = default_document()
  for name, (x, y, enabled) in (placed or {}).items():
    layout["layouts"][size][names[name]] = {"x": x, "y": y, "enabled": enabled}
  if order:
    layout["widgetOrder"] = {size: [names.get(name, name) for name in order]}
  state = NS(**{**dict(alert=NS(size=AlertSize.NONE, critical=False, user_prompt=False, visual_alert=False), border_signals=None, signal_prompt=None,
    customization=layout, quick_select_open=False, slc_prompt_open=False, reversing=False, reverse_driver_camera=False, metric=False, navigation=None,
    appearance=NS(camera_view=None), viewport_width=Screen.size[0], speed_limit=NS(action_enabled=False), longitudinal_active=False,
    longitudinal_overridden=False), **changes})
  owner = NS(fonts=NS(profile=Screen(size)), alert=NS(fading=False), projection_viewport=None, navigation=Navigation())
  stock = zerog_views.Renderer([(item["manifest"], dict(view, layoutId=names[item["id"]])) for item in items for view in item["port"]["extension"]["views"]])
  card = H.card({"side": "left", "shape": shape, "size": wide})     # the old setting for the side says nothing any more
  assert stock.road(lambda *a: card.road(lambda *b: "stock", {}, owner, state), {}, owner, state) == "stock"
  movable.card = card
  return drawn


def test_the_card_goes_where_it_was_dragged(monkeypatch):
  assert movable(monkeypatch) == [("card", (162, 102, 142, 42))]                                    # once, and not StarPilot's plain one beside it
  assert movable(monkeypatch, {"sweet-spot": (172, 40, True)}) == [("card", (172, 40, 142, 42))]
  assert movable(monkeypatch, {"sweet-spot": (700, 600, True)}, size="large") == [("card", (850, 600, 254, 72))]
  assert movable(monkeypatch, {"sweet-spot": (700, 600, True)}, size="large", navigation=object()) == [("card", (850, 600, 254, 72))]
  assert movable(monkeypatch, {"sweet-spot": (6, 6, True)}) == []                                   # on StarPilot's own speed: no
  assert movable(monkeypatch, {"sweet-spot": (172, 40, True)}, order=["backdrop"], navigation=object()) == []      # Galaxy draws it there itself


def test_switched_off_in_the_editor_means_off(monkeypatch):
  for navigation in (None, object()):
    assert movable(monkeypatch, {"sweet-spot": (172, 40, False)}, navigation=navigation) == []


def test_the_button_during_directions_keeps_to_the_cards_side(monkeypatch):
  assert movable(monkeypatch, {"sweet-spot": (300, 60, True)}, navigation=object()) == [("button", (414, 177, 54, 54))]
  assert movable(monkeypatch, {"sweet-spot": (20, 60, True)}, navigation=object()) == [("button", (84, 177, 54, 54))]
  assert movable(monkeypatch, {"sweet-spot": (162, 102, True)}, navigation=object()) == [("button", (414, 177, 54, 54))]     # saved, but never touched


def test_two_cards_follow_starpilots_rule(monkeypatch):
  other = ("other", "f" * 64, [{"id": "theirs", "surface": "road", "title": "Theirs", "position": "left"}])
  assert sorted(movable(monkeypatch, others=[other])) == [("card", (162, 102, 142, 42)), ("theirs", (162, 52, 142, 42))]
  both = {"sweet-spot": (172, 40, True), "other": (162, 45, True)}
  assert movable(monkeypatch, both, [other], ["other", "sweet-spot"]) == [("card", (172, 40, 142, 42))]
  assert movable(monkeypatch, both, [other], ["sweet-spot", "other"]) == [("theirs", (162, 45, 142, 42))]


def test_a_finger_on_starpilots_button_beside_the_card_stays_starpilots(monkeypatch):
  movable(monkeypatch, {"sweet-spot": (700, 600, True)}, size="large")
  assert movable.card.touched(840, 630) and movable.card.touched(1110, 630) and not movable.card.touched(800, 630)     # room all around
  movable(monkeypatch, {"sweet-spot": (172, 40, True)})
  assert movable.card.touched(315, 60) is False and movable.card.touched(313, 60) and movable.card.touched(165, 60)     # the speed limit begins at 314


def test_the_round_button_is_there_all_the_time(monkeypatch):
  corner = [("button", (414, 177, 54, 54))]
  for navigation in (None, object()):                                    # directions start: it stays where it is
    assert on_a_four(monkeypatch, shape="round", navigation=navigation) == corner
    assert on_a_four(monkeypatch, "left", "round", navigation=navigation) == [("button", (84, 177, 54, 54))]
  assert on_a_four(monkeypatch, shape="round", navigation=None, reversing=True) == []
  for navigation in (None, object()):
    assert movable(monkeypatch, shape="round", navigation=navigation) == corner
    assert movable(monkeypatch, {"sweet-spot": (162, 102, True)}, shape="round", navigation=navigation) == corner     # saved, but never touched
    assert movable(monkeypatch, {"sweet-spot": (20, 60, False)}, shape="round", navigation=navigation) == []
    assert movable(monkeypatch, {"sweet-spot": (700, 400, True)}, shape="round", size="large", navigation=navigation) == [("button", (917, 376, 120, 120))]
  for placed in ({}, {"sweet-spot": (942, 64, True)}, {"sweet-spot": (90, 90, True)}):      # never touched, saved untouched, on StarPilot's own speed
    assert movable(monkeypatch, placed, shape="round", size="large") == [("button", (1159, 40, 120, 120))]


def test_the_round_button_goes_where_the_card_was_dragged(monkeypatch):
  assert movable(monkeypatch, {"sweet-spot": (150, 60, True)}, shape="round") == [("button", (194, 54, 54, 54))]         # the middle of Galaxy's wide card
  assert movable(monkeypatch, {"sweet-spot": (150, 60, True)}, shape="round", navigation=object()) == [("button", (414, 177, 54, 54))]
  assert movable(monkeypatch, {"sweet-spot": (370, 190, True)}, shape="round") == [("button", (414, 177, 54, 54))]       # a wide card would never fit here
  (_, (left, top, *_)), = movable(monkeypatch, {"sweet-spot": (130, 60, True)}, shape="round")
  assert 156 <= left <= 190 and 42 <= top <= 90                          # a bit on StarPilot's speed: the nearest free place


def test_the_size_slider(monkeypatch):
  for wide in range(40, 66, 2):
    for navigation in (None, object()):
      (kind, (x, y, w, h)), = movable(monkeypatch, shape="round", wide=wide, navigation=navigation)
      assert kind == "button" and w == h == wide and abs(x + w / 2 - 441) <= 1 and y + h == 231        # always the same corner
  assert movable(monkeypatch, {"sweet-spot": (700, 600, True)}, shape="round", wide=64, size="large")[0][1][2] == 142


def test_a_round_button_beside_another_modules_card(monkeypatch):
  other = ("other", "f" * 64, [{"id": "theirs", "surface": "road", "title": "Theirs", "position": "left"}])
  drawn = dict(movable(monkeypatch, {"sweet-spot": (165, 50, True), "other": (162, 45, True)}, [other], ["sweet-spot", "other"], shape="round"))
  assert drawn["theirs"] == (162, 45, 142, 42) and load("hooks").apart(drawn["button"], drawn["theirs"])


def test_a_small_button_while_directions_run(monkeypatch):
  assert on_a_four(monkeypatch, navigation=None) == [("card", (162, 102, 142, 42))]
  assert on_a_four(monkeypatch) == [("button", (414, 177, 54, 54))]
  assert on_a_four(monkeypatch, "left") == [("button", (84, 177, 54, 54))]
  assert on_a_four(monkeypatch, box={"y": 29}) == [("button", (414, 177, 54, 54))]
  assert on_a_four(monkeypatch, box={"y": 60}) == [("button", (84, 177, 54, 54))]       # something is there: the other corner
  assert on_a_four(monkeypatch, reversing=True) == on_a_four(monkeypatch, quick_select_open=True) == []
  assert on_a_four(monkeypatch, border_signals=NS(left_blinker=True, right_blinker=False)) == []


def test_no_name_is_used_twice(monkeypatch):
  from openpilot.starpilot.software.zerog_views import Renderer
  card, _, _ = real_card(monkeypatch)
  base = set(vars(Renderer([]))) | {n for n in dir(Renderer) if not n.startswith("__")}
  assert {n for n in vars(type(card)) if not n.startswith("__")} & base == {"road", "paint"}


class Comma:
  """A made-up comma: its clock, and how long everything takes on it. StarPilot's own rule for a tenth of a core is checked all along."""
  def __init__(self, monkeypatch, slow=1., look=.05, length=CAR):
    self.now, self.work, self.slow, self.look, self.looks, self.said, self.start, self.worst, self.taps = 100., 1., slow, look, 0, [], None, 0., []
    self.gear = "drive"
    comma = self

    class Thread:
      def __init__(self, target, args, daemon):
        self.job = target, args

      def start(self):
        target, args = self.job
        target(*args)

      def is_alive(self):
        return False

    class Messages:
      ceiling = NS(send=lambda data: None)

      def update(self):
        pass

      def get(self, name, age):
        return {"carState": NS(vEgo=6., gearShifter=comma.gear, gasPressed=False, brakePressed=False), "carControl": NS(longActive=False),
                "extrinsicsCalibration": NS(calStatus="calibrated", rpyCalib=[0., 0., 0.], height=[1.2])}[name]

      def road(self):
        return None, 0., 1.

    class Eye:
      def __init__(self, net):
        pass

      def age(self):
        return .05

      def look(self, *asked):
        comma.looks += 1
        comma.work += comma.look
        return {1: np.full((len(S.LINES), len(S.AHEAD)), .9)}
    for name, guess in S.Loader.PIECES:
      monkeypatch.setattr(S.Loader, name, lambda self, guess=guess: setattr(comma, "work", comma.work + guess * comma.slow))
    monkeypatch.setattr(S, "threading", NS(Thread=Thread))
    monkeypatch.setattr(S, "time", NS(monotonic=lambda: self.now, process_time=lambda: self.work, thread_time=lambda: self.work, monotonic_ns=time.monotonic_ns))
    monkeypatch.setattr(S, "MODULE", None), monkeypatch.setattr(S, "TROUBLE", [])
    monkeypatch.setattr(S, "Messages", Messages), monkeypatch.setattr(S, "Eye", Eye), monkeypatch.setattr(S, "Net", lambda file: None)
    monkeypatch.setattr(S, "own_car", lambda files: length), monkeypatch.setattr(S, "play", lambda name, folder: self.said.append(name))
    self.context = NS(files=HERE, settings={})

  def event(self, name, data=None):
    out = S.handle(name, data or {}, self.context)
    self.work += .002 * self.slow                # StarPilot's own part of it
    if self.start is None:
      self.start = self.now, self.work
    if self.now - self.start[0] >= 10:
      self.worst = max(self.worst, 100 * (self.work - self.start[1]) / (self.now - self.start[0]))
      self.start = self.now, self.work
    return out

  def drive(self, seconds):
    for _ in range(int(seconds * 4)):
      self.now += .25
      if self.taps and self.taps.pop():
        self.event("shortcut", {"id": "look"})
      out = self.event("vehicle")
    return out


def test_the_wheel_button_starts_and_stops_it(monkeypatch):
  comma = Comma(monkeypatch)
  assert comma.event("startup")["mood"] == "idle"
  assert comma.event("shortcut", {"id": "look"})["mood"] == "looking"
  assert comma.event("shortcut", {"id": "other"})["mood"] == "looking"
  assert comma.event("shortcut", {"id": "look"})["mood"] == "idle" and comma.said == ["looking", "over"]


def test_the_first_answer_needs_nothing_big():
  """StarPilot waits 2 s for it, while the whole comma starts. 0.3.1 took a real comma 3.8 s."""
  import subprocess
  code = f"""import sys, types
sys.path.insert(0, {str(HERE)!r})
import service
context = types.SimpleNamespace(files={str(HERE)!r}, settings={{}})
for event in ("startup", "onroad", "vehicle"): assert service.handle(event, {{}}, context) == {{"mood": "idle", "length": 0, "presses": 0}}
print([name for name in ("numpy", "capnp", "openpilot", "opendbc", "msgq") if name in sys.modules])"""
  assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"


@pytest.mark.parametrize("slow", [.1, 1., 1.6])
def test_it_stays_inside_starpilots_limits_on_a_slow_comma(monkeypatch, slow):
  comma = Comma(monkeypatch, slow, look=.05 * slow)
  comma.event("startup")
  assert comma.drive(3)["mood"] == "idle" and comma.work < 1.1           # nothing big while the comma starts
  comma.taps.append(1)                                                   # somebody taps right away
  out = comma.drive(1)
  assert out["mood"] == "looking" and not out["sees"] and comma.looks == 0 and comma.said == ["looking"]
  comma.drive(60)
  before = comma.looks
  out = comma.drive(60)
  assert out["sees"] or slow > 1
  assert (comma.looks - before) / 60 > min(3.9, .055 / comma.look)      # as often as it can
  assert 0 < comma.worst < 9.5 and abs(out["work"] - 50 * slow) <= 1 and out["pace"] > 0
  comma.taps.append(1)
  assert comma.drive(1)["mood"] == "idle" and comma.said[-1] == "over"


def test_a_press_in_park_waits_until_you_drive(monkeypatch):
  comma = Comma(monkeypatch)
  comma.gear = "park"
  comma.event("startup"), comma.drive(60)
  comma.taps.append(1)
  out = comma.drive(20)
  assert out["mood"] == "looking" and out["waiting"] and out["presses"] == 1 and comma.looks == 0 and comma.said == ["looking"]
  comma.gear = "reverse"                                                 # backing out of the driveway
  assert comma.drive(10)["waiting"] and comma.looks == 0
  comma.gear = "drive"
  out = comma.drive(5)
  assert out["mood"] == "looking" and not out["waiting"] and out["sees"] and comma.looks > 5
  comma.gear = "park"                                                    # parked: the search is over
  assert comma.drive(1)["mood"] == "idle"
  comma.gear = "drive"
  assert comma.drive(5)["mood"] == "idle"
  comma.gear = "park"
  comma.taps += [1]
  assert comma.drive(1)["waiting"]
  comma.taps += [1]
  assert comma.drive(1)["mood"] == "idle"                                # a second press takes it back


def test_a_car_it_cannot_measure(monkeypatch):
  comma = Comma(monkeypatch, length=None)
  comma.event("startup"), comma.drive(60)
  comma.taps.append(1)
  out = comma.drive(5)
  assert out["mood"] == "looking" and not out["sees"] and comma.looks == 0          # it says that it can't see, and finds nothing


def test_an_error_of_ours_does_not_end_the_module(monkeypatch):
  comma = Comma(monkeypatch)
  comma.event("startup")
  monkeypatch.setattr(S, "Messages", lambda: 1 / 0)
  comma.drive(60)
  assert S.TROUBLE and comma.drive(600) == {"mood": "broken", "error": "ZeroDivisionError: division by zero"} and len(S.TROUBLE) == 4


def test_words_for_every_mood():
  H = load("hooks")
  assert H.words({"mood": "found", "size": "large", "side": "left", "ahead": 5}, False) == ("Large spot", "On the left, 15 ft")
  assert H.words({"mood": "found", "size": "tight", "side": "right", "ahead": 5.2}, True) == ("Tight spot", "On the right, 5 m")
  assert H.words({"mood": "found", "size": "tight", "side": "right", "ahead": 1}, False)[1] == "On the right" and H.words({"mood": "found", "size": "tight", "side": "right", "ahead": -2}, False)[1] == "Right here"
  assert H.words({"mood": "looking", "waiting": True, "sees": False}, False) == ("Looking", "When you drive")
  assert H.words({"mood": "looking", "sees": False}, False)[1] == "Can't see yet" and H.words({}, False) is None and "Restart" in H.words({"mood": "broken"}, False)[1]
  assert struct.calcsize("<Qf") == H.CEILING.size == S.CEILING.size


def test_every_sound_is_there_and_in_zerogs_format():
  import wave
  names = [f"{size}-{side}" for _, size in S.SIZES for side in ("left", "right")] + ["looking", "over"]
  assert sorted(f.stem for f in HERE.glob("*.wav")) == sorted(names)
  for name in names:
    with wave.open(str(HERE / f"{name}.wav")) as w:
      assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 48000) and 1 < w.getnframes() / 48000 < 6


def test_a_new_message_cuts_off_the_old_one(monkeypatch):
  log = []

  class Player:
    def __init__(self, command, **_):
      self.name = Path(command[-1]).stem
      log.append("start " + self.name)
    def poll(self):
      return None
    def terminate(self):
      log.append("stop " + self.name)
    def wait(self, _):
      pass
  monkeypatch.setattr(S, "PLAYER", None)
  monkeypatch.setattr(S.subprocess, "Popen", Player)
  S.play("looking", HERE), S.play("large-right", HERE), S.play("nothing", HERE)
  assert log == ["start looking", "stop looking", "start large-right"]
