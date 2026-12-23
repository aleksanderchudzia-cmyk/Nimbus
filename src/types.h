#pragma once

#include <cstdint>
#include <cassert>
#include <string>

using Bitboard = uint64_t;
using Key = uint64_t;

enum Color : int { WHITE, BLACK, COLOR_NB = 2 };

enum PieceType : int {
    PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING,
    PIECE_TYPE_NB = 6, NO_PIECE_TYPE = 6
};

// White pieces 1..6, black pieces 9..14 (bit 3 encodes color).
enum Piece : int {
    NO_PIECE = 0,
    W_PAWN = 1, W_KNIGHT, W_BISHOP, W_ROOK, W_QUEEN, W_KING,
    B_PAWN = 9, B_KNIGHT, B_BISHOP, B_ROOK, B_QUEEN, B_KING,
    PIECE_NB = 16
};

enum Square : int {
    SQ_A1, SQ_B1, SQ_C1, SQ_D1, SQ_E1, SQ_F1, SQ_G1, SQ_H1,
    SQ_A2, SQ_B2, SQ_C2, SQ_D2, SQ_E2, SQ_F2, SQ_G2, SQ_H2,
    SQ_A3, SQ_B3, SQ_C3, SQ_D3, SQ_E3, SQ_F3, SQ_G3, SQ_H3,
    SQ_A4, SQ_B4, SQ_C4, SQ_D4, SQ_E4, SQ_F4, SQ_G4, SQ_H4,
    SQ_A5, SQ_B5, SQ_C5, SQ_D5, SQ_E5, SQ_F5, SQ_G5, SQ_H5,
    SQ_A6, SQ_B6, SQ_C6, SQ_D6, SQ_E6, SQ_F6, SQ_G6, SQ_H6,
    SQ_A7, SQ_B7, SQ_C7, SQ_D7, SQ_E7, SQ_F7, SQ_G7, SQ_H7,
    SQ_A8, SQ_B8, SQ_C8, SQ_D8, SQ_E8, SQ_F8, SQ_G8, SQ_H8,
    NO_SQ = 64, SQUARE_NB = 64
};

// Move encoding (16 bits):
//   bits 0-5   from square
//   bits 6-11  to square
//   bits 12-13 promotion piece (KNIGHT..QUEEN) when type == 1
//   bits 14-15 special: 0 = normal, 1 = promotion, 2 = en passant, 3 = castling
using Move = uint16_t;

constexpr Move MOVE_NONE = 0;
constexpr Move MOVE_NULL = 65;

constexpr Move make_move(Square from, Square to) {
    return Move(int(from) | (int(to) << 6));
}
constexpr Move make_promo_move(Square from, Square to, PieceType pt) {
    return Move(int(from) | (int(to) << 6) | ((pt - KNIGHT) << 12) | (1 << 14));
}
constexpr Move make_ep_move(Square from, Square to) {
    return Move(int(from) | (int(to) << 6) | (2 << 14));
}
constexpr Move make_castle_move(Square from, Square to) {
    return Move(int(from) | (int(to) << 6) | (3 << 14));
}

constexpr Square from_sq(Move m) { return Square(m & 63); }
constexpr Square to_sq(Move m) { return Square((m >> 6) & 63); }
constexpr PieceType promo_type(Move m) { return PieceType(((m >> 12) & 3) + KNIGHT); }
constexpr int move_special(Move m) { return (m >> 14) & 3; }
constexpr bool is_promo(Move m) { return move_special(m) == 1; }
constexpr bool is_ep(Move m) { return move_special(m) == 2; }
constexpr bool is_castle(Move m) { return move_special(m) == 3; }

constexpr Color operator~(Color c) { return Color(c ^ 1); }

constexpr Piece make_piece(Color c, PieceType pt) { return Piece((c << 3) + pt + 1); }
constexpr Color color_of(Piece pc) { return Color(pc >> 3); }
constexpr PieceType type_of(Piece pc) { return PieceType((pc & 7) - 1); }
constexpr bool is_ok(Square s) { return s >= SQ_A1 && s <= SQ_H8; }

constexpr int file_of(Square s) { return int(s) & 7; }
constexpr int rank_of(Square s) { return int(s) >> 3; }
constexpr Square make_square(int f, int r) { return Square(r * 8 + f); }
constexpr Square flip_rank(Square s) { return Square(int(s) ^ 56); }
constexpr int relative_rank(Color c, Square s) { return rank_of(s) ^ (c == BLACK ? 7 : 0); }
constexpr Square relative_square(Color c, Square s) { return c == WHITE ? s : flip_rank(s); }
constexpr Bitboard square_bb(Square s) { return 1ULL << s; }

// Castling rights
enum CastlingRight : int {
    NO_CASTLING = 0,
    WHITE_OO = 1, WHITE_OOO = 2, BLACK_OO = 4, BLACK_OOO = 8,
    WHITE_CASTLING = WHITE_OO | WHITE_OOO,
    BLACK_CASTLING = BLACK_OO | BLACK_OOO,
    ANY_CASTLING = WHITE_CASTLING | BLACK_CASTLING
};

enum Bound : int { BOUND_NONE, BOUND_UPPER, BOUND_LOWER, BOUND_EXACT };

// Score constants
constexpr int VALUE_ZERO = 0;
constexpr int VALUE_DRAW = 0;
constexpr int VALUE_MATE = 32000;
constexpr int VALUE_INFINITE = 32500;
constexpr int VALUE_NONE = 32501;

constexpr int MATE_IN_MAX_PLY = VALUE_MATE - 2 * 128;
constexpr int MAX_PLY = 128;

// Material values used by search / SEE (centipawns)
constexpr int PieceValue[PIECE_TYPE_NB + 1] = { 100, 320, 330, 500, 900, 0, 0 };

inline int mate_in(int ply) { return VALUE_MATE - ply; }
inline int mated_in(int ply) { return -VALUE_MATE + ply; }

inline std::string sq_to_str(Square s) {
    std::string str;
    str += char('a' + file_of(s));
    str += char('1' + rank_of(s));
    return str;
}

inline Square str_to_sq(const std::string& s) {
    return make_square(s[0] - 'a', s[1] - '1');
}

inline std::string move_to_uci(Move m) {
    if (m == MOVE_NONE)
        return "0000";
    std::string s = sq_to_str(from_sq(m)) + sq_to_str(to_sq(m));
    if (is_promo(m))
        s += "nbrq"[promo_type(m) - KNIGHT];
    return s;
}
