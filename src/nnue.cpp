#include "nnue.h"

#include "bitboard.h"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

#ifdef __AVX2__
#include <immintrin.h>
#endif

namespace {

constexpr int InKp = 768;
constexpr int InHalfKp = 40960;
constexpr int HK_PLANES = 640;  // relative colour x {P,N,B,R,Q} x square
constexpr int H1 = NNUE_H1;
constexpr int MaxH2 = 128;
constexpr int MaxBuckets = 8;

// Quantization scales (must match tools/train_nnue.py).
constexpr int S1 = 1024;       // first layer weights are w * S1 (int16)
constexpr int S2 = 128;        // second layer weights are w * S2 (int8)
constexpr int Shift12 = 7;     // S1*S2 / 1024: a2 stays in 1/1024 pawn units
constexpr int S3 = 1024;       // output layer weights are w * S3 (int16)
constexpr int OutCp = 100;     // output is pawn units -> centipawns
constexpr int OutDiv = 1 << 20;  // a2 (1024-ths) * W3 (x1024) -> cp
constexpr int ActMax = 8192;   // clipped ReLU bound for hidden activations
// Layer-2 activations are trained unclipped (trainer ACT2 = 8192.0 in float
// units, i.e. 8.4M here); cap at int16 max so the int pipeline matches float.
constexpr int ActMax2 = 32767;

// W1 transposed to [inFeatures][H1]: the 512 weights of one feature sit in a
// contiguous 1 KB block, so accumulator updates stream instead of striding
// across H1 cache lines.
alignas(64) std::vector<int16_t> W1;
int32_t B1[H1];
// W2 transposed to [h][j] so the eval accumulates 64+ independent outputs
// vector-wise (no horizontal dot-product reduction per row).
alignas(64) int16_t W2t[H1][MaxH2];
#if defined(__AVX2__) || defined(__AVX512F__)
// AVX2 copy: rows h=2p and h=2p+1 interleaved per output column, so one
// VPMADDWD turns 8 columns x 2 row-products into 8 int32 partial sums.
// With AVX-512 two adjacent 8-column vectors are one contiguous 16-column
// 512-bit load.
alignas(64) int16_t W2p[H1 / 2][MaxH2 / 8][16];
#endif
int32_t B2[MaxH2];
int16_t W3[MaxBuckets][MaxH2];
int32_t B3[MaxBuckets];

int h2 = 0;       // hidden-2 width, from the net header
int w2cols = 0;   // W2t column count rounded up to a multiple of 16
int buckets = 0;  // output heads selected by material (piece count)
int bucketTh[MaxBuckets];  // descending piece-count thresholds, buckets-1 of them
int inFeatures = InKp;  // 768 (kp768) or 40960 (halfkp), from the header
bool halfKp = false;
int scalePct = 100;

bool loaded = false;
bool useFlag = true;
std::string desc;

// Feature index from a fixed perspective (0 = white, 1 = black).
// kp768: colours are relative to the perspective, own pieces = 0, and the
// king is an ordinary piece.  halfkp: the own king square selects a 640-entry
// block, colours are relative, and kings are not features at all.
inline int feature_kp(Color c, PieceType pt, Square s, Color persp) {
    int sq = persp == WHITE ? int(s) : (int(s) ^ 56);
    const int rel = c == persp ? 0 : 1;
    return (rel * 6 + int(pt)) * 64 + sq;
}

inline int feature_halfkp(Color c, PieceType pt, Square s, Color persp,
                          Square kingSq) {
    int sq = persp == WHITE ? int(s) : (int(s) ^ 56);
    const int rel = c == persp ? 0 : 1;
    const int k = persp == WHITE ? int(kingSq) : (int(kingSq) ^ 56);
    return k * HK_PLANES + (rel * 5 + int(pt)) * 64 + sq;
}

template <typename T>
bool read_vec(std::ifstream& f, T* data, size_t n) {
    return bool(f.read(reinterpret_cast<char*>(data), std::streamsize(n * sizeof(T))));
}

void accumulate_persp(int32_t* dst, const Position& pos, Piece pc, Square s,
                      int sign, Color persp) {
    const Color c = color_of(pc);
    const PieceType pt = type_of(pc);
    if (halfKp && pt == KING)
        return;
    const int idx = halfKp ? feature_halfkp(c, pt, s, persp, pos.king_sq(persp))
                           : feature_kp(c, pt, s, persp);
    const int16_t* w = &W1[size_t(idx) * H1];
    if (sign > 0)
        for (int h = 0; h < H1; h++)
            dst[h] += int(w[h]);
    else
        for (int h = 0; h < H1; h++)
            dst[h] -= int(w[h]);
}

void accumulate(int32_t* acc, const Position& pos, Piece pc, Square s, int sign) {
    for (Color p : {WHITE, BLACK})
        accumulate_persp(acc + int(p) * H1, pos, pc, s, sign, p);
}

void refresh_into(const Position& pos, int32_t (&acc)[COLOR_NB][H1]) {
    for (Color p : {WHITE, BLACK})
        for (int h = 0; h < H1; h++)
            acc[p][h] = loaded ? B1[h] : 0;
    if (!loaded)
        return;
    for (int s = 0; s < SQUARE_NB; s++) {
        Piece pc = pos.piece_on(Square(s));
        if (pc != NO_PIECE)
            accumulate(&acc[0][0], pos, pc, Square(s), +1);
    }
}

int bucket_index(const Position& pos) {
    if (buckets <= 1)
        return 0;
    const int pieces = popcount(pos.occupied);
    for (int b = 0; b < buckets - 1; b++)
        if (pieces >= bucketTh[b])
            return b;
    return buckets - 1;
}

}  // namespace

