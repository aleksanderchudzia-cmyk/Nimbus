#include "eval.h"

#include "nnue.h"

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

// PeSTO piece-square tables, listed from a8 to h1.
// White uses square ^ 56, black uses the raw square.

static int16_t MgValue[PIECE_TYPE_NB] = {82, 337, 365, 477, 1025, 0};
static int16_t EgValue[PIECE_TYPE_NB] = {94, 281, 297, 512, 936, 0};

static int16_t MgPawn[64] = {
      0,   0,   0,   0,   0,   0,  0,   0,
     98, 134,  61,  95,  68, 126, 34, -11,
     -6,   7,  26,  31,  65,  56, 25, -20,
    -14,  13,   6,  21,  23,  12, 17, -23,
    -27,  -2,  -5,  12,  17,   6, 10, -25,
    -26,  -4,  -4, -10,   3,   3, 33, -12,
    -35,  -1, -20, -23, -15,  24, 38, -22,
      0,   0,   0,   0,   0,   0,  0,   0,
};

static int16_t EgPawn[64] = {
      0,   0,   0,   0,   0,   0,   0,   0,
    178, 173, 158, 134, 147, 132, 165, 187,
     94, 100,  85,  67,  56,  53,  82,  84,
     32,  24,  13,   5,  -2,   4,  17,  17,
     13,   9,  -3,  -7,  -7,  -8,   3,  -1,
      4,   7,  -6,   1,   0,  -5,  -1,  -8,
     13,   8,   8,  10,  13,   0,   2,  -7,
      0,   0,   0,   0,   0,   0,   0,   0,
};

static int16_t MgKnight[64] = {
    -167, -89, -34, -49,  61, -97, -15, -107,
     -73, -41,  72,  36,  23,  62,   7,  -17,
     -47,  60,  37,  65,  84, 129,  73,   44,
      -9,  17,  19,  53,  37,  69,  18,   22,
     -13,   4,  16,  13,  28,  19,  21,   -8,
     -23,  -9,  12,  10,  19,  17,  25,  -16,
     -29, -53, -12,  -3,  -1,  18, -14,  -19,
    -105, -21, -58, -33, -17, -28, -19,  -23,
};

static int16_t EgKnight[64] = {
    -58, -38, -13, -28, -31, -27, -63, -99,
    -25,  -8, -25,  -2,  -9, -25, -24, -52,
    -24, -20,  10,   9,  -1,  -9, -19, -41,
    -17,   3,  22,  22,  22,  11,   8, -18,
    -18,  -6,  16,  25,  16,  17,   4, -18,
    -23,  -3,  -1,  15,  10,  -3, -20, -22,
    -42, -20, -10,  -5,  -2, -20, -23, -44,
    -29, -51, -23, -15, -22, -18, -50, -64,
};

static int16_t MgBishop[64] = {
    -29,   4, -82, -37, -25, -42,   7,  -8,
    -26,  16, -18, -13,  30,  59,  18, -47,
    -16,  37,  43,  40,  35,  50,  37,  -2,
     -4,   5,  19,  50,  37,  37,   7,  -2,
     -6,  13,  13,  26,  34,  12,  10,   4,
      0,  15,  15,  15,  14,  27,  18,  10,
      4,  15,  16,   0,   7,  21,  33,   1,
    -33,  -3, -14, -21, -13, -12, -39, -21,
};

static int16_t EgBishop[64] = {
    -14, -21, -11,  -8,  -7,  -9, -17, -24,
     -8,  -4,   7, -12,  -3, -13,  -4, -14,
      2,  -8,   0,  -1,  -2,   6,   0,   4,
     -3,   9,  12,   9,  14,  10,   3,   2,
     -6,   3,  13,  19,   7,  10,  -3,  -9,
    -12,  -3,   8,  10,  13,   3,  -7, -15,
    -14, -18,  -7,  -1,   4,  -9, -15, -27,
    -23,  -9, -23,  -5,  -9, -16,  -5, -17,
};

static int16_t MgRook[64] = {
     32,  42,  32,  51,  63,   9,  31,  43,
     27,  32,  58,  62,  80,  67,  26,  44,
     -5,  19,  26,  36,  17,  45,  61,  16,
    -24, -11,   7,  26,  24,  35,  -8, -20,
    -36, -26, -12,  -1,   9,  -7,   6, -23,
    -45, -25, -16, -17,   3,   0,  -5, -33,
    -44, -16, -20,  -9,  -1,  11,  -6, -71,
    -19, -13,   1,  17,  16,   7, -37, -26,
};

static int16_t EgRook[64] = {
    13, 10, 18, 15, 12,  12,   8,   5,
    11, 13, 13, 11, -3,   3,   8,   3,
     7,  7,  7,  5,  4,  -3,  -5,  -3,
     4,  3, 13,  1,  2,   1,  -1,   2,
     3,  5,  8,  4, -5,  -6,  -8, -11,
    -4,  0, -5, -1, -7, -12,  -8, -16,
    -6, -6,  0,  2, -9,  -9, -11,  -3,
    -9,  2,  3, -1, -5, -13,   4, -20,
};

static int16_t MgQueen[64] = {
    -28,   0,  29,  12,  59,  44,  43,  45,
    -24, -39,  -5,   1, -16,  57,  28,  54,
    -13, -17,   7,   8,  29,  56,  47,  57,
    -27, -27, -16, -16,  -1,  17,  -2,   1,
     -9, -26,  -9, -10,  -2,  -4,   3,  -3,
    -14,   2, -11,  -2,  -5,   2,  14,   5,
    -35,  -8,  11,   2,   8,  15,  -3,   1,
     -1, -18,  -9,  10, -15, -25, -31, -50,
};

static int16_t EgQueen[64] = {
     -9,  22,  22,  27,  27,  19,  10,  20,
    -17,  20,  32,  41,  58,  25,  30,   0,
    -20,   6,   9,  49,  47,  35,  19,   9,
      3,  22,  24,  45,  57,  40,  57,  36,
    -18,  28,  19,  47,  31,  34,  39,  23,
    -16, -27,  15,   6,   9,  17,  10,   5,
    -22, -23, -30, -16, -16, -23, -36, -32,
    -33, -28, -22, -43,  -5, -32, -20, -41,
};

