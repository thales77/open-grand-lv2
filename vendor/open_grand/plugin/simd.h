#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>

#if defined(_MSC_VER)
#define LUNE_FORCE_INLINE __forceinline
#define LUNE_ALIGN16 __declspec(align(16))
#define LUNE_ALIGN32 __declspec(align(32))
#else
#define LUNE_FORCE_INLINE inline __attribute__((always_inline))
#define LUNE_ALIGN16 alignas(16)
#define LUNE_ALIGN32 alignas(32)
#endif

#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__) || defined(_M_IX86)
#include <immintrin.h>
#define LUNE_X86_SIMD 1
#endif

#if defined(__AVX2__)
#define LUNE_HAS_AVX2 1
#else
#define LUNE_HAS_AVX2 0
#endif

namespace lune_simd {

struct LUNE_ALIGN16 Vec4 {
#if defined(LUNE_X86_SIMD)
    __m128 v;

    LUNE_FORCE_INLINE Vec4() = default;
    LUNE_FORCE_INLINE Vec4(__m128 x) : v(x) {}
    LUNE_FORCE_INLINE explicit Vec4(float s) : v(_mm_set1_ps(s)) {}
    LUNE_FORCE_INLINE Vec4(float a, float b, float c, float d) : v(_mm_setr_ps(a, b, c, d)) {}

    LUNE_FORCE_INLINE static Vec4 zero() { return _mm_setzero_ps(); }
    LUNE_FORCE_INLINE static Vec4 load(const float* p) { return _mm_load_ps(p); }
    LUNE_FORCE_INLINE static Vec4 loadu(const float* p) { return _mm_loadu_ps(p); }
    LUNE_FORCE_INLINE void store(float* p) const { _mm_store_ps(p, v); }
    LUNE_FORCE_INLINE void storeu(float* p) const { _mm_storeu_ps(p, v); }

    LUNE_FORCE_INLINE float operator[](int i) const {
#if defined(_MSC_VER)
        return v.m128_f32[i];
#else
        LUNE_ALIGN16 float t[4];
        _mm_store_ps(t, v);
        return t[i];
#endif
    }
    LUNE_FORCE_INLINE float& operator[](int i) {
        return reinterpret_cast<float*>(&v)[i];
    }

