// LV2 wrapper for Open Grand's Lune Physical piano. MIDI, touch, pedal, width and
// limiter behaviour follow upstream's plugin/Processor.cpp, without JUCE.
#include "Lune.inc"
#include <lv2/atom/atom.h>
#include <lv2/atom/util.h>
#include <lv2/core/lv2.h>
#include <lv2/midi/midi.h>
#include <lv2/urid/urid.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#if defined(__SSE__)
#include <xmmintrin.h>
#endif

namespace {
// Decaying resonators end in denormals, which are slow. Restored on exit.
struct FlushDenormals {
#if defined(__aarch64__)
    uint64_t old;
    FlushDenormals() {
        asm volatile("mrs %0, fpcr" : "=r"(old));
        asm volatile("msr fpcr, %0" : : "r"(old | (1ull << 24)));
    }
    ~FlushDenormals() { asm volatile("msr fpcr, %0" : : "r"(old)); }
#elif defined(__SSE__)
    unsigned old = _mm_getcsr();
    FlushDenormals() { _mm_setcsr(old | 0x8040); }
    ~FlushDenormals() { _mm_setcsr(old); }
#endif
};

enum Port { MIDI, LEFT, RIGHT, GAIN, TONE, ROOM, WIDTH, PEDAL, TOUCH, QUALITY, TUNING, RESONANCE, EVENNESS, PORTS };
// Output ports for the display, after the controls. Whole numbers below 2^24, which a float
// holds exactly: 22 with four strings of 6 bits, 4 with the held keys, 1 with the pedals.
constexpr int STRINGS = 22, KEYS = 4, DISPLAY = STRINGS + KEYS + 1;
constexpr float lowest[PORTS] = {0, 0, 0, -36, -1, 0, 0, 0, 0, 0, 415, 0, 0};
constexpr float highest[PORTS] = {0, 0, 0, 12, 1, 100, 150, 100, 3, 2, 466, 200, 100};
constexpr float initial[PORTS] = {0, 0, 0, 0, 0, 100, 100, 10, 0, 2, 440, 100, 80};

class Piano {
public:
    const LV2_Atom_Sequence* midi = nullptr;
    float *left = nullptr, *right = nullptr;
    const float* control[PORTS] = {};
    float* display[DISPLAY] = {};
    LV2_URID midiEvent = 0;

    bool load(const char* bundle, double sampleRate) {
        std::string path = std::string(bundle) + "/lune.bin";
        std::FILE* f = std::fopen(path.c_str(), "rb");
        if (!f) return false;
        bool ok = std::fread(p->params(), sizeof(Lune::Model), 1, f) == 1 && std::fgetc(f) == EOF;
        std::fclose(f);
        if (!ok) return false;
        // The fitted piano sits near A4 = 442.4 Hz. Bring it to 440 so it plays in
        // tune with other instruments. The stretch between keys is kept.
        const float retune = std::pow(2.f, -9.5f / 1200);
        auto& model = p->bank.model;
        for (auto& course : model.curve) course.freq *= retune;
        for (auto& mode : model.modes) mode.f *= retune;
        rate = std::clamp(int(sampleRate + .5), 8000, 192000);
        p->live = true;  // the extensions in tools/gen.py
        p->init(rate);
        slew = 1 - std::exp(-1.f / (.008f * rate));
        reset();
        return true;
    }

    void reset() {
        p->reset();
        std::fill(std::begin(owners), std::end(owners), 0u);
        sustain = 0;
        lastPedal = -1;
        silent = 0;
        sleeping = true;
        std::fill(std::begin(swing), std::end(swing), 0.f);
        untilDisplay = 0;
    }