static int16_t MgKing[64] = {
    -65,  23,  16, -15, -56, -34,   2,  13,
     29,  -1, -20,  -7,  -8,  -4, -38, -29,
     -9,  24,   2, -16, -20,   6,  22, -22,
    -17, -20, -12, -27, -30, -25, -14, -36,
    -49,  -1, -27, -39, -46, -44, -33, -51,
    -14, -14, -22, -46, -44, -30, -15, -27,
      1,   7,  -8, -64, -43, -16,   9,   8,
    -15,  36,  12, -54,   8, -28,  24,  14,
};

static int16_t EgKing[64] = {
    -74, -35, -18, -18, -11,  15,   4, -17,
    -12,  17,  14,  17,  17,  38,  23,  11,
     10,  17,  23,  15,  20,  45,  44,  13,
     -8,  22,  24,  27,  26,  33,  26,   3,
    -18,  -4,  21,  24,  27,  23,   9, -11,
    -19,  -3,  11,  21,  23,  16,   7,  -9,
    -27, -11,   4,  13,  14,   4,  -5, -17,
    -53, -34, -21, -11, -28, -14, -24, -43,
};

static int16_t* const PSTs[PIECE_TYPE_NB][2] = {
    {MgPawn, EgPawn},     {MgKnight, EgKnight}, {MgBishop, EgBishop},
    {MgRook, EgRook},     {MgQueen, EgQueen},   {MgKing, EgKing},
};

static const int PhaseWeight[PIECE_TYPE_NB] = {0, 1, 1, 2, 4, 0};

static Bitboard PassedMask[COLOR_NB][SQUARE_NB];
static Bitboard AdjacentFiles[8];
static Bitboard LightSquares, DarkSquares;

// Tunable weights (defaults are the hand-tuned values; an EvalParams file
// overrides them at startup).
static int BishopPairMg = 30, BishopPairEg = 50;
// Space: pawns occupying the central files (c-f) in our own half.
static int SpaceMg = 6, SpaceEg = 0;
// Material imbalance: rook-pair synergy and bishop-vs-knight relative value,
// the latter shrinking as the pawn count grows (open positions favour bishops).
static int RookPairMg = 8, RookPairEg = 16;
static int BvNMg = 10, BvNEg = 15;
static int BvNPawnMg = -1, BvNPawnEg = -1;
// Rook on the seventh rank, connected pawns (each defended by a pawn) and
// bad bishops (penalty per own pawn on the bishop's square colour).
static int Rook7Mg = 20, Rook7Eg = 10;
static int ConnectedMg = 6, ConnectedEg = 4;
static int BishopPawnMg = -3, BishopPawnEg = -2;
static int HangingMg = 24, HangingEg = 8;
static int PassedBonusMg[8] = {0, 5, 10, 20, 35, 60, 100, 0};
static int PassedBonusEg[8] = {0, 10, 20, 35, 60, 100, 160, 0};
static int MobilityMg[PIECE_TYPE_NB] = {0, 4, 3, 2, 1, 0};
static int MobilityEg[PIECE_TYPE_NB] = {0, 3, 3, 2, 1, 0};
static int DoubledMg = -12, DoubledEg = -18;
static int IsolatedMg = -14, IsolatedEg = -12;
static int RookSemiMg = 10, RookSemiEg = 5;
static int RookOpenMg = 22, RookOpenEg = 12;
static int OutpostMg = 24, OutpostEg = 14;
static int BackwardMg = 10, BackwardEg = 8;
static int IslandMg = 9, IslandEg = 7;
static int StormMg = 12, StormEg = 6;
static int ShieldPawnMg = 10, ShieldPawnEg = 5;
static int ShieldActiveMg = -25, ShieldActiveEg = -10;
static int TempoBonus = 10;
// NNUE branch only: tempo bonus interpolated towards this value in the
// endgame (phase 0). Negative = flat TempoBonus everywhere.
static int TempoEndgame = -1;
static int KingDangerMg[16] = {0, 0, 2, 4, 8, 12, 18, 24, 32, 40,
                               50, 60, 72, 84, 98, 112};
static int KingDangerEg[16] = {0, 0, 0, 0, 1, 2, 3, 4, 5, 6,
                               8, 10, 12, 14, 16, 18};

static const int AttackWeight[PIECE_TYPE_NB] = {0, 2, 3, 3, 5, 0};

static int ThreatPawnMg = 30, ThreatPawnEg = 18;
static int ThreatMinorMg = 25, ThreatMinorEg = 15;

// Endgame conversion: passed-pawn king proximity, connected passers and a
// rook behind the passer (eg only; scaled down by the phase interpolation).
static int PassedKingEg = 6;
static int ConnectedPasserEg = 12;
static int RookBehindPasserEg = 15;
// Passed-pawn defence: a blockading piece or a rook on the passer's file
// makes holding easier; a passer whose stop and promotion squares no enemy
// piece covers is close to queening and worth far more (eg only).
static int BlockadeEg = 12;
static int RookVsPasserEg = 20;
static int UnstoppableEg = 40;

// Pawn-structure cache: doubled/isolated pawns depend only on the pawns.
struct PawnEntry {
    Key key;
    int mg;
    int eg;
};
constexpr int PawnHashSize = 1 << 15;
static thread_local PawnEntry PawnCache[PawnHashSize];

static void pawn_structure(const Position& pos, int& mg, int& eg) {
    mg = 0;
    eg = 0;
    for (Color c : {WHITE, BLACK}) {
        int sgn = c == WHITE ? 1 : -1;
        Bitboard pawns = pos.pieces(c, PAWN);
        int smg = 0, seg = 0;
        for (int f = 0; f < 8; f++) {
            Bitboard filePawns = pawns & (BB::FILE_A << f);
            int count = popcount(filePawns);
            if (count > 1) {
                smg += DoubledMg * (count - 1);
                seg += DoubledEg * (count - 1);
            }
            if (!(pawns & AdjacentFiles[f]) && count > 0) {
                smg += IsolatedMg * count;
                seg += IsolatedEg * count;
            }
        }
        mg += sgn * smg;
        eg += sgn * seg;
    }
}