    LUNE_FORCE_INLINE Vec4 operator+(Vec4 o) const { return _mm_add_ps(v, o.v); }
    LUNE_FORCE_INLINE Vec4 operator-(Vec4 o) const { return _mm_sub_ps(v, o.v); }
    LUNE_FORCE_INLINE Vec4 operator*(Vec4 o) const { return _mm_mul_ps(v, o.v); }
    LUNE_FORCE_INLINE Vec4 operator*(float s) const { return _mm_mul_ps(v, _mm_set1_ps(s)); }
    LUNE_FORCE_INLINE Vec4& operator+=(Vec4 o) { v = _mm_add_ps(v, o.v); return *this; }
    LUNE_FORCE_INLINE Vec4& operator-=(Vec4 o) { v = _mm_sub_ps(v, o.v); return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(Vec4 o) { v = _mm_mul_ps(v, o.v); return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(float s) { v = _mm_mul_ps(v, _mm_set1_ps(s)); return *this; }
#else
    float v[4];

    LUNE_FORCE_INLINE Vec4() = default;
    LUNE_FORCE_INLINE explicit Vec4(float s) { v[0]=v[1]=v[2]=v[3]=s; }
    LUNE_FORCE_INLINE Vec4(float a, float b, float c, float d) { v[0]=a; v[1]=b; v[2]=c; v[3]=d; }

    LUNE_FORCE_INLINE static Vec4 zero() { return Vec4(0.f); }
    LUNE_FORCE_INLINE static Vec4 load(const float* p) { return Vec4(p[0],p[1],p[2],p[3]); }
    LUNE_FORCE_INLINE static Vec4 loadu(const float* p) { return Vec4(p[0],p[1],p[2],p[3]); }
    LUNE_FORCE_INLINE void store(float* p) const { std::memcpy(p, v, sizeof(v)); }
    LUNE_FORCE_INLINE void storeu(float* p) const { std::memcpy(p, v, sizeof(v)); }

    LUNE_FORCE_INLINE float operator[](int i) const { return v[i]; }
    LUNE_FORCE_INLINE float& operator[](int i) { return v[i]; }

    LUNE_FORCE_INLINE Vec4 operator+(Vec4 o) const { return Vec4(v[0]+o.v[0],v[1]+o.v[1],v[2]+o.v[2],v[3]+o.v[3]); }
    LUNE_FORCE_INLINE Vec4 operator-(Vec4 o) const { return Vec4(v[0]-o.v[0],v[1]-o.v[1],v[2]-o.v[2],v[3]-o.v[3]); }
    LUNE_FORCE_INLINE Vec4 operator*(Vec4 o) const { return Vec4(v[0]*o.v[0],v[1]*o.v[1],v[2]*o.v[2],v[3]*o.v[3]); }
    LUNE_FORCE_INLINE Vec4 operator*(float s) const { return Vec4(v[0]*s,v[1]*s,v[2]*s,v[3]*s); }
    LUNE_FORCE_INLINE Vec4& operator+=(Vec4 o) { for(int i=0;i<4;i++) v[i]+=o.v[i]; return *this; }
    LUNE_FORCE_INLINE Vec4& operator-=(Vec4 o) { for(int i=0;i<4;i++) v[i]-=o.v[i]; return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(Vec4 o) { for(int i=0;i<4;i++) v[i]*=o.v[i]; return *this; }
    LUNE_FORCE_INLINE Vec4& operator*=(float s) { for(int i=0;i<4;i++) v[i]*=s; return *this; }
#endif
};

LUNE_FORCE_INLINE Vec4 operator*(float s, Vec4 a) { return a * s; }
LUNE_FORCE_INLINE Vec4 operator+(Vec4 a, float s) { return a + Vec4(s); }
LUNE_FORCE_INLINE Vec4 operator-(Vec4 a, float s) { return a - Vec4(s); }

LUNE_FORCE_INLINE float sum(Vec4 a) {
#if defined(LUNE_X86_SIMD)
    __m128 shuf = _mm_movehl_ps(a.v, a.v);
    __m128 s = _mm_add_ps(a.v, shuf);
    __m128 shuf2 = _mm_shuffle_ps(s, s, _MM_SHUFFLE(1, 1, 1, 1));
    return _mm_cvtss_f32(_mm_add_ss(s, shuf2));
#else
    return (a.v[0] + a.v[2]) + (a.v[1] + a.v[3]);
#endif
}

LUNE_FORCE_INLINE float max_abs(Vec4 a) {
#if defined(LUNE_X86_SIMD)
    __m128 mask = _mm_castsi128_ps(_mm_set1_epi32(0x7fffffff));
    __m128 m = _mm_and_ps(a.v, mask);
    m = _mm_max_ps(m, _mm_movehl_ps(m, m));
    m = _mm_max_ss(m, _mm_shuffle_ps(m, m, _MM_SHUFFLE(1, 1, 1, 1)));
    return _mm_cvtss_f32(m);
#else
    float m = 0.f;
    for (int i = 0; i < 4; ++i) {
        float x = std::fabs(a[i]);
        if (x > m) m = x;
    }
    return m;
#endif
}

#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
struct LUNE_ALIGN32 Vec8 {
    __m256 v;

    LUNE_FORCE_INLINE Vec8() = default;
    LUNE_FORCE_INLINE Vec8(__m256 x) : v(x) {}
    LUNE_FORCE_INLINE explicit Vec8(float s) : v(_mm256_set1_ps(s)) {}
    LUNE_FORCE_INLINE Vec8(float a0, float a1, float a2, float a3,
                           float a4, float a5, float a6, float a7)
        : v(_mm256_setr_ps(a0, a1, a2, a3, a4, a5, a6, a7)) {}

    LUNE_FORCE_INLINE static Vec8 zero() { return _mm256_setzero_ps(); }
    LUNE_FORCE_INLINE static Vec8 load(const float* p) { return _mm256_load_ps(p); }
    LUNE_FORCE_INLINE static Vec8 loadu(const float* p) { return _mm256_loadu_ps(p); }
    LUNE_FORCE_INLINE void store(float* p) const { _mm256_store_ps(p, v); }
    LUNE_FORCE_INLINE void storeu(float* p) const { _mm256_storeu_ps(p, v); }

    LUNE_FORCE_INLINE float operator[](int i) const {
#if defined(_MSC_VER)
        return v.m256_f32[i];
#else
        LUNE_ALIGN32 float t[8];
        _mm256_store_ps(t, v);
        return t[i];
#endif
    }
    LUNE_FORCE_INLINE float& operator[](int i) {
        return reinterpret_cast<float*>(&v)[i];
    }

    LUNE_FORCE_INLINE Vec8 operator+(Vec8 o) const { return _mm256_add_ps(v, o.v); }
    LUNE_FORCE_INLINE Vec8 operator-(Vec8 o) const { return _mm256_sub_ps(v, o.v); }
    LUNE_FORCE_INLINE Vec8 operator*(Vec8 o) const { return _mm256_mul_ps(v, o.v); }
    LUNE_FORCE_INLINE Vec8 operator*(float s) const { return _mm256_mul_ps(v, _mm256_set1_ps(s)); }
    LUNE_FORCE_INLINE Vec8& operator+=(Vec8 o) { v = _mm256_add_ps(v, o.v); return *this; }
    LUNE_FORCE_INLINE Vec8& operator-=(Vec8 o) { v = _mm256_sub_ps(v, o.v); return *this; }
    LUNE_FORCE_INLINE Vec8& operator*=(Vec8 o) { v = _mm256_mul_ps(v, o.v); return *this; }
    LUNE_FORCE_INLINE Vec8& operator*=(float s) { v = _mm256_mul_ps(v, _mm256_set1_ps(s)); return *this; }

    LUNE_FORCE_INLINE void zero_hi4() {
        const __m256 mask = _mm256_castsi256_ps(_mm256_setr_epi32(-1, -1, -1, -1, 0, 0, 0, 0));
        v = _mm256_and_ps(v, mask);
    }
};

LUNE_FORCE_INLINE Vec8 operator*(float s, Vec8 a) { return a * s; }
LUNE_FORCE_INLINE Vec8 operator+(Vec8 a, float s) { return a + Vec8(s); }
LUNE_FORCE_INLINE Vec8 operator-(Vec8 a, float s) { return a - Vec8(s); }

LUNE_FORCE_INLINE float sum(Vec8 a) {
    __m128 hi = _mm256_extractf128_ps(a.v, 1);
    __m128 lo = _mm256_castps256_ps128(a.v);
    __m128 s4 = _mm_add_ps(lo, hi);
    return sum(Vec4(s4));
}

LUNE_FORCE_INLINE float max_abs(Vec8 a) {
    __m256 mask = _mm256_castsi256_ps(_mm256_set1_epi32(0x7fffffff));
    __m256 ab = _mm256_and_ps(a.v, mask);
    __m128 hi = _mm256_extractf128_ps(ab, 1);
    __m128 lo = _mm256_castps256_ps128(ab);
    __m128 m = _mm_max_ps(lo, hi);
    m = _mm_max_ps(m, _mm_movehl_ps(m, m));
    m = _mm_max_ss(m, _mm_shuffle_ps(m, m, _MM_SHUFFLE(1, 1, 1, 1)));
    return _mm_cvtss_f32(m);
}
#endif

} // namespace lune_simd
