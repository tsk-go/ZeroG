# Deja Vu: Boss Fight

A module for [StarPilot](https://github.com/StarPilotHQ/StarPilot) with ZeroG. In Galaxy, while parked: **ZeroG > Sources**, GitHub, `tsk-go/ZeroG@deja-vu`.

![Deja Vu: Boss Fight](modules/deja-vu/files/pictures/1-cover.png)

Your comma remembers every place where you had to take over and turns it into a boss with three hearts. Each drive StarPilot gets past one by itself is a hit. Three hits and it's beaten. If you ever have to take over there again, it comes back.

- It only watches. No steering, no pedals, no Konik, no Panda firmware.
- Taking over is always right: it counts as a save for you, and nothing shows up while you are busy.
- Places stay on your comma. Galaxy and the screen only get names, hearts and distances.
- The card stands still and makes room for alerts, blinkers and your own widgets.
- Settings: card, side, sounds, silly names, Home screen card.

It works while StarPilot is engaged. ZeroG doesn't tell modules about Always On Lateral or the blinkers yet, so those takeovers are missed.

![Meet your bosses](modules/deja-vu/files/pictures/3-bosses.png)

Experimental. Tried on recorded drives, not on the road yet.

## For developers

`sounds.py` makes the sounds, `art/pictures.py` draws the logo, the pictures and the bosses. `python3 -m pytest tests/test_deja_vu.py` plays the game on made-up drives. Run `python3 catalog.py` after every change.

Every module here has its own branch. The tools and guides come from [firestar5683/ZeroG](https://github.com/firestar5683/ZeroG).