void init_eval() {
    LightSquares = DarkSquares = 0;
    for (int s = 0; s < SQUARE_NB; s++) {
        Bitboard b = square_bb(Square(s));
        if ((file_of(Square(s)) + rank_of(Square(s))) & 1)
            LightSquares |= b;
        else
            DarkSquares |= b;
    }

    for (int f = 0; f < 8; f++) {
        Bitboard files = 0;
        if (f > 0) files |= BB::FILE_A << (f - 1);
        if (f < 7) files |= BB::FILE_A << (f + 1);
        AdjacentFiles[f] = files;
    }

    for (int c = 0; c < COLOR_NB; c++) {
        for (int s = 0; s < SQUARE_NB; s++) {
            int f = file_of(Square(s)), r = rank_of(Square(s));
            Bitboard m = 0;
            for (int ff = std::max(0, f - 1); ff <= std::min(7, f + 1); ff++) {
                if (c == WHITE) {
                    for (int rr = r + 1; rr <= 7; rr++) m |= square_bb(make_square(ff, rr));
                } else {
                    for (int rr = r - 1; rr >= 0; rr--) m |= square_bb(make_square(ff, rr));
                }
            }
            PassedMask[c][s] = m;
        }
    }
}

static inline int pst_index(Color c, Square s) {
    return c == WHITE ? (int(s) ^ 56) : int(s);
}

static inline int piece_value(int pt, int phase) {
    return phase == 0 ? MgValue[pt] : EgValue[pt];
}

// PeSTO evaluation split into terms so the NNUE branch can borrow the
// components it cannot see (king safety, threats, pawn structure, ...).
enum EvalTerm {
    TERM_MAT = 0,     // material and piece-square tables
    TERM_PAWNS,       // doubled, isolated, connected, backward, islands, storm
    TERM_PASSED,      // passed pawn bonuses and endgame conversion
    TERM_MOBILITY,
    TERM_THREATS,     // pawn/minor threats and hanging pieces
    TERM_KING,        // pawn shield and king danger
    TERM_POSITIONAL,  // bishop pair, space, imbalance, rooks, bad bishop, outposts
    TERM_NB
};

// Percent of each PeSTO term blended into the NNUE score (0 = off).
static int HybridWeight[TERM_NB] = {0, 0, 0, 0, 0, 0, 0};

struct EvalBreakdown {
    int mg[TERM_NB][COLOR_NB] = {};
    int eg[TERM_NB][COLOR_NB] = {};
    int phase = 0;
};