bool nnue_load(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) {
        desc = "missing";
        return false;
    }

    char magic[8] = {};
    uint32_t version = 0, input = 0, h1 = 0, h2r = 0;
    int32_t s1 = 0, s2 = 0, shift12 = 0, s3 = 0, out_cp = 0, out_div = 0;
    bool ok = read_vec(f, magic, 8);
    const bool v1 = ok && std::memcmp(magic, "NMBNUE1", 8) == 0;
    const bool v4 = ok && std::memcmp(magic, "NMBNUE4", 8) == 0;
    ok = ok && (v1 || v4);
    ok = ok && read_vec(f, &version, 1) && version == (v1 ? 1u : 4u);
    ok = ok && read_vec(f, &input, 1) && (input == InKp || input == InHalfKp);
    ok = ok && read_vec(f, &h1, 1) && h1 == H1;
    ok = ok && read_vec(f, &h2r, 1) && h2r >= 1 && h2r <= MaxH2;
    ok = ok && read_vec(f, &s1, 1) && s1 == S1;
    ok = ok && read_vec(f, &s2, 1) && s2 == S2;
    ok = ok && read_vec(f, &shift12, 1) && shift12 == Shift12;
    ok = ok && read_vec(f, &s3, 1) && s3 == S3;
    ok = ok && read_vec(f, &out_cp, 1) && out_cp == OutCp;
    ok = ok && read_vec(f, &out_div, 1) && out_div == OutDiv;

    int nbr = 1;
    int th[MaxBuckets] = {};
    if (v4) {
        ok = ok && read_vec(f, &nbr, 1) && nbr >= 1 && nbr <= MaxBuckets;
        for (int i = 0; i < nbr - 1 && ok; i++) {
            ok = read_vec(f, th + i, 1);
            if (ok && i > 0 && th[i] >= th[i - 1])
                ok = false;  // thresholds must be strictly descending
        }
    }

    std::vector<int16_t> w1raw(size_t(H1) * input, 0);
    ok = ok && read_vec(f, w1raw.data(), size_t(H1) * input);
    ok = ok && read_vec(f, &B1[0], H1);
    std::vector<int8_t> w2raw(size_t(h2r) * H1);
    ok = ok && read_vec(f, w2raw.data(), size_t(h2r) * H1);
    ok = ok && read_vec(f, &B2[0], h2r);
    for (int b = 0; b < nbr && ok; b++)
        ok = read_vec(f, &W3[b][0], h2r);  // rows are MaxH2 wide, file rows h2r
    ok = ok && read_vec(f, &B3[0], nbr);

    if (!ok) {
        loaded = false;
        desc = "incompatible file: " + path;
        return false;
    }

    h2 = int(h2r);
    buckets = nbr;
    for (int i = 0; i < nbr - 1; i++)
        bucketTh[i] = th[i];
    inFeatures = int(input);
    halfKp = (input == InHalfKp);
    w2cols = (h2 + 15) & ~15;
    for (int h = 0; h < H1; h++)
        for (int j = 0; j < w2cols; j++)
            W2t[h][j] = j < h2 ? int16_t(w2raw[size_t(j) * H1 + h]) : 0;
