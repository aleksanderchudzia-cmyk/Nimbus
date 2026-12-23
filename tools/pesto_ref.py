#!/usr/bin/env python3
"""Exact Python replica of src/eval.cpp (PeSTO), plus the linear feature
vector used to tune the eval weights against Stockfish labels.

Features are white-POV differences (white count - black count), so the
regression target is cp * (+1 if white to move else -1).
"""

import math

# ---- defaults, copied 1:1 from src/eval.cpp ----------------------------

MG_VALUE = [82, 337, 365, 477, 1025, 0]
EG_VALUE = [94, 281, 297, 512, 936, 0]

MG_PAWN = [
    0, 0, 0, 0, 0, 0, 0, 0,
    98, 134, 61, 95, 68, 126, 34, -11,
    -6, 7, 26, 31, 65, 56, 25, -20,
    -14, 13, 6, 21, 23, 12, 17, -23,
    -27, -2, -5, 12, 17, 6, 10, -25,
    -26, -4, -4, -10, 3, 3, 33, -12,
    -35, -1, -20, -23, -15, 24, 38, -22,
    0, 0, 0, 0, 0, 0, 0, 0,
]
EG_PAWN = [
    0, 0, 0, 0, 0, 0, 0, 0,
    178, 173, 158, 134, 147, 132, 165, 187,
    94, 100, 85, 67, 56, 53, 82, 84,
    32, 24, 13, 5, -2, 4, 17, 17,
    13, 9, -3, -7, -7, -8, 3, -1,
    4, 7, -6, 1, 0, -5, -1, -8,
    13, 8, 8, 10, 13, 0, 2, -7,
    0, 0, 0, 0, 0, 0, 0, 0,
]
MG_KNIGHT = [
    -167, -89, -34, -49, 61, -97, -15, -107,
    -73, -41, 72, 36, 23, 62, 7, -17,
    -47, 60, 37, 65, 84, 129, 73, 44,
    -9, 17, 19, 53, 37, 69, 18, 22,
    -13, 4, 16, 13, 28, 19, 21, -8,
    -23, -9, 12, 10, 19, 17, 25, -16,
    -29, -53, -12, -3, -1, 18, -14, -19,
    -105, -21, -58, -33, -17, -28, -19, -23,
]
EG_KNIGHT = [
    -58, -38, -13, -28, -31, -27, -63, -99,
    -25, -8, -25, -2, -9, -25, -24, -52,
    -24, -20, 10, 9, -1, -9, -19, -41,
    -17, 3, 22, 22, 22, 11, 8, -18,
    -18, -6, 16, 25, 16, 17, 4, -18,
    -23, -3, -1, 15, 10, -3, -20, -22,
    -42, -20, -10, -5, -2, -20, -23, -44,
    -29, -51, -23, -15, -22, -18, -50, -64,
]
MG_BISHOP = [
    -29, 4, -82, -37, -25, -42, 7, -8,
    -26, 16, -18, -13, 30, 59, 18, -47,
    -16, 37, 43, 40, 35, 50, 37, -2,
    -4, 5, 19, 50, 37, 37, 7, -2,
    -6, 13, 13, 26, 34, 12, 10, 4,
    0, 15, 15, 15, 14, 27, 18, 10,
    4, 15, 16, 0, 7, 21, 33, 1,
    -33, -3, -14, -21, -13, -12, -39, -21,
]
EG_BISHOP = [
    -14, -21, -11, -8, -7, -9, -17, -24,
    -8, -4, 7, -12, -3, -13, -4, -14,
    2, -8, 0, -1, -2, 6, 0, 4,
    -3, 9, 12, 9, 14, 10, 3, 2,
    -6, 3, 13, 19, 7, 10, -3, -9,
    -12, -3, 8, 10, 13, 3, -7, -15,
    -14, -18, -7, -1, 4, -9, -15, -27,
    -23, -9, -23, -5, -9, -16, -5, -17,
]
MG_ROOK = [
    32, 42, 32, 51, 63, 9, 31, 43,
    27, 32, 58, 62, 80, 67, 26, 44,
    -5, 19, 26, 36, 17, 45, 61, 16,
    -24, -11, 7, 26, 24, 35, -8, -20,
    -36, -26, -12, -1, 9, -7, 6, -23,
    -45, -25, -16, -17, 3, 0, -5, -33,
    -44, -16, -20, -9, -1, 11, -6, -71,
    -19, -13, 1, 17, 16, 7, -37, -26,
]
EG_ROOK = [
    13, 10, 18, 15, 12, 12, 8, 5,
    11, 13, 13, 11, -3, 3, 8, 3,
    7, 7, 7, 5, 4, -3, -5, -3,
    4, 3, 13, 1, 2, 1, -1, 2,
    3, 5, 8, 4, -5, -6, -8, -11,
    -4, 0, -5, -1, -7, -12, -8, -16,
    -6, -6, 0, 2, -9, -9, -11, -3,
    -9, 2, 3, -1, -5, -13, 4, -20,
]
MG_QUEEN = [
    -28, 0, 29, 12, 59, 44, 43, 45,
    -24, -39, -5, 1, -16, 57, 28, 54,
    -13, -17, 7, 8, 29, 56, 47, 57,
    -27, -27, -16, -16, -1, 17, -2, 1,
    -9, -26, -9, -10, -2, -4, 3, -3,
    -14, 2, -11, -2, -5, 2, 14, 5,
    -35, -8, 11, 2, 8, 15, -3, 1,
    -1, -18, -9, 10, -15, -25, -31, -50,
]
EG_QUEEN = [
    -9, 22, 22, 27, 27, 19, 10, 20,
    -17, 20, 32, 41, 58, 25, 30, 0,
    -20, 6, 9, 49, 47, 35, 19, 9,
    3, 22, 24, 45, 57, 40, 57, 36,
    -18, 28, 19, 47, 31, 34, 39, 23,
    -16, -27, 15, 6, 9, 17, 10, 5,
    -22, -23, -30, -16, -16, -23, -36, -32,
    -33, -28, -22, -43, -5, -32, -20, -41,
]
MG_KING = [
    -65, 23, 16, -15, -56, -34, 2, 13,
    29, -1, -20, -7, -8, -4, -38, -29,
    -9, 24, 2, -16, -20, 6, 22, -22,
    -17, -20, -12, -27, -30, -25, -14, -36,
    -49, -1, -27, -39, -46, -44, -33, -51,
    -14, -14, -22, -46, -44, -30, -15, -27,
    1, 7, -8, -64, -43, -16, 9, 8,
    -15, 36, 12, -54, 8, -28, 24, 14,
]
EG_KING = [
    -74, -35, -18, -18, -11, 15, 4, -17,
    -12, 17, 14, 17, 17, 38, 23, 11,
    10, 17, 23, 15, 20, 45, 44, 13,
    -8, 22, 24, 27, 26, 33, 26, 3,
    -18, -4, 21, 24, 27, 23, 9, -11,
    -19, -3, 11, 21, 23, 16, 7, -9,
    -27, -11, 4, 13, 14, 4, -5, -17,
    -53, -34, -21, -11, -28, -14, -24, -43,
]
PST_MG = [MG_PAWN, MG_KNIGHT, MG_BISHOP, MG_ROOK, MG_QUEEN, MG_KING]
PST_EG = [EG_PAWN, EG_KNIGHT, EG_BISHOP, EG_ROOK, EG_QUEEN, EG_KING]
PHASE_W = [0, 1, 1, 2, 4, 0]

