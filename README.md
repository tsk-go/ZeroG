# Sweet Spot

A parking finder for [StarPilot](https://github.com/StarPilotHQ/StarPilot), as a ZeroG module. In Galaxy, while parked: **ZeroG > Sources**, GitHub, `tsk-go/ZeroG@sweet-spot`. It needs StarPilot's `testing` from December 31, 2026 or newer.

[![Watch the film](docs/film.jpg)](https://github.com/tsk-go/ZeroG/raw/sweet-spot/docs/sweet-spot.mp4)

*An animated film, a minute and a half with sound. Not a real drive.*

Tap the card on the road screen and your comma looks for parking with you. It looks at the parked cars on both sides of the street, measures every gap, and says "Large spot on the right. Take over." You always park yourself.

- **For your own car.** The comma knows your car from its fingerprint. A spot is tight, medium or large for that car.
- **Your own button.** Start and stop it with a steering wheel button instead of the screen. In Galaxy, open **Wheel Controls > Set up**, pick **Find a spot: start or stop** under ZeroG, then assign that Quick Select number to a button.
- **Any one of these ends the search:** a tap, your button, Reverse, or Park.
- **Slow down while looking** is off until you turn it on. It only ever lowers the speed StarPilot aims at, gently, to about 15 mph and a bit less at a spot, never to a stop. StarPilot has to control the speed. Gas or brake pauses it. It needs a fresh picture and stays out of the way above 30 mph.
- Every part has its own switch. With all of them off, StarPilot drives and looks the same as always.
- No picture and no place is saved or sent. No steering, no Panda firmware.

## Before you trust it

Experimental. Tried on a PC with StarPilot's own code, **not on a road yet**.

- It can't read parking signs, and it can miss a hydrant, a driveway or a bus stop. Always check before you park.
- It can miss a spot or call one that isn't there. Night, rain and trucks are harder.
- Gaps longer than about two cars are left out: they are mostly crossings.
- It needs a car on both ends of the gap.

## How it works

Four times a second it cuts small pieces out of the road camera's picture, where the parked cars would be, and a small net answers "car or empty?" for each. The answers add up along the curb with the distance the car has driven. The net learned from comma's public road pictures ([comma10k](https://github.com/commaai/comma10k), MIT license). Car lengths come from Transport Canada's Canadian Vehicle Specifications. The voice is [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), Apache 2.0.

## For developers

`STARPILOT=<checkout> python3 -m pytest tests` drives it down made-up streets. `train/` has what trained the net. Run `python3 catalog.py` after every change.

Every module here has its own branch. The tools and guides come from [firestar5683/ZeroG](https://github.com/firestar5683/ZeroG).
