#pragma once
// Vec4 for the Open Grand solver, on GCC/Clang vector types: NEON on ARM, SSE/FMA on
// x86. It shadows upstream's simd.h because this folder is first on the include path.
#include <cmath>
#include <cstdint>
#include <cstring>
#if defined(__aarch64__)
#include <arm_neon.h>
#endif

#define LUNE_FORCE_INLINE inline __attribute__((always_inline))
#define LUNE_ALIGN16 alignas(16)

namespace lune_simd {
typedef float Lanes __attribute__((vector_size(16)));
typedef float LooseLanes __attribute__((vector_size(16), aligned(4), may_alias));

struct Vec4 {
    Lanes v;
    LUNE_FORCE_INLINE Vec4() = default;
    LUNE_FORCE_INLINE Vec4(Lanes x) : v(x) {}
    LUNE_FORCE_INLINE explicit Vec4(float s) : v{s, s, s, s} {}
    LUNE_FORCE_INLINE Vec4(float a, float b, float c, float d) : v{a, b, c, d} {}
    LUNE_FORCE_INLINE static Vec4 zero() { return Vec4(0.f); }
    LUNE_FORCE_INLINE static Vec4 load(const float* p) { return loadu(p); }
    LUNE_FORCE_INLINE static Vec4 loadu(const float* p) { return Lanes(*reinterpret_cast<const LooseLanes*>(p)); }
    LUNE_FORCE_INLINE void store(float* p) const { storeu(p); }
    LUNE_FORCE_INLINE void storeu(float* p) const { *reinterpret_cast<LooseLanes*>(p) = v; }
    LUNE_FORCE_INLINE float operator[](int i) const { return v[i]; }
    LUNE_FORCE_INLINE float& operator[](int i) { return reinterpret_cast<float*>(&v)[i]; }
    // Plain vector operators, so the compiler may fuse a*b+c into one instruction.
    LUNE_FORCE_INLINE Vec4 operator+(Vec4 o) const { return v + o.v; }
    LUNE_FORCE_INLINE Vec4 operator-(Vec4 o) const { return v - o.v; }
    LUNE_FORCE_INLINE Vec4 operator*(Vec4 o) const { return v * o.v; }
    LUNE_FORCE_INLINE Vec4 operator*(float s) const { return v * Vec4(s).v; }
    LUNE_FORCE_INLINE Vec4& operator+=(Vec4 o) { v = v + o.v; return *this; }
    LUNE_FORCE_INLINE Vec4& operator-=(Vec4 o) { v = v - o.v; return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(Vec4 o) { v = v * o.v; return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(float s) { v = v * Vec4(s).v; return *this; }
};
LUNE_FORCE_INLINE Vec4 operator*(float s, Vec4 a) { return a * s; }
LUNE_FORCE_INLINE Vec4 operator+(Vec4 a, float s) { return a + Vec4(s); }
LUNE_FORCE_INLINE Vec4 operator-(Vec4 a, float s) { return a - Vec4(s); }
#if defined(__aarch64__)
LUNE_FORCE_INLINE float sum(Vec4 a) { return vaddvq_f32(a.v); }
LUNE_FORCE_INLINE float max_abs(Vec4 a) { return vmaxvq_f32(vabsq_f32(a.v)); }
#else
LUNE_FORCE_INLINE float sum(Vec4 a) { return (a[0] + a[2]) + (a[1] + a[3]); }
LUNE_FORCE_INLINE float max_abs(Vec4 a) {
    Lanes n = -a.v, m = a.v > n ? a.v : n;
    float x = m[0] > m[1] ? m[0] : m[1], y = m[2] > m[3] ? m[2] : m[3];
    return x > y ? x : y;
}
#endif
} // namespace lune_simd