BISHOP_PAIR = (30, 50)
PASSED = ([0, 5, 10, 20, 35, 60, 100, 0], [0, 10, 20, 35, 60, 100, 160, 0])
MOBILITY = ([0, 4, 3, 2, 1, 0], [0, 3, 3, 2, 1, 0])
DOUBLED = (12, 18)
ISOLATED = (14, 12)
ROOK_SEMI = (10, 5)
ROOK_OPEN = (22, 12)
SHIELD_PAWN = (10, 5)
SHIELD_ACTIVE = (-25, -10)
TEMPO = 10
KING_DANGER_MG = [0, 0, 2, 4, 8, 12, 18, 24, 32, 40, 50, 60, 72, 84, 98, 112]
KING_DANGER_EG = [0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18]
ATTACK_W = [0, 2, 3, 3, 5, 0]
THREAT_PAWN = (30, 18)
THREAT_MINOR = (25, 15)
PASSED_KING_EG = 6
CONNECTED_PASSER_EG = 12
ROOK_BEHIND_PASSER_EG = 15
OUTPOST = (24, 14)
BACKWARD = (10, 8)
ISLAND = (9, 7)
STORM = (12, 6)

KNIGHT_D = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
KING_D = ((0, 1), (1, 0), (1, 1), (1, -1), (0, -1), (-1, 0), (-1, -1), (-1, 1))
BISHOP_D = ((1, 1), (1, -1), (-1, -1), (-1, 1))
ROOK_D = ((0, 1), (1, 0), (0, -1), (-1, 0))

