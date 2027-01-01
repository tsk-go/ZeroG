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
ROW = [(0, 30)]                                  # cars bumper to bumper, as one long car


def street(*gaps, end=120):
  """parked cars everywhere but in the gaps: (start, length)"""
  cars, at = [], 0.
  for start, length in gaps:
    cars.append((at, start))
    at = start + length
  return [*cars, (at, end)]


def drive(finder, cars, meters=70, speed=6., gear="drive", free=False, side=1, begin=0., blind=()):
  """Four looks a second. Everything it said and every speed it asked for."""
  said, speeds, t = [], [], begin
  for i in range(int(meters / speed * 4)):
    at, t = i * speed / 4, begin + i / 4
    cells = None if i in blind else {side: [(a / 2, .9 if any(s <= at + a / 2 < e for s, e in cars) else .1) for a in range(12, 38)]}
    finder.step(t, speed, gear, free, cells)
    if finder.say:
      said.append((finder.say, round(finder.found["start"], 1), round(finder.found["gap"], 1)))
      finder.say = None
    speeds.append(finder.ceiling)
  return said, speeds


def searching(**settings):
  finder = S.Finder(settings, CAR)
  assert finder.tap()
  return finder


@pytest.mark.parametrize("gap,name", [(5.5, None), (6, "tight"), (7, "medium"), (8, "large"), (20, None)])
def test_sizes_are_for_this_car(gap, name):
  said, _ = drive(searching(), street((40, gap)))
  assert said == ([(f"{name}-right", 40., float(gap))] if name else [])


def test_the_same_gap_is_smaller_for_a_longer_car():
  assert S.size(7, 4.2) == "large" and S.size(7, 5.0) == "medium" and S.size(7, 6.1) == "tight" and S.size(7, 6.5) is None


def test_a_spot_is_told_once_and_before_the_car_gets_there():
  finder = searching()
  told = []
  for i in range(60):
    at = i * 1.5
    finder.step(i / 4, 6., "drive", False, {1: [(a / 2, .1 if 40 <= at + a / 2 < 48 else .9) for a in range(12, 38)]})
    if finder.say:
      told.append(40 - finder.travelled)
      finder.say = None
  assert len(told) == 1 and told[0] > 3


def test_left_side():
  said, _ = drive(searching(), street((40, 8)), side=-1)
  assert said[0][0] == "large-left"


def test_smallest_spot():
  assert drive(searching(smallest="large"), street((40, 7)))[0] == []
  assert len(drive(searching(smallest="medium"), street((40, 7)))[0]) == 1


def test_an_open_end_is_no_spot():
  assert drive(searching(), [(0, 40)])[0] == []             # the row ends: nobody parks behind it, maybe a crossing
  assert drive(searching(), [(40, 120)])[0] == []


def test_only_a_tap_starts_it():
  finder = S.Finder({}, CAR)
  assert drive(finder, street((40, 8)))[0] == [] and not finder.looking


@pytest.mark.parametrize("gear", ["park", "reverse"])
def test_park_or_reverse_ends_it(gear):
  finder = searching()
  finder.step(0., 0., gear, False, None)
  assert not finder.looking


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
  assert not finder.curbs[1].odds and finder.looking


def test_length_from_the_list_or_the_wheelbase():
  known = json.loads((HERE / "lengths.json").read_text())
  assert 240 < len(known) and all(3 < v < 7 for v in known.values())
  assert S.car_length("SOMETHING_NEW", 2.7, known) == pytest.approx(4.59) and S.car_length("COMMA_BODY", .4, known) is None
  assert S.Finder({}, None).tap() is False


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
  seen = S.read(picture, S.Net(HERE / "net.json"), (1, -1), (0., 0., 0.), 1.22)
  assert set(seen) == {1, -1}
  for cells in seen.values():
    assert min(a for a, _ in cells) <= 10 and max(a for a, _ in cells) == 19 and all(0 <= p <= 1 for _, p in cells)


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
  own = NS(down=False, broken=False, connect=lambda: None, touched=lambda x, y: x < 100, tap=lambda: sent.append(1))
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
  card.sock, card.drawn = NS(send=sent.append), time.monotonic()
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


def test_our_own_mistake_never_reaches_starpilots_screen(monkeypatch):
  card, navigation, sent = real_card(monkeypatch)
  card.bounds = "nonsense"
  assert navigation.press(5, 5, None) is False and card.broken
  card.bounds = (162, 102, 142, 42)
  assert navigation.press(230, 120, None) is False and not sent          # switched off, StarPilot gets every touch
  card, navigation, _ = real_card(monkeypatch)
  card.bounds, card.sock = (162, 102, 142, 42), None
  monkeypatch.setattr(card, "tap", lambda: 1 / 0)
  assert navigation.press(230, 120, None) is True and navigation.release(230, 120, None) is None and card.broken


def test_the_line_for_taps_is_open_before_the_first_tap(monkeypatch):
  opened = []
  monkeypatch.setitem(sys.modules, "openpilot.cereal", NS(messaging=NS(pub_sock=lambda name: opened.append(name) or NS(send=opened.append))))
  monkeypatch.setitem(sys.modules, "openpilot.starpilot.ui.presentation", NS(FontRole=NS(BOLD=0)))
  H = load("hooks")
  card, owner = H.card({"side": "right"}), NS(navigation=Navigation())
  H.listen(card, owner), H.listen(card, owner)
  assert opened == ["sweetSpotTap"]


def on_a_four(monkeypatch, side="right", **changes):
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
  card = H.card({"side": side})
  card.sock = NS(send=lambda data: None)
  assert card.road(lambda *a: "stock", {"side": side}, owner, state) == "stock"
  assert card.bounds == (drawn[0][1] if drawn else None)
  return drawn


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


def test_the_wheel_button_starts_and_stops_it(monkeypatch):
  said = []
  monkeypatch.setattr(S, "MODULE", None)
  monkeypatch.setattr(S, "Messages", lambda: NS())
  monkeypatch.setattr(S, "own_car", lambda files: CAR)
  monkeypatch.setattr(S, "play", lambda name, folder: said.append(name))
  context = NS(files=HERE, settings={})
  assert S.handle("shortcut", {"id": "look"}, context)["mood"] == "looking"
  assert S.handle("shortcut", {"id": "other"}, context)["mood"] == "looking"
  assert S.handle("shortcut", {"id": "look"}, context)["mood"] == "idle" and said == ["looking", "over"]
  monkeypatch.setattr(S, "MODULE", None)
  monkeypatch.setattr(S, "own_car", lambda files: None)        # a car it can't measure: nothing starts, nothing is said
  assert S.handle("shortcut", {"id": "look"}, context)["mood"] == "unknown" and len(said) == 2


def test_words_for_every_mood():
  H = load("hooks")
  assert H.words({"mood": "found", "size": "large", "side": "left", "ahead": 5}, False) == ("Large spot", "On the left")
  assert H.words({"mood": "looking", "sees": False}, False)[1] == "Can't see yet" and H.words({"mood": "unknown"}, False) is None and H.words({}, False) is None
  assert struct.calcsize("<Qf") == H.CEILING.size == S.CEILING.size


def test_a_slow_comma_looks_less_often(monkeypatch):
  m, clock = S.Module(NS(files=HERE, settings={})), [0.]
  monkeypatch.setattr(S.time, "process_time", lambda: clock[0])
  for now in range(0, 30, 4):
    m.busy(float(now))
    clock[0] += .12
  assert m.every == 1
  for now in range(32, 60, 4):
    m.busy(float(now))
    clock[0] += .5
  assert m.every == 3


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
