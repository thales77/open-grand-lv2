#include "Lune.inc"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <memory>
#include <vector>

namespace {
constexpr int kSampleRate = 48000;
constexpr int kBlockSize = 64;
constexpr double kBudgetUs = 1e6 * double(kBlockSize) / double(kSampleRate); // 1333.333 us

// Deterministic 16-note and 32-note rich fortissimo piano chords across the keyboard.
constexpr int kChord16[16] = {
    24, 31, 36, 40, 43, 48, 52, 55,
    59, 60, 64, 67, 71, 74, 79, 84
};
constexpr int kChord32[32] = {
    21, 24, 28, 31, 33, 36, 40, 43,
    45, 48, 50, 52, 55, 57, 59, 60,
    62, 64, 67, 69, 71, 72, 74, 76,
    79, 81, 83, 84, 88, 91, 96, 100
};

struct Result {
    double avgUs = 0.0;
    double p99Us = 0.0;
    double maxUs = 0.0;
    double avgPct = 0.0;
    double p99Pct = 0.0;
    float peak = 0.0f;
    double rms = 0.0;
    bool allFinite = true;
};

Result runScenario(const std::vector<unsigned char>& modelBytes, int mode, const int* notes, int noteCount) {
    auto p = std::make_unique<Lune>();
    std::memcpy(p->params(), modelBytes.data(), p->parameterBytes());
    p->init(kSampleRate);
    p->setCpuMode(mode);
    p->space(1);
    // Room = 100%: wet = min(1, 1/0.38) = 1.0, echo = (1 - 0.38) * 0.45 = 0.279
    p->controls(0.0f, 1.0f, 0.279f, 0);
    // Sustain pedal down (CC64 = 127)
    p->event(3, 64, 1.0f);

    // Total render length: 2250 blocks = 3.0 seconds at 48 kHz / 64 samples.
    // Notes attack in rapid rolled groups over the first ~100 blocks, sustain with
    // pedal down, keys release at block 1500, pedal lifts at block 1875 for active release.
    constexpr int kBlocks = 2250;
    constexpr int kKeyReleaseBlock = 1500;
    constexpr int kPedalReleaseBlock = 1875;

    std::vector<double> blockUs;
    blockUs.reserve(kBlocks);

    double sumSq = 0.0;
    long long totalSamples = 0;
    Result res;

    for (int b = 0; b < kBlocks; ++b) {
        // Trigger chord notes deterministically, fortissimo (115..127)
        for (int i = 0; i < noteCount; ++i) {
            if (b == i * 2) {
                float vel = float(115 + ((i * 7) % 13));
                p->event(4, notes[i], vel);
            }
        }
        // Release keys while keeping sustain pedal active, then lift pedal
        if (b == kKeyReleaseBlock) {
            for (int i = 0; i < noteCount; ++i)
                p->event(2, notes[i], 0.0f);
        }
        if (b == kPedalReleaseBlock) {
            p->event(3, 64, 0.0f);
        }

        const auto t0 = std::chrono::steady_clock::now();
        const float* audio = p->render(kBlockSize);
        const auto t1 = std::chrono::steady_clock::now();

        const double us = std::chrono::duration<double, std::micro>(t1 - t0).count();
        blockUs.push_back(us);

        for (int i = 0; i < kBlockSize * 2; ++i) {
            const float s = audio[i];
            if (!std::isfinite(s)) res.allFinite = false;
            const float a = std::fabs(s);
            if (a > res.peak) res.peak = a;
            sumSq += double(s) * double(s);
        }
        totalSamples += kBlockSize * 2;
    }

    std::sort(blockUs.begin(), blockUs.end());
    double sumUs = 0.0;
    for (double u : blockUs) sumUs += u;

    res.avgUs = sumUs / double(blockUs.size());
    const size_t p99Idx = std::min(blockUs.size() - 1, static_cast<size_t>(std::ceil(blockUs.size() * 0.99)) - 1);
    res.p99Us = blockUs[p99Idx];
    res.maxUs = blockUs.back();
    res.avgPct = 100.0 * res.avgUs / kBudgetUs;
    res.p99Pct = 100.0 * res.p99Us / kBudgetUs;
    res.rms = totalSamples > 0 ? std::sqrt(sumSq / double(totalSamples)) : 0.0;
    return res;
}

const char* modeName(int mode) {
    switch (mode) {
        case 0: return "Eco";
        case 1: return "Balanced";
        case 2: return "Full";
        default: return "Unknown";
    }
}
} // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::fprintf(stderr, "Usage: %s <path/to/lune.bin>\n", argv[0]);
        return 1;
    }

    auto probe = std::make_unique<Lune>();
    const size_t bytes = static_cast<size_t>(probe->parameterBytes());
    std::vector<unsigned char> modelBytes(bytes);

    std::FILE* f = std::fopen(argv[1], "rb");
    if (!f) {
        std::fprintf(stderr, "Failed to open %s\n", argv[1]);
        return 2;
    }
    if (std::fread(modelBytes.data(), 1, bytes, f) != bytes) {
        std::fclose(f);
        std::fprintf(stderr, "Failed to read %zu bytes from %s\n", bytes, argv[1]);
        return 2;
    }
    std::fclose(f);

    std::printf("Open Grand Bench | %d Hz | %d-sample block (%.1f us RT budget) | Room=100%% | CC64=127 | ff chords\n",
                kSampleRate, kBlockSize, kBudgetUs);
    std::printf("%-9s %-10s %10s %10s %10s %8s %8s %9s %10s %7s\n",
                "Mode", "Chord", "avg(us)", "p99(us)", "max(us)", "avg%", "p99%", "peak", "rms", "finite");
    std::printf("----------------------------------------------------------------------------------------------------\n");

    int exitCode = 0;
    for (int mode : {2, 1, 0}) {
        for (int chord : {16, 32}) {
            const int* notes = (chord == 16) ? kChord16 : kChord32;
            const Result r = runScenario(modelBytes, mode, notes, chord);
            const char* label = (chord == 16) ? "16-note" : "32-note";
            std::printf("%-9s %-10s %10.2f %10.2f %10.2f %7.2f%% %7.2f%% %9.5f %10.6f %7s\n",
                        modeName(mode), label,
                        r.avgUs, r.p99Us, r.maxUs,
                        r.avgPct, r.p99Pct,
                        r.peak, r.rms,
                        r.allFinite ? "OK" : "FAIL");
            if (!r.allFinite || r.peak <= 0.0f) {
                exitCode = 3;
            }
        }
    }

    return exitCode;
}
