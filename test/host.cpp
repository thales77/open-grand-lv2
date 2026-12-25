// Minimal LV2 host: loads the built bundle, checks behaviour, times it, renders WAVs.
#include <dlfcn.h>
#include <lv2/atom/atom.h>
#include <lv2/atom/util.h>
#include <lv2/core/lv2.h>
#include <lv2/midi/midi.h>
#include <lv2/urid/urid.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

static std::map<std::string, LV2_URID> urids;
static LV2_URID mapUri(LV2_URID_Map_Handle, const char* u) { return urids.try_emplace(u, urids.size() + 1).first->second; }
static LV2_URID_Map urid{nullptr, mapUri};
static LV2_Feature feature{LV2_URID__map, &urid};
static const LV2_Feature* features[] = {&feature, nullptr};
static const LV2_Descriptor* d;
static std::string bundle;
struct Ev { long at; int a, b, c; };
enum { GAIN, TONE, ROOM, WIDTH, PEDAL, TOUCH, QUALITY, TUNING, RESONANCE, EVENNESS, CONTROLS };

struct Host {
    LV2_Handle h;
    double rate;
    float c[CONTROLS] = {0, 0, 100, 100, 10, 0, 2, 440, 100, 80};
    float display[27];
    std::vector<float> l, r;
    std::vector<double> us;
    alignas(8) uint8_t buf[65536];
    explicit Host(double hz = 48000) : rate(hz) {
        h = d->instantiate(d, rate, bundle.c_str(), features);
        if (!h) { std::puts("instantiate failed"); std::exit(2); }
        for (int i = 0; i < CONTROLS; i++) d->connect_port(h, 3 + i, &c[i]);
        for (int i = 0; i < 27; i++) display[i] = -1, d->connect_port(h, 13 + i, &display[i]);
        d->connect_port(h, 0, buf);
        d->activate(h);
    }
    ~Host() { d->cleanup(h); }
    void play(std::vector<Ev> ev, double seconds, int block = 128) {
        std::stable_sort(ev.begin(), ev.end(), [](auto& a, auto& b) { return a.at < b.at; });
        long total = long(seconds * rate);
        l.assign(total, 9.f); r.assign(total, 9.f); us.clear();
        size_t k = 0;
        for (long t = 0; t < total;) {
            int n = int(std::min<long>(block, total - t));
            auto* s = reinterpret_cast<LV2_Atom_Sequence*>(buf);
            s->atom.type = mapUri(nullptr, LV2_ATOM__Sequence);
            s->body = {0, 0};
            s->atom.size = sizeof(s->body);
            for (; k < ev.size() && ev[k].at < t + n; k++) {
                struct { LV2_Atom_Event e; uint8_t m[8]; } x{};
                x.e.time.frames = ev[k].at - t;
                x.e.body = {3, mapUri(nullptr, LV2_MIDI__MidiEvent)};
                auto* m = reinterpret_cast<uint8_t*>(&x) + sizeof(LV2_Atom_Event);
                m[0] = ev[k].a; m[1] = ev[k].b; m[2] = ev[k].c;
                lv2_atom_sequence_append_event(s, sizeof(buf), &x.e);
            }
            d->connect_port(h, 1, &l[t]); d->connect_port(h, 2, &r[t]);
            auto a = std::chrono::steady_clock::now();
            d->run(h, n);
            us.push_back(std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - a).count());
            t += n;
        }
    }
    // Unpack the display ports, as the Zynthian widget does.
    int string(int key) const { int k = key - 21; return int(display[k / 4]) >> (6 * (k % 4)) & 63; }
    bool struck(int key) const { return string(key) & 32; }
    int level(int key) const { return string(key) & 31; }
    bool held(int key) const { int k = key - 21; return int(display[22 + k / 22]) >> (k % 22) & 1; }
    int pedal(int i) const { return int(display[26]) >> (7 * i) & 127; }
    double rms(double from, double to) const {
        double s = 0; long a = long(from * rate), b = long(to * rate);
        for (long i = a; i < b; i++) s += l[i] * l[i] + r[i] * r[i];
        return std::sqrt(s / (2 * (b - a)));
    }
    void wav(const std::string& path) const {
        std::FILE* f = std::fopen(path.c_str(), "wb");
        uint32_t n = l.size() * 4, hz = uint32_t(rate), x;
        uint16_t w;
        auto u32 = [&](uint32_t v) { x = v; std::fwrite(&x, 4, 1, f); };
        auto u16 = [&](uint16_t v) { w = v; std::fwrite(&w, 2, 1, f); };
        std::fwrite("RIFF", 4, 1, f); u32(36 + n); std::fwrite("WAVEfmt ", 8, 1, f);
        u32(16); u16(1); u16(2); u32(hz); u32(hz * 4); u16(4); u16(16); std::fwrite("data", 4, 1, f); u32(n);
        for (size_t i = 0; i < l.size(); i++) { u16(int16_t(std::lround(l[i] * 32767))); u16(int16_t(std::lround(r[i] * 32767))); }
        std::fclose(f);
    }
};
static int failures = 0;
static void check(bool ok, const char* name, double a = 0, double b = 0) {
    std::printf("%s  %-46s %.6g  %.6g\n", ok ? "ok  " : "FAIL", name, a, b);
    failures += !ok;
}
static double db(double a, double b) { return 20 * std::log10(a / b); }
// Strongest component near f, in cents from f.
static double cents(const Host& h, double f) {
    double best = -1, at = 0;
    long a = long(.1 * h.rate), n = long(.9 * h.rate);
    for (double c = -60; c <= 60; c += 2) {
        double w = 2 * M_PI * f * std::pow(2, c / 1200) / h.rate, re = 0, im = 0, cr = 1, ci = 0, kr = std::cos(w), ki = std::sin(w);
        for (long i = 0; i < n; i++) {
            double x = (h.l[a + i] + h.r[a + i]) * (.5 - .5 * std::cos(2 * M_PI * i / n));
            re += x * cr; im += x * ci;
            double t = cr * kr - ci * ki; ci = cr * ki + ci * kr; cr = t;
        }
        double p = re * re + im * im;
        if (p > best) { best = p; at = c; }
    }
    return at;
}
static int tests() {
    {
        Host h; h.play({}, .5);
        check(h.rms(0, .5) == 0, "silent without notes");
        h.play({{1000, 0x90, 60, 100}}, 1);
        double before = 0, peak = 0;
        for (long i = 0; i < 1000; i++) before = std::max<double>(before, std::fabs(h.l[i]));
        long first = 0; while (first < 48000 && std::fabs(h.l[first]) < 1e-5) first++;
        for (float x : h.l) peak = std::max<double>(peak, std::fabs(x));
        check(before == 0 && first >= 1000 && first < 1300, "note starts at its frame offset", first, before);
        check(peak > .01 && peak < 1, "note level sane", peak);
    }
    for (int q = 0; q < 3; q++) {
        double last = 0; bool up = true;
        for (int v : {10, 30, 50, 70, 90, 110, 127}) {
            Host h; h.c[QUALITY] = q; h.play({{0, 0x90, 60, v}}, .6);
            double x = h.rms(0, .6); up &= x > last; last = x;
        }
        check(up, "louder with velocity, quality", q, last);
    }
    for (int key : {33, 45, 57, 69, 81, 93}) {
        Host h; h.c[ROOM] = 0; h.play({{0, 0x90, key, 90}}, 1.1);
        double c = cents(h, 440 * std::pow(2, (key - 69) / 12.));
        check(std::fabs(c) <= (key == 69 ? 3 : 15), "in tune (key, cents)", key, c);
    }
    {
        Host a, b, c;
        for (Host* h : {&a, &b, &c}) h->c[ROOM] = 0, h->c[PEDAL] = 0;
        a.play({{0, 0x90, 60, 100}}, 2);
        b.play({{0, 0x90, 60, 100}, {24000, 0x80, 60, 0}}, 2);
        c.play({{0, 0xb0, 64, 127}, {0, 0x90, 60, 100}, {24000, 0x90, 60, 0}}, 2);
        check(db(a.rms(1, 2), b.rms(1, 2)) > 30, "damper stops the note (dB below held)", db(a.rms(1, 2), b.rms(1, 2)));
        check(std::fabs(db(a.rms(1, 2), c.rms(1, 2))) < 1, "sustain pedal keeps it ringing (dB)", db(a.rms(1, 2), c.rms(1, 2)));
        Host e; e.play({{0, 0x90, 60, 110}, {24000, 0xb0, 120, 0}}, 1);
        check(e.rms(.5, 1) == 0, "CC120 silences immediately", e.rms(.5, 1));
        Host s; s.play({{0, 0x90, 60, 110}, {24000, 0xb0, 123, 0}}, 40, 1024);
        check(s.rms(39, 40) == 0, "goes fully to sleep after release", s.rms(39, 40));
    }
    {
        std::vector<Ev> ev;
        for (int i = 0; i < 40; i++) ev.push_back({i * 1777L, 0x90, 30 + (i * 7) % 60, 40 + (i * 13) % 80});
        Host a, b; a.play(ev, 2, 128); b.play(ev, 2, 1024);
        double e = 0, p = 0;
        for (size_t i = 0; i < a.l.size(); i++) { e += std::pow(a.l[i] - b.l[i], 2); p += std::pow(a.l[i], 2); }
        check(std::sqrt(e / p) < 1e-3, "same sound at block 128 and 1024", std::sqrt(e / p));
    }
    {
        auto dry = [](std::vector<Ev> ev, double from, double to, float resonance = 100, float tuning = 440) {
            Host h; h.c[ROOM] = 0; h.c[PEDAL] = 0; h.c[RESONANCE] = resonance; h.c[TUNING] = tuning;
            h.play(ev, to);
            return h.rms(from, to);
        };
        const Ev on{0, 0x90, 48, 90}, off{24000, 0x80, 48, 0};
        double held = dry({on}, 1.5, 2);
        double caught = db(dry({on, off, {24000 + 2880, 0xb0, 64, 127}}, 1.5, 2), held);
        check(caught > -18 && caught < -5, "pedal catches a note 60 ms after release (dB)", caught);
        double last = -200, biggest = 0; bool up = true;
        for (int cc = 0; cc <= 127; cc += 4) {
            double x = std::max(-60., db(dry({{0, 0xb0, 64, cc}, on, off}, .8, 1), dry({on}, .8, 1)));
            up &= x >= last - .1;
            if (last > -200) biggest = std::max(biggest, x - last);
            last = x;
        }
        check(up && biggest < 12 && last > -.5, "half pedal is gradual (biggest step, full)", biggest, last);
        std::vector<Ev> soft{{0, 0xb0, 64, 127}, {0, 0x90, 60, 100}, {28800, 0x90, 60, 40}};
        double ring = db(dry(soft, .7, 1.2), dry({soft[0], soft[1]}, .7, 1.2));
        check(ring > -6 && ring < 1, "soft repeat keeps the loud note ringing (dB)", ring);
        // A softly held C3 should answer a short, loud C4. Compare with the note alone.
        double r[3]; int n = 0;
        for (float amount : {0.f, 100.f, 200.f}) {
            Host a, b;
            for (Host* h : {&a, &b}) h->c[ROOM] = 0, h->c[PEDAL] = 0, h->c[RESONANCE] = amount;
            a.play({{0, 0x90, 48, 1}, {9600, 0x90, 60, 110}, {19200, 0x80, 60, 0}}, 1.7);
            b.play({{0, 0x90, 48, 1}}, 1.7);
            double strike = a.rms(.2, .4);
            for (size_t i = 0; i < a.l.size(); i++) a.l[i] -= b.l[i], a.r[i] -= b.r[i];
            r[n++] = std::max(-120., db(a.rms(1.2, 1.7), strike));
        }
        check(r[0] < -100 && r[1] > -52 && r[1] < -40 && r[2] > r[1] + 4, "held strings answer other notes (dB)", r[1], r[2]);
        for (float hz : {415.f, 466.f}) {
            Host h; h.c[ROOM] = 0; h.c[TUNING] = hz; h.play({{0, 0x90, 69, 90}}, 1.1);
            check(std::fabs(cents(h, hz)) <= 3, "follows the tuning control (Hz, cents)", hz, cents(h, hz));
        }
    }
    {
        // Tone should not jump where one hammer layer hands over to the next. The layers
        // are separate fits: version 0.1 averages 250 to 280 cents here and 0.2 about 170.
        // Only Full mixes neighbouring layers, which nearly removes the steps.
        for (int q : {1, 2}) {
        double total = 0;
        for (int key : {40, 60, 72}) for (int v : {31, 56, 79, 103}) {
            double c[2];
            for (int i = 0; i < 2; i++) {
                Host h; h.c[ROOM] = 0; h.c[TOUCH] = 2; h.c[QUALITY] = q; h.play({{0, 0x90, key, v + i}}, .3);
                double slope = 0, power = 0;  // rms of the derivative over rms: a brightness measure
                for (size_t n = 1; n < h.l.size(); n++) { slope += std::pow(h.l[n] - h.l[n - 1], 2); power += h.l[n] * h.l[n]; }
                c[i] = std::sqrt(slope / power);
            }
            total += std::fabs(1200 * std::log2(c[1] / c[0])) / 12;
        }
        check(total < (q == 2 ? 60 : 190), "small brightness steps between layers (quality, cents)", q, total);
        }
    }
    {
        // Neighbouring keys should be about equally loud, unless evenness is turned down.
        int uneven[2]; double worst = 0;
        for (int on = 0; on < 2; on++) {
            Host h; h.c[ROOM] = 0; h.c[TOUCH] = 2; h.c[EVENNESS] = on ? 80 : 0;
            std::vector<Ev> ev;
            for (int i = 0; i < 88; i++) ev.push_back({i * 19200L, 0xb0, 120, 0}), ev.push_back({i * 19200L, 0x90, 21 + i, 60});
            h.play(ev, 88 * .4);
            uneven[on] = 0;
            for (int i = 1; i < 88; i++) {
                double step = std::fabs(db(h.rms(i * .4 + .012, i * .4 + .28), h.rms(i * .4 - .388, i * .4 - .12)));
                uneven[on] += step > 3;
                if (on) worst = std::max(worst, step);
            }
        }
        check(uneven[0] > 5 && uneven[1] == 0, "even keyboard (steps over 3 dB without, worst dB)", uneven[0], worst);
    }
    {
        Host h; h.c[ROOM] = 0; h.c[PEDAL] = 0;
        h.play({}, .1);
        bool still = true;
        for (float x : h.display) still &= x == 0;
        check(still, "display: at rest");
        h.play({{0, 0x90, 48, 100}, {0, 0x90, 108, 100}}, .2);
        int others = 0, lit = 0;
        for (int k = 21; k <= 108; k++) others += h.held(k), lit += h.struck(k);
        check(h.held(48) && h.held(108) && others == 2 && h.struck(48) && h.struck(108) && lit == 2, "display: keys and struck strings", others, lit);
        int loud = h.level(48);
        h.play({}, 2);
        check(h.level(48) < loud && h.level(48) > 0, "display: a held note fades", loud, h.level(48));
        int answering = 0;
        for (int k = 21; k <= 91; k++) answering += !h.struck(k) && h.level(k) > 12;
        check(answering == 0, "display: damped strings stay dark", answering);
        h.play({{0, 0xb0, 64, 64}, {0, 0xb0, 67, 127}, {0, 0xb0, 66, 127}, {0, 0x80, 48, 0}, {0, 0x80, 108, 0}}, .1);
        check(h.pedal(0) == 64 && h.pedal(1) == 127 && h.pedal(2) == 127 && !h.held(48), "display: pedals", h.pedal(0), h.pedal(2));
        h.play({{0, 0xb0, 64, 127}, {0, 0x90, 48, 110}}, 1);
        answering = 0;
        for (int k = 21; k <= 108; k++) answering += !h.struck(k) && h.level(k) > 12;
        check(answering > 5, "display: undamped strings answer", answering);
        h.play({{0, 0xb0, 120, 0}}, .1);
        lit = 0;
        for (int k = 21; k <= 108; k++) lit += h.level(k);
        check(lit == 0, "display: dark after CC120", lit);
        Host quiet, bare; quiet.play({{0, 0x90, 60, 90}}, 1);
        for (int i = 0; i < 27; i++) d->connect_port(bare.h, 13 + i, nullptr);
        bare.play({{0, 0x90, 60, 90}}, 1);
        check(quiet.l == bare.l && quiet.r == bare.r, "same sound without the display ports");
    }
    for (double hz : {44100., 96000.}) {
        Host h(hz); h.c[ROOM] = 0; h.play({{0, 0x90, 69, 90}}, 1.1);
        check(std::fabs(cents(h, 440)) <= 3, "in tune at rate", hz, cents(h, 440));
    }
    {
        // Every key, junk MIDI, and controls jumping about, including out-of-range values.
        Host h; std::srand(1); bool ok = true; float peak = 0;
        for (int s = 0; s < 30; s++) {
            std::vector<Ev> ev;
            for (int i = 0; i < 60; i++) ev.push_back({std::rand() % 12000, 0x80 + std::rand() % 128, std::rand() % 256, std::rand() % 256});
            for (int i = 0; i < 40; i++) ev.push_back({std::rand() % 12000, 0x90, 21 + std::rand() % 88, 127});
            for (float& c : h.c) c = std::rand() % 9 ? float(std::rand() % 300 - 100) / 10 : NAN;
            h.play(ev, .25, 1 + std::rand() % 300);
            for (size_t i = 0; i < h.l.size(); i++) for (float x : {h.l[i], h.r[i]}) { ok &= std::isfinite(x); peak = std::max(peak, std::fabs(x)); }
        }
        check(ok && peak < 1, "stress: finite and limited", peak);
    }
    std::printf("%d failures\n", failures);
    return failures != 0;
}
static void timing(int block) {
    std::printf("budget %.0f us per %d frames\n%-9s %-34s %8s %8s %8s\n", block / .048, block, "quality", "scene", "avg %", "p99 %", "max %");
    for (int q = 2; q >= 0; q--) for (int scene = 0; scene < 4; scene++) {
        std::vector<Ev> ev;
        const char* name[] = {"8-note chords, 1/s, no pedal", "pedal down, 12 notes/s for 5 s", "32-note ff cluster, pedal down", "pedal down, 12/s, any velocity"};
        if (scene == 0) for (int b = 0; b < 5; b++) for (int k : {36, 43, 48, 52, 60, 64, 67, 72}) { ev.push_back({b * 48000L, 0x90, k, 90}); ev.push_back({b * 48000L + 40000, 0x80, k, 0}); }
        if (scene == 1) { ev.push_back({0, 0xb0, 64, 127}); for (int i = 0; i < 60; i++) { ev.push_back({i * 4000L, 0x90, 28 + (i * 5) % 61, 80}); ev.push_back({i * 4000L + 3000, 0x80, 28 + (i * 5) % 61, 0}); } }
        if (scene == 2) { ev.push_back({0, 0xb0, 64, 127}); for (int i = 0; i < 32; i++) ev.push_back({100, 0x90, 24 + i * 2, 120}); }
        if (scene == 3) { ev.push_back({0, 0xb0, 64, 127}); for (int i = 0; i < 60; i++) ev.push_back({i * 4000L, 0x90, 28 + (i * 5) % 61, 20 + (i * 37) % 100}); }
        Host h; h.c[QUALITY] = q; h.play(ev, 5, block);
        auto u = h.us; std::sort(u.begin(), u.end());
        double s = 0; for (double x : u) s += x;
        double k = 100 / (block / .048);
        std::printf("%-9s %-34s %8.1f %8.1f %8.1f\n", (const char*[]){"Eco", "Balanced", "Full"}[q], name[scene], k * s / u.size(), k * u[size_t(u.size() * .99)], k * u.back());
    }
}
// C major arpeggio with pedal, then chords at three dynamics, then a repeated low octave.
static void demo(const std::string& out) {
    std::vector<Ev> ev; long t = 4800;
    auto play = [&](int k, int v, long len) { ev.push_back({t, 0x90, k, v}); ev.push_back({t + len, 0x80, k, 0}); };
    ev.push_back({t, 0xb0, 64, 127});
    for (int k : {36, 48, 55, 60, 64, 67, 72, 76, 79, 84}) { play(k, 62 + k / 4, 12000); t += 10000; }
    t += 70000; ev.push_back({t, 0xb0, 64, 0}); t += 12000;
    for (int v : {35, 75, 118}) { for (int k : {41, 53, 57, 60, 65}) play(k, v, 40000); t += 60000; }
    for (int i = 0; i < 4; i++) { play(33, 100, 14000); play(45, 100, 14000); t += 18000; }
    const char* q[] = {"eco", "balanced", "full"};
    for (int i = 0; i < 3; i++) { Host h; h.c[QUALITY] = i; h.play(ev, t / 48000. + 3);
        float peak = 0; for (float x : h.l) peak = std::max(peak, std::fabs(x));
        std::printf("%s peak %.1f dBFS, rms %.1f dBFS\n", q[i], db(peak, 1), db(h.rms(0, t / 48000.), 1)); h.wav(out + "/open-grand-" + q[i] + ".wav"); }
}
// render <events.txt> <out.f32 or out.wav> <seconds> [control=value ...]
// Each event line is: milliseconds status data1 data2
static int renderFile(int argc, char** argv) {
    if (argc < 6) return 1;
    static const char* names[] = {"gain", "tone", "room", "width", "pedal", "touch", "quality", "tuning", "resonance", "evenness"};
    std::vector<Ev> ev;
    std::FILE* f = std::fopen(argv[3], "r");
    if (!f) return 1;
    double ms; int a, b, c;
    while (std::fscanf(f, "%lf %d %d %d", &ms, &a, &b, &c) == 4) ev.push_back({std::lround(ms * 48), a, b, c});
    std::fclose(f);
    Host h;
    for (int i = 6; i < argc; i++) for (int j = 0; j < CONTROLS; j++) {
        size_t n = std::strlen(names[j]);
        if (!std::strncmp(argv[i], names[j], n) && argv[i][n] == '=') h.c[j] = float(std::atof(argv[i] + n + 1));
    }
    h.play(ev, std::atof(argv[5]));
    std::string out = argv[4];
    if (out.ends_with(".wav")) { h.wav(out); return 0; }
    f = std::fopen(out.c_str(), "wb");
    for (size_t i = 0; i < h.l.size(); i++) { std::fwrite(&h.l[i], 4, 1, f); std::fwrite(&h.r[i], 4, 1, f); }
    return std::fclose(f);
}
// watch <events.txt> <seconds>: print the display ports 30 times a second.
static int watch(int argc, char** argv) {
    if (argc < 5) return 1;
    std::vector<Ev> ev;
    std::FILE* f = std::fopen(argv[3], "r");
    if (!f) return 1;
    double ms; int a, b, c;
    while (std::fscanf(f, "%lf %d %d %d", &ms, &a, &b, &c) == 4) ev.push_back({std::lround(ms * 48), a, b, c});
    std::fclose(f);
    Host h;
    for (int i = 0; i < std::atof(argv[4]) * 30; i++) {
        std::vector<Ev> now;
        for (auto e : ev) if (e.at >= i * 1600L && e.at < (i + 1) * 1600L) now.push_back({e.at - i * 1600L, e.a, e.b, e.c});
        h.play(now, 1600 / 48000.);
        for (float x : h.display) std::printf("%.0f ", x);
        std::puts("");
    }
    return 0;
}
int main(int argc, char** argv) {
    if (argc < 3) return 1;
    bundle = argv[1];
    void* so = dlopen((bundle + "/open_grand.so").c_str(), RTLD_NOW);
    if (!so) { std::puts(dlerror()); return 1; }
    d = reinterpret_cast<LV2_Descriptor_Function>(dlsym(so, "lv2_descriptor"))(0);
    std::string mode = argv[2];
    if (mode == "test") return tests();
    if (mode == "render") return renderFile(argc, argv);
    if (mode == "watch") return watch(argc, argv);
    if (mode == "time") timing(argc > 3 ? std::atoi(argv[3]) : 128);
    if (mode == "demo") demo(argc > 3 ? argv[3] : ".");
}