    void run(uint32_t frames) {
        FlushDenormals guard;
        targetGain = std::pow(10.f, value(GAIN) / 20.f);
        targetWidth = value(WIDTH) * .01f;
        targetMix = value(ROOM) * .01f;
        p->colour = 22 * value(TONE);
        p->setCpuMode(int(value(QUALITY) + .5f));
        p->setTuning(value(TUNING) / 440.f);
        p->evenness = value(EVENNESS) * .01f;
        targetResonance = value(RESONANCE) * .01f * fullResonance;
        updatePedal();
        uint32_t pos = 0;
        if (midi) LV2_ATOM_SEQUENCE_FOREACH(midi, e) {
            if (e->body.type != midiEvent || e->body.size != 3) continue;
            const auto* m = reinterpret_cast<const uint8_t*>(e + 1);
            int type = m[0] & 0xf0;
            if (type != 0x80 && type != 0x90 && type != 0xb0) continue;
            auto at = uint32_t(std::clamp<int64_t>(e->time.frames, pos, frames));
            render(pos, at);
            pos = at;
            int k = m[1] & 127, v = m[2] & 127;
            unsigned source = 1u << (m[0] & 15);
            if (type == 0xb0) controller(k, v, source);
            else note(k, type == 0x90 ? v : 0, source);
        }
        render(pos, frames);
        untilDisplay -= int(frames);
        if (untilDisplay <= 0) {
            untilDisplay = rate / 40;
            updateDisplay();
        }
        for (int i = 0; i < DISPLAY; i++) if (display[i]) *display[i] = shown[i];
    }

private:
    std::unique_ptr<Lune> p = std::make_unique<Lune>();
    // Exchange with the undamped strings at 100 %, relative to upstream.
    static constexpr float fullResonance = 18;
    static constexpr float sympathyTop = .5f;  // brightest sympathetic string on the display
    float targetResonance = fullResonance;
    unsigned owners[128] = {};
    int rate = 48000, silent = 0;
    bool sleeping = true;
    float gain = 1, width = 1, mix = 1, slew = 0, targetGain = 1, targetWidth = 1, targetMix = 1;
    float sustain = 0, lastPedal = -1;
    float swing[88] = {}, shown[DISPLAY] = {};  // recent peak of each struck string, port values
    int untilDisplay = 0;