KNIGHT_ATT = [0] * 64
KING_ATT = [0] * 64
PAWN_ATT = [[0] * 64, [0] * 64]  # [color][sq]
for _s in range(64):
    _f, _r = _s & 7, _s >> 3
    for _df, _dr in KNIGHT_D:
        _nf, _nr = _f + _df, _r + _dr
        if 0 <= _nf < 8 and 0 <= _nr < 8:
            KNIGHT_ATT[_s] |= 1 << (_nr * 8 + _nf)
    for _df, _dr in KING_D:
        _nf, _nr = _f + _df, _r + _dr
        if 0 <= _nf < 8 and 0 <= _nr < 8:
            KING_ATT[_s] |= 1 << (_nr * 8 + _nf)
    if _r < 7:
        if _f > 0:
            PAWN_ATT[0][_s] |= 1 << ((_r + 1) * 8 + _f - 1)
        if _f < 7:
            PAWN_ATT[0][_s] |= 1 << ((_r + 1) * 8 + _f + 1)
    if _r > 0:
        if _f > 0:
            PAWN_ATT[1][_s] |= 1 << ((_r - 1) * 8 + _f - 1)
        if _f < 7:
            PAWN_ATT[1][_s] |= 1 << ((_r - 1) * 8 + _f + 1)


def _slide(sq, occ, dirs):
    res = 0
    f, r = sq & 7, sq >> 3
    for df, dr in dirs:
        nf, nr = f + df, r + dr
        while 0 <= nf < 8 and 0 <= nr < 8:
            b = 1 << (nr * 8 + nf)
            res |= b
            if occ & b:
                break
            nf += df
            nr += dr
    return res


def _adjacent_files(f):
    m = 0
    if f > 0:
        m |= 0x0101010101010101 << (f - 1)
    if f < 7:
        m |= 0x0101010101010101 << (f + 1)
    return m


FILE_A = 0x0101010101010101


def parse_fen(fen):
    board = [None] * 64
    rank, file = 7, 0
    for ch in fen.split()[0]:
        if ch == '/':
            rank -= 1
            file = 0
        elif ch.isdigit():
            file += int(ch)
        else:
            board[rank * 8 + file] = ch
            file += 1
    return board, fen.split()[1]


def _passed_mask(color, sq):
    f, r = sq & 7, sq >> 3
    m = 0
    ranks = range(r + 1, 8) if color == 0 else range(r - 1, -1, -1)
    for ff in (f - 1, f, f + 1):
        if 0 <= ff < 8:
            for rr in ranks:
                m |= 1 << (rr * 8 + ff)
    return m


def _collect(board):
    """Return per-color piece lists and bitboards."""
    pieces = {0: {pt: [] for pt in range(6)}, 1: {pt: [] for pt in range(6)}}
    bb = {0: [0] * 6, 1: [0] * 6}
    occ = 0
    for s, ch in enumerate(board):
        if ch is None:
            continue
        c = 0 if ch.isupper() else 1
        pt = "PNBRQK".index(ch.upper())
        pieces[c][pt].append(s)
        b = 1 << s
        bb[c][pt] |= b
        occ |= b
    return pieces, bb, occ


