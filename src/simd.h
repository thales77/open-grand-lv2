#pragma once
// Vec4 for the Open Grand solver. Shadows upstream's simd.h (this folder is first
// on the include path): on ARM upstream falls back to scalar code, here it is NEON.
#if defined(__aarch64__)
#include <arm_neon.h>
#include <cmath>
#include <cstdint>
#include <cstring>

#define LUNE_FORCE_INLINE inline __attribute__((always_inline))
#define LUNE_ALIGN16 alignas(16)
#define LUNE_ALIGN32 alignas(32)
#define LUNE_HAS_AVX2 0

namespace lune_simd {
struct Vec4 {
    float32x4_t v;
    LUNE_FORCE_INLINE Vec4() = default;
    LUNE_FORCE_INLINE Vec4(float32x4_t x) : v(x) {}
    LUNE_FORCE_INLINE explicit Vec4(float s) : v(vdupq_n_f32(s)) {}
    LUNE_FORCE_INLINE Vec4(float a, float b, float c, float d) : v{a, b, c, d} {}
    LUNE_FORCE_INLINE static Vec4 zero() { return vdupq_n_f32(0.f); }
    LUNE_FORCE_INLINE static Vec4 load(const float* p) { return vld1q_f32(p); }
    LUNE_FORCE_INLINE static Vec4 loadu(const float* p) { return vld1q_f32(p); }
    LUNE_FORCE_INLINE void store(float* p) const { vst1q_f32(p, v); }
    LUNE_FORCE_INLINE void storeu(float* p) const { vst1q_f32(p, v); }
    LUNE_FORCE_INLINE float operator[](int i) const { return v[i]; }
    LUNE_FORCE_INLINE float& operator[](int i) { return reinterpret_cast<float*>(&v)[i]; }
    // Plain vector operators, so the compiler may fuse a*b+c into one instruction.
    LUNE_FORCE_INLINE Vec4 operator+(Vec4 o) const { return v + o.v; }
    LUNE_FORCE_INLINE Vec4 operator-(Vec4 o) const { return v - o.v; }
    LUNE_FORCE_INLINE Vec4 operator*(Vec4 o) const { return v * o.v; }
    LUNE_FORCE_INLINE Vec4 operator*(float s) const { return v * vdupq_n_f32(s); }
    LUNE_FORCE_INLINE Vec4& operator+=(Vec4 o) { v = v + o.v; return *this; }
    LUNE_FORCE_INLINE Vec4& operator-=(Vec4 o) { v = v - o.v; return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(Vec4 o) { v = v * o.v; return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(float s) { v = v * vdupq_n_f32(s); return *this; }
};
LUNE_FORCE_INLINE Vec4 operator*(float s, Vec4 a) { return a * s; }
LUNE_FORCE_INLINE Vec4 operator+(Vec4 a, float s) { return a + Vec4(s); }
LUNE_FORCE_INLINE Vec4 operator-(Vec4 a, float s) { return a - Vec4(s); }
LUNE_FORCE_INLINE float sum(Vec4 a) { return vaddvq_f32(a.v); }
LUNE_FORCE_INLINE float max_abs(Vec4 a) { return vmaxvq_f32(vabsq_f32(a.v)); }
} // namespace lune_simd
#else
#include "../vendor/open_grand/plugin/simd.h"
#endif
