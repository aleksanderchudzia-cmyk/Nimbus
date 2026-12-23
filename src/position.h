#pragma once

#include "types.h"
#include "bitboard.h"

#include <string>
#include <vector>

constexpr int NNUE_H1 = 512;

struct StateInfo {
    Key key;
    int castlingRights;
    Square epSquare;
    int halfmoveClock;
    int fullmoveNumber;
    Piece capturedPiece;
    // Whether an NNUE accumulator snapshot was pushed for this state.
    // The snapshot lives in Position::nnueAccStack so that PeSTO play pays
    // nothing for it.
    uint8_t hasNnueAcc = 0;
};

class MoveList {
public:
    void add(Move m) { moves[size++] = m; }
    int size = 0;
    Move moves[256];
    Move* begin() { return moves; }
    Move* end() { return moves + size; }
    const Move* begin() const { return moves; }
    const Move* end() const { return moves + size; }
    Move operator[](int i) const { return moves[i]; }
};

class Position {
public:
    Position();
    Position(const Position& other);
    Position& operator=(const Position&) = delete;

    void set(const std::string& fen);
    std::string fen() const;

    // Returns false (and leaves the position untouched) if the move is illegal.
    bool do_move(Move m);
    void undo_move(Move m);
    void do_null_move();
    void undo_null_move();

    Bitboard attackers_to(Square s, Bitboard occ) const;
    Bitboard attackers_to(Square s) const { return attackers_to(s, occupied); }
    bool is_square_attacked(Square s, Color by) const;
    bool in_check() const { return is_square_attacked(king_sq(sideToMove), ~sideToMove); }

    bool is_capture(Move m) const {
        return move_special(m) == 2 || board[to_sq(m)] != NO_PIECE;
    }
    bool is_quiet(Move m) const { return !is_capture(m) && !is_promo(m); }
    bool is_legal(Move m);
    int see(Move m) const;  // static exchange evaluation, from side to move POV

    void generate_pseudo_legal(MoveList& list, bool capturesOnly = false) const;
    bool is_draw() const;  // 50-move rule or repetition in the game tree
    int repetitions() const;

    std::string to_san(Move m);  // SAN of a legal move in this position

    uint64_t perft(int depth);

    Bitboard pieces(PieceType pt) const { return byType[pt]; }
    Bitboard pieces(Color c, PieceType pt) const { return byType[pt] & byColor[c]; }
    Bitboard pieces(Color c) const { return byColor[c]; }
    Piece piece_on(Square s) const { return board[s]; }
    Square king_sq(Color c) const { return lsb(byType[KING] & byColor[c]); }
    bool has_non_pawn_material(Color c) const {
        return (byType[KNIGHT] | byType[BISHOP] | byType[ROOK] | byType[QUEEN]) & byColor[c];
    }

    Bitboard byType[PIECE_TYPE_NB];
    Bitboard byColor[COLOR_NB];
    Bitboard occupied;
    Piece board[SQUARE_NB];
    Color sideToMove;
    int castlingRights;
    Square epSquare;
    int halfmoveClock;
    int fullmoveNumber;
    Key key;
    Key pawnKey;
    int gamePly;

    // NNUE accumulator per perspective (indexed by Color).
    int32_t nnueAcc[COLOR_NB][NNUE_H1];

    StateInfo* st;
    std::vector<StateInfo> stateStack;
    std::vector<int32_t> nnueAccStack;  // saved accumulators, NNUE mode only
    std::vector<Key> posHistory;

private:
    void put_piece(Square s, Piece pc);
    void remove_piece(Square s, Piece pc);
    void move_piece(Square from, Square to);
    Key compute_key() const;
    void add_pawn_moves(MoveList& list, Square from, Square to) const;
};

extern Key ZobristPSQ[PIECE_NB][SQUARE_NB];
extern Key ZobristCastling[16];
extern Key ZobristEp[8];
extern Key ZobristSide;
extern int CastlingRightsMask[SQUARE_NB];

void init_zobrist();