def evaluate(fen):
    """Mirror of pesto_evaluate(); returns cp from the side to move POV."""
    board, stm = parse_fen(fen)
    pieces, bb, occ = _collect(board)
    mg = [0, 0]
    eg = [0, 0]
    phase = 0
    for c in (0, 1):
        for pt in range(6):
            for s in pieces[c][pt]:
                idx = (s ^ 56) if c == 0 else s
                mg[c] += MG_VALUE[pt] + PST_MG[pt][idx]
                eg[c] += EG_VALUE[pt] + PST_EG[pt][idx]
                phase += PHASE_W[pt]
        if len(pieces[c][2]) >= 2:
            mg[c] += BISHOP_PAIR[0]
            eg[c] += BISHOP_PAIR[1]
        pawns = bb[c][0]
        enemy_pawns = bb[1 - c][0]
        for f in range(8):
            file_pawns = pawns & (FILE_A << f)
            count = bin(file_pawns).count("1")
            if count > 1:
                mg[c] -= DOUBLED[0] * (count - 1)
                eg[c] -= DOUBLED[1] * (count - 1)
            if not (pawns & _adjacent_files(f)) and count:
                mg[c] -= ISOLATED[0] * count
                eg[c] -= ISOLATED[1] * count
        for s in pieces[c][0]:
            if not (_passed_mask(c, s) & enemy_pawns):
                rr = (s >> 3) ^ (7 if c == 1 else 0)
                mg[c] += PASSED[0][rr]
                eg[c] += PASSED[1][rr]
        for s in pieces[c][3]:
            file_bb = FILE_A << (s & 7)
            if not (file_bb & pawns):
                if file_bb & enemy_pawns:
                    mg[c] += ROOK_SEMI[0]
                    eg[c] += ROOK_SEMI[1]
                else:
                    mg[c] += ROOK_OPEN[0]
                    eg[c] += ROOK_OPEN[1]
        for pt in range(1, 5):
            for s in pieces[c][pt]:
                if pt == 1:
                    att = KNIGHT_ATT[s]
                elif pt == 2:
                    att = _slide(s, occ, BISHOP_D)
                elif pt == 3:
                    att = _slide(s, occ, ROOK_D)
                else:
                    att = _slide(s, occ, BISHOP_D + ROOK_D)
                att &= ~sum(bb[c], 0)
                m = bin(att).count("1")
                mg[c] += m * MOBILITY[0][pt]
                eg[c] += m * MOBILITY[1][pt]

        pawn_att = 0
        for s in pieces[c][0]:
            pawn_att |= PAWN_ATT[c][s]

        enemy_pawn_att = 0
        for s in pieces[1 - c][0]:
            enemy_pawn_att |= PAWN_ATT[1 - c][s]

        for pt in (1, 2):
            for s in pieces[c][pt]:
                rr = (s >> 3) ^ (7 if c == 1 else 0)
                if 3 <= rr <= 5 and not (enemy_pawn_att & (1 << s)) \
                        and (PAWN_ATT[1 - c][s] & pawns):
                    mg[c] += OUTPOST[0] * (rr - 2)
                    eg[c] += OUTPOST[1] * (rr - 2)

        enemy_k = pieces[1 - c][5][0]
        for s in pieces[c][0]:
            rr = (s >> 3) ^ (7 if c == 1 else 0)
            f = s & 7
            rr_abs = s >> 3
            if c == 0:
                rear = (1 << (8 * (rr_abs + 1))) - 1 if rr_abs < 7 else (1 << 64) - 1
            else:
                rear = ~((1 << (8 * rr_abs)) - 1) & ((1 << 64) - 1)
            adj = _adjacent_files(f)
            stop = s + 8 if c == 0 else s - 8
            if (adj & pawns) and not (adj & pawns & rear) \
                    and (enemy_pawn_att & (1 << stop)):
                mg[c] -= BACKWARD[0]
                eg[c] -= BACKWARD[1]
            if rr >= 3 and abs(f - (enemy_k & 7)) <= 1:
                mg[c] += STORM[0]
                eg[c] += STORM[1]

        files_with = 0
        for f in range(8):
            if pawns & (FILE_A << f):
                files_with |= 1 << f
        islands = bin(files_with & ~(files_with << 1) & 0xFF).count("1")
        mg[c] -= ISLAND[0] * islands
        eg[c] -= ISLAND[1] * islands

        their_pieces = bb[1 - c][1] | bb[1 - c][2] | bb[1 - c][3] | bb[1 - c][4]
        pawn_threats = bin(pawn_att & their_pieces).count("1")
        heavy = bb[1 - c][3] | bb[1 - c][4]
        minor_att = 0
        for s in pieces[c][1]:
            minor_att |= KNIGHT_ATT[s]
        for s in pieces[c][2]:
            minor_att |= _slide(s, occ, BISHOP_D)
        minor_threats = bin(minor_att & heavy).count("1")
        mg[c] += pawn_threats * THREAT_PAWN[0] + minor_threats * THREAT_MINOR[0]
        eg[c] += pawn_threats * THREAT_PAWN[1] + minor_threats * THREAT_MINOR[1]

        k = pieces[c][5][0]
        kr = k >> 3
        if (c == 0 and kr <= 1) or (c == 1 and kr >= 6):
            shield = 0
            for df in (-1, 0, 1):
                f = (k & 7) + df
                r = kr + (1 if c == 0 else -1)
                if 0 <= f < 8 and 0 <= r < 8:
                    if board[r * 8 + f] == ("P" if c == 0 else "p"):
                        shield += 1
            mg[c] += shield * SHIELD_PAWN[0] + SHIELD_ACTIVE[0]
            eg[c] += shield * SHIELD_PAWN[1] + SHIELD_ACTIVE[1]

        zone = KING_ATT[k] | (1 << k)
        danger = 0
        for pt in range(1, 5):
            for s in pieces[1 - c][pt]:
                if pt == 1:
                    att = KNIGHT_ATT[s]
                elif pt == 2:
                    att = _slide(s, occ, BISHOP_D)
                elif pt == 3:
                    att = _slide(s, occ, ROOK_D)
                else:
                    att = _slide(s, occ, BISHOP_D + ROOK_D)
                danger += bin(att & zone).count("1") * ATTACK_W[pt]
        danger = min(danger, 15)
        mg[c] -= KING_DANGER_MG[danger]
        eg[c] -= KING_DANGER_EG[danger]

        passers = [s for s in pieces[c][0]
                   if not (_passed_mask(c, s) & enemy_pawns)]
        if passers:
            enemy_k = pieces[1 - c][5][0]
            passer_bb = sum(1 << s for s in passers)
            for s in passers:
                own_d = max(abs((k & 7) - (s & 7)), abs((k >> 3) - (s >> 3)))
                enemy_d = max(abs((enemy_k & 7) - (s & 7)),
                              abs((enemy_k >> 3) - (s >> 3)))
                eg[c] += PASSED_KING_EG * (enemy_d - own_d)
                if passer_bb & _adjacent_files(s & 7):
                    eg[c] += CONNECTED_PASSER_EG
            back = 7 if c == 1 else 0
            for rs in pieces[c][3]:
                on_file = [p for p in passers if (p & 7) == (rs & 7)]
                if on_file:
                    rel_rook = (rs >> 3) ^ back
                    rel_pawn = min((p >> 3) ^ back for p in on_file)
                    if rel_rook < rel_pawn:
                        eg[c] += ROOK_BEHIND_PASSER_EG

    phase = min(phase, 24)
    score = int((mg[0] - mg[1]) * phase + (eg[0] - eg[1]) * (24 - phase)) / 24
    score = math.trunc(score)
    if stm == "b":
        score = -score
    return score + TEMPO