static void pesto_breakdown(const Position& pos, EvalBreakdown& out) {
    auto add = [&](int term, Color c, int m, int e) {
        out.mg[term][c] += m;
        out.eg[term][c] += e;
    };

    // Attack sets of every minor and heavy piece, computed once and shared by
    // mobility, threat and king-danger terms.
    const Bitboard occ = pos.occupied;
    Bitboard att[SQUARE_NB];
    for (int pt = KNIGHT; pt <= QUEEN; pt++) {
        Bitboard bb = pos.pieces(PieceType(pt));
        while (bb) {
            Square s = pop_lsb(bb);
            att[s] = attacks_bb(PieceType(pt), s, occ);
        }
    }

    for (Color c : {WHITE, BLACK}) {
        for (int pt = PAWN; pt <= KING; pt++) {
            Bitboard bb = pos.pieces(c, PieceType(pt));
            while (bb) {
                Square s = pop_lsb(bb);
                int idx = pst_index(c, s);
                add(TERM_MAT, c, MgValue[pt] + PSTs[pt][0][idx],
                    EgValue[pt] + PSTs[pt][1][idx]);
                out.phase += PhaseWeight[pt];
            }
        }

        // Bishop pair
        if (more_than_one(pos.pieces(c, BISHOP)))
            add(TERM_POSITIONAL, c, BishopPairMg, BishopPairEg);

        Bitboard pawns = pos.pieces(c, PAWN);
        Bitboard enemyPawns = pos.pieces(~c, PAWN);

        // Space: our pawns controlling the central files.
        {
            Bitboard area = 0;
            for (int rr = 1; rr <= 3; rr++)
                for (int f = 2; f <= 5; f++)
                    area |= square_bb(make_square(f, c == WHITE ? rr : 7 - rr));
            int sp = popcount(pawns & area);
            add(TERM_POSITIONAL, c, sp * SpaceMg, sp * SpaceEg);
        }

        // Material imbalance: rook-pair synergy and bishops vs knights.
        {
            if (popcount(pos.pieces(c, ROOK)) >= 2)
                add(TERM_POSITIONAL, c, RookPairMg, RookPairEg);
            int totalPawns = popcount(pos.pieces(PAWN));
            int netBishops = popcount(pos.pieces(c, BISHOP)) -
                             popcount(pos.pieces(c, KNIGHT));
            add(TERM_POSITIONAL, c, netBishops * (BvNMg + BvNPawnMg * totalPawns),
                netBishops * (BvNEg + BvNPawnEg * totalPawns));
        }

        // Rooks on open / semi-open files and on the seventh rank
        Bitboard rooks = pos.pieces(c, ROOK);
        while (rooks) {
            Square s = pop_lsb(rooks);
            Bitboard fileBB = BB::FILE_A << file_of(s);
            if (!(fileBB & pawns))
                add(TERM_POSITIONAL, c,
                    (fileBB & enemyPawns) ? RookSemiMg : RookOpenMg,
                    (fileBB & enemyPawns) ? RookSemiEg : RookOpenEg);
            if (relative_rank(c, s) == 6)
                add(TERM_POSITIONAL, c, Rook7Mg, Rook7Eg);
        }

        // Bad bishop: own pawns on the bishop's square colour.
        {
            Bitboard bishops = pos.pieces(c, BISHOP);
            while (bishops) {
                Square s = pop_lsb(bishops);
                Bitboard same = ((file_of(s) + rank_of(s)) & 1) ? LightSquares
                                                                : DarkSquares;
                int n = popcount(pawns & same);
                add(TERM_POSITIONAL, c, n * BishopPawnMg, n * BishopPawnEg);
            }
        }

        // Squares controlled by enemy pawns: a piece standing on (or moving to)
        // one of them can be chased away, so they do not count as mobility.
        Bitboard enemyPawnAtt = 0;
        {
            Bitboard ep = enemyPawns;
            while (ep)
                enemyPawnAtt |= PawnAttacks[~c][pop_lsb(ep)];
        }

        // Mobility (mobility area: own pieces and enemy pawn attacks excluded)
        const Bitboard ownPieces = pos.pieces(c);
        for (int pt = KNIGHT; pt <= QUEEN; pt++) {
            Bitboard bb = pos.pieces(c, PieceType(pt));
            while (bb) {
                Square s = pop_lsb(bb);
                int m = popcount(att[s] & ~ownPieces & ~enemyPawnAtt);
                add(TERM_MOBILITY, c, m * MobilityMg[pt], m * MobilityEg[pt]);
            }
        }

        Bitboard pawnAtt = 0;
        Bitboard pw = pawns;
        while (pw)
            pawnAtt |= PawnAttacks[c][pop_lsb(pw)];

        // Connected pawns: defended by a friendly pawn.
        {
            int conn = 0;
            Bitboard pc = pawns;
            while (pc) {
                Square s = pop_lsb(pc);
                if (PawnAttacks[~c][s] & pawns)
                    conn++;
            }
            add(TERM_PAWNS, c, conn * ConnectedMg, conn * ConnectedEg);
        }

#ifndef NIMBUS_NO_EVAL_PKG
        {
            // Outposts: minor on a square enemy pawns can never hit, backed by
            // one of our pawns. Deeper outposts are worth more.
            for (int pt : {KNIGHT, BISHOP}) {
                Bitboard bb = pos.pieces(c, PieceType(pt));
                while (bb) {
                    Square s = pop_lsb(bb);
                    int rr = relative_rank(c, s);
                    if (rr >= 3 && rr <= 5 && !(enemyPawnAtt & square_bb(s)) &&
                        (PawnAttacks[~c][s] & pawns))
                        add(TERM_POSITIONAL, c, OutpostMg * (rr - 2),
                            OutpostEg * (rr - 2));
                }
            }

            // Backward: no friendly pawn on an adjacent file that is level or
            // behind, and the stop square is covered by an enemy pawn.
            const Square ek = pos.king_sq(~c);
            Bitboard p2 = pawns;
            while (p2) {
                Square s = pop_lsb(p2);
                int rr = relative_rank(c, s);
                int rk = rank_of(s);
                int f = file_of(s);
                Bitboard rear = ~Bitboard(0);
                if (c == WHITE && rk < 7)
                    rear = (uint64_t(1) << (8 * (rk + 1))) - 1;
                else if (c == BLACK && rk > 0)
                    rear = ~((uint64_t(1) << (8 * rk)) - 1);
                Square stop = Square(int(s) + (c == WHITE ? 8 : -8));
                if ((AdjacentFiles[f] & pawns) && !(AdjacentFiles[f] & pawns & rear) &&
                    (enemyPawnAtt & square_bb(stop)))
                    add(TERM_PAWNS, c, -BackwardMg, -BackwardEg);
                // Pawn storm: advanced pawn aimed at the enemy king's wing.
                if (rr >= 3 && std::abs(f - file_of(ek)) <= 1)
                    add(TERM_PAWNS, c, StormMg, StormEg);
            }

            // Pawn islands: each block of pawns separated by an empty file.
            Bitboard filesWith = 0;
            for (int f = 0; f < 8; f++)
                if (pawns & (BB::FILE_A << f))
                    filesWith |= Bitboard(1) << f;
            int islands = popcount(filesWith & ~(filesWith << 1));
            add(TERM_PAWNS, c, -IslandMg * islands, -IslandEg * islands);
        }
#endif

        // Attack-based terms are scored only for the side that moves next: only
        // it can exploit them immediately. A threat made by the side that just
        // moved can be answered, so counting it for both colours double-
        // penalises normal developing moves.
        if (c == pos.sideToMove) {
            // Threats: pawn attacks on enemy pieces, minors on heavy pieces
            Bitboard theirPieces =
                pos.pieces(~c) & ~pos.pieces(~c, KING) & ~pos.pieces(~c, PAWN);
            int pawnThreats = popcount(pawnAtt & theirPieces);
            Bitboard heavy = pos.pieces(~c, ROOK) | pos.pieces(~c, QUEEN);
            Bitboard minorAtt = 0;
            Bitboard nb = pos.pieces(c, KNIGHT) | pos.pieces(c, BISHOP);
            while (nb) {
                Square s = pop_lsb(nb);
                minorAtt |= att[s];
            }
            int minorThreats = popcount(minorAtt & heavy);
            add(TERM_THREATS, c,
                pawnThreats * ThreatPawnMg + minorThreats * ThreatMinorMg,
                pawnThreats * ThreatPawnEg + minorThreats * ThreatMinorEg);
        }

        // Hanging pieces: the opponent's non-pawn material attacked by us and
        // defended by nothing - the side to move can win it right away.
        if (c != pos.sideToMove) {
            Bitboard defended = pawnAtt | attacks_bb(KING, pos.king_sq(c), occ);
            Bitboard mine = pos.pieces(c, KNIGHT) | pos.pieces(c, BISHOP) |
                            pos.pieces(c, ROOK) | pos.pieces(c, QUEEN);
            while (mine)
                defended |= att[pop_lsb(mine)];
            Bitboard attackedByEnemy = 0;
            Bitboard epMine = pos.pieces(~c, PAWN);
            while (epMine)
                attackedByEnemy |= PawnAttacks[~c][pop_lsb(epMine)];
            attackedByEnemy |= attacks_bb(KING, pos.king_sq(~c), occ);
            Bitboard foes = pos.pieces(~c, KNIGHT) | pos.pieces(~c, BISHOP) |
                            pos.pieces(~c, ROOK) | pos.pieces(~c, QUEEN);
            while (foes)
                attackedByEnemy |= att[pop_lsb(foes)];
            Bitboard loose = (pos.pieces(c, KNIGHT) |
                              pos.pieces(c, BISHOP) |
                              pos.pieces(c, ROOK) |
                              pos.pieces(c, QUEEN)) &
                             attackedByEnemy & ~defended;
            int n = popcount(loose);
            add(TERM_THREATS, c, -n * HangingMg, -n * HangingEg);
        }

        // King pawn shield
        Square k = pos.king_sq(c);
        int shield = 0;
        int kr = rank_of(k);
        if ((c == WHITE && kr <= 1) || (c == BLACK && kr >= 6)) {
            for (int df = -1; df <= 1; df++) {
                int f = file_of(k) + df;
                int r = kr + (c == WHITE ? 1 : -1);
                if (f < 0 || f > 7 || r < 0 || r > 7)
                    continue;
                if (pos.piece_on(make_square(f, r)) == make_piece(c, PAWN))
                    shield++;
            }
            add(TERM_KING, c, shield * ShieldPawnMg + ShieldActiveMg,
                shield * ShieldPawnEg + ShieldActiveEg);
        }

        // King safety: weighted enemy attacks into the king zone
        Square ksq = pos.king_sq(c);
        Bitboard zone = square_bb(ksq) | attacks_bb(KING, ksq, pos.occupied);
        int danger = 0;
        for (int pt = KNIGHT; pt <= QUEEN; pt++) {
            Bitboard bb = pos.pieces(~c, PieceType(pt));
            while (bb) {
                Square s = pop_lsb(bb);
                danger += popcount(att[s] & zone) * AttackWeight[pt];
            }
        }
        if (danger > 15)
            danger = 15;
        add(TERM_KING, c, -KingDangerMg[danger], -KingDangerEg[danger]);

        // Passed pawns: base bonus scaled down when the run to promotion is
        // stopped (blocked front square) or the enemy king is closer than ours.
        Bitboard ppAll = pawns;
        while (ppAll) {
            Square s = pop_lsb(ppAll);
            if (PassedMask[c][s] & enemyPawns)
                continue;
            int rr = relative_rank(c, s);
            Square promo = make_square(file_of(s), c == WHITE ? 7 : 0);
            Square ownK = pos.king_sq(c), enemyK = pos.king_sq(~c);
            int ownD = std::max(std::abs(file_of(ownK) - file_of(promo)),
                                std::abs(rank_of(ownK) - rank_of(promo)));
            int enemyD = std::max(std::abs(file_of(enemyK) - file_of(promo)),
                                  std::abs(rank_of(enemyK) - rank_of(promo)));
            int migScale = std::min(130, std::max(70, 100 + 4 * (enemyD - ownD)));
            int egScale = std::min(160, std::max(25, 100 + 12 * (enemyD - ownD)));
            Square front = Square(int(s) + (c == WHITE ? 8 : -8));
            if (pos.occupied & square_bb(front)) {
                migScale = migScale * 70 / 100;
                egScale = egScale * 40 / 100;
            }
            add(TERM_PASSED, c, PassedBonusMg[rr] * migScale / 100,
                PassedBonusEg[rr] * egScale / 100);
        }

        // Endgame conversion: passed pawns and the pieces supporting them.
#ifndef NIMBUS_NO_EG_TERMS
        Bitboard passers = 0;
        Bitboard pp = pawns;
        while (pp) {
            Square s = pop_lsb(pp);
            if (!(PassedMask[c][s] & enemyPawns))
                passers |= square_bb(s);
        }
        if (passers) {
            Square ownK = pos.king_sq(c), enemyK = pos.king_sq(~c);
            Bitboard pp2 = passers;
            while (pp2) {
                Square s = pop_lsb(pp2);
                int ownD = std::max(std::abs(file_of(ownK) - file_of(s)),
                                    std::abs(rank_of(ownK) - rank_of(s)));
                int enemyD = std::max(std::abs(file_of(enemyK) - file_of(s)),
                                      std::abs(rank_of(enemyK) - rank_of(s)));
                add(TERM_PASSED, c, 0, PassedKingEg * (enemyD - ownD));
                if (passers & AdjacentFiles[file_of(s)])
                    add(TERM_PASSED, c, 0, ConnectedPasserEg);
            }
            Bitboard rookBB = pos.pieces(c, ROOK);
            while (rookBB) {
                Square rs = pop_lsb(rookBB);
                Bitboard onFile = passers & (BB::FILE_A << file_of(rs));
                if (onFile) {
                    Square ps = pop_lsb(onFile);
                    if (relative_rank(c, rs) < relative_rank(c, ps))
                        add(TERM_PASSED, c, 0, RookBehindPasserEg);
                }
            }
        }

        // Defence against enemy passers: our piece on the stop square and our
        // rook fighting the pawn along its file.
        Bitboard ePassers = 0;
        Bitboard ep = enemyPawns;
        while (ep) {
            Square s = pop_lsb(ep);
            if (!(PassedMask[~c][s] & pawns))
                ePassers |= square_bb(s);
        }
        if (ePassers) {
            Bitboard blockers = pos.pieces(c) & ~pos.pieces(c, PAWN) &
                                ~pos.pieces(c, KING);
            Bitboard ep2 = ePassers;
            while (ep2) {
                Square s = pop_lsb(ep2);
                int rr = relative_rank(~c, s);
                Square front = Square(int(s) + (~c == WHITE ? 8 : -8));
                if (rr >= 3 && (blockers & square_bb(front)))
                    add(TERM_PASSED, c, 0, BlockadeEg * (rr - 2));
            }
            Bitboard rk = pos.pieces(c, ROOK);
            while (rk) {
                Square rs = pop_lsb(rk);
                Bitboard onFile = ePassers & (BB::FILE_A << file_of(rs));
                if (onFile && relative_rank(~c, pop_lsb(onFile)) >= 3)
                    add(TERM_PASSED, c, 0, RookVsPasserEg);
            }
        }

        // Unstoppable passers: neither the stop square nor the promotion
        // square is covered by an enemy piece or pawn attack.
        Bitboard eAtt = 0;
        for (int pt = KNIGHT; pt <= QUEEN; pt++) {
            Bitboard bb = pos.pieces(~c, PieceType(pt));
            while (bb)
                eAtt |= att[pop_lsb(bb)];
        }
        eAtt |= attacks_bb(KING, pos.king_sq(~c), occ);
        Bitboard epp = enemyPawns;
        while (epp)
            eAtt |= PawnAttacks[~c][pop_lsb(epp)];
        Bitboard up = passers;
        while (up) {
            Square s = pop_lsb(up);
            int rr = relative_rank(c, s);
            if (rr < 4)
                continue;
            Square front = Square(int(s) + (c == WHITE ? 8 : -8));
            Square promo = make_square(file_of(s), c == WHITE ? 7 : 0);
            if (!(pos.occupied & square_bb(front)) &&
                !(eAtt & (square_bb(front) | square_bb(promo))))
                add(TERM_PASSED, c, 0, UnstoppableEg * (rr - 3));
        }
#endif
    }

    int pawnMg, pawnEg;
    PawnEntry& pe = PawnCache[pos.pawnKey & (PawnHashSize - 1)];
    if (pe.key == pos.pawnKey) {
        pawnMg = pe.mg;
        pawnEg = pe.eg;
    } else {
        pawn_structure(pos, pawnMg, pawnEg);
        pe.key = pos.pawnKey;
        pe.mg = pawnMg;
        pe.eg = pawnEg;
    }
    out.mg[TERM_PAWNS][WHITE] += pawnMg;
    out.eg[TERM_PAWNS][WHITE] += pawnEg;
    out.phase = std::min(out.phase, 24);
}

