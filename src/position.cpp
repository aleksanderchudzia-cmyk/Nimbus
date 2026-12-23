#include "position.h"

#include "nnue.h"

#include <sstream>
#include <cstring>
#include <algorithm>
#include <iostream>

Key ZobristPSQ[PIECE_NB][SQUARE_NB];
Key ZobristCastling[16];
Key ZobristEp[8];
Key ZobristSide;
int CastlingRightsMask[SQUARE_NB];

static uint64_t zobrist_state = 0x1234567890ABCDEFULL;

static uint64_t zrand() {
    uint64_t z = (zobrist_state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

void init_zobrist() {
    for (int p = 0; p < PIECE_NB; p++)
        for (int s = 0; s < SQUARE_NB; s++)
            ZobristPSQ[p][s] = zrand();
    for (int i = 0; i < 16; i++) ZobristCastling[i] = zrand();
    for (int i = 0; i < 8; i++) ZobristEp[i] = zrand();
    ZobristSide = zrand();

    for (int s = 0; s < SQUARE_NB; s++) CastlingRightsMask[s] = ANY_CASTLING;
    CastlingRightsMask[SQ_H1] &= ~WHITE_OO;
    CastlingRightsMask[SQ_A1] &= ~WHITE_OOO;
    CastlingRightsMask[SQ_H8] &= ~BLACK_OO;
    CastlingRightsMask[SQ_A8] &= ~BLACK_OOO;
    CastlingRightsMask[SQ_E1] &= ~WHITE_CASTLING;
    CastlingRightsMask[SQ_E8] &= ~BLACK_CASTLING;
}

static const char* PieceChars = " PNBRQK  pnbrqk";

Position::Position() {
    stateStack.reserve(1024);
    posHistory.reserve(2048);
    set("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1");
}

Position::Position(const Position& o)
    : sideToMove(o.sideToMove), castlingRights(o.castlingRights), epSquare(o.epSquare),
      halfmoveClock(o.halfmoveClock), fullmoveNumber(o.fullmoveNumber), key(o.key),
      pawnKey(o.pawnKey), gamePly(o.gamePly), st(nullptr), stateStack(o.stateStack),
      nnueAccStack(o.nnueAccStack), posHistory(o.posHistory) {
    std::memcpy(byType, o.byType, sizeof(byType));
    std::memcpy(byColor, o.byColor, sizeof(byColor));
    occupied = o.occupied;
    std::memcpy(board, o.board, sizeof(board));
    std::memcpy(nnueAcc, o.nnueAcc, sizeof(nnueAcc));
    if (o.st)
        st = &stateStack[size_t(o.st - o.stateStack.data())];
}

void Position::put_piece(Square s, Piece pc) {
    board[s] = pc;
    Bitboard b = square_bb(s);
    byType[type_of(pc)] |= b;
    byColor[color_of(pc)] |= b;
    occupied |= b;
    if (type_of(pc) == PAWN)
        pawnKey ^= ZobristPSQ[pc][s];
}

void Position::remove_piece(Square s, Piece pc) {
    board[s] = NO_PIECE;
    Bitboard b = square_bb(s);
    byType[type_of(pc)] &= ~b;
    byColor[color_of(pc)] &= ~b;
    occupied &= ~b;
    if (type_of(pc) == PAWN)
        pawnKey ^= ZobristPSQ[pc][s];
}

Key Position::compute_key() const {
    Key k = 0;
    for (int s = 0; s < SQUARE_NB; s++)
        if (board[s] != NO_PIECE)
            k ^= ZobristPSQ[board[s]][s];
    if (sideToMove == BLACK)
        k ^= ZobristSide;
    k ^= ZobristCastling[castlingRights];
    if (epSquare != NO_SQ)
        k ^= ZobristEp[file_of(epSquare)];
    return k;
}

void Position::set(const std::string& fen) {
    std::memset(board, 0, sizeof(board));
    for (auto& b : byType) b = 0;
    for (auto& b : byColor) b = 0;
    occupied = 0;

    std::istringstream ss(fen);
    std::string boardStr, turn, castleStr, epStr;
    int hm = 0, fm = 1;
    ss >> boardStr >> turn >> castleStr >> epStr;
    ss >> hm >> fm;

    int r = 7, f = 0;
    for (char c : boardStr) {
        if (c == '/') {
            r--;
            f = 0;
        } else if (c >= '1' && c <= '8') {
            f += c - '0';
        } else {
            Piece pc = NO_PIECE;
            switch (c) {
            case 'P': pc = W_PAWN; break;
            case 'N': pc = W_KNIGHT; break;
            case 'B': pc = W_BISHOP; break;
            case 'R': pc = W_ROOK; break;
            case 'Q': pc = W_QUEEN; break;
            case 'K': pc = W_KING; break;
            case 'p': pc = B_PAWN; break;
            case 'n': pc = B_KNIGHT; break;
            case 'b': pc = B_BISHOP; break;
            case 'r': pc = B_ROOK; break;
            case 'q': pc = B_QUEEN; break;
            case 'k': pc = B_KING; break;
            default: break;
            }
            if (pc != NO_PIECE && f < 8 && r >= 0)
                board[make_square(f, r)] = pc;
            f++;
        }
    }

    for (int s = 0; s < SQUARE_NB; s++) {
        if (board[s] != NO_PIECE) {
            Bitboard b = square_bb(Square(s));
            byType[type_of(board[s])] |= b;
            byColor[color_of(board[s])] |= b;
        }
    }
    occupied = byColor[WHITE] | byColor[BLACK];

    pawnKey = 0;
    for (int s = 0; s < SQUARE_NB; s++)
        if (board[s] != NO_PIECE && type_of(board[s]) == PAWN)
            pawnKey ^= ZobristPSQ[board[s]][s];

    sideToMove = (turn == "b") ? BLACK : WHITE;

    castlingRights = NO_CASTLING;
    for (char c : castleStr) {
        switch (c) {
        case 'K': castlingRights |= WHITE_OO; break;
        case 'Q': castlingRights |= WHITE_OOO; break;
        case 'k': castlingRights |= BLACK_OO; break;
        case 'q': castlingRights |= BLACK_OOO; break;
        default: break;
        }
    }

    epSquare = (epStr.size() == 2 && epStr[0] >= 'a' && epStr[0] <= 'h')
                   ? str_to_sq(epStr)
                   : NO_SQ;
    halfmoveClock = hm;
    fullmoveNumber = fm;
    gamePly = (fullmoveNumber - 1) * 2 + (sideToMove == BLACK ? 1 : 0);

    if (popcount(byType[KING] & byColor[WHITE]) != 1 ||
        popcount(byType[KING] & byColor[BLACK]) != 1) {
        std::cerr << "info string invalid FEN (need one king per side): " << fen << "\n";
        set("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1");
        return;
    }

    key = compute_key();
    stateStack.clear();
    nnueAccStack.clear();
    posHistory.clear();
    posHistory.push_back(key);
    st = nullptr;
    nnue_refresh(*this);
}

std::string Position::fen() const {
    std::string out;
    for (int r = 7; r >= 0; r--) {
        int empty = 0;
        for (int f = 0; f < 8; f++) {
            Piece pc = board[make_square(f, r)];
            if (pc == NO_PIECE) {
                empty++;
            } else {
                if (empty) {
                    out += char('0' + empty);
                    empty = 0;
                }
                out += PieceChars[pc];
            }
        }
        if (empty) out += char('0' + empty);
        if (r) out += '/';
    }
    out += ' ';
    out += sideToMove == WHITE ? 'w' : 'b';
    out += ' ';
    std::string cast;
    if (castlingRights & WHITE_OO) cast += 'K';
    if (castlingRights & WHITE_OOO) cast += 'Q';
    if (castlingRights & BLACK_OO) cast += 'k';
    if (castlingRights & BLACK_OOO) cast += 'q';
    out += cast.empty() ? "-" : cast;
    out += ' ';
    out += epSquare == NO_SQ ? "-" : sq_to_str(epSquare);
    out += ' ' + std::to_string(halfmoveClock);
    out += ' ' + std::to_string(fullmoveNumber);
    return out;
}

Bitboard Position::attackers_to(Square s, Bitboard occ) const {
    return (PawnAttacks[BLACK][s] & pieces(WHITE, PAWN))
         | (PawnAttacks[WHITE][s] & pieces(BLACK, PAWN))
         | (PseudoAttacks[KNIGHT][s] & byType[KNIGHT])
         | (PseudoAttacks[KING][s] & byType[KING])
         | (attacks_bb(BISHOP, s, occ) & (byType[BISHOP] | byType[QUEEN]))
         | (attacks_bb(ROOK, s, occ) & (byType[ROOK] | byType[QUEEN]));
}

bool Position::is_square_attacked(Square s, Color by) const {
    return (attackers_to(s, occupied) & byColor[by]) != 0;
}

void Position::add_pawn_moves(MoveList& list, Square from, Square to) const {
    if (relative_rank(sideToMove, to) == 7) {
        list.add(make_promo_move(from, to, QUEEN));
        list.add(make_promo_move(from, to, ROOK));
        list.add(make_promo_move(from, to, BISHOP));
        list.add(make_promo_move(from, to, KNIGHT));
    } else {
        list.add(make_move(from, to));
    }
}

void Position::generate_pseudo_legal(MoveList& list, bool capturesOnly) const {
    const Color us = sideToMove, them = ~us;
    const Bitboard own = byColor[us], enemy = byColor[them], occ = occupied;
    const Bitboard pawns = byType[PAWN] & own;
    const Bitboard empty = ~occ;

    // Pawn pushes (only promotions when capturesOnly).
    Bitboard b = shift_bb(us, pawns) & empty;
    Bitboard bb = b;
    while (bb) {
        Square to = pop_lsb(bb);
        if (!capturesOnly || relative_rank(us, to) == 7) {
            Square from = Square(int(to) - (us == WHITE ? 8 : -8));
            add_pawn_moves(list, from, to);
        }
    }
    Bitboard dbl = shift_bb(us, b) & empty & (us == WHITE ? BB::RANK_4 : BB::RANK_5);
    if (!capturesOnly) {
        bb = dbl;
        while (bb) {
            Square to = pop_lsb(bb);
            Square from = Square(int(to) - (us == WHITE ? 16 : -16));
            list.add(make_move(from, to));
        }
    }

    // Pawn captures
    Bitboard capL, capR;
    if (us == WHITE) {
        capL = ((pawns & ~BB::FILE_A) << 7) & enemy;
        capR = ((pawns & ~BB::FILE_H) << 9) & enemy;
    } else {
        capL = ((pawns & ~BB::FILE_A) >> 9) & enemy;
        capR = ((pawns & ~BB::FILE_H) >> 7) & enemy;
    }
    bb = capL;
    while (bb) {
        Square to = pop_lsb(bb);
        Square from = Square(int(to) - (us == WHITE ? 7 : -9));
        add_pawn_moves(list, from, to);
    }
    bb = capR;
    while (bb) {
        Square to = pop_lsb(bb);
        Square from = Square(int(to) - (us == WHITE ? 9 : -7));
        add_pawn_moves(list, from, to);
    }

    // En passant
    if (epSquare != NO_SQ) {
        Bitboard epPawns = PawnAttacks[them][epSquare] & pawns;
        while (epPawns) {
            Square from = pop_lsb(epPawns);
            list.add(make_ep_move(from, epSquare));
        }
    }

    auto add_targets = [&](Square from, Bitboard targets) {
        Bitboard t = targets;
        while (t) list.add(make_move(from, pop_lsb(t)));
    };
    const Bitboard targetMask = capturesOnly ? enemy : ~own;

    bb = byType[KNIGHT] & own;
    while (bb) {
        Square s = pop_lsb(bb);
        add_targets(s, PseudoAttacks[KNIGHT][s] & targetMask);
    }
    bb = byType[BISHOP] & own;
    while (bb) {
        Square s = pop_lsb(bb);
        add_targets(s, attacks_bb(BISHOP, s, occ) & targetMask);
    }
    bb = byType[ROOK] & own;
    while (bb) {
        Square s = pop_lsb(bb);
        add_targets(s, attacks_bb(ROOK, s, occ) & targetMask);
    }
    bb = byType[QUEEN] & own;
    while (bb) {
        Square s = pop_lsb(bb);
        add_targets(s, attacks_bb(QUEEN, s, occ) & targetMask);
    }
    bb = byType[KING] & own;
    while (bb) {
        Square s = pop_lsb(bb);
        add_targets(s, PseudoAttacks[KING][s] & targetMask);
    }

    // Castling
    if (capturesOnly)
        return;
    if (us == WHITE) {
        if ((castlingRights & WHITE_OO) && board[SQ_E1] == W_KING &&
            !(occ & (square_bb(SQ_F1) | square_bb(SQ_G1))) &&
            !is_square_attacked(SQ_E1, BLACK) && !is_square_attacked(SQ_F1, BLACK) &&
            !is_square_attacked(SQ_G1, BLACK))
            list.add(make_castle_move(SQ_E1, SQ_G1));
        if ((castlingRights & WHITE_OOO) && board[SQ_E1] == W_KING &&
            !(occ & (square_bb(SQ_B1) | square_bb(SQ_C1) | square_bb(SQ_D1))) &&
            !is_square_attacked(SQ_E1, BLACK) && !is_square_attacked(SQ_D1, BLACK) &&
            !is_square_attacked(SQ_C1, BLACK))
            list.add(make_castle_move(SQ_E1, SQ_C1));
    } else {
        if ((castlingRights & BLACK_OO) && board[SQ_E8] == B_KING &&
            !(occ & (square_bb(SQ_F8) | square_bb(SQ_G8))) &&
            !is_square_attacked(SQ_E8, WHITE) && !is_square_attacked(SQ_F8, WHITE) &&
            !is_square_attacked(SQ_G8, WHITE))
            list.add(make_castle_move(SQ_E8, SQ_G8));
        if ((castlingRights & BLACK_OOO) && board[SQ_E8] == B_KING &&
            !(occ & (square_bb(SQ_B8) | square_bb(SQ_C8) | square_bb(SQ_D8))) &&
            !is_square_attacked(SQ_E8, WHITE) && !is_square_attacked(SQ_D8, WHITE) &&
            !is_square_attacked(SQ_C8, WHITE))
            list.add(make_castle_move(SQ_E8, SQ_C8));
    }
}

bool Position::do_move(Move m) {
    stateStack.push_back({key, castlingRights, epSquare, halfmoveClock, fullmoveNumber, NO_PIECE, 0});
    st = &stateStack.back();

    const bool trackNnue = nnue_enabled();
    if (trackNnue) {
        st->hasNnueAcc = 1;
        const size_t n = size_t(COLOR_NB) * NNUE_H1;
        nnueAccStack.resize(nnueAccStack.size() + n);
        std::memcpy(nnueAccStack.data() + nnueAccStack.size() - n, nnueAcc, sizeof(nnueAcc));
    }

    const Square from = from_sq(m), to = to_sq(m);
    const Color us = sideToMove, them = ~us;
    const Piece pc = board[from];
    const PieceType pt = type_of(pc);
    const int special = move_special(m);

    Key k = key;
    k ^= ZobristSide;
    if (epSquare != NO_SQ)
        k ^= ZobristEp[file_of(epSquare)];
    k ^= ZobristCastling[castlingRights];
    epSquare = NO_SQ;
    halfmoveClock++;

    Piece captured = NO_PIECE;
    if (special == 2) {  // en passant
        Square capSq = Square(int(to) ^ 8);
        captured = board[capSq];
        remove_piece(capSq, captured);
        if (trackNnue)
            nnue_remove_piece(*this, captured, capSq);
        k ^= ZobristPSQ[captured][capSq];
    } else if (board[to] != NO_PIECE) {
        captured = board[to];
        remove_piece(to, captured);
        if (trackNnue)
            nnue_remove_piece(*this, captured, to);
        k ^= ZobristPSQ[captured][to];
    }
    st->capturedPiece = captured;

    remove_piece(from, pc);
    if (trackNnue)
        nnue_remove_piece(*this, pc, from);
    k ^= ZobristPSQ[pc][from];
    if (special == 1) {  // promotion
        Piece promoPc = make_piece(us, promo_type(m));
        put_piece(to, promoPc);
        if (trackNnue)
            nnue_add_piece(*this, promoPc, to);
        k ^= ZobristPSQ[promoPc][to];
    } else {
        put_piece(to, pc);
        if (trackNnue)
            nnue_add_piece(*this, pc, to);
        k ^= ZobristPSQ[pc][to];
    }

    if (special == 3) {  // castling: move the rook
        bool kingside = int(to) > int(from);
        Square rf = kingside ? Square(int(to) + 1) : Square(int(to) - 2);
        Square rt = kingside ? Square(int(to) - 1) : Square(int(to) + 1);
        Piece rook = board[rf];
        remove_piece(rf, rook);
        put_piece(rt, rook);
        if (trackNnue) {
            nnue_remove_piece(*this, rook, rf);
            nnue_add_piece(*this, rook, rt);
        }
        k ^= ZobristPSQ[rook][rf] ^ ZobristPSQ[rook][rt];
    }

    // halfkp features are bucketed by the own king square, so a king move
    // invalidates the whole own-perspective accumulator.
    if (trackNnue && pt == KING)
        nnue_refresh_color(*this, us);

    if (pt == PAWN || captured != NO_PIECE)
        halfmoveClock = 0;

    if (pt == PAWN && (int(to) - int(from) == 16 || int(from) - int(to) == 16)) {
        Square epSq = Square((int(from) + int(to)) / 2);
        // Set the ep square only if an enemy pawn can actually capture there.
        if (PawnAttacks[us][epSq] & (byType[PAWN] & byColor[them])) {
            epSquare = epSq;
            k ^= ZobristEp[file_of(epSq)];
        }
    }

    castlingRights &= CastlingRightsMask[from] & CastlingRightsMask[to];
    k ^= ZobristCastling[castlingRights];

    sideToMove = them;
    if (us == BLACK)
        fullmoveNumber++;
    key = k;
    gamePly++;

    posHistory.push_back(key);

    if (is_square_attacked(king_sq(us), them)) {
        undo_move(m);
        return false;
    }
    return true;
}

void Position::undo_move(Move m) {
    const Color us = ~sideToMove;
    sideToMove = us;
    if (st->hasNnueAcc) {
        const size_t n = size_t(COLOR_NB) * NNUE_H1;
        nnueAccStack.resize(nnueAccStack.size() - n);
        std::memcpy(nnueAcc, nnueAccStack.data() + nnueAccStack.size(), sizeof(nnueAcc));
    }

    const Square from = from_sq(m), to = to_sq(m);
    const int special = move_special(m);
    const Piece pc = board[to];

    if (special == 1) {
        remove_piece(to, pc);
        put_piece(from, make_piece(us, PAWN));
    } else {
        remove_piece(to, pc);
        put_piece(from, pc);
    }

    if (special == 3) {
        bool kingside = int(to) > int(from);
        Square rf = kingside ? Square(int(to) + 1) : Square(int(to) - 2);
        Square rt = kingside ? Square(int(to) - 1) : Square(int(to) + 1);
        Piece rook = board[rt];
        remove_piece(rt, rook);
        put_piece(rf, rook);
    }

    Piece captured = st->capturedPiece;
    if (captured != NO_PIECE) {
        Square capSq = (special == 2) ? Square(int(to) ^ 8) : to;
        put_piece(capSq, captured);
    }

    castlingRights = st->castlingRights;
    epSquare = st->epSquare;
    halfmoveClock = st->halfmoveClock;
    fullmoveNumber = st->fullmoveNumber;
    key = st->key;
    gamePly--;

    posHistory.pop_back();
    stateStack.pop_back();
    st = stateStack.empty() ? nullptr : &stateStack.back();
}

void Position::do_null_move() {
    stateStack.push_back({key, castlingRights, epSquare, halfmoveClock, fullmoveNumber, NO_PIECE, 0});
    st = &stateStack.back();

    if (nnue_enabled()) {
        st->hasNnueAcc = 1;
        const size_t n = size_t(COLOR_NB) * NNUE_H1;
        nnueAccStack.resize(nnueAccStack.size() + n);
        std::memcpy(nnueAccStack.data() + nnueAccStack.size() - n, nnueAcc, sizeof(nnueAcc));
    }

    if (epSquare != NO_SQ) {
        key ^= ZobristEp[file_of(epSquare)];
        epSquare = NO_SQ;
    }
    key ^= ZobristSide;
    sideToMove = ~sideToMove;
    posHistory.push_back(key);
}

void Position::undo_null_move() {
    sideToMove = ~sideToMove;
    if (st->hasNnueAcc) {
        const size_t n = size_t(COLOR_NB) * NNUE_H1;
        nnueAccStack.resize(nnueAccStack.size() - n);
        std::memcpy(nnueAcc, nnueAccStack.data() + nnueAccStack.size(), sizeof(nnueAcc));
    }
    castlingRights = st->castlingRights;
    epSquare = st->epSquare;
    halfmoveClock = st->halfmoveClock;
    fullmoveNumber = st->fullmoveNumber;
    key = st->key;
    posHistory.pop_back();
    stateStack.pop_back();
    st = stateStack.empty() ? nullptr : &stateStack.back();
}

int Position::repetitions() const {
    int count = 0;
    const int n = int(posHistory.size());
    const int limit = std::min(halfmoveClock, n - 1);
    for (int i = 2; i <= limit; i += 2)
        if (posHistory[n - 1 - i] == key)
            count++;
    return count;
}

bool Position::is_draw() const {
    if (halfmoveClock >= 100)
        return true;
    return repetitions() > 0;
}

bool Position::is_legal(Move m) {
    if (!do_move(m))
        return false;
    undo_move(m);
    return true;
}

int Position::see(Move m) const {
    if (m == MOVE_NONE || is_castle(m))
        return 0;

    const Square from = from_sq(m);
    const Square to = to_sq(m);

    Bitboard occ = occupied;
    int gain[40];
    int d = 0;

    PieceType nextVictim = type_of(piece_on(from));
    if (is_promo(m))
        nextVictim = promo_type(m);

    if (is_ep(m)) {
        gain[0] = PieceValue[PAWN];
        occ ^= square_bb(make_square(file_of(to), rank_of(from)));
    } else {
        const Piece captured = piece_on(to);
        gain[0] = captured != NO_PIECE ? PieceValue[type_of(captured)] : 0;
    }
    if (is_promo(m))
        gain[0] += PieceValue[promo_type(m)] - PieceValue[PAWN];

    occ ^= square_bb(from);
    Bitboard attackers = attackers_to(to, occ) & occ;
    Color stm = ~sideToMove;

    while (true) {
        attackers &= occ;
        const Bitboard stmAttackers = attackers & byColor[stm];
        if (!stmAttackers)
            break;

        PieceType pt;
        Bitboard bb = 0;
        for (pt = PAWN; pt <= KING; pt = PieceType(pt + 1)) {
            bb = stmAttackers & byType[pt];
            if (bb)
                break;
        }

        // A king can only recapture when the square is not defended.
        if (pt == KING && (attackers & byColor[~stm]))
            break;

        d++;
        gain[d] = PieceValue[nextVictim] - gain[d - 1];
        nextVictim = pt;

        occ ^= square_bb(lsb(bb));

        if (pt == PAWN || pt == BISHOP || pt == QUEEN)
            attackers |= attacks_bb(BISHOP, to, occ) & (byType[BISHOP] | byType[QUEEN]);
        if (pt == ROOK || pt == QUEEN)
            attackers |= attacks_bb(ROOK, to, occ) & (byType[ROOK] | byType[QUEEN]);

        stm = ~stm;
    }

    while (d > 0) {
        gain[d - 1] = -std::max(-gain[d - 1], gain[d]);
        d--;
    }
    return gain[0];
}

uint64_t Position::perft(int depth) {
    if (depth == 0)
        return 1;
    MoveList list;
    generate_pseudo_legal(list);
    uint64_t nodes = 0;
    for (Move m : list) {
        if (!do_move(m))
            continue;
        nodes += depth == 1 ? 1 : perft(depth - 1);
        undo_move(m);
    }
    return nodes;
}

std::string Position::to_san(Move m) {
    if (m == MOVE_NONE)
        return "0000";

    const bool capture = is_capture(m);
    const PieceType pt = type_of(board[from_sq(m)]);
    std::string san;

    if (is_castle(m)) {
        san = to_sq(m) > from_sq(m) ? "O-O" : "O-O-O";
    } else {
        if (pt == PAWN) {
            if (capture)
                san += char('a' + file_of(from_sq(m)));
        } else {
            san += "PNBRQK"[pt];
            bool ambiguous = false, sameFile = false, sameRank = false;
            MoveList list;
            generate_pseudo_legal(list);
            for (Move o : list) {
                if (o == m || to_sq(o) != to_sq(m))
                    continue;
                if (type_of(board[from_sq(o)]) != pt)
                    continue;
                if (!is_legal(o))
                    continue;
                ambiguous = true;
                sameFile |= file_of(from_sq(o)) == file_of(from_sq(m));
                sameRank |= rank_of(from_sq(o)) == rank_of(from_sq(m));
            }
            if (ambiguous) {
                if (!sameFile)
                    san += char('a' + file_of(from_sq(m)));
                else if (!sameRank)
                    san += char('1' + rank_of(from_sq(m)));
                else
                    san += sq_to_str(from_sq(m));
            }
        }
        if (capture)
            san += 'x';
        san += sq_to_str(to_sq(m));
        if (is_promo(m))
            san += std::string("=") + "NBRQ"[promo_type(m) - KNIGHT];
    }

    if (!do_move(m))
        return san + "?";
    bool check = in_check();
    MoveList replies;
    generate_pseudo_legal(replies);
    int legal = 0;
    for (Move r : replies)
        if (is_legal(r))
            legal++;
    undo_move(m);

    if (check)
        san += legal == 0 ? "#" : "+";
    return san;
}
