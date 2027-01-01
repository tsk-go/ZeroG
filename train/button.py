"""Draws the parts of the round button into one picture, files/extension/button.png. The comma's screen doesn't smooth edges, so they are smooth in here.
Every part is a square of CELL pixels, and the button is WIDE times smaller than its square: room for the glow."""
from pathlib import Path

import numpy as np
from PIL import Image

CELL, FINE, WIDE, COLUMNS = 192, 6, 1.25, 4
PARTS = ("off", "look", "blind", "found", "glow", "ring", "light", "bars", "middle", "arrow", "disc")
n = CELL * FINE
y, x = np.mgrid[0:n, 0:n]
x, y = (((v + .5) / n * 2 - 1) * WIDE for v in (x, y))         # the button's edge is at 1
d, angle = np.hypot(x, y), np.degrees(np.arctan2(y, x)) % 360


def soft(a, b, v):
  t = np.clip((v - a) / (b - a), 0, 1)
  return t * t * (3 - 2 * t)


def pill(cx, w, h):
  return np.hypot(np.maximum(np.abs(x - cx) - 0, 0), np.maximum(np.abs(y) - (h - w) / 2, 0)) <= w / 2


def glass(dark, bright, rim, shine):
  """A dark bowl with light from above."""
  glow = np.clip(1 - np.hypot(x, y + .32) / 1.05, 0, 1)[..., None] ** 1.15
  colour = np.array(dark) + (np.array(bright) - np.array(dark)) * glow
  gloss = (.16 * soft(.05, -.75, y) * (np.hypot(x / .74, (y + .36) / .46) < 1))[..., None]
  colour = colour + (255 - colour) * gloss
  if rim is not None:
    edge = (soft(.825, .85, d) * soft(.915, .89, d))[..., None]
    top = soft(75, 0, np.abs((angle - 270 + 180) % 360 - 180))[..., None]
    colour = colour * (1 - edge) + (np.array(rim) * (1 - top) + np.array(shine) * top) * edge
  return colour, (d <= .93).astype(float)


white = np.full((n, n, 3), 255.)
tail = (360 - angle) % 360                                     # the light goes clockwise, its tail behind it
arrow = (x >= .36) & (x <= .68) & (np.abs(y) <= .26 * (.68 - x) / .32 + .02)
drawn = {
  "off": glass((9, 12, 26), (58, 67, 104), (122, 132, 172), (222, 229, 252)),
  "look": glass((4, 27, 24), (22, 122, 92), None, None),
  "blind": glass((38, 25, 8), (138, 95, 30), None, None),
  "found": glass((34, 205, 146), (214, 255, 236), (232, 255, 246), (255, 255, 255)),
  "glow": (white, soft(1.24, .86, d) ** 1.6),
  "ring": (white, ((d > .79) & (d < .9)).astype(float)),
  "light": (white, ((d > .775) & (d < .915)) * np.clip(1 - tail / 170, 0, 1) ** 1.5),
  "bars": (white, (pill(-.4, .19, .62) | pill(.4, .19, .62)).astype(float)),
  "middle": (white, pill(0, .27, .92).astype(float)),
  "arrow": (white, arrow.astype(float)),
  "disc": (white, (d <= .93).astype(float)),
}
sheet = np.zeros((CELL * -(-len(PARTS) // COLUMNS), CELL * COLUMNS, 4))
for i, name in enumerate(PARTS):
  colour, alpha = drawn[name]
  small = [v.reshape(CELL, FINE, CELL, FINE, -1).mean((1, 3)) for v in (colour, alpha[..., None])]      # the colour goes on outside: no dark rim
  top, left = i // COLUMNS * CELL, i % COLUMNS * CELL
  sheet[top:top + CELL, left:left + CELL] = np.concatenate([small[0], small[1] * 255], -1)
out = Path(__file__).parents[1] / "modules/sweet-spot/files/extension/button.png"
Image.fromarray(np.clip(sheet + .5, 0, 255).astype(np.uint8)).save(out, optimize=True)
print(out.stat().st_size // 1024, "KB", sheet.shape)