# ---- linear feature vector ---------------------------------------------

def feature_layout():
    """Ordered (name, size) blocks; index offsets follow in this order."""
    return [
        ("mat_mg", 6), ("mat_eg", 6),
        ("pst_mg", 384), ("pst_eg", 384),
        ("bishop_pair_mg", 1), ("bishop_pair_eg", 1),
        ("passed_mg", 8), ("passed_eg", 8),
        ("mob_mg", 4), ("mob_eg", 4),
        ("doubled_mg", 1), ("doubled_eg", 1),
        ("isolated_mg", 1), ("isolated_eg", 1),
        ("rook_semi_mg", 1), ("rook_semi_eg", 1),
        ("rook_open_mg", 1), ("rook_open_eg", 1),
        ("shield_pawns_mg", 1), ("shield_pawns_eg", 1),
        ("shield_active_mg", 1), ("shield_active_eg", 1),
        ("threat_pawn_mg", 1), ("threat_pawn_eg", 1),
        ("threat_minor_mg", 1), ("threat_minor_eg", 1),
        ("king_danger_mg", 16), ("king_danger_eg", 16),
        ("passed_king_eg", 1), ("connected_passer_eg", 1),
        ("rook_behind_passer_eg", 1),
        ("outpost_mg", 1), ("outpost_eg", 1),
        ("backward_mg", 1), ("backward_eg", 1),
        ("island_mg", 1), ("island_eg", 1),
        ("storm_mg", 1), ("storm_eg", 1),
        ("tempo", 1),
    ]