static int term_value(const EvalBreakdown& b, int term) {
    int m = b.mg[term][WHITE] - b.mg[term][BLACK];
    int e = b.eg[term][WHITE] - b.eg[term][BLACK];
    return (m * b.phase + e * (24 - b.phase)) / 24;
}

static int pesto_evaluate(const Position& pos) {
    EvalBreakdown b;
    pesto_breakdown(pos, b);
    int mgScore = 0, egScore = 0;
    for (int t = 0; t < TERM_NB; t++) {
        mgScore += b.mg[t][WHITE] - b.mg[t][BLACK];
        egScore += b.eg[t][WHITE] - b.eg[t][BLACK];
    }
    int score = (mgScore * b.phase + egScore * (24 - b.phase)) / 24;
    if (pos.sideToMove == BLACK)
        score = -score;
    return score + TempoBonus;
}

static int nnue_hybrid_correction(const Position& pos) {
    bool any = false;
    for (int t = 0; t < TERM_NB; t++)
        any = any || HybridWeight[t] != 0;
    if (!any)
        return 0;
    EvalBreakdown b;
    pesto_breakdown(pos, b);
    int score = 0;
    for (int t = 0; t < TERM_NB; t++)
        if (HybridWeight[t])
            score += term_value(b, t) * HybridWeight[t] / 100;
    if (pos.sideToMove == BLACK)
        score = -score;
    return score;
}

