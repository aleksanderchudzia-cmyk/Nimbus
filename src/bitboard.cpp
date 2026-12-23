#include "bitboard.h"

#include <vector>
#include <cstring>
#include <cstdlib>
#include <cmath>

Bitboard PawnAttacks[COLOR_NB][SQUARE_NB];
Bitboard PseudoAttacks[PIECE_TYPE_NB][SQUARE_NB];
Magic RookMagics[SQUARE_NB];
Magic BishopMagics[SQUARE_NB];

static Bitboard RookTable[0x40000];
static Bitboard BishopTable[0x10000];

static uint64_t rng_state = 0x9E3779B97F4A7C15ULL;

static uint64_t rand64() {
    uint64_t z = (rng_state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

static uint64_t sparse_rand() { return rand64() & rand64() & rand64(); }

static const int RookDirs[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
static const int BishopDirs[4][2] = {{1, 1}, {1, -1}, {-1, 1}, {-1, -1}};

static Bitboard sliding_attack(PieceType pt, Square sq, Bitboard occ) {
    const int(*dirs)[2] = pt == ROOK ? RookDirs : BishopDirs;
    int f = file_of(sq), r = rank_of(sq);
    Bitboard att = 0;
    for (int i = 0; i < 4; i++) {
        int df = dirs[i][0], dr = dirs[i][1];
        int ff = f + df, rr = r + dr;
        while (ff >= 0 && ff < 8 && rr >= 0 && rr < 8) {
            Square s = make_square(ff, rr);
            att |= square_bb(s);
            if (occ & square_bb(s))
                break;
            ff += df;
            rr += dr;
        }
    }
    return att;
}

static Bitboard relevant_mask(PieceType pt, Square sq) {
    const int(*dirs)[2] = pt == ROOK ? RookDirs : BishopDirs;
    int f = file_of(sq), r = rank_of(sq);
    Bitboard m = 0;
    for (int i = 0; i < 4; i++) {
        int df = dirs[i][0], dr = dirs[i][1];
        int ff = f + df, rr = r + dr;
        while (ff >= 0 && ff < 8 && rr >= 0 && rr < 8) {
            int nf = ff + df, nr = rr + dr;
            // The last square of a ray is excluded: a blocker there never
            // changes the attack set on the board.
            if (nf < 0 || nf > 7 || nr < 0 || nr > 7)
                break;
            m |= square_bb(make_square(ff, rr));
            ff = nf;
            rr = nr;
        }
    }
    return m;
}

static void init_magics(PieceType pt, Magic* magics, Bitboard* table, size_t tableSize) {
    (void)tableSize;
    Bitboard* ptr = table;
    for (int sq = 0; sq < SQUARE_NB; sq++) {
        Magic& m = magics[sq];
        m.mask = relevant_mask(pt, Square(sq));
        int bits = popcount(m.mask);
        int size = 1 << bits;
        m.shift = 64 - bits;
        m.attacks = ptr;
        ptr += size;
        assert(size_t(ptr - table) <= tableSize);

        std::vector<Bitboard> occs(size);
        std::vector<Bitboard> refs(size);
        Bitboard occ = 0;
        for (int i = 0; i < size; i++) {
            occs[i] = occ;
            refs[i] = sliding_attack(pt, Square(sq), occ);
            occ = (occ - m.mask) & m.mask;  // carry-rippler enumeration
        }

        std::vector<uint8_t> used(size);
        for (int attempt = 0;; attempt++) {
            if (attempt >= 100000000)
                std::abort();
            m.magic = sparse_rand();
            if (popcount((m.mask * m.magic) >> 56) < 6)
                continue;
            std::fill(used.begin(), used.end(), 0);
            bool ok = true;
            for (int i = 0; i < size; i++) {
                unsigned idx = unsigned(((occs[i] & m.mask) * m.magic) >> m.shift);
                if (!used[idx]) {
                    used[idx] = 1;
                    m.attacks[idx] = refs[i];
                } else if (m.attacks[idx] != refs[i]) {
                    ok = false;
                    break;
                }
            }
            if (ok)
                break;
        }
    }
}

void init_bitboards() {
    for (int s = 0; s < SQUARE_NB; s++) {
        Bitboard b = square_bb(Square(s));
        PawnAttacks[WHITE][s] = ((b << 7) & ~BB::FILE_H) | ((b << 9) & ~BB::FILE_A);
        PawnAttacks[BLACK][s] = ((b >> 7) & ~BB::FILE_A) | ((b >> 9) & ~BB::FILE_H);
    }

    static const int KnightDeltas[8][2] = {{1, 2},  {2, 1},  {2, -1},  {1, -2},
                                           {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}};
    static const int KingDeltas[8][2] = {{0, 1},  {1, 1},   {1, 0},  {1, -1},
                                         {0, -1}, {-1, -1}, {-1, 0}, {-1, 1}};

    for (int s = 0; s < SQUARE_NB; s++) {
        int f = file_of(Square(s)), r = rank_of(Square(s));
        Bitboard kn = 0, kg = 0;
        for (auto& d : KnightDeltas) {
            int ff = f + d[0], rr = r + d[1];
            if (ff >= 0 && ff < 8 && rr >= 0 && rr < 8)
                kn |= square_bb(make_square(ff, rr));
        }
        for (auto& d : KingDeltas) {
            int ff = f + d[0], rr = r + d[1];
            if (ff >= 0 && ff < 8 && rr >= 0 && rr < 8)
                kg |= square_bb(make_square(ff, rr));
        }
        PseudoAttacks[KNIGHT][s] = kn;
        PseudoAttacks[KING][s] = kg;
    }

    init_magics(ROOK, RookMagics, RookTable, sizeof(RookTable) / sizeof(Bitboard));
    init_magics(BISHOP, BishopMagics, BishopTable, sizeof(BishopTable) / sizeof(Bitboard));

    for (int s = 0; s < SQUARE_NB; s++) {
        PseudoAttacks[BISHOP][s] = attacks_bb(BISHOP, Square(s), 0);
        PseudoAttacks[ROOK][s] = attacks_bb(ROOK, Square(s), 0);
    }
}