DIM = sum(size for _, size in feature_layout())
_OFFSET = {}
_o = 0
for _name, _size in feature_layout():
    _OFFSET[_name] = _o
    _o += _size


def features(fen):
    """Dense white-POV feature vector (float64) and phase."""
    board, stm = parse_fen(fen)
    pieces, bb, occ = _collect(board)
    x = [0.0] * DIM
    phase = 0
    for c in (0, 1):
        sgn = 1.0 if c == 0 else -1.0
        for pt in range(6):
            x[_OFFSET["mat_mg"] + pt] += sgn * len(pieces[c][pt])
            x[_OFFSET["mat_eg"] + pt] += sgn * len(pieces[c][pt])
            for s in pieces[c][pt]:
                idx = (s ^ 56) if c == 0 else s
                x[_OFFSET["pst_mg"] + pt * 64 + idx] += sgn
                x[_OFFSET["pst_eg"] + pt * 64 + idx] += sgn
                phase += PHASE_W[pt]
        if len(pieces[c][2]) >= 2:
            x[_OFFSET["bishop_pair_mg"]] += sgn
            x[_OFFSET["bishop_pair_eg"]] += sgn
        pawns = bb[c][0]
        enemy_pawns = bb[1 - c][0]
        for f in range(8):
            file_pawns = pawns & (FILE_A << f)
            count = bin(file_pawns).count("1")
            if count > 1:
                x[_OFFSET["doubled_mg"]] += sgn * (count - 1)
                x[_OFFSET["doubled_eg"]] += sgn * (count - 1)
            if not (pawns & _adjacent_files(f)) and count:
                x[_OFFSET["isolated_mg"]] += sgn * count
                x[_OFFSET["isolated_eg"]] += sgn * count
        for s in pieces[c][0]:
            if not (_passed_mask(c, s) & enemy_pawns):
                rr = (s >> 3) ^ (7 if c == 1 else 0)
                x[_OFFSET["passed_mg"] + rr] += sgn
                x[_OFFSET["passed_eg"] + rr] += sgn
        for s in pieces[c][3]:
            file_bb = FILE_A << (s & 7)
            if not (file_bb & pawns):
                if file_bb & enemy_pawns:
                    x[_OFFSET["rook_semi_mg"]] += sgn
                    x[_OFFSET["rook_semi_eg"]] += sgn
                else:
                    x[_OFFSET["rook_open_mg"]] += sgn
                    x[_OFFSET["rook_open_eg"]] += sgn
        own = 0
        for pt in range(6):
            own |= bb[c][pt]
        for pt in range(1, 5):
            for s in pieces[c][pt]:
                if pt == 1:
                    att = KNIGHT_ATT[s]
                elif pt == 2:
                    att = _slide(s, occ, BISHOP_D)
                elif pt == 3:
                    att = _slide(s, occ, ROOK_D)
                else:
                    att = _slide(s, occ, BISHOP_D + ROOK_D)
                m = bin(att & ~own).count("1")
                x[_OFFSET["mob_mg"] + pt - 1] += sgn * m
                x[_OFFSET["mob_eg"] + pt - 1] += sgn * m

        pawn_att = 0
        for s in pieces[c][0]:
            pawn_att |= PAWN_ATT[c][s]

        enemy_pawn_att = 0
        for s in pieces[1 - c][0]:
            enemy_pawn_att |= PAWN_ATT[1 - c][s]

        for pt in (1, 2):
            for s in pieces[c][pt]:
                rr = (s >> 3) ^ (7 if c == 1 else 0)
                if 3 <= rr <= 5 and not (enemy_pawn_att & (1 << s)) \
                        and (PAWN_ATT[1 - c][s] & pawns):
                    x[_OFFSET["outpost_mg"]] += sgn * (rr - 2)
                    x[_OFFSET["outpost_eg"]] += sgn * (rr - 2)

        enemy_k = pieces[1 - c][5][0]
        for s in pieces[c][0]:
            rr = (s >> 3) ^ (7 if c == 1 else 0)
            f = s & 7
            rr_abs = s >> 3
            if c == 0:
                rear = (1 << (8 * (rr_abs + 1))) - 1 if rr_abs < 7 else (1 << 64) - 1
            else:
                rear = ~((1 << (8 * rr_abs)) - 1) & ((1 << 64) - 1)
            adj = _adjacent_files(f)
            stop = s + 8 if c == 0 else s - 8
            if (adj & pawns) and not (adj & pawns & rear) \
                    and (enemy_pawn_att & (1 << stop)):
                x[_OFFSET["backward_mg"]] += sgn
                x[_OFFSET["backward_eg"]] += sgn
            if rr >= 3 and abs(f - (enemy_k & 7)) <= 1:
                x[_OFFSET["storm_mg"]] += sgn
                x[_OFFSET["storm_eg"]] += sgn

        files_with = 0
        for f in range(8):
            if pawns & (FILE_A << f):
                files_with |= 1 << f
        islands = bin(files_with & ~(files_with << 1) & 0xFF).count("1")
        x[_OFFSET["island_mg"]] += sgn * islands
        x[_OFFSET["island_eg"]] += sgn * islands

        their_pieces = bb[1 - c][1] | bb[1 - c][2] | bb[1 - c][3] | bb[1 - c][4]
        pt_count = bin(pawn_att & their_pieces).count("1")
        heavy = bb[1 - c][3] | bb[1 - c][4]
        minor_att = 0
        for s in pieces[c][1]:
            minor_att |= KNIGHT_ATT[s]
        for s in pieces[c][2]:
            minor_att |= _slide(s, occ, BISHOP_D)
        mt_count = bin(minor_att & heavy).count("1")
        if pt_count:
            x[_OFFSET["threat_pawn_mg"]] += sgn * pt_count
            x[_OFFSET["threat_pawn_eg"]] += sgn * pt_count
        if mt_count:
            x[_OFFSET["threat_minor_mg"]] += sgn * mt_count
            x[_OFFSET["threat_minor_eg"]] += sgn * mt_count
        k = pieces[c][5][0]
        kr = k >> 3
        if (c == 0 and kr <= 1) or (c == 1 and kr >= 6):
            x[_OFFSET["shield_active_mg"]] += sgn
            x[_OFFSET["shield_active_eg"]] += sgn
            for df in (-1, 0, 1):
                f = (k & 7) + df
                r = kr + (1 if c == 0 else -1)
                if 0 <= f < 8 and 0 <= r < 8:
                    if board[r * 8 + f] == ("P" if c == 0 else "p"):
                        x[_OFFSET["shield_pawns_mg"]] += sgn
                        x[_OFFSET["shield_pawns_eg"]] += sgn
        zone = KING_ATT[k] | (1 << k)
        danger = 0
        for pt in range(1, 5):
            for s in pieces[1 - c][pt]:
                if pt == 1:
                    att = KNIGHT_ATT[s]
                elif pt == 2:
                    att = _slide(s, occ, BISHOP_D)
                elif pt == 3:
                    att = _slide(s, occ, ROOK_D)
                else:
                    att = _slide(s, occ, BISHOP_D + ROOK_D)
                danger += bin(att & zone).count("1") * ATTACK_W[pt]
        danger = min(danger, 15)
        x[_OFFSET["king_danger_mg"] + danger] -= sgn
        x[_OFFSET["king_danger_eg"] + danger] -= sgn

        passers = [s for s in pieces[c][0]
                   if not (_passed_mask(c, s) & enemy_pawns)]
        if passers:
            enemy_k = pieces[1 - c][5][0]
            passer_bb = sum(1 << s for s in passers)
            for s in passers:
                own_d = max(abs((k & 7) - (s & 7)), abs((k >> 3) - (s >> 3)))
                enemy_d = max(abs((enemy_k & 7) - (s & 7)),
                              abs((enemy_k >> 3) - (s >> 3)))
                x[_OFFSET["passed_king_eg"]] += sgn * (enemy_d - own_d)
                if passer_bb & _adjacent_files(s & 7):
                    x[_OFFSET["connected_passer_eg"]] += sgn
            back = 7 if c == 1 else 0
            for rs in pieces[c][3]:
                on_file = [p for p in passers if (p & 7) == (rs & 7)]
                if on_file:
                    rel_rook = (rs >> 3) ^ back
                    rel_pawn = min((p >> 3) ^ back for p in on_file)
                    if rel_rook < rel_pawn:
                        x[_OFFSET["rook_behind_passer_eg"]] += sgn
    x[_OFFSET["tempo"]] = 1.0 if stm == "w" else -1.0
    return x, min(phase, 24)