std::vector<int> eval_terms(const Position& pos) {
    EvalBreakdown b;
    pesto_breakdown(pos, b);
    int sign = pos.sideToMove == WHITE ? 1 : -1;
    std::vector<int> out(TERM_NB);
    for (int t = 0; t < TERM_NB; t++)
        out[t] = sign * term_value(b, t);
    return out;
}

static int nnue_tempo_bonus(const Position& pos) {
    if (TempoEndgame < 0 || TempoEndgame == TempoBonus)
        return TempoBonus;
    int phase = popcount(pos.pieces(QUEEN)) * PhaseWeight[QUEEN] +
                popcount(pos.pieces(ROOK)) * PhaseWeight[ROOK] +
                popcount(pos.pieces(KNIGHT)) * PhaseWeight[KNIGHT] +
                popcount(pos.pieces(BISHOP)) * PhaseWeight[BISHOP];
    phase = std::min(phase, 24);
    return (TempoBonus * phase + TempoEndgame * (24 - phase)) / 24;
}

int evaluate(const Position& pos) {
    // PeSTO adds TempoBonus inside pesto_evaluate; the NNUE branch has no
    // tempo term of its own, so apply the same bonus here to keep both evals
    // on the same tempo scale. The NNUE score can also be corrected with
    // weighted PeSTO terms (HybridWeight).
    int s = nnue_enabled()
                ? nnue_evaluate(pos) + nnue_tempo_bonus(pos) +
                      nnue_hybrid_correction(pos)
                : pesto_evaluate(pos);
#ifndef NIMBUS_NO_FIFTY_SCALE
    // As the halfmove counter approaches 100, a winning score is worth less.
    if (pos.halfmoveClock > 80 && std::abs(s) < 15000)
        s = s * (100 - pos.halfmoveClock) / 20;
#endif
    return s;
}

