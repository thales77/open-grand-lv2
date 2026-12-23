# Open Grand LV2

A physically modelled concert grand for [Zynthian](https://zynthian.org) and other Linux LV2 hosts.

This is a port of the *Lune Physical* piano engine from [Open Grand](https://github.com/o-zhu/open_grand) by Oliver Zhu. The sound is computed as you play, from hammers, strings, dampers, sympathetic resonance and a simulated hall. There are no audio samples to load: the whole plugin is about 3 MB.

It is an independent port, not an official Open Grand release.

## Features

- Runs in real time on a Raspberry Pi 5, with NEON code for the string and room models
- Three quality levels, to trade CPU for detail
- Half-pedalling, sostenuto and una corda
- Six presets, from a dry close piano to a wide hall
- No GUI and no JUCE, so it suits headless hosts. The controls appear as normal LV2 parameters

## Install on a Zynthian

You need SSH access to the Zynthian as `root`. Save your snapshot first, because the last step restarts Zynthian.

```bash
git clone https://github.com/thales77/open-grand-lv2.git
cd open-grand-lv2
./deploy.sh                      # default host: root@zynthian.local
ssh root@zynthian.local systemctl restart zynthian
```

`deploy.sh` needs `rsync` on your computer. It copies the source to the Zynthian, builds and tests it there, installs the plugin and registers it. Then add an instrument chain and choose **Piano → Open Grand**.

To update, run `git pull` and `./deploy.sh` again, then remove and re-add the chain.

Tested on a Raspberry Pi 5 (4 GB) with ZynthianOS on Debian 13, at 48 kHz with 128-frame periods. Older Pis are untested.

## Install on other Linux systems

You need CMake 3.22 or later, a C++20 compiler, Python 3 and the LV2 headers (`lv2-dev` on Debian, `lv2` on Arch).

```bash
cmake -S . -B build
cmake --build build -j4
mkdir -p ~/.lv2
cp -r build/open-grand.lv2 ~/.lv2/
```

The build is optimised for the machine it runs on. To make a bundle for other computers, set a baseline CPU, for example `-DOPEN_GRAND_CPU=x86-64-v3`.

## Controls

| Control | Range | What it does |
|---|---|---|
| Output | -36 to +12 dB | Volume, followed by a soft limiter |
| Voicing | -1 to 1 | Soft, felt-like hammers to hard, bright ones |
| Concert Room | 0 to 100 % | Simulated hall. At 0 it is switched off and uses no CPU |
| Stereo Width | 0 to 150 % | Mono to extra wide |
| Sustain Depth | 0 to 100 % | How far the dampers are lifted when the pedal is up |
| Touch | Balanced, Gentle, Linear, Original | Velocity response |
| Quality | Eco, Balanced, Full | Number of string modes, voices and room detail |

**Presets:** Concert Grand, Close Studio, Felt & Wood, Recital Hall, Bright Pop, Wide Nocturne. If you already use a reverb, start with Close Studio, which has no hall.

**MIDI:** notes 21–108 on any channel, CC64 sustain (continuous), CC66 sostenuto, CC67 una corda, CC120 all sound off, CC121 reset controllers, CC123 all notes off.

## CPU use

Share of the time available per 128-frame block on one Raspberry Pi 5 core at 48 kHz, with the hall on. The CPU was in Zynthian's default `powersave` governor.

| Quality | 8-note chords, average | Pedal down, 12 notes/s, average | Worst block in any test |
|---|---|---|---|
| Eco | 9 % | 15 % | 40 % |
| Balanced (default) | 14 % | 29 % | 54 % |
| Full | 33 % | 54 % | 82 % |

To measure your own machine: `./build/host build/open-grand.lv2 time 128`

## Differences from upstream

- **Tuning:** the original piano sits near A4 = 442.4 Hz. This port plays at 440 Hz, so it is in tune with other instruments. The stretch tuning between keys is unchanged.
- **ARM:** upstream's native plugin uses scalar code on ARM. This one uses NEON.
- **Compiler:** upstream's native engine builds with Clang and MSVC. This one also builds with GCC.
- **Wrapper:** the JUCE plugin and its editor are replaced by a small LV2 wrapper with the same MIDI, pedal and limiter behaviour.

Before retuning, the engine's output matches upstream's reference solver to within 0.00001 of full scale. The `parity` test checks this.

## Development

| Path | Contents |
|---|---|
| `src/` | LV2 wrapper, NEON vector type, plugin description and presets |
| `test/host.cpp` | Small LV2 host with tests, timing and a WAV demo |
| `tools/gen.py` | Runs upstream's adapter and fixes its output for GCC |
| `vendor/open_grand/` | Unmodified upstream files, with the commit in `UPSTREAM.txt` |

```bash
ctest --test-dir build -j2                       # engine parity and plugin tests
mkdir -p demo
./build/host build/open-grand.lv2 demo demo      # renders a WAV at each quality level
```

## Credits and licence

The code is under the [MIT licence](LICENSE), like Open Grand itself.

The fitted parameters, in `lune.bin` and the room geometry, are adapted by Open Grand from two sources under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/):

- [The bitKlavier Grand](https://bitklavier.com/the-bitklavier-grand/), Princeton University: piano calibration
- [Open Database of Spatial Room Impulse Responses](https://doi.org/10.5281/zenodo.4116247), Detmold University of Music: concert hall

This port changes the piano's tuning at load, as described above. Full credits are in [`NOTICE.txt`](vendor/open_grand/NOTICE.txt). Keep that file with any copy of the plugin.
