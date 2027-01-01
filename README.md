# Sweet Spot

A parking finder for [StarPilot](https://github.com/StarPilotHQ/StarPilot), as a ZeroG module. In Galaxy, while parked: **ZeroG > Sources**, GitHub, `tsk-go/ZeroG@sweet-spot`. It needs StarPilot's `testing` from January 1, 2027 or newer, the one with ZeroG 1.0.0.

[![Watch the film](docs/film.jpg)](https://github.com/tsk-go/ZeroG/raw/sweet-spot/docs/sweet-spot.mp4)

*An animated film, a minute and a half with sound. Not a real drive. It shows an earlier card in place of the round button.*

Tap the button on the road screen and your comma looks for parking with you. It looks at the parked cars on both sides of the street, measures every gap, and says "Large spot on the right. Take over." You always park yourself.

- **For your own car.** The comma knows your car from its fingerprint. A spot is tight, medium or large for that car.
- **Your own button.** Start and stop it with a steering wheel button instead of the screen. In Galaxy, open **Wheel Controls > Set up**, pick **Find a spot: start or stop** under ZeroG, then assign that Quick Select number to a button.
- **A small round button.** Gray is off. A light going around means it looks. A green ring that breathes means it waits for you to drive. Bright green with S, M or L and an arrow is a spot. An exclamation mark means the search has stopped until the next restart. On a comma four it sits in the bottom right corner, also while directions run.
- **Put it where you like.** In Galaxy, open **Colors & Layout** and drag **ZeroG · Sweet Spot** and set its size, the same as StarPilot's steering wheel. On a comma four, Galaxy first shows it in the middle of the lane, while it really sits in the corner. Once you drag it, it is where you put it. If something is in the way, it takes the nearest free place or its corner. **Show on StarPort** puts it on the car's own screen, too, where you can see it but not tap it. StarPilot has room for one module card per side, and this one takes the right.
- **Any one of these ends the search:** a tap, your button, Reverse, or Park. If you press it while still parked, it waits and starts when you drive.
- **Slow down while looking** is off until you turn it on. It only ever lowers the speed StarPilot aims at, gently, to about 15 mph and a bit less at a spot, never to a stop. StarPilot has to control the speed. Gas or brake pauses it. It needs a fresh picture and stays out of the way above 30 mph.
- Every part has its own switch. With all of them off, StarPilot drives and looks the same as always.
- No picture and no place is saved or sent. No steering, no Panda firmware.

## Before you trust it

Experimental. Tried on a PC with StarPilot's own code and with recorded drives, **not on a real street yet**. The numbers below are for four looks a second, which the PC manages. StarPilot gives a module a tenth of a core, so a comma may look less often. With half the looks it finds about a third fewer spots and calls a few more wrong ones. Driving slower makes up for it.

On recorded drives (44 minutes of streets, comma 3X and comma four): on the streets with parked cars it found 15 of the 25 spots a 17 ft car fits in, and the length was off by 4.5 ft on average. On the right side it never called a spot that wasn't there. On the left side it did twice. It learned the night from pictures, but there was no street with parked cars among the night drives.

- If the search stops with an exclamation mark, the reason is in Galaxy: **ZeroG > Installed > Sweet Spot > Module activity**.
- It can't read parking signs, and it can miss a hydrant, a driveway or a bus stop. Always check before you park.
- It misses about every third spot, and it can call one that isn't there. Night, rain and trucks are harder.
- A very long gap can be a crossing or a no-parking zone.
- The left side is for one-way streets. It stays quiet where there is a lane line on your left.
- Parked cars hide the gaps behind them. Most spots are known 10 to 20 ft before they begin, or right beside you.
- It needs a car on both ends of the gap.

## How it works

Four times a second it cuts small pieces out of the road camera's picture, along the curb and around the bends of the road, and a small net answers "does a car cover the ground here, or is it free?" for each. The answers add up along the curb with the distance the car has driven. Parked cars stay where they are from look to look. Cars that drive don't, so a gap between those doesn't count. The net learned from comma's public road pictures ([comma10k](https://github.com/commaai/comma10k), MIT license). Car lengths come from Transport Canada's Canadian Vehicle Specifications. The voice is [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), Apache 2.0.

## For developers

`STARPILOT=<checkout> python3 -m pytest tests` drives it down made-up streets. `train/` has what trained the net, and `rules.json` holds the numbers the search goes by, set with recorded drives. Run `python3 catalog.py` after every change.

Every module here has its own branch. The tools and guides come from [firestar5683/ZeroG](https://github.com/firestar5683/ZeroG).