bool eval_load_params(const std::string& path) {
    std::ifstream f(path);
    if (!f)
        return false;

    int16_t matMg[PIECE_TYPE_NB], matEg[PIECE_TYPE_NB];
    int16_t pstMg[PIECE_TYPE_NB][64], pstEg[PIECE_TYPE_NB][64];
    std::memcpy(matMg, MgValue, sizeof(matMg));
    std::memcpy(matEg, EgValue, sizeof(matEg));
    for (int pt = 0; pt < PIECE_TYPE_NB; ++pt) {
        std::memcpy(pstMg[pt], PSTs[pt][0], sizeof(pstMg[pt]));
        std::memcpy(pstEg[pt], PSTs[pt][1], sizeof(pstEg[pt]));
    }
    int bishopPairMg = BishopPairMg, bishopPairEg = BishopPairEg;
    int spaceMg = SpaceMg, spaceEg = SpaceEg;
    int rookPairMg = RookPairMg, rookPairEg = RookPairEg;
    int bvnMg = BvNMg, bvnEg = BvNEg;
    int bvnPawnMg = BvNPawnMg, bvnPawnEg = BvNPawnEg;
    int rook7Mg = Rook7Mg, rook7Eg = Rook7Eg;
    int connectedMg = ConnectedMg, connectedEg = ConnectedEg;
    int bishopPawnMg = BishopPawnMg, bishopPawnEg = BishopPawnEg;
    int hangingMg = HangingMg, hangingEg = HangingEg;
    int passedMg[8], passedEg[8], mobMg[PIECE_TYPE_NB], mobEg[PIECE_TYPE_NB];
    std::memcpy(passedMg, PassedBonusMg, sizeof(passedMg));
    std::memcpy(passedEg, PassedBonusEg, sizeof(passedEg));
    std::memcpy(mobMg, MobilityMg, sizeof(mobMg));
    std::memcpy(mobEg, MobilityEg, sizeof(mobEg));
    int doubledMg = DoubledMg, doubledEg = DoubledEg;
    int isolatedMg = IsolatedMg, isolatedEg = IsolatedEg;
    int rookSemiMg = RookSemiMg, rookSemiEg = RookSemiEg;
    int rookOpenMg = RookOpenMg, rookOpenEg = RookOpenEg;
    int shieldPawnMg = ShieldPawnMg, shieldPawnEg = ShieldPawnEg;
    int shieldActiveMg = ShieldActiveMg, shieldActiveEg = ShieldActiveEg;
    int tempoBonus = TempoBonus;
    int tempoEndgame = TempoEndgame;
    int hyb[TERM_NB];
    std::memcpy(hyb, HybridWeight, sizeof(hyb));
    int threatPawnMg = ThreatPawnMg, threatPawnEg = ThreatPawnEg;
    int threatMinorMg = ThreatMinorMg, threatMinorEg = ThreatMinorEg;
    int passedKingEg = PassedKingEg;
    int connectedPasserEg = ConnectedPasserEg;
    int rookBehindPasserEg = RookBehindPasserEg;
    int blockadeEg = BlockadeEg;
    int rookVsPasserEg = RookVsPasserEg;
    int unstoppableEg = UnstoppableEg;
    int outpostMg = OutpostMg, outpostEg = OutpostEg;
    int backwardMg = BackwardMg, backwardEg = BackwardEg;
    int islandMg = IslandMg, islandEg = IslandEg;
    int stormMg = StormMg, stormEg = StormEg;
    int kingDangerMg[16], kingDangerEg[16];
    std::memcpy(kingDangerMg, KingDangerMg, sizeof(kingDangerMg));
    std::memcpy(kingDangerEg, KingDangerEg, sizeof(kingDangerEg));

    static const char* PstNames[PIECE_TYPE_NB] = {"pawn", "knight", "bishop",
                                                  "rook", "queen", "king"};
    auto in16 = [](int x) { return x >= -32768 && x <= 32767; };
    bool ok = true;
    std::string line;
    while (ok && std::getline(f, line)) {
        std::istringstream is(line);
        std::string key;
        if (!(is >> key) || key.empty() || key[0] == '#')
            continue;
        std::vector<int> v;
        for (int x; is >> x;)
            v.push_back(x);

        bool matched = false;
        if (key == "mat_mg" || key == "mat_eg") {
            matched = true;
            if (v.size() != PIECE_TYPE_NB) {
                ok = false;
                break;
            }
            int16_t* dst = key == "mat_mg" ? matMg : matEg;
            for (size_t i = 0; i < v.size(); ++i) {
                if (!in16(v[i])) {
                    ok = false;
                    break;
                }
                dst[i] = int16_t(v[i]);
            }
        }
        for (int pt = 0; pt < PIECE_TYPE_NB && !matched; ++pt) {
            std::string mgKey = std::string("pst_mg_") + PstNames[pt];
            std::string egKey = std::string("pst_eg_") + PstNames[pt];
            if (key != mgKey && key != egKey)
                continue;
            matched = true;
            if (v.size() != 64) {
                ok = false;
                break;
            }
            int16_t* dst = key == mgKey ? pstMg[pt] : pstEg[pt];
            for (size_t i = 0; i < v.size(); ++i) {
                if (!in16(v[i])) {
                    ok = false;
                    break;
                }
                dst[i] = int16_t(v[i]);
            }
        }

        auto single = [&](int& dst) {
            if (v.size() != 1) {
                ok = false;
                return;
            }
            dst = v[0];
        };
        auto list = [&](int* dst, size_t n) {
            if (v.size() != n) {
                ok = false;
                return;
            }
            for (size_t i = 0; i < n; ++i)
                dst[i] = v[i];
        };
        if (matched)
            ;
        else if (key == "bishop_pair_mg")
            single(bishopPairMg);
        else if (key == "bishop_pair_eg")
            single(bishopPairEg);
        else if (key == "space_mg")
            single(spaceMg);
        else if (key == "space_eg")
            single(spaceEg);
        else if (key == "rook_pair_mg")
            single(rookPairMg);
        else if (key == "rook_pair_eg")
            single(rookPairEg);
        else if (key == "bvn_mg")
            single(bvnMg);
        else if (key == "bvn_eg")
            single(bvnEg);
        else if (key == "bvn_pawn_mg")
            single(bvnPawnMg);
        else if (key == "bvn_pawn_eg")
            single(bvnPawnEg);
        else if (key == "rook7_mg")
            single(rook7Mg);
        else if (key == "rook7_eg")
            single(rook7Eg);
        else if (key == "connected_mg")
            single(connectedMg);
        else if (key == "connected_eg")
            single(connectedEg);
        else if (key == "bishop_pawn_mg")
            single(bishopPawnMg);
        else if (key == "bishop_pawn_eg")
            single(bishopPawnEg);
        else if (key == "hanging_mg")
            single(hangingMg);
        else if (key == "hanging_eg")
            single(hangingEg);
        else if (key == "passed_mg")
            list(passedMg, 8);
        else if (key == "passed_eg")
            list(passedEg, 8);
        else if (key == "mob_mg")
            list(mobMg + KNIGHT, 4);
        else if (key == "mob_eg")
            list(mobEg + KNIGHT, 4);
        else if (key == "doubled_mg")
            single(doubledMg);
        else if (key == "doubled_eg")
            single(doubledEg);
        else if (key == "isolated_mg")
            single(isolatedMg);
        else if (key == "isolated_eg")
            single(isolatedEg);
        else if (key == "rook_semi_mg")
            single(rookSemiMg);
        else if (key == "rook_semi_eg")
            single(rookSemiEg);
        else if (key == "rook_open_mg")
            single(rookOpenMg);
        else if (key == "rook_open_eg")
            single(rookOpenEg);
        else if (key == "shield_pawns_mg")
            single(shieldPawnMg);
        else if (key == "shield_pawns_eg")
            single(shieldPawnEg);
        else if (key == "shield_active_mg")
            single(shieldActiveMg);
        else if (key == "shield_active_eg")
            single(shieldActiveEg);
        else if (key == "tempo")
            single(tempoBonus);
        else if (key == "tempo_eg")
            single(tempoEndgame);
        else if (key == "hyb_mat")
            single(hyb[TERM_MAT]);
        else if (key == "hyb_pawns")
            single(hyb[TERM_PAWNS]);
        else if (key == "hyb_passed")
            single(hyb[TERM_PASSED]);
        else if (key == "hyb_mobility")
            single(hyb[TERM_MOBILITY]);
        else if (key == "hyb_threats")
            single(hyb[TERM_THREATS]);
        else if (key == "hyb_king")
            single(hyb[TERM_KING]);
        else if (key == "hyb_positional")
            single(hyb[TERM_POSITIONAL]);
        else if (key == "threat_pawn_mg")
            single(threatPawnMg);
        else if (key == "threat_pawn_eg")
            single(threatPawnEg);
        else if (key == "threat_minor_mg")
            single(threatMinorMg);
        else if (key == "threat_minor_eg")
            single(threatMinorEg);
        else if (key == "king_danger_mg")
            list(kingDangerMg, 16);
        else if (key == "king_danger_eg")
            list(kingDangerEg, 16);
        else if (key == "passed_king_eg")
            single(passedKingEg);
        else if (key == "connected_passer_eg")
            single(connectedPasserEg);
        else if (key == "rook_behind_passer_eg")
            single(rookBehindPasserEg);
        else if (key == "blockade_eg")
            single(blockadeEg);
        else if (key == "rook_vs_passer_eg")
            single(rookVsPasserEg);
        else if (key == "unstoppable_eg")
            single(unstoppableEg);
        else if (key == "outpost_mg")
            single(outpostMg);
        else if (key == "outpost_eg")
            single(outpostEg);
        else if (key == "backward_mg")
            single(backwardMg);
        else if (key == "backward_eg")
            single(backwardEg);
        else if (key == "island_mg")
            single(islandMg);
        else if (key == "island_eg")
            single(islandEg);
        else if (key == "storm_mg")
            single(stormMg);
        else if (key == "storm_eg")
            single(stormEg);
        else
            ok = false;
    }

    if (!ok)
        return false;

    std::memcpy(MgValue, matMg, sizeof(matMg));
    std::memcpy(EgValue, matEg, sizeof(matEg));
    for (int pt = 0; pt < PIECE_TYPE_NB; ++pt) {
        std::memcpy(PSTs[pt][0], pstMg[pt], sizeof(pstMg[pt]));
        std::memcpy(PSTs[pt][1], pstEg[pt], sizeof(pstEg[pt]));
    }
    BishopPairMg = bishopPairMg;
    BishopPairEg = bishopPairEg;
    SpaceMg = spaceMg;
    SpaceEg = spaceEg;
    RookPairMg = rookPairMg;
    RookPairEg = rookPairEg;
    BvNMg = bvnMg;
    BvNEg = bvnEg;
    BvNPawnMg = bvnPawnMg;
    BvNPawnEg = bvnPawnEg;
    Rook7Mg = rook7Mg;
    Rook7Eg = rook7Eg;
    ConnectedMg = connectedMg;
    ConnectedEg = connectedEg;
    BishopPawnMg = bishopPawnMg;
    BishopPawnEg = bishopPawnEg;
    HangingMg = hangingMg;
    HangingEg = hangingEg;
    std::memcpy(PassedBonusMg, passedMg, sizeof(passedMg));
    std::memcpy(PassedBonusEg, passedEg, sizeof(passedEg));
    std::memcpy(MobilityMg, mobMg, sizeof(mobMg));
    std::memcpy(MobilityEg, mobEg, sizeof(mobEg));
    DoubledMg = doubledMg;
    DoubledEg = doubledEg;
    IsolatedMg = isolatedMg;
    IsolatedEg = isolatedEg;
    RookSemiMg = rookSemiMg;
    RookSemiEg = rookSemiEg;
    RookOpenMg = rookOpenMg;
    RookOpenEg = rookOpenEg;
    ShieldPawnMg = shieldPawnMg;
    ShieldPawnEg = shieldPawnEg;
    ShieldActiveMg = shieldActiveMg;
    ShieldActiveEg = shieldActiveEg;
    TempoBonus = tempoBonus;
    TempoEndgame = tempoEndgame;
    std::memcpy(HybridWeight, hyb, sizeof(hyb));
    ThreatPawnMg = threatPawnMg;
    ThreatPawnEg = threatPawnEg;
    ThreatMinorMg = threatMinorMg;
    ThreatMinorEg = threatMinorEg;
    std::memcpy(KingDangerMg, kingDangerMg, sizeof(kingDangerMg));
    std::memcpy(KingDangerEg, kingDangerEg, sizeof(kingDangerEg));
    PassedKingEg = passedKingEg;
    ConnectedPasserEg = connectedPasserEg;
    RookBehindPasserEg = rookBehindPasserEg;
    BlockadeEg = blockadeEg;
    RookVsPasserEg = rookVsPasserEg;
    UnstoppableEg = unstoppableEg;
    OutpostMg = outpostMg;
    OutpostEg = outpostEg;
    BackwardMg = backwardMg;
    BackwardEg = backwardEg;
    IslandMg = islandMg;
    IslandEg = islandEg;
    StormMg = stormMg;
    StormEg = stormEg;
    return true;
}