#if defined(__AVX2__) || defined(__AVX512F__)
    for (int p = 0; p < H1 / 2; p++)
        for (int v = 0; v < w2cols / 8; v++)
            for (int k = 0; k < 8; k++) {
                W2p[p][v][2 * k] = W2t[2 * p][v * 8 + k];
                W2p[p][v][2 * k + 1] = W2t[2 * p + 1][v * 8 + k];
            }
#endif
    {
        const int in = int(input);
        W1.assign(size_t(in) * H1, 0);
        constexpr int B = 32;  // cache-blocked transpose [H1][in] -> [in][H1]
        for (int h0 = 0; h0 < H1; h0 += B)
            for (int i0 = 0; i0 < in; i0 += B)
                for (int h = h0; h < std::min(h0 + B, H1); h++)
                    for (int i = i0; i < std::min(i0 + B, in); i++)
                        W1[size_t(i) * H1 + h] = w1raw[size_t(h) * in + i];
    }
    loaded = true;
    desc = path;
    return true;
}

bool nnue_enabled() { return loaded && useFlag; }

void nnue_set_enabled(bool on) { useFlag = on; }

std::string nnue_description() { return desc; }

void nnue_refresh(Position& pos) {
    refresh_into(pos, pos.nnueAcc);
}

void nnue_add_piece(Position& pos, Piece pc, Square s) {
    if (loaded)
        accumulate(&pos.nnueAcc[0][0], pos, pc, s, +1);
}

void nnue_remove_piece(Position& pos, Piece pc, Square s) {
    if (loaded)
        accumulate(&pos.nnueAcc[0][0], pos, pc, s, -1);
}

void nnue_refresh_color(Position& pos, Color c) {
    if (!loaded || !halfKp)
        return;
    int32_t* acc = pos.nnueAcc[c];
    for (int h = 0; h < H1; h++)
        acc[h] = B1[h];
    for (int s = 0; s < SQUARE_NB; s++) {
        Piece pc = pos.piece_on(Square(s));
        if (pc != NO_PIECE)
            accumulate_persp(acc, pos, pc, Square(s), +1, c);
    }
}

bool nnue_verify(const Position& pos) {
    int32_t tmp[COLOR_NB][H1];
    refresh_into(pos, tmp);
    return std::memcmp(tmp, pos.nnueAcc, sizeof(tmp)) == 0;
}

