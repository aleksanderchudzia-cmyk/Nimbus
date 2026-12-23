#pragma once

#include "types.h"

namespace BB {
constexpr Bitboard FILE_A = 0x0101010101010101ULL;
constexpr Bitboard FILE_B = FILE_A << 1;
constexpr Bitboard FILE_C = FILE_A << 2;
constexpr Bitboard FILE_D = FILE_A << 3;
constexpr Bitboard FILE_E = FILE_A << 4;
constexpr Bitboard FILE_F = FILE_A << 5;
constexpr Bitboard FILE_G = FILE_A << 6;
constexpr Bitboard FILE_H = FILE_A << 7;
constexpr Bitboard RANK_1 = 0xFFULL;
constexpr Bitboard RANK_2 = RANK_1 << 8;
constexpr Bitboard RANK_3 = RANK_1 << 16;
constexpr Bitboard RANK_4 = RANK_1 << 24;
constexpr Bitboard RANK_5 = RANK_1 << 32;
constexpr Bitboard RANK_6 = RANK_1 << 40;
constexpr Bitboard RANK_7 = RANK_1 << 48;
constexpr Bitboard RANK_8 = RANK_1 << 56;
}

struct Magic {
    Bitboard mask;
    Bitboard magic;
    int shift;
    Bitboard* attacks;
};

extern Bitboard PawnAttacks[COLOR_NB][SQUARE_NB];
extern Bitboard PseudoAttacks[PIECE_TYPE_NB][SQUARE_NB];
extern Magic RookMagics[SQUARE_NB];
extern Magic BishopMagics[SQUARE_NB];

void init_bitboards();

inline int popcount(Bitboard b) { return __builtin_popcountll(b); }
inline Square lsb(Bitboard b) { return Square(__builtin_ctzll(b)); }
inline Square msb(Bitboard b) { return Square(63 ^ __builtin_clzll(b)); }
inline Square pop_lsb(Bitboard& b) {
    Square s = lsb(b);
    b &= b - 1;
    return s;
}
inline bool more_than_one(Bitboard b) { return (b & (b - 1)) != 0; }

inline Bitboard shift_bb(Color c, Bitboard b) { return c == WHITE ? b << 8 : b >> 8; }

inline Bitboard attacks_bb(PieceType pt, Square s, Bitboard occ) {
    switch (pt) {
    case BISHOP: {
        const Magic& m = BishopMagics[s];
        return m.attacks[((occ & m.mask) * m.magic) >> m.shift];
    }
    case ROOK: {
        const Magic& m = RookMagics[s];
        return m.attacks[((occ & m.mask) * m.magic) >> m.shift];
    }
    case QUEEN:
        return attacks_bb(BISHOP, s, occ) | attacks_bb(ROOK, s, occ);
    default:
        return PseudoAttacks[pt][s];
    }
}
