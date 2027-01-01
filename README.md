# Open Grand LV2

![A black concert grand piano with its lid open](docs/open-grand.jpg)

A physically modelled concert grand for [Zynthian](https://zynthian.org) and other Linux LV2 hosts.

This is a port of the *Lune Physical* piano engine from [Open Grand](https://github.com/o-zhu/open_grand) by Oliver Zhu. The sound is computed as you play, from hammers, strings, dampers, sympathetic resonance and a simulated hall. There are no audio samples to load: the whole plugin is about 3 MB.

It is an independent port, not an official Open Grand release.

**[▶ Listen to a 20-second demo](https://raw.githubusercontent.com/thales77/open-grand-lv2/main/docs/open-grand-demo.mp3)** (MP3). The piece is *Afterlight*, the example clip from Open Grand, played at Full quality with the room at 60 %.

## Features

- Runs in real time on a Raspberry Pi 5, with NEON code for the string and room models
- Three quality levels, to trade CPU for detail
- Gradual half-pedalling, late pedal that catches a fading note, sostenuto and una corda
- Tone that follows velocity smoothly
- An even keyboard, with a control to bring back the original unevenness
- Repeated notes that build on the string's earlier vibration
- Sympathetic resonance with overtones, and an amount control
- Six presets, from a dry close piano to a wide hall
- A touchscreen view for Zynthian, with the strings, keys and pedals moving as you play
- No desktop window and no JUCE, so it suits headless hosts. The controls appear as normal LV2 parameters

## Install on a Zynthian

### From webconf

Open Grand is in Zynthian's package list, so no commands are needed:

1. Open `http://zynthian.local` in a browser and choose **Library → Packages**, then the **Plugins** tab.
2. Find **Open Grand** and install it.
3. Add an instrument chain and choose **Synth → Open Grand**. Packages go into the Synth section for now.

**If it is not in the instrument list:** the stable version (2612.2) installs the plugin but does not add it to the list. In webconf, open **Software → Engines**, press **Scan for Engines**, then tick Open Grand to enable it. The command below does this for you.

If the package is missing from the page, your package list is older than 25 December 2026. Updating Zynthian refreshes it.

### With one command

This installer puts the piano in the Piano section and always gets the latest release.

1. Save your snapshot, because Zynthian has to restart at the end.
2. Open `http://zynthian.local` in a browser and go to the **Terminal** page.
3. Paste this line and press Enter:

```bash
curl -fsSL https://raw.githubusercontent.com/thales77/open-grand-lv2/main/install.sh | bash
```

4. Answer `y` when it offers to restart Zynthian.
5. Add an instrument chain and choose **Piano → Open Grand**.

The [installer](install.sh) downloads a ready-made plugin, checks that it plays on your machine, and registers it with Zynthian. Nothing is changed if that check fails.

**Update:** run the same line again. The previous version is kept in `/root/open-grand-backup`.

**Remove:**

```bash
curl -fsSL https://raw.githubusercontent.com/thales77/open-grand-lv2/main/install.sh | bash -s uninstall
```

Tested on a Raspberry Pi 5 (4 GB) with ZynthianOS on Debian 13, at 48 kHz with 128-frame periods. The download is built to run on a Pi 4 as well, but nobody has tested that yet.

### Build it yourself

With SSH access and `rsync` on your computer, `./deploy.sh` copies this source to the Zynthian, builds and tests it there, and installs the result. `package.sh` makes the archives of a release, for the machine it runs on (arm64 or x86_64).

## Install on other Linux systems

You need CMake 3.22 or later, a C++20 compiler, Python 3 and the LV2 headers (`lv2-dev` on Debian, `lv2` on Arch).

```bash
cmake -S . -B build
cmake --build build -j4
mkdir -p ~/.lv2
cp -r build/open-grand.lv2 ~/.lv2/
```

The build is optimised for the machine it runs on. To make a bundle for other computers, set a baseline CPU, for example `-DOPEN_GRAND_CPU=x86-64-v3`.

## The Zynthian screen

![The Open Grand screen on Zynthian: a grand piano from above, with its strings, keyboard, three pedals and tabs for the control pages](docs/zynthian-screen.png)

Open the piano's controls to see it. It is a grand seen from above. Strings you strike turn gold and fade with the note, strings that ring along turn pale blue, and the keys and pedals follow your playing. Tap **Sound**, **Playing** or **Strings** to choose what the knobs change. With the processor option "Fullscreen widget" the knobs are hidden and the screen shows their values: drag one to change it, tap it twice for its default.

This needs Zynthian's development version, currently the `tomita` branch. The stable version (2612.2) shows the normal control pages instead, and the piano sounds the same.

## Controls

On Zynthian the controls are on three pages: **Sound** (Output, Voicing, Concert Room, Stereo Width), **Playing** (Sustain Depth, Touch, Key Evenness) and **Strings** (Quality, A4 Tuning, String Resonance).

| Control | Range | What it does |
|---|---|---|
| Output | -36 to +12 dB | Volume, followed by a soft limiter |
| Voicing | -1 to 1 | Soft, felt-like hammers to hard, bright ones |
| Concert Room | 0 to 100 % | Simulated hall. At 0 it is switched off and uses no CPU |
| Stereo Width | 0 to 150 % | Mono to extra wide |
| Sustain Depth | 0 to 100 % | How far the dampers are lifted when the pedal is up |
| Touch | Balanced, Gentle, Linear, Original | Velocity response |
| Quality | Eco, Balanced, Full (default) | Number of string modes, voices and room detail. Full sounds the most natural. Use Balanced if you hear crackles |
| A4 Tuning | 415 to 466 Hz | Concert pitch. Applies to notes played after the change |
| String Resonance | 0 to 200 % | How strongly undamped strings answer other notes. Not available in Eco |
| Key Evenness | 0 to 100 % | Evens out loudness between neighbouring keys. 0 is the piano as fitted |

**Presets:** Concert Grand, Close Studio, Felt & Wood, Recital Hall, Bright Pop, Wide Nocturne. If you already use a reverb, start with Close Studio, which has no hall.

**MIDI:** notes 21–108 on any channel, CC64 sustain (continuous), CC66 sostenuto, CC67 una corda, CC120 all sound off, CC121 reset controllers, CC123 all notes off.

## CPU use

Share of the time available per 128-frame block on one Raspberry Pi 5 core at 48 kHz, with the hall on and Zynthian's default `powersave` governor. Averages are from one run. The last column is the slowest single block across several runs, because the clock speed varies.

| Quality | 8-note chords, average | Pedal down, 12 notes/s at mixed velocities, average | Slowest block seen |
|---|---|---|---|
| Eco | 7 % | 9 % | 39 % |
| Balanced | 13 % | 19 % | 54 % |
| Full (default) | 33 % | 42 % | 71 % |

If other instruments or effects run at the same time and you hear crackles, set Quality to Balanced.

To measure your own machine: `./build/host build/open-grand.lv2 time 128`

## Differences from upstream

- **Tuning:** the original piano sits near A4 = 442.4 Hz. This port plays at 440 Hz, so it is in tune with other instruments. The stretch tuning between keys is unchanged.
- **Velocity:** upstream switches between five separately fitted hammer layers. This port shapes each strike so that its spectrum moves gradually from one layer to the next. At Full quality it also mixes both layers near a changeover. Eco and Balanced do not, so small steps remain there.
- **Evenness:** at the same velocity, about 15 pairs of neighbouring keys in the fitted piano differ by more than 3 dB. This port corrects 80 % of each key's deviation by default.
- **Repaired keys:** some keys do not match their neighbours in the fitted piano. F#5, C#4, A3, F#3, C#3, D#3, E3 and D#6 swell in instead of being struck, D4 and D#4 die away too fast, and F5 is dull next to a bright G5. From F6 up, and on A#5 and C#6, the overtones step between dull and bright every few keys. `tools/repair.py` corrects these and leaves the other keys as fitted.
- **Pedal:** upstream treats anything above half as fully down, and a damped note cannot be caught again. Here the dampers lift gradually between about CC64 = 32 and 83, and lifting them frees notes that are still sounding.
- **Repeated notes:** upstream fades out the old note. Here the last strike keeps ringing, somewhat reduced, under the new one.
- **Sympathetic strings:** four partials per string instead of one, and a stronger exchange by default.
- **ARM:** upstream's native plugin uses scalar code on ARM. This one uses NEON.
- **Compiler:** upstream's native engine builds with Clang and MSVC. This one also builds with GCC.
- **Wrapper:** the JUCE plugin and its editor are replaced by a small LV2 wrapper with the same MIDI, pedal and limiter behaviour.

With these extensions switched off, the engine's output matches upstream's reference solver to within 0.00001 of full scale. The `parity` test checks this.

## Development

| Path | Contents |
|---|---|
| `src/` | LV2 wrapper, NEON vector type, plugin description and presets |
| `zyngui/` | The Zynthian screen (`zyngui:widget`) and its help page |
| `package/` | Entry of the [zynthian package catalog](https://github.com/zynthian/zynthian-packages) |
| `SPEC.md` | Specification: ports, pages, screen and what is open |
| `tools/bundle_check.py` | Validates the bundle and the package script (needs python3-lilv) |
| `tools/package_pr.py` | Sends `package/` to the zynthian package catalog as a pull request |
| `test/host.cpp` | Small LV2 host with tests, timing and a WAV demo |
| `tools/gen.py` | Runs upstream's adapter, fixes its output for GCC and adds this port's extensions |
| `tools/repair.py` | Repairs uneven keys: makes `src/lune.bin` from upstream's file (needs numpy) |
| `tools/spectrum.py` | Measures the hammer layers into `src/envelope.h` (needs numpy, only if `lune.bin` changes) |
| `vendor/open_grand/` | Unmodified upstream files, with the commit in `UPSTREAM.txt` |

```bash
ctest --test-dir build -j2                       # engine parity and plugin tests
mkdir -p demo
./build/host build/open-grand.lv2 demo demo      # renders a WAV at each quality level
```

### Releases and the Zynthian package

GitHub Actions builds and tests every push for arm64 and x86_64, in the Debian release of ZynthianOS. The default branch is published as the `latest` prerelease and each `vX.Y.Z` tag as a release. To publish a version:

1. Set it in `CMakeLists.txt`, and `lv2:minorVersion` and `lv2:microVersion` in `src/open_grand.ttl` (Y and Z). Commit and push.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`, and wait for the release.
3. `tools/package_pr.py --dry-run` updates `package/` and shows what would change in the catalog. Without `--dry-run` it sends the pull request (needs the GitHub CLI, `gh`). Commit `package/` here too.

## Credits and licence

The code is under the [MIT licence](LICENSE), like Open Grand itself.

The fitted parameters, in `lune.bin` and the room geometry, are adapted by Open Grand, and for the repaired keys changed here, from two sources under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/):

- [The bitKlavier Grand](https://bitklavier.com/the-bitklavier-grand/), Princeton University: piano calibration
- [Open Database of Spatial Room Impulse Responses](https://doi.org/10.5281/zenodo.4116247), Detmold University of Music: concert hall

This port changes the tuning, key loudness, strike spectrum and resonance, as described above. The piano picture comes from Open Grand (MIT). Full credits are in [`NOTICE.txt`](vendor/open_grand/NOTICE.txt). Keep that file with any copy of the plugin.