    float value(Port i) const {
        float x = control[i] ? *control[i] : initial[i];
        return std::isfinite(x) ? std::clamp(x, lowest[i], highest[i]) : initial[i];
    }
    void updatePedal() {
        float x = std::max(sustain, value(PEDAL) * .01f);
        if (x != lastPedal) p->event(3, 64, lastPedal = x);
    }
    // Follow the loudness of the struck strings. Only reads the engine.
    void follow(int n) {
        const float fall = std::exp(-float(n) / (.06f * rate));
        for (int k = 0; k < 88; k++) {
            float peak = 0;
            if (p->ownUsed[k]) for (int i = 0; i < n; i++) peak = std::max(peak, std::abs(p->own[k][i]));
            swing[k] = std::max(peak, swing[k] * fall);
        }
    }
    // 0 is at rest, 1 to 31 are 2 dB apart.
    static int steps(float amplitude, float top) {
        if (!(amplitude > 0)) return 0;
        return std::clamp(int(std::lround(31 + 10 * std::log10(amplitude / top))), 0, 31);
    }
    void updateDisplay() {
        const bool bed = !sleeping && p->cpuMode >= 1 && p->resonance > 0;
        for (int port = 0; port < STRINGS; port++) {
            int bits = 0;
            for (int i = 0; i < 4; i++) {
                int k = port * 4 + i, level = sleeping ? 0 : steps(swing[k], .1f), struck = level > 0;
                if (!struck && bed) {
                    float energy = p->sum(p->bed[k].x * p->bed[k].x + p->bed[k].y * p->bed[k].y);
                    level = steps(std::sqrt(energy), sympathyTop);
                }
                bits |= (level | struck << 5) << (6 * i);
            }
            shown[port] = float(bits);
        }
        for (int port = 0; port < KEYS; port++) {
            int bits = 0;
            for (int i = 0; i < 22; i++) bits |= (p->down[port * 22 + i] != 0) << i;
            shown[STRINGS + port] = float(bits);
        }
        auto seven = [](float x) { return int(std::lround(127 * std::clamp(x, 0.f, 1.f))); };
        shown[STRINGS + KEYS] = float(seven(sustain) | seven(p->hold) << 7 | seven(p->soft) << 14);
    }
    void note(int k, int v, unsigned source) {
        if (k < 21 || k > 108) return;
        auto& mask = owners[k];
        if (v) {
            mask |= source;
            int mode = int(value(TOUCH) + .5f);
            float x = (v - 1) / 126.f;
            v = int(std::lround(v - 4 * (mode == 0 ? 9 : mode == 1 ? 18 : 0) * x * (1 - x)));
            p->event(mode == 3 ? 1 : 4, k, v);
            sleeping = false;
            silent = 0;
        } else if ((mask & source) && !(mask &= ~source)) p->event(2, k, 0);
    }
    void controller(int k, int v, unsigned source) {
        switch (k) {
            case 64: sustain = v / 127.f; updatePedal(); break;
            case 66: p->event(3, 66, v >= 64); break;
            case 67: p->event(3, 67, v / 127.f); break;
            case 120: reset(); updatePedal(); break;
            case 121: sustain = 0; updatePedal(); p->event(3, 66, 0); p->event(3, 67, 0); break;
            case 123: for (int i = 21; i <= 108; i++) note(i, 0, source); break;
        }
    }
    void render(uint32_t pos, uint32_t end) {
        while (pos < end) {
            if (sleeping) {
                std::fill(left + pos, left + end, 0.f);
                std::fill(right + pos, right + end, 0.f);
                gain = targetGain; width = targetWidth; mix = targetMix;
                p->setResonance(targetResonance);
                return;
            }
            int n = int(std::min<uint32_t>(128, end - pos));
            mix += (targetMix - mix) * (1 - std::exp(-float(n) / (.025f * rate)));
            if (std::abs(targetMix - mix) < .00001f) mix = targetMix;
            float step = targetResonance - p->resonance;
            p->setResonance(std::abs(step) < .001f ? targetResonance : p->resonance + .1f * step);
            // A dry piano skips the room entirely. space(0) also clears its old tail.
            if (mix == 0 && p->concert) p->space(0);
            else if (mix > 0) p->concert = 1;
            p->wet = std::min(1.f, mix / .38f);
            p->echo = std::max(0.f, mix - .38f) * .45f;
            const float* audio = p->render(n);
            follow(n);
            float magnitude = 0;
            for (int i = 0; i < n; i++) {
                gain += (targetGain - gain) * slew;
                width += (targetWidth - width) * slew;
                float mid = .5f * (audio[2*i] + audio[2*i+1]), side = .5f * width * (audio[2*i] - audio[2*i+1]);
                float a = mid + side, c = mid - side;
                float raw = std::max(std::abs(a), std::abs(c)), g = gain;
                magnitude = std::max(magnitude, raw);
                if (gain * raw > .9f) {  // soft limiter, never above 0.985
                    float excess = gain * raw - .9f, u = excess / .085f;
                    g = (.9f + excess / std::sqrt(1 + u * u)) / raw;
                }
                left[pos + i] = a * g;
                right[pos + i] = c * g;
            }
            pos += n;
            silent = magnitude < 1e-7f ? silent + n : 0;
            if (silent > rate / 2 && !p->ringing()) sleeping = true;
        }
    }
};

LV2_Handle instantiate(const LV2_Descriptor*, double rate, const char* bundle, const LV2_Feature* const* features) {
    const LV2_URID_Map* map = nullptr;
    for (; features && *features; features++)
        if (!std::strcmp((*features)->URI, LV2_URID__map)) map = static_cast<const LV2_URID_Map*>((*features)->data);
    if (!map) return nullptr;
    try {
        auto piano = std::make_unique<Piano>();
        piano->midiEvent = map->map(map->handle, LV2_MIDI__MidiEvent);
        if (piano->load(bundle, rate)) return piano.release();
        std::fprintf(stderr, "open-grand: cannot read lune.bin in %s\n", bundle);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "open-grand: %s\n", e.what());
    }
    return nullptr;
}
void connect(LV2_Handle h, uint32_t port, void* data) {
    auto& p = *static_cast<Piano*>(h);
    if (port == MIDI) p.midi = static_cast<const LV2_Atom_Sequence*>(data);
    else if (port == LEFT) p.left = static_cast<float*>(data);
    else if (port == RIGHT) p.right = static_cast<float*>(data);
    else if (port < PORTS) p.control[port] = static_cast<const float*>(data);
    else if (port < PORTS + DISPLAY) p.display[port - PORTS] = static_cast<float*>(data);
}
void activate(LV2_Handle h) { static_cast<Piano*>(h)->reset(); }
void run(LV2_Handle h, uint32_t n) { static_cast<Piano*>(h)->run(n); }
void cleanup(LV2_Handle h) { delete static_cast<Piano*>(h); }
const LV2_Descriptor descriptor = {"urn:open-grand-lv2:piano", instantiate, connect, activate, run, nullptr, cleanup, nullptr};
} // namespace

LV2_SYMBOL_EXPORT const LV2_Descriptor* lv2_descriptor(uint32_t i) { return i ? nullptr : &descriptor; }
