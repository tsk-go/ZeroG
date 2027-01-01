# Make your own ZeroG module

If you asked us to make StarPilot play a sad trombone every time you engage, we'd probably tell you no.

So now you can add it without us.

Using an AI agent? [Point it here](ZEROG_AGENT.md) and tell it what you want to build.

Changing one function? [Try a runtime hook](#can-i-change-one-function).

Already have code in a branch? [Package it in one command](#my-code-is-already-in-a-branch). If you're adding [driving models](#i-just-want-to-add-my-models) or [a radar](#can-i-add-a-radar-without-editing-cardpy), skip the System build.

[Do I need to push again every time we update StarPilot?](#do-i-need-to-push-again-every-time-we-update-starpilot)

## Start a module from scratch

Fork the [example ZeroG repo](https://github.com/firestar5683/ZeroG). Keep `catalog.py`, `zerog.py`, `studio.py` and `studio.html` together. Remove the example folders you don't want in your repo. You can put as many of your own modules in it as you like, up to 64 per catalog.

Set `STARPILOT` to a clean copy of StarPilot you trust. The checker imports code from it. Activate that checkout's Python environment and run these commands in your ZeroG fork. The tools need Python 3.11 or newer. For pictures and some older releases you'll also need Pillow.

```sh
export STARPILOT=../StarPilot
python3 zerog.py create "$ID" --experimental true --kind dashboard --author "$AUTHOR"
python3 zerog.py test "$ID"
```

Every module needs an explicit choice. The examples use `--experimental true` to show the **Experimental** label. Use `--experimental false` to leave it off. In Studio, choose **Yes** or **No** under **Experimental?**.

Set `ID` to the folder name you want and `AUTHOR` to the name you want people to see. The command makes `modules/<id>/module.json` and the files to go with it. Change the name and description before you send it to anybody.

| If you're adding | Use `--kind` | What you get |
| --- | --- | --- |
| Something on the comma's Home screen | `widget` | A card you can tap to open a second view |
| A page in Galaxy | `dashboard` | A chart, a second page, a button and the code behind it |
| A job that runs in the background | `service` | A parked worker with a timer and an on/off switch |
| [Separate driving and parked jobs](#can-one-module-run-two-background-processes) | `workers` | Two processes that share the last completed batch |
| A shared function | `library` | An export other modules can import |
| A change to one Python function | `hook` | A wrapper for the `--target` you picked |
| A controller, planner or StarPort change | `controller`, `planner` or `starport` | A wrapper that calls through unchanged until you edit it |
| A StarBoard theme | `theme` | A palette and matching fallback |
| A model list | `models` | A reference to your `--repository` URL |
| A radar decoder | `radar` | The interface for your `--platform`. It reports no completed scan until you implement it. |
| Changes you already committed | `system` | The [branch importer](#my-code-is-already-in-a-branch). Pass `--from` and any required `--platform` arguments. |

### ZeroG Studio

Run `python3 zerog.py studio` with `STARPILOT` set as above. Open the address it prints on this computer. Close the server with Ctrl+C when you're done.

Start with **API explorer** if you already know what you want to read. Pick a signal and click **Create files** after filling in the package details. A dashboard gets a Python service, event subscriptions, permissions, a chart and a reset action. In the terminal use `python3 zerog.py create "$ID" --experimental true --kind dashboard --signal vehicle.vEgo`. The part before the first dot is the event name. The rest is the field. The service starts in parked mode. You can also click **Create hook** next to a function.

1. Choose **New module** if you'd rather start with a template. Pick a starter and check the extra parts you want. You can put a Home widget, a road card, a page in Galaxy, a service and a hook in one module. You can also use `python3 zerog.py create "$ID" --experimental true --kind widget --with road --with dashboard`. Add `--with hook --target "$TARGET"` for a function you found in **API explorer**.
2. Open **Manifest**. Edit your listing, add switches, choose events and set up the display cards. Check the requested access. **Save manifest** validates your edits before writing `module.json`. Adding an event can add access. Remove unused permissions in your editor when you're done. Open `modules/$ID` in your editor. The starter gives you the files and wires up the switches. Write the code for your feature, change the labels and tap **Reload files**. Try each switch on its own. Only screens with a visible view appear in the preview. The StarBoard preview samples the palette and road colors.
3. **Check compatibility** runs the same checks as `test`. Pass `--against PATH` when starting Studio to check another checkout too. Repeat it for each release. An older release may handle the rest of your catalog even if it can't use this package.
4. For a service or hook you trust, select **Replay**. For a stream, try a few numbers and click **Fill events**. Review the handler before **Run once**. Choose **View output** and drag the slider to inspect the chart and cards. For your own inputs, paste one JSON object per line as described [below](#can-i-see-it-without-pushing-it). Replay runs Python as you. Check the output, CPU time and slowest call. The total time includes startup. You'll see the last 20 results and the preview can use the final service result. Try it on the comma before drawing conclusions about performance.
5. To send it to your parked development device, start Studio with `--device HOST`. Check the package, prepare the upload and confirm the destination. A change to the bundle after that review cancels the upload. Finish in **Galaxy → ZeroG → Sources → Review upload**.

When you're ready to publish, **Checks & upload → Build catalog** checks the whole repo and replaces `zerog.json`. Review and commit the generated catalog with your changes.

Use the [branch importer](#my-code-is-already-in-a-branch) for an existing System change. Studio won't pick a branch or publish anything for you.

### Does everyone need the latest StarPilot?

Open **Galaxy → ZeroG** to see the version on your comma. **Sources** shows it alongside your StarPilot version. Studio shows the version from your checkout under **API explorer**. From a terminal, look for `zeroGVersion` in `python3 zerog.py api`.

Leave **Minimum ZeroG version** blank unless your module needs a particular release. For example, if you need a fix that shipped in ZeroG v1.0.0, enter `1.0.0` in Studio or put `"minZeroG": "1.0.0"` at the top of `module.json`. Anyone on an older version will need to update StarPilot first. Run `python3 catalog.py` as usual.

The catalog already groups packages by the features they need. Required hooks still have to exist. Keep `version` for your package and `testedOn` for the StarPilot releases you tried.

### Where should people report bugs?

Turn on **Issues** in your GitHub or GitLab repo. That’s it. When someone taps **Report a problem** in **Galaxy → ZeroG → Installed**, they’ll see your issue tracker. They can check for an existing report before opening another one. You don’t need to publish a Discord username or add anything to your manifest.

If you forked the example repo, check your own fork. Make sure the Issues page opens while you’re signed out.

Want your package featured in Browse? Run this from your package repo, replacing `ID` with your module ID.

```sh
python3 catalog.py --check --featured --only ID
```

This checks the public tracker on `origin`. If you publish somewhere else, add `--repo` followed by the repo’s HTTPS URL. If you don’t use Issues, enter your public Discord username without the @ in **Studio → Manifest** or set `discord` in `module.json`. The checker accepts that instead. Only share a handle you want everyone to see.

If you changed the manifest, run `python3 catalog.py` and commit both files. A contact change alone doesn’t need a version bump. If you just turned on Issues, refresh the source in Galaxy.

[Open a ticket](https://firestar.link/discord) and paste your **Share package** link. We’ll check that people can reach you before we feature it. You can still build and share a module directly without a public contact.

### Where should my package show up?

Open **Manifest → Browse categories** in Studio and pick up to three. Think about where you'd look for it. If you made a chime, pick **Sounds**, even if you had to write a service to play it.

**Vehicle Specific** covers anything meant for a particular car. You can use it for a single feature or a whole port. Set `vehicles` separately if the package should only install on certain cars.

Editing `module.json` yourself? Put `categories` next to `name`. For a sound that's only useful on certain cars, the line would look like this.

```json
"categories": ["Sounds", "Vehicle Specific"]
```

Pick from **Themes**, **Sounds**, **Widgets**, **Vehicle Specific**, **Driving**, **Models**, **Navigation**, **Hardware**, **Connectivity**, **Utilities**, **System** and **Developer Tools**. Leave it out and Galaxy will use the package contents to pick for you.

Use the latest `catalog.py`. Run `python3 catalog.py` and commit `zerog.json` along with `module.json`. If all you changed was the categories, keep the same version. The new labels show up after a source refresh. Older clients can still install the package.

### Where do I hook in?

Run `python3 zerog.py api` to see what the checkout supports. Try `python3 zerog.py api --search starport` to see matching functions, arguments and line numbers. You can use the short name if there is one. You can also use the full Python target.

If we move a function, the short name can stay the same. If you've already tested both paths yourself, list the second one under `extension.aliases` using the binding name as the key. ZeroG takes the first match. Use `optional` only if you know your module still works without that part.

### Put a card in Galaxy

Open `files/extension/service.py` in the dashboard starter. Change the values it returns. Then open `module.json` and look at `extension.views`. That's where you pick the title, the value to display and where it goes. You can change one without touching the other.

- `surface` picks a spot. `galaxy` is the installed module's own page. You can also use `galaxy.home`, `galaxy.models`, `galaxy.navigation`, `galaxy.system` or `galaxy.starport`.
- `key` displays a value from the service. `unit` goes after it. `chart` draws a list of up to 64 numbers.
- `open` links to another view ID in your module. Give the second view a `page` value to keep it off the main list. `action` sends the name of a button press to your service while parked.
- `home` is the comma's Home screen. It supports `orbit`, `pulse` and `sweep` animations. On the smaller screen, tap to step through multiple cards. `road` is a static card that yields to alerts. Check it with your usual layout.
- In **Manifest → Display cards**, choose **Round** and set the diameter, or give a rectangle a width and height. On a `road` view, use `"shape": "round", "size": 54` for a 54 px circle. It shows the value or falls back to the title. Keep it short. Diameter is 24–240 px. Rectangle defaults accept `width` from 64–476 and `height` from 24–240. Use whole pixels. Omit the dimensions for device defaults.
- Studio offers custom shapes and dimensions when the checkout supports them. Existing cards can be resized without a package update. Pick the card in **Colors & Layout**. Big, Small and StarPort save separate positions and sizes. Check **Show on StarPort** in its layout to put the card on the car screen. The `galaxy.starport` surface is for the settings page.
- `when` is the ID of a toggle in your module's settings. If someone wants the chart but doesn't want the card on Home, let them turn off just the card.

You can put an `extension` next to an existing `port` in the same manifest. Keep its files under `files/extension/`. They don't replace release files. The [field reference](ZEROG_AGENT.md#extensions-api-1) covers events, access declarations, storage, libraries and limits.

### Can I see it without pushing it?

```sh
python3 zerog.py preview "$ID" --live
python3 zerog.py simulate "$ID" --allow-code
python3 zerog.py replay "$ID" --events events.jsonl --allow-code
```

The first command prints a local URL. Save a change and the preview refreshes. Leave off `--live` to save SVG layout sketches for C3, C3X, C4 and Galaxy where applicable. Use `--data values.json` to try your own values. Check on the real screen before you publish. The sketches don't run the comma UI.

Want to see your actual numbers? If you've read the service code and trust it, save the result and open it in the preview.

```sh
python3 zerog.py simulate "$ID" --allow-code > output.json
python3 zerog.py preview "$ID" --data output.json --live
```

The preview uses the last result, including any chart data. To try a switch both ways, put just the settings you're changing in `settings.json` and add `--settings settings.json` to both commands. Use the IDs from `module.json`. Leave a setting out and you get its default.

Simulation sends startup and timer events to a service. For replay, put one JSON object per line with `event` and `data`. For a hook, pass `--binding` and use `args`, `kwargs` and a recorded `stock` result on each line. It compares your return value with the recorded one. That won't test a real vehicle or reproduce side effects. Both commands run Python as you. Only use them with code you've reviewed.

Both `hooks` and `extension.bindings` work with replay. Use the exact key from your manifest for `--binding`. If an optional target is missing on that release, you'll see `skipped`. Your print statements go to the terminal even when you save the results to a file.

### Try it on your own comma

Set `DEVICE` to your configured SSH host. Park first.

```sh
python3 zerog.py install "$ID" --device "$DEVICE"
```

Open **Galaxy → ZeroG → Sources → Review upload**. Compare the digest with the one the command printed. Open the package in Browse and install it. You can send another build with the same version while you're working on it. Bump the version when you publish.

Still working on something else in the same repo? Leave it alone. Both `test` and `install` take one or more IDs. They include the packages listed in `depends` and anything those packages need from your repo. Leave the IDs off to include everything.

To see exactly what you'd send, run `python3 zerog.py install "$ID" --output build.zip` and open the zip. Your repo's `zerog.json` stays put. You don't need a repo token. Keep the upload under 40 MiB and 512 entries.

### Check the same package on two releases

```sh
python3 zerog.py test --against ../StarPilot-stable
python3 catalog.py --starpilot "$STARPILOT"
```

The first command checks your whole catalog on both releases. Do this before you publish, even if you already checked one package. It prints a result for each checkout and leaves your catalog alone. You can run it in your CI. It exits with an error if either check fails. If one release doesn't have the API yet, keep the new catalog on a separate branch for now. A successful check by itself doesn't belong in `testedOn`.

The second command writes `zerog.json`. Review and commit it with the files. `python3 zerog.py publish` checks the committed copy. Add `--push` when you're ready to update the current branch on your fork.

## Start with one sound

1. Fork the [example ZeroG repo](https://github.com/firestar5683/ZeroG) and clone **your fork**. Leave the repo name as `ZeroG` if you want people to add it with just your username.
2. Keep `catalog.py` and `modules/sad-trombone`. Delete the other example folders from your copy. Change `Firestar’s Workshop` in `catalog.py` to whatever you want to call your repo.
3. Replace `modules/sad-trombone/files/engage.wav` with your sound. Keep the filename. Use a mono, 48 kHz, 16-bit PCM WAV, three seconds max.
4. Edit [module.json](modules/sad-trombone/module.json). Change the name, author and description. If you're publishing your own module, give it a new ID and rename the folder to match.

The folder and `id` have to match. Keep that ID when you update it or people will end up with two different modules.

From the top of your repo, run

```sh
python3 catalog.py
git status --short
```

That first command writes `zerog.json`. It's the file Galaxy reads to see what's in your repo. Commit it **and** the files you changed, then push. Don't hand edit the hashes. If you change one byte in the WAV and forget to rerun the script, ZeroG will refuse to install it.

Here’s the layout for Sad Trombone before you rename the folder.

```text
catalog.py
zerog.json
modules/
  sad-trombone/
    module.json
    files/
      engage.wav
```

## Can I play a sound for something else?

Say you want Sad Trombone when you turn on steering, but you want cruise to sound like it always has. Use `aol_engage` in a service. Leave the regular `engage.wav` out of the top level of `files/`.

1. Create a service in Studio. In **Manifest**, set it to **driving**, pick the events you want and save. Keep the generated `extension/service.py`. It gets the events even if you don't play a sound.
2. Put your WAVs under `files/extension/`. Use short mono, 48 kHz, 16-bit PCM clips. Filenames are up to you.
3. Open `module.json` in your editor. Keep the service's existing settings and access. Add `audio` to `extension.access` and add `sounds` alongside `service`. Paths start at `files/`. Here's the relevant part of `extension` for two different sounds.

```json
{
  "version": 1,
  "access": ["python", "vehicle", "audio"],
  "service": {
    "mode": "driving",
    "events": ["aol_engage", "longitudinal_engage"]
  },
  "sounds": {
    "aol_engage": "extension/steering.wav",
    "longitudinal_engage": "extension/cruise.wav"
  }
}
```

| Event | When you'll hear it |
| --- | --- |
| `aol_engage`, `aol_disengage` | Steering first becomes active with AOL, then the driver pauses or disarms it. Arming alone and recovery from a temporary steering fault stay quiet. |
| `longitudinal_engage`, `longitudinal_disengage` | Speed control turns on or off, including a separate longitudinal pause. |
| `lead_acquired`, `lead_lost` | A lead appears or disappears for two consecutive samples. A radar fault doesn't count as losing the lead. |
| `lead_departure`, `green_light` | StarPilot shows the corresponding departure alert. Turn on Lead Departing Alert or Green Light Alert for the one you want. |
| `stop_confirmed` | The planner first reports a stop scene. This can happen before the car stops. |
| `slc_detected` | The selected speed limit appears or changes. |
| `slc_confirmation_requested` | SLC asks the driver to accept a limit. |
| `slc_confirmed` | StarPilot accepts the matching pending limit. A timeout or rejection stays quiet. |

The three SLC callbacks get `data["speedLimitMps"]`. The others get `{}`. If you just want to do something in `handle`, leave out `sounds` and `audio`. The existing `engage`, `disengage`, `onroad`, `offroad` and `action` events still work.

Service clips play separately from StarPilot's built-in sounds. A module plays one clip at a time. A specific event takes priority over a generic one in the same sample. Keep clips short. Events are sampled about four times a second, so a brief transition can be missed. Use the existing alerts for driving decisions.

Run `python3 zerog.py api` and look for `DriveEvents`, `audioEvents` and `driveEvents`. Run `python3 zerog.py test` and regenerate `zerog.json` with the latest `catalog.py`. Only packages that need these new events or depend on them move to format 15. Older clients can still see compatible packages in a mixed catalog.

## Check it before you push

If you've got StarPilot checked out next to your ZeroG repo, activate StarPilot's Python environment and run this from ZeroG.

```sh
python3 catalog.py --starpilot ../StarPilot
```

Use the path to your own trusted checkout. This runs that copy of Galaxy's checks on your files. It'll catch things like a WAV in the wrong format or a package that needs a version you forgot to include. If it fails, the old `zerog.json` stays put. Fix the error and run the command again.

For a port, start with the StarPilot commit you built it from. You can run the same check against newer releases too. You'll still need to try the install, startup and rollback on your bench.

## Try it before you post it

Park, open **Galaxy → ZeroG → Sources**, pick GitHub or GitLab and type `your-username/repo-name`. That opens the default branch. To try a different one, add `@branch` to the end. You can also paste the repo URL.

Keeping it private? Give your testers read access. Each tester checks **Private repository** and enters their own short-lived token in a direct Galaxy session. Local Galaxy uses HTTP, so use a trusted hotspot or a secure tunnel. Pick just that repo with read access to **Contents** on GitHub or use `read_api` on GitLab. Keep tokens out of the repo, links, screenshots and messages. [How to reconnect or forget a token](https://wiki.firestar.link/testing/usage/zerog/#can-i-use-a-private-repo).

Open your module. Check the owner, the files and the version. Install it, disable it and make sure you get your old sound back. If somebody else forks your repo they can leave your name in the author field. Check who's actually hosting it before you install anything.

For the next change, bump `version`, add a sentence in `notes` saying what you fixed, run `python3 catalog.py` again and push both changes. In **Sources**, tap **Check for updates**. Open **Updates** and try upgrading the copy you already installed. A fresh install won't tell you if you broke the upgrade.

## Which versions of StarPilot did you test?

If you tried this version of your module on StarPilot 7.1.5, add `"testedOn": ["7.1.5"]` to its `module.json`. If you tried it on more than one release, put them in the same list. Leave it out if you haven't tested it yet.

Galaxy shows the versions you listed. Somebody running a different release gets a heads-up when they tap **Install**. They can still try it. A real file conflict or a port built for the wrong commit will still stop the install.

When you bump your module's version, check that list again. We don't want people seeing what worked three versions ago.

## Want a few people to try it first?

Leave the working version on `main`. Put the changes on `testing` and give your testers `your-username/repo-name@testing` to paste into **Add source**. You can use any branch name. Run `python3 catalog.py` on each branch and commit the catalog with your changes.

Packages from both branches show up in **Browse**. Open the package and pick the branch and version you want. Disable the other copy first if you already have it installed. Each branch keeps its own settings.

If your `module.json` is missing the flag, add `"experimental": true` or `"experimental": false`. Leave the quotes off the value. ZeroG rejects a missing flag or a string like `"false"`. Either way, your package shows up in Browse and users still review what it can do. Bump the version and rebuild the catalog if you change this after publishing.

If you're supporting an older StarPilot release, test against it too. Older releases require `true` for extensions, hooks, radar, ports, system packages and model lists. The catalog builder puts those packages in format 16 when the label is off so older devices can still see other compatible packages in the repo.

For a public repo, open your module and tap **Share package**. The other person can paste the link in **Add source**. It points to that specific copy. If you've pushed again and they can't find that revision, send a fresh link.

## What else can I put in files/?

- **A theme.** Copy [theme.json](modules/starboard/files/theme.json). Try changing the text color first. Colors are `#RRGGBBAA`. The last two digits are opacity. Check both `compact` and `large`. If you want a sticker, add a transparent 768 × 256 RGBA PNG named `sticker.png` next to it.
- **Pictures.** Put a JPG or PNG in `files/pictures/` and add `"pictures": ["pictures/preview.jpg"]` to `module.json`. You can also use `["sticker.png"]`. Keep each preview under 1 MiB.
- **A vehicle restriction.** Set `"vehicles"` to a list of exact StarPilot platform IDs. Leave it out if the module works on everything. Don't use the marketing name here.

Keep separate things separate. Somebody might actually like your theme and hate your sound. Give them two folders and let them pick. StarBoard themes can layer over each other. Two sounds can’t both own the engage clip.

## Make a StarBoard theme

[Copy the StarBoard folder](modules/starboard). Give it your own folder name and ID. Open [module.json](modules/starboard/module.json) and look at the first entry under `starboard.styles`. That's Nebula. Change the colors, give it a name and delete any styles you don't want. You can keep up to 12.

- `palette` sets the panel fill, border and text. Galaxy uses the border color for its accent.
- `roadColors` is for the path, edges and lane lines. Set `pathMode` to `color` if you want the path to use your color.
- `widgetColors` lets you pick a color for just one thing, like the speed or clock. Check both screen sizes. The speed widget on the large screen and the one on the compact screen have different names.

Keep [files/theme.json](modules/starboard/files/theme.json) identical to the first style with the `name` field removed. That's what an older version of ZeroG will use. Run `python3 catalog.py` again.

Once you install StarBoard, open **Galaxy → ZeroG → Installed** and tap **Settings** on its card. Choose a style, then try mixing in another road color. **Leave unchanged** lets the next layer underneath show through. Bigger priority numbers win. If two are the same, the one you installed last wins. Turn everything off and your original layout and colors should still be there.

## What if my module needs another module?

Put the package ID and version in `depends` in `module.json`. Use `conflicts` for IDs you can't run alongside. Both use the same source. If a dependency is missing, Galaxy checks the sources the user already has and includes the required changes in one review. It won't add a source for them. Each package needs approval.

| Version | What will work |
| --- | --- |
| `1.2.3` | Just that version |
| `~1.2.3` | From 1.2.3 up to, but excluding, 1.3.0 |
| `^1.2.3` | From 1.2.3 up to, but excluding, 2.0.0 |
| `^0.2.3` | From 0.2.3 up to, but excluding, 0.3.0 |

A caret keeps the first nonzero component fixed. Pin a prerelease exactly. If you can work without the package, use `optionalDepends`. Look up its ID in `context.optional` in a service or `optional` in an extension hook. You'll get the enabled version if it matches. Otherwise the key is missing. Keep imports from other sources pinned to an exact version.

Ranges, optional dependencies, text and private settings, CAN subscriptions and service messages need `Studio: 1` and catalog format 12. Run the generator once. It groups packages by the features they need in the same `zerog.json`. Check each package against the oldest release you're telling people it works on.

## Steering wheel buttons and Quick Select

In Studio, open **Manifest → Wheel buttons and Quick Select** on a module with a service. Choose **always** or **driving** under **Run service**. Click **+ Add shortcut**, enter an ID and a label, then save. Studio adds the event and the permission. You still write what the button does in `files/extension/service.py`.

If you're editing `module.json` yourself, merge these fields into `extension`. Keep the events and permissions you already use.

```json
{
  "version": 1,
  "access": ["python", "actions"],
  "service": {
    "mode": "driving",
    "events": ["shortcut"],
    "shortcuts": {"toggle_overlay": "Toggle overlay"}
  }
}
```

Inside your existing `handle(event, data, context)`, check `event == "shortcut"` and `data["id"] == "toggle_overlay"`. Pick an ID you'll keep. You can change the label later without making everyone reassign their buttons.

To test it on your computer, replay this line in Studio.

```json
{"event":"shortcut","data":{"id":"toggle_overlay"}}
```

On the comma, enable the module and restart if prompted. In Galaxy, go to **Wheel Controls → Set up**, pick the action under **ZeroG** and enable its Quick Select slot. Assign that number to a supported button. On a supported Tesla, select the action directly for a right wheel nudge or hold.

You can offer up to eight shortcuts per service. Leave anything that needs the car to be parked on its regular Galaxy `action`. A shortcut runs onroad and a press can be dropped if your service is busy or unavailable.

## Service inputs

Use `python3 zerog.py api` to see what the checkout already provides. Stick with the standard events if they have what you need.

- **A field the user fills in.** Set `type` to `text` for up to 192 printable characters. Use `secret` for a webhook with a token. Give it an empty string as the default. The user fills it in directly in Galaxy. In the service, call `context.secret(key)` and handle `None`. The value stays out of regular settings, shared lists and restore points. Keep the same setting ID and type across updates so users only have to enter it once. Changing the source or package ID starts fresh. Don't print it or send it to a card. The service has access to the value.
- **A few CAN IDs.** Add `can` to `extension.access` and `service.events`. Set `service.can` to a list of up to 16 unique `[bus, address]` pairs as integers. Read `data["frames"]`. Each frame includes `bus`, `address`, hex `data` and a monotonic `timestamp` in nanoseconds. You get the latest value sampled for each matching pair. You can't send frames here. Don't count packets or use this for a radar decoder.
- **Data from another service.** Both packages need `messages` access and the same source. List topic names in `service.publish`. Send a dictionary with `context.emit(topic, fields)`. In the other module add `message` to `service.events` and list `ID/topic` strings under `service.subscribe`. The event dictionary is keyed by those strings. Allow for missed updates, an absent publisher and a restart. Keep the whole outgoing batch under 1 KiB and the combined subscription under 2 KiB.

## Where do the toggles go?

If you're putting five things in one module, somebody's going to want two of them. Give people a switch for each thing they can use on its own. If two features have to work together, say why.

Keep your controls in your module's own section. People get there by tapping **Settings** on its card in **ZeroG → Installed**. For a bigger project, put related switches next to each other. Make it clear which ones need a restart. Try one switch at a time and make sure turning one off leaves the others alone.

Module settings show up in route logs. Don't put passwords, tokens or personal info in them. If somebody reports a slowdown, compare the same setup with your module on and off. A theme shares the UI process, so the UI's CPU usage alone won't tell you what your theme costs.

If your theme has a `sticker.png`, that switch comes with it. For your own controls, add `settings` to `module.json` and run `python3 catalog.py` again. [Here's how to declare controls](https://wiki.firestar.link/testing/usage/zerog/#give-your-module-a-settings-section). Galaxy saves the choices. Your module has to do something with them.

## Do I need to push again every time we update StarPilot?

Usually no. If we move a button in Galaxy, you shouldn't have to put out a new version of your module.

For a System module or an external port that uses the Panda firmware we ship, leave `base` and `requires` alone. They tell ZeroG what you started with. If we both changed the same file, ZeroG uses that original to figure out which lines you changed and which ones we changed.

The comma builds your approved version against the update before it switches over. That can take a while. Stay parked and leave it powered. If the changes conflict or the build fails, you can keep running what you have. If you decide to disable the module, check what you'll lose first.

This needs `SystemRebuild` on the comma and on the release you're moving to. Check [the release's API list](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/zerog_api.json). A stable and a testing install with that support can use the same package. Put the versions you actually tried in `testedOn`.

If you ship **your own Panda firmware**, you still need [a matching build](#if-the-port-needs-different-panda-firmware). The commit is in the binary.

## Can I change one function?

Yes. If you keep a copy of a whole file in your repo because you wanted to change one line, check whether you can use a hook. You don't have to wait for us to add a setting or a plugin specifically for what you're doing.

1. Find the Python file that **defines** the function. Use its import name, leave off `.py` and put a colon before the function name. For a method, include the class. Use `openpilot.…:function`, `openpilot.…:Class.method` or `opendbc.car.…:Class.method`. Replace the dots and names with the ones you found.
2. In `module.json`, keep the usual ID, name, version, author and description. Set `experimental` to `true` or `false`. Add a `hooks` object. Each key is a target from step 1 and its value is the name of your function in `files/hooks.py`. Leave out `base`, `requires` and `port`.
3. Put your code in `files/hooks.py`. That one file can handle up to 64 targets. You can include pictures too. Keep setup at the top of the file to a minimum. ZeroG loads the file once to check it during installation and again when StarPilot imports a target.
4. Run `python3 catalog.py --starpilot ../StarPilot` against a clean checkout you trust. Look for `"Hooks":1` in [the release's API list](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/zerog_api.json). Basic hooks make the whole catalog format 8. [Hooks API 2](#hooks-api-2) uses format 9. If you still support older installs, put it on a separate branch.
5. Commit the module and `zerog.json`. Install it over a direct Galaxy connection, restart while parked and check the result with your module on and off.

Here's the starting point for a handler. Use the name you put in `hooks`. This passes everything through unchanged.

```python
def handler(next_call, settings, *args, **kwargs):
  return next_call(*args, **kwargs)
```

Change the arguments before the call or work with what comes back. You can return your own result, too. If you skip `next_call`, you skip the original and every hook inside yours. Call it at most once. For methods, `self` or `cls` is already in `args`. Keep the return type and any work the caller relies on.

`settings` holds [your module's settings](#where-do-the-toggles-go) at startup. Give people switches for things they might want separately. When a switch is off, return `next_call(*args, **kwargs)` straight away.

By default, the last module installed runs first. If it calls through, the earlier one runs next. An exception in your handler takes that hook out of the chain for the rest of that process. If the original ran, ZeroG keeps its result. It won't run it a second time. Errors from the original still get through.

Use regular Python functions, instance methods, static methods or class methods. Use API 2 for async functions and properties. You can't hook generators, arbitrary decorators, special methods or native code. Some files are reserved, including ZeroG, the updater, manager and Panda verification. [Check the loader and target rules](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/software/zerog_hooks.py).

Your code runs inside StarPilot with the same access. Keep downloads, disk access and waits out of the call. A hook that hangs can hang the whole process. Test with another module wrapping the same function. An update that removes a required target stops before it switches over. If the name stays the same but the meaning changes, you'll need to catch that in testing.

### Hooks API 2

If all you're doing is wrapping a regular function, keep using the short form. You can mix both forms in one module. The generator picks API 2 when you use an option or a suffix below. Check for `"Hooks2":1` in the release's API list. Older builds can't read a format 9 catalog.

You can replace a handler name in `hooks` with an object like this. Use your own function name and the ID of a toggle you declared in `settings`.

```json
{"handler": "handler", "when": "toggle_id", "optional": true, "priority": 0}
```

Only `handler` is required.

- `when` leaves the hook out at startup if the toggle is off. Restart after changing it.
- `optional` lets the rest of your module run if that target is missing. ZeroG checks again on the next build. It still stops if every target is missing, a required one is gone, or a definition has changed to an unsupported kind. Run the catalog check against both releases. It'll list any targets it skipped.
- `priority` is a whole number from −100 to 100. Higher goes first. The default is 0. A tie goes to the last module installed. Open **Installed → your module → Hook order on next start** in Galaxy to check it.

To read a property, append `@get` to the target, as in `openpilot.…:Class.property_name@get`. For writes use `@set`. They take separate handlers. A getter receives the instance. A setter receives the instance and the new value. Keep the other accessor working.

Append `@async` to an async function or method. Use an async handler and await the next call right there.

```python
async def handler(next_call, settings, *args, **kwargs):
  return await next_call(*args, **kwargs)
```

Don't save the call for later or start another task with it. Check cancellation and errors too.

## I just want to add my models

Use `files/models.json`. Put one field in it called `repository` with the public Hugging Face or raw GitHub URL for your model repo. Choose `true` or `false` for `experimental` in `module.json`. Leave out `port` and `base`.

StarPilot looks for `<repository>/<compiler revision>/manifest.json`. Put your builds and list there. Keep the list under 32 KiB and use your own model IDs. [The model loader](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/models/zerog_models.py) shows how it picks the compiler revision and checks the list.

Once people have your package, you can update the list in your repo. You don't need to edit ours. Models run code, so tell people who controls that repo and what you're changing.

## Can one module run two background processes?

Yes. If you want to collect something while you drive and work on it after you park, keep both jobs in the same module. On your computer, point `STARPILOT` at your testing checkout and run this from the ZeroG repo. Set `ID` to your module ID.

```sh
python3 zerog.py create "$ID" --experimental true --kind controller --with workers
python3 zerog.py test "$ID"
```

In Studio, choose **+ New module → controller** and check **workers**. Just need the background jobs? Pick **workers** as the starter.

Open `files/extension/`. Here's what you get.

| File | What it does |
| --- | --- |
| `worker_capture.py` | Measures time between samples while driving. Publishes the latest batch of 100 as `samples`. |
| `worker_process.py` | Reads that batch while parked and publishes the mean interval as `result`. |
| `hooks.py` | Calls the existing lateral controller factory. You still get the stock controller. |

Each part has its own switch. The starter measures its own timing so you can check the handoff before adding vehicle data. To add the same workers to an existing module, keep its `port` if it has one. Merge these fields into `extension` in `module.json` and copy over the two worker files. Keep any other access your module needs.

```json
{
  "version": 1,
  "access": ["python", "storage"],
  "workers": {
    "capture": {"mode": "driving", "intervalMs": 100, "outputs": ["samples"]},
    "process": {"mode": "parked", "intervalMs": 1000, "outputs": ["result"]}
  }
}
```

- ZeroG calls `def step(context)` in a separate process for each worker. Do a little work and return. Don't put a loop or a sleep in there. Set `when` to the ID of a toggle to make that job optional.
- `intervalMs` defaults to 1000. You can request 10 through 60000 ms. Missed intervals are skipped. For vehicle data, declare `vehicle` and read a timestamped stream without blocking. Check validity and age. A 10 ms timer doesn't guarantee 100 fresh frames a second. For example, create `messaging.sub_sock("carState", conflate=True)` once, keep it on the context and call `messaging.recv_one_or_none(sock)` each step. Skip the step if there’s no new message.
- A worker can stop between any two instructions. Save progress as you go. Use `context.state` and `context.save()` for a small checkpoint. Call `context.snapshots.publish("samples", data)` with bytes for a completed batch. The other worker calls `context.snapshots.read("samples")`. It gets the last complete batch or `None`. This is a single file per name. Publishing again replaces it.
- Each module can declare eight outputs, up to 4 MiB apiece, with one writer each. They're stored separately for each source, module ID and package manifest. Expect a clean start on a new package version. Leave the installed files alone.
- There's room for six enabled services and workers combined across all modules. Keep each process under 96 MiB peak memory and 10% of one CPU over a ten-second window. A new process gets eight seconds for its first reply, including imports. Later replies and individual worker steps have a two-second limit. If a worker stops, connect directly to Galaxy and open **ZeroG → Installed → your module → Module activity**. The last six lines of standard error can appear there, up to 512 characters. Keep passwords and private data out of your logs. Split expensive work across parked steps or train on your computer.

### How does my controller get the result?

Read it once at startup. Replace `ID` below with your module ID. For the starter, `result` is JSON with `meanIntervalMs`. If you change the parked worker to publish model weights, check the format, dimensions, vehicle, age and finite values before using them. Keep the original controller available if any check fails.

```python
from openpilot.starpilot.zerog import module_snapshot

raw = module_snapshot("ID", "result")
```

Pass `source=` to disambiguate two installs with the same ID. Missing, disabled, ambiguous or damaged snapshots return `None`. Keep disk reads and training out of the control loop. Start by comparing your predictions against the stock output in replay without sending commands.

Use `lateral.controller` to wrap the factory and `longitudinal.controller` to wrap `LongControl.update`. They have different arguments. Give each its own handler in `hooks.py` and declare `driving`. Both can live in the same package. If you need a new class in `controls/lib/` and changes in your car's `carcontroller.py`, [include the port](#what-if-i-changed-a-file-all-the-cars-use) in that package too.

## How do I follow head movement?

In Studio, choose **New module**, pick **hook**, enter `road.render` and check **Read head position and rotation**. If you use the terminal, replace `ID` with your package ID and run `python3 zerog.py create ID --experimental true --kind hook --target road.render --head-pose`.

Already have the hook? Add `display` and `head_pose` alongside `python` in `extension.access`. Use the named `road.render` binding. Check for `"HeadPose": 1` in `python3 zerog.py api` on the release you're targeting.

Read `next_call.head_pose` in `files/extension/hooks.py` before you call through. You get a read-only snapshot for this frame.

- `pose.x` and `pose.y` give the face position in the camera image. The center is `(0, 0)`. Right and down are positive. Each edge is half a frame from center.
- `pose.pitch`, `pose.yaw` and `pose.roll` are angles in radians. There's no distance measurement.
- If the value is `None`, put your layer back in its normal spot. Don't keep using the last sample. Keep the native alerts in place and call `next_call(*args, **kwargs)` once.

Click **Replay** in Studio. Review your code and click **Run once → View output**. Drag the slider through the sample positions and the frame where tracking drops out. The dot shows the input your code received. You'll still need to check how your layer looks on the comma.

For your own replay file, put one sample on each line. Use `{"stock":null,"head_pose":{"x":0.1,"y":0,"pitch":0,"yaw":0,"roll":0}}` for a face just right of center and `{"stock":null,"head_pose":null}` for lost tracking.

## Can I add a radar without editing card.py?

Yes. If the car doesn't have an active factory radar, all you need is a decoder. Leave `card.py` alone.

If you already have a working Radar API 1 module, you can leave it alone too. Use **Radar API 2** if you want to check which CAN IDs the car used at startup or tell someone why their radar isn't working.

```sh
python3 zerog.py create "$ID" --experimental true --kind radar --platform "$PLATFORM" --author "$AUTHOR" --radar-api 2
```

Use the actual StarPilot platform ID. Repeat `--platform` for each supported car. Add `--dashcam` if the car runs in Dashcam Mode. The starter stays in `searching` until you write the decoder.

1. Put your `Radar` class in `files/radar.py`. Helpers go in `files/radar/`. Use relative imports.
2. API 2 calls `Radar(platform, settings, fingerprint)`. For each bus, `fingerprint[bus]` maps the CAN IDs seen at startup to their lengths in bytes. The install check passes `{}`. Handle missing buses and IDs. Just because we didn't see an ID at startup doesn't mean it's free. Keep checking the live frames.
3. Implement `update(self, packets, speed)`. Each packet pairs a timestamp in nanoseconds with a list of `(address, data, bus)` frames. Data is bytes. Speed is in m/s.
4. Run `python3 zerog.py test "$ID"` and `python3 catalog.py --starpilot "$STARPILOT"`. API 2 needs catalog format 11. Older releases can't read that catalog. If you still need those releases, keep API 1 on a separate branch.

Already have a decoder? Change `port.radar` from `1` to `2` and add the third argument. Keep `port.firmware` set to `{}` and leave out `base`, `requires` and `system`. API 1 uses `Radar(platform, settings)`, takes the same packets and supports lists and `None` on format 7 or newer.

**What do I return?**

| What happened | Return |
| --- | --- |
| Still putting the scan together | `None` |
| Finished a scan with no targets | `[]` |
| Finished a scan with targets | A list of tracks |
| Waiting for the sensor | `{"status": "searching"}` |
| The radar is obstructed | `{"status": "blocked", "reason": "Check the sensor cover"}` |
| The sensor stopped responding | `{"status": "lost"}` |
| Finished a scan and want to include a reason | `{"status": "active", "tracks": tracks, "reason": "Receiving scans"}` |

Only API 2 accepts a status. Only `active` takes tracks, and it requires them. Each track is `(trackId, dRel, yRel, vRel)`. Use IDs from 0 through 4294967295. Keep the same ID on the same object and never use it twice in a scan. Higher IDs are reserved and API 2 rejects them. Distances are in meters from the front bumper and left of center. Relative speed is in m/s. A closing target has negative relative speed. Send up to 128 tracks.

If you unplug the sensor, don't return `[]`. That tells StarPilot the radar just looked and saw nothing. Don't keep sending the last scan either. A crashed decoder or 200 ms without a fresh report raises a radar fault. There's no automatic switch to vision.

With StarPilot longitudinal control, `searching` and `blocked` use the temporary radar alert. `lost` uses the radar fault. You can include a `reason` of up to 96 printable characters. Open **Galaxy → ZeroG → Installed**, select the module and tap **Refresh** under **Last radar report**. The reason stays there. The driver sees the standard alert.

ZeroG runs one decoder per vehicle in a separate process. It doesn't add a CAN bus, power the sensor, send setup messages or change Panda. A bad track can affect braking and acceleration. Check against a recording and test on a parked bench. Try a missing sensor, dropped frames, ID conflicts, multiple targets and the module disabled.

[Read the decoder interface and checks](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/software/zerog_radar.py).

## My code is already in a branch

Leave your code where it is. Fork the [example ZeroG repo](https://github.com/firestar5683/ZeroG) and keep the latest `catalog.py`. In a separate StarPilot checkout, check out the release you want people to install on. Fetch your feature branch there too. Leave the release checked out.

Just want to try it? Run `python3 zerog.py create "$ID" --experimental true --kind system --from FEATURE_BRANCH` from your ZeroG repo. Add `--platform PLATFORM_ID` for a car. This creates the module folder and leaves your catalog alone. Check it with `python3 zerog.py test "$ID"`.

To create the folder and update the whole catalog in one go, use this command instead.

```sh
python3 catalog.py --starpilot ../StarPilot --system MODULE_ID --experimental true --from FEATURE_BRANCH --platform PLATFORM_ID
```

For a UI change, leave off `--platform PLATFORM_ID`. For multiple cars, repeat it. Add `--dashcam` only if all the cars you listed should be in Dashcam Mode.

That finds where your branch split off, applies the changes to the release and writes `modules/MODULE_ID` and `zerog.json`. It leaves your branch alone. It only sees commits, so commit your changes first. If you already have that folder, it stops before overwriting anything.

Read the diff. The name, description and author come from the last commit. Fix those in `module.json`, add your toggles and run `python3 catalog.py --starpilot ../StarPilot` again. Nothing gets pushed for you.

You still need to [try it on the comma](#will-it-work-with-other-modules). A package passing the catalog check doesn't tell you how a car will drive. If you changed Panda or need to put several branches together, use [pack-port](#put-the-port-together).

## What about an actual port or a Panda change?

Use the exporter from your StarPilot checkout. Give it the commit you started from and the commit with your changes. If the last commit contains the whole port, use the commands below. Replace `MODULE_ID` with your package ID and start with an empty folder.

```sh
python3 openpilot/starpilot/galaxy/zerog_source.py export HEAD^ HEAD ../ZeroG/modules/MODULE_ID --experimental true
python3 openpilot/starpilot/galaxy/zerog_source.py compose HEAD^ ../ZeroG/modules/MODULE_ID --output review.patch
```

The exporter mirrors your changed files under `files/`, records deletions and saves the exact StarPilot base in `module.json`. Read the patch. Fill in what the port does, which cars you've actually tested and what still doesn't work. Then rebuild your catalog like you did for the sound.

### Why does mine say Track compatibility?

That's what you get if you just run the exporter. You can see what would conflict with a StarPilot update without running the port on your comma.

If you want to install it from your own repo, open `module.json`. Keep the `base` and `requires` the exporter wrote. Set `experimental` to `true` or `false`. Add a `port` object with these three fields.

| Field | What goes there |
| --- | --- |
| `platforms` | A list of the exact platform IDs your interface registers. |
| `dashcam` | `true` if every interface in the list runs in Dashcam Mode. The installer checks each one. |
| `firmware` | Use `{}` if the car runs on the Panda firmware that ships with StarPilot. Otherwise put the build results here. |

Keep the files you actually changed. You can include the car interface, controller, DBCs and supported native headers. Check [the installer](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/software/zerog_native.py) for the exact paths. Don't include deleted files, build scripts or binaries.

If your changes go beyond those folders, [build a system package](#what-if-i-changed-half-of-starpilot).

### What if I changed a file all the cars use?

Start with the exporter above. Keep the full file in the same folder under `files/`. The exporter puts the original Git blob ID in `requires`. If you copy files over by hand, you need to do that part too. From the StarPilot checkout, run `git rev-parse COMMIT:PATH` with your base commit and the file's path from the top of the repo.

These shared files can go in a port.

- `openpilot/selfdrive/car/card.py`
- `openpilot/selfdrive/controls/controlsd.py` and `openpilot/selfdrive/controls/plannerd.py`
- New or existing Python files directly in `openpilot/selfdrive/controls/lib/`. Start the filename with a lowercase letter and use lowercase letters, numbers and underscores. Only pin files you're replacing.
- `openpilot/selfdrive/selfdrived/selfdrived.py`

**These files load for every car while the port is active.** Listing the cars you support doesn't limit where the code runs. Check the platform in your code and leave everything else alone. Try another car in replay before you ship it. Keep the normal `main()` entry point for each process.

### What can I change at Panda startup?

Include the full `panda/board/main.c` from your base with your additions. Start at `current_board->init();` in `main()` and stay above the `// init to SILENT and can silent` comment. Keep every original line in order. Don't let your editor reformat the rest of the file.

You need a new firmware build even if that's the only file you touched. Leave the bootstub, transport, watchdog and safety setup alone. ZeroG checks the source layout and hashes. It can't tell whether the lines you added are safe.

### If the port needs different Panda firmware

Use a clean StarPilot checkout at the exact commit in `base`, with the same build tools as the device. Run this from that checkout, replacing the path and choosing the profiles you support.

```sh
python3 -m openpilot.starpilot.galaxy.zerog_source firmware ../ZeroG/modules/YOUR_MODULE_ID panda_h7
```

Use `panda_h7` for a C3X or C4 and `panda` or `panda_paired` for a C3. List all the profiles you need on the same line, including any extra boards and wake settings. Copy the JSON it prints into `port.firmware`. Run `python3 catalog.py` in the module repo and commit the updated catalog with your changes.

The comma builds it again and compares the hashes. If yours don't match, check the base, the compiler and the files you published. Don't change the hashes to get around a failed build. A matching build tells you what you built. You still have to test the car.

Connect directly to Galaxy while parked. Check the repo owner and the files before you confirm. The developer's Python runs during installation. If the port includes firmware, keep the car off and the comma powered through the restart. Test on a bench you can recover. Safe Mode can disable a module, but a failed flash may need hardware recovery.

When StarPilot changes, export against the new base, test it again and bump the version. If you want it to show up for everybody, send us the repo, branch, version, platform IDs and what you tested. We pick each package separately for Browse.

## We changed more than one thing. Now what?

Keep your source folders separate while you're working on them. Run these commands from the StarPilot checkout you want to support. Replace the names in angle brackets with your paths.

```sh
python3 -m openpilot.starpilot.galaxy.zerog_source stage HEAD <folder-one> <folder-two> --output ../review
```

Pick a new folder outside the checkout. You'll get a separate copy of StarPilot with both sets of changes. Your own edits stay put. If the same line changed twice, fix the files it names and try again. Even a clean merge can leave you with two messages using the same field number. The schema check catches that too.

For a complete local build, use `build` in place of `stage`, add `--trust-source` and pick a new destination. Do this on a disposable builder with the StarPilot toolchain and no keys or accounts. Read the changes first. SCons runs code from that checkout. A successful build still needs testing. It doesn't turn the whole checkout into something Galaxy will install.

### Put the port together

Make a small metadata file with `id`, `name`, `author`, `version`, `description` and `experimental`. Set `experimental` to `true` or `false`. Keep the full source files in your working module folders. Each folder needs its own `module.json` with the full `base` commit. Use one folder or several.

```sh
python3 -m openpilot.starpilot.galaxy.zerog_source pack-port <folder-one> <folder-two> \
  --metadata <metadata-file> --platform <PLATFORM_ID> --dashcam \
  --output ../ZeroG/modules/<module-id>
```

Leave `--dashcam` on for a dashcam port. Repeat `--platform` for each car. If you changed Panda, add `--profile` for each board you support. The tool combines the files, records the originals, builds the requested images and writes one new module. Run `python3 catalog.py` in your ZeroG repo and check what you're about to publish. If you've got files outside the car folders, check the system package instructions below before you take anything out.

A port can carry JSON and CSV data with its vehicle code, plus TOML. Use `opendbc_repo/opendbc/car/`, `opendbc_repo/opendbc/dbc/` or put data directly in `openpilot/starpilot/car/<brand>/`. Read the files relative to your code. Test the actual value your controller sees, another vehicle that shouldn't change and the original values after you uninstall it.

### What if I changed half of StarPilot?

Add `--system` to the same `pack-port` command. You can put the car, its messages, shared libraries, parameters, manager, services and UI in one package. You still only upload the files you changed. The comma builds the rest from its copy of StarPilot. You get 32 MiB for a system package, including the pictures.

### Will it work with other modules?

You don't have to put everything in one repo. You can install more than one System module, and a vehicle port can stay installed alongside them.

Start with a clean copy of the StarPilot commit you're building for. If you start with the files on your comma, you might ship somebody else's mod with yours. Do everyone a favor and leave the rest of the file alone. Running a formatter over the whole thing makes a two-line change a pain to merge.

ZeroG tries to merge edits to the same file. If both modules change the same line differently, it stops and tells you which file to look at. Different keys in a JSON object can merge even when the file is all one line. Two edits to the same list need to agree.

1. Try your module by itself on a parked bench. Check that each switch actually does something.
2. Install the other module, restart and try both. Do it in the other order too.
3. Turn yours off. After the rebuild and restart, the other one should still work. Check its settings too.
4. If you changed Panda, check every board you support. The finished build still has to match the firmware hashes. If both packages need different firmware for the same board, build and test a combined version before you share it.

Use `depends` if a module needs a specific version of another package in your repo. Use `conflicts` for combinations you know won't work. Sharing a filename alone is fine.

### What if I only changed the UI?

Leave off `--platform` and `--dashcam`. Keep `--system`. You don't have to pick a car just to change a menu. Galaxy still asks for full system access. If all you want is a color change, [StarBoard](#make-a-starboard-theme) is a lot quicker.

You can include PNGs and JPEGs under `openpilot/selfdrive/assets/`, `openpilot/starpilot/ui/` and `openpilot/starpilot/galaxy/web/assets/`. Stick to one frame, 4 megapixels, 4096 pixels on either side and 6 MiB per file. Put new WAVs in `openpilot/selfdrive/assets/sounds/` or Galaxy's web assets. Use 48 kHz mono, 16-bit PCM, up to 10 seconds. Give the file its own name and leave the built-in alerts alone.

Changing Galaxy's home screen icon? Keep `id`, `scope` and `start_url` set to `./` in `manifest.webmanifest`. Point the icons at files in `./assets/`.

### My Galaxy page needs to talk to Python

If it's a switch, slider or list, put it in [your module settings](#where-do-the-toggles-go). If you need a button to actually do something, add `openpilot/starpilot/galaxy/module_api.py` to your system package. Use a regular `def handle(action, data)`. Galaxy passes both arguments in that order and expects a dict it can send back as JSON.

Run `python3 zerog.py test "$ID"` against the StarPilot checkout you're targeting. That catches a missing argument on a plain function before you spend time building it. If you import or wrap `handle`, ZeroG checks the actual function on the comma. It doesn't press your button for you. Try it once you're parked and the new build has started.

From your page, POST to `./api/zerog/module` with `Content-Type: application/json`. Send your module `id`, the `action` and a `data` object. Only accept actions you wrote. Check the fields before using them.

You have to be parked, signed in and connected directly to Galaxy. It works once your package has finished starting. Each tap starts a new worker. It gets 10 seconds. Don't keep state in a Python global. Leave Galaxy's server alone.

### What if my car needs a new Panda safety mode?

If the car uses a mode that's already in StarPilot, skip this part.

1. Look at `SafetyModel` in `opendbc_repo/opendbc/car/car.capnp` on the exact commit you're using. Append your name in lower camel case with the next number. Keep the other entries exactly as they are. Don't assume the number you used on an old branch is still free.
2. Under `opendbc_repo/opendbc/safety/`, add `modes/<name>.h` with `<name>_hooks` and `tests/test_<name>.py`. Use lowercase with underscores for the filenames. Include that test even if you used `--runtime-only`. Keep the shared headers and existing tests out of your module.
3. Have the interface select the new mode. Add `--safety-mode <name>` to `pack-port` along with `--system`, the vehicle's `--platform` and the right `--profile` for the board. ZeroG adds the registration to both builds.

The new mode has to start disarmed. At least one of the cars you listed has to use it. Test the actual hardware and flags, what gets sent, what gets blocked and what happens when messages stop coming in. A firmware hash only tells you the builds match.

### What if the same car uses two different buses?

Use a system package. You can add one car mode in `panda/board/main.c` right before the default case. The first flag has to be present. You can check the other flags with `&& GET_FLAG(...)` or rule one out with `&& !GET_FLAG(...)`. The matching configuration uses `CAN_MODE_OBD_CAN2`. Everything else in that case uses `CAN_MODE_NORMAL`.

[Check the exact layout in check_board](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/software/zerog_system.py) before you start. Keep the relay, heartbeat, silent mode and fallback behavior intact. Test both routes, including what happens with no flags set. Build twice on the same commit and compare the hashes.

### Before you publish a system package

Try it, restart, then try it again. ZeroG checks the whole build every time it starts. If you save a log, unpack a model or even create a temporary file next to your code, the build can fail that check the next time you start the car. Keep anything you write outside the build. Use [module settings](#where-do-the-toggles-go) for preferences.

Started on an older version? Use the commit you actually started with. ZeroG checks whether StarPilot moved `selfdrive`, `starpilot`, `common`, `system` or `cereal` under `openpilot/`. Look at `relocated` in the report. If both sides changed the same lines, you still have to put your changes back into the current file. If the file's gone, find out where that code lives now.

Panda puts the StarPilot commit in the firmware. Even if all we changed was the UI, build your package again on the new commit. Run it twice on the same checkout. You should get the same firmware hash both times.

If your branch includes tests, add `--runtime-only` to the `export` command. Check the `developmentOnly` list it prints. Tests, diagnostic tools, docs and editor files stay in your repo. Run them there. The comma runs StarPilot's own safety checks.

Run `stage` first. Check the merged files, especially if you started on an older branch. Make sure the functions you import still exist, your message fields have their own numbers and manager still confirms a successful startup. Put your switches in your module's settings.

Use `--profile` for each board if you changed Panda or a header shared with Panda. If the car needs a different bus on some hardware, [check the system package rules](#what-if-the-same-car-uses-two-different-buses). [Check the source rules here](https://github.com/StarPilotHQ/StarPilot/blob/testing/openpilot/starpilot/software/zerog_system.py). The launcher, updater, recovery code, Panda transport and bootloader stay with StarPilot.

Run `python3 catalog.py --starpilot ../StarPilot` from your ZeroG repo. Point it at the exact checkout you used. A system package needs format 5. Registering a new safety mode needs format 6. Older clients won't load that catalog, including the other packages in it.

Try it on a bench. Connect directly to Galaxy and leave at least 6 GiB free. Keep it powered and parked through the build and restart. Check that your changes actually load, then disable the package, restart and check again. A failed startup can roll back the build. It can't undo something your code already did to somebody's data.

If you hit something ZeroG can't do, open a ticket in [Discord](https://firestar.link/discord). Tell us what you tried, which version and commit you're on, what stopped it and how we can reproduce it. Leave private code and device details out.

## What if it won't start?

Restart while parked. If the first startup didn't finish, ZeroG checks the last working build. If it's still valid, its modules come back together with their saved settings. A module you just added stays off. If the backup can't be used, StarPilot goes back to the original vehicle software.

Try **Safe Mode** on the error screen. When you exit Safe Mode, everything stays off. Turn your packages back on one at a time. If a source went missing, add it again. You can still uninstall what you downloaded.

You'll only see **Recover ZeroG** if the package list is broken and you're connected directly in Safe Mode. That starts you over with an empty list and saves the old one on the comma.

[Safe Mode and recovery](https://wiki.firestar.link/testing/usage/zerog/#stuck-at-the-logo-or-looking-at-a-traceback) · [Vehicle ports and Panda](https://wiki.firestar.link/testing/usage/zerog-ports/)