def default_vector():
    """Default parameter vector in the feature layout (white-POV)."""
    v = [0.0] * DIM
    for pt in range(6):
        v[_OFFSET["mat_mg"] + pt] = MG_VALUE[pt]
        v[_OFFSET["mat_eg"] + pt] = EG_VALUE[pt]
        for idx in range(64):
            v[_OFFSET["pst_mg"] + pt * 64 + idx] = PST_MG[pt][idx]
            v[_OFFSET["pst_eg"] + pt * 64 + idx] = PST_EG[pt][idx]
    v[_OFFSET["bishop_pair_mg"]] = BISHOP_PAIR[0]
    v[_OFFSET["bishop_pair_eg"]] = BISHOP_PAIR[1]
    for rr in range(8):
        v[_OFFSET["passed_mg"] + rr] = PASSED[0][rr]
        v[_OFFSET["passed_eg"] + rr] = PASSED[1][rr]
    for pt in range(4):
        v[_OFFSET["mob_mg"] + pt] = MOBILITY[0][pt + 1]
        v[_OFFSET["mob_eg"] + pt] = MOBILITY[1][pt + 1]
    v[_OFFSET["doubled_mg"]] = -DOUBLED[0]
    v[_OFFSET["doubled_eg"]] = -DOUBLED[1]
    v[_OFFSET["isolated_mg"]] = -ISOLATED[0]
    v[_OFFSET["isolated_eg"]] = -ISOLATED[1]
    v[_OFFSET["rook_semi_mg"]] = ROOK_SEMI[0]
    v[_OFFSET["rook_semi_eg"]] = ROOK_SEMI[1]
    v[_OFFSET["rook_open_mg"]] = ROOK_OPEN[0]
    v[_OFFSET["rook_open_eg"]] = ROOK_OPEN[1]
    v[_OFFSET["shield_pawns_mg"]] = SHIELD_PAWN[0]
    v[_OFFSET["shield_pawns_eg"]] = SHIELD_PAWN[1]
    v[_OFFSET["shield_active_mg"]] = SHIELD_ACTIVE[0]
    v[_OFFSET["shield_active_eg"]] = SHIELD_ACTIVE[1]
    v[_OFFSET["threat_pawn_mg"]] = THREAT_PAWN[0]
    v[_OFFSET["threat_pawn_eg"]] = THREAT_PAWN[1]
    v[_OFFSET["threat_minor_mg"]] = THREAT_MINOR[0]
    v[_OFFSET["threat_minor_eg"]] = THREAT_MINOR[1]
    for d in range(16):
        v[_OFFSET["king_danger_mg"] + d] = KING_DANGER_MG[d]
        v[_OFFSET["king_danger_eg"] + d] = KING_DANGER_EG[d]
    v[_OFFSET["passed_king_eg"]] = PASSED_KING_EG
    v[_OFFSET["connected_passer_eg"]] = CONNECTED_PASSER_EG
    v[_OFFSET["rook_behind_passer_eg"]] = ROOK_BEHIND_PASSER_EG
    v[_OFFSET["outpost_mg"]] = OUTPOST[0]
    v[_OFFSET["outpost_eg"]] = OUTPOST[1]
    v[_OFFSET["backward_mg"]] = -BACKWARD[0]
    v[_OFFSET["backward_eg"]] = -BACKWARD[1]
    v[_OFFSET["island_mg"]] = -ISLAND[0]
    v[_OFFSET["island_eg"]] = -ISLAND[1]
    v[_OFFSET["storm_mg"]] = STORM[0]
    v[_OFFSET["storm_eg"]] = STORM[1]
    v[_OFFSET["tempo"]] = TEMPO
    return v


def predict(feats, phase, v):
    """White-POV score from a fitted parameter vector."""
    mg = 0.0
    eg = 0.0
    off = 0
    for name, size in feature_layout():
        if name.endswith("_mg"):
            for i in range(size):
                mg += feats[off + i] * v[off + i]
        elif name.endswith("_eg"):
            for i in range(size):
                eg += feats[off + i] * v[off + i]
        off += size
    tempo = feats[_OFFSET["tempo"]] * v[_OFFSET["tempo"]]
    return (mg * phase + eg * (24 - phase)) / 24.0 + tempo