# Open Grand: specification

Living document, as used by the zynthian-lv2-plugin skill (zynthian-ui). The code follows it.

## Identity
- Name: Open Grand · bundle: `open-grand.lv2` · URI: `urn:open-grand-lv2:piano` (saved in snapshots: don't change)
- Maker: thales77 · license: MIT (code) and CC-BY-4.0 (fitted data) · LV2 category: `lv2:InstrumentPlugin`
- Purpose: physically modelled concert grand, port of the Lune Physical engine of Open Grand

## I/O
MIDI in, stereo out.

## Controls (LV2 input ports)
Pages are port groups, in port order. Symbols are stable API: presets, snapshots and MIDI learn use them.

| Page | Symbol | Name | Range | Default | Unit |
|---|---|---|---|---|---|
| Sound | `gain` | Output | -36 to 12 | 0 | dB |
| Sound | `tone` | Voicing | -1 to 1 | 0 | |
| Sound | `room` | Concert Room | 0 to 100 | 100 | % |
| Sound | `width` | Stereo Width | 0 to 150 | 100 | % |
| Playing | `pedal` | Sustain Depth | 0 to 100 | 10 | % |
| Playing | `touch` | Touch | Balanced, Gentle, Linear, Original | Balanced | |
| Playing | `evenness` | Key Evenness | 0 to 100 | 80 | % |
| Strings | `quality` | Quality | Eco, Balanced, Full | Full | |
| Strings | `tuning` | A4 Tuning | 415 to 466 | 440 | Hz |
| Strings | `resonance` | String Resonance | 0 to 200 | 100 | % |

## Outputs (LV2 output ports, for the widget)
Whole numbers below 2^24, about 40 updates per second. See `updateDisplay()` in `src/open_grand.cpp`.

| Symbol | Meaning |
|---|---|
| `strings_1`..`strings_22` | Four strings each, 6 bits per string: level (0-31, 2 dB steps), then 32 if struck |
| `keys_1`..`keys_4` | 22 keys each, one bit per held key |
| `pedals` | Sustain, sostenuto and soft, 7 bits each |

## Presets
Six factory presets in `src/presets.ttl`.

## Zynthian widget
A grand piano seen from above, minimal: black, one brass line for the case, a dark soundboard, ivory and ebony.
- Tabs for the three control pages, in sync with the knobs both ways. UP/DOWN keep Zynthian's default (next page).
- Struck strings turn gold, sympathetic ones pale blue. Keys turn brass while held. Pedals fill gradually.
- Fullscreen: the values of the page appear under the tabs. Drag to change, double tap for the default.
- The still parts are one smooth picture, made only when the size changes. Nothing is drawn when idle.

## Differences from the skill's defaults (on purpose)
- Not a DPF project: a small LV2 wrapper built with CMake. A rewrite would risk the engine parity tests for no gain.
- No native X11 GUI: the plugin is made for headless hosts.
- The symbol has a hyphen (`open-grand`), as released. Renaming it would orphan installed copies.

## Open
- The images in `package/Art` and `docs` are renders of the widget with simulated data: replace them with a screenshot
  of a zynthian.
- Next release: new pages, widget and x86_64 build. Set the version, tag it, then run `tools/package_pr.py`.