int nnue_evaluate(const Position& pos) {
    if (!loaded)
        return 0;

    const int32_t* acc = pos.nnueAcc[pos.sideToMove];

    alignas(64) int32_t a1[H1];
#ifdef __AVX512F__
    {
        const __m512i zero = _mm512_setzero_si512();
        const __m512i vmax = _mm512_set1_epi32(ActMax);
        for (int h = 0; h < H1; h += 16) {
            __m512i v = _mm512_load_si512(reinterpret_cast<const void*>(acc + h));
            v = _mm512_min_epi32(_mm512_max_epi32(v, zero), vmax);
            _mm512_store_si512(reinterpret_cast<void*>(a1 + h), v);
        }
    }
#else
    for (int h = 0; h < H1; h++)
        a1[h] = std::clamp(acc[h], 0, ActMax);
#endif

    alignas(64) int32_t a2v[MaxH2];
    for (int j = 0; j < w2cols; j++)
        a2v[j] = j < h2 ? B2[j] : 0;
#ifdef __AVX512F__
    // 16 hidden columns per VPMADDWD (two adjacent 8-column W2p blocks are
    // contiguous and 64-byte aligned). Same pairwise int32 accumulation
    // order as the AVX2 path, so the result is bit-identical.
    const int jvecs = w2cols / 16;
    for (int p = 0; p < H1 / 2; p++) {
        const uint32_t pair = uint32_t(uint16_t(a1[2 * p])) |
                              (uint32_t(uint16_t(a1[2 * p + 1])) << 16);
        const __m512i av = _mm512_set1_epi32(int(pair));
        const int16_t* row = &W2p[p][0][0];
        for (int v = 0; v < jvecs; v++) {
            const __m512i w =
                _mm512_load_si512(reinterpret_cast<const void*>(row + v * 32));
            __m512i acc =
                _mm512_load_si512(reinterpret_cast<const void*>(a2v + v * 16));
            _mm512_store_si512(reinterpret_cast<void*>(a2v + v * 16),
                               _mm512_add_epi32(acc, _mm512_madd_epi16(av, w)));
        }
    }
#elif defined(__AVX2__)
    // Two hidden rows per VPMADDWD (both activations fit int16, |w| <= 127,
    // so each pairwise sum is exact in int32 and the total is bit-identical
    // to the scalar accumulation).
    const int jvecs = w2cols / 8;
    for (int p = 0; p < H1 / 2; p++) {
        const uint32_t pair = uint32_t(uint16_t(a1[2 * p])) |
                              (uint32_t(uint16_t(a1[2 * p + 1])) << 16);
        const __m256i av = _mm256_set1_epi32(int(pair));
        const int16_t* row = &W2p[p][0][0];
        for (int v = 0; v < jvecs; v++) {
            const __m256i w = _mm256_load_si256(
                reinterpret_cast<const __m256i*>(row + v * 16));
            __m256i acc = _mm256_load_si256(reinterpret_cast<__m256i*>(a2v + v * 8));
            _mm256_store_si256(reinterpret_cast<__m256i*>(a2v + v * 8),
                               _mm256_add_epi32(acc, _mm256_madd_epi16(av, w)));
        }
    }
#else
    for (int h = 0; h < H1; h++) {
        const int32_t a = a1[h];
        const int16_t* row = W2t[h];
        for (int j = 0; j < w2cols; j++)
            a2v[j] += a * row[j];
    }
#endif

    alignas(64) int32_t a2[MaxH2];
#ifdef __AVX512F__
    {
        const __m512i rnd = _mm512_set1_epi32(1 << (Shift12 - 1));
        const __m512i zero = _mm512_setzero_si512();
        const __m512i vmax2 = _mm512_set1_epi32(ActMax2);
        for (int j = 0; j < w2cols; j += 16) {
            __m512i v = _mm512_load_si512(reinterpret_cast<const void*>(a2v + j));
            v = _mm512_srai_epi32(_mm512_add_epi32(v, rnd), Shift12);
            v = _mm512_min_epi32(_mm512_max_epi32(v, zero), vmax2);
            _mm512_store_si512(reinterpret_cast<void*>(a2 + j), v);
        }
    }
#else
    for (int j = 0; j < h2; j++)
        a2[j] = std::clamp((a2v[j] + (1 << (Shift12 - 1))) >> Shift12, 0, ActMax2);
#endif

    const int b = bucket_index(pos);
    int64_t out = B3[b];
    for (int j = 0; j < h2; j++)
        out += int64_t(W3[b][j]) * a2[j];

    int64_t cp = (out * OutCp + OutDiv / 2) / OutDiv;
    cp = cp * scalePct / 100;  // eval-scale calibration, see NNUEScale option
    return int(std::clamp<int64_t>(cp, -10000, 10000));
}

void nnue_set_scale(int percent) { scalePct = std::clamp(percent, 10, 300); }
