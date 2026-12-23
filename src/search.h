#pragma once

#include "position.h"
#include "tt.h"

#include <atomic>
#include <chrono>
#include <cstring>

struct SearchLimits {
    int64_t wtime = 0, btime = 0, winc = 0, binc = 0;
    int movestogo = 0;
    int depth = 0;
    int movetime = 0;
    int overhead = 30;
    uint64_t nodes = 0;
    bool infinite = false;
    bool ponder = false;
};

class Search {
public:
    explicit Search(TranspositionTable& tt, int threadId = 0);

    Move think(Position& pos, const SearchLimits& limits, std::atomic<bool>& externalStop,
               std::atomic<bool>& ponderHit);

    Move ponder_move() const { return pvLen[0] > 1 ? pvTable[0][1] : MOVE_NONE; }

    void clear_state() {
        std::memset(history, 0, sizeof(history));
        std::memset(killers, 0, sizeof(killers));
        std::memset(countermove, 0, sizeof(countermove));
        std::memset(contHist, 0, sizeof(contHist));
        std::memset(contHist2, 0, sizeof(contHist2));
        std::memset(pawnHist, 0, sizeof(pawnHist));
        std::memset(corrHist, 0, sizeof(corrHist));
    }
    uint64_t node_count() const { return nodes; }

private:
    using Clock = std::chrono::steady_clock;

    int negamax(Position& pos, int depth, int alpha, int beta, int ply, bool isPV,
                bool nullAllowed, Move excluded = MOVE_NONE);
    int quiesce(Position& pos, int alpha, int beta, int ply);
    bool check_time();
    void set_time_limits();
    int64_t elapsed_ms() const;
    void update_pv(int ply, Move m);
    void score_moves(const Position& pos, const MoveList& list, int* scores, int* seeVals,
                     Move ttMove, Move prev, int ply);
    void print_info(int depth, int score);
    void apply_tb_root(Position& pos);
    bool root_allowed(Move m) const;
    static int score_to_tt(int score, int ply) {
        return score > MATE_IN_MAX_PLY ? score + ply : (score < -MATE_IN_MAX_PLY ? score - ply : score);
    }
    static int score_from_tt(int score, int ply) {
        return score > MATE_IN_MAX_PLY ? score - ply : (score < -MATE_IN_MAX_PLY ? score + ply : score);
    }

    TranspositionTable& tt;
    const int threadId;
    SearchLimits limits;
    std::atomic<bool>* externalStop = nullptr;
    std::atomic<bool>* ponderHit = nullptr;
    std::atomic<bool> stopRequested{false};
    bool pondering = false;
    Color rootColor = WHITE;

    Clock::time_point startTime;
    int64_t softLimitMs = INT64_MAX;
    int64_t hardLimitMs = INT64_MAX;
    bool clockBased = false;
    int completedDepth = 0;

    uint64_t nodes = 0;
    int seldepth = 0;

    Move killers[MAX_PLY + 2][2];
    int history[COLOR_NB][SQUARE_NB][SQUARE_NB];
    // countermove[prevMoverColor][prevPieceType][prevTo] -> best quiet reply
    Move countermove[COLOR_NB][PIECE_TYPE_NB][SQUARE_NB];
    // continuation history: [prevPieceType][prevTo][pieceType][to]
    int contHist[PIECE_TYPE_NB][SQUARE_NB][PIECE_TYPE_NB][SQUARE_NB];
    int contHist2[PIECE_TYPE_NB][SQUARE_NB][PIECE_TYPE_NB][SQUARE_NB];
    // pawn history: [pawnKey & 4095][pieceType][to], quiet moves only
    int pawnHist[4096][PIECE_TYPE_NB][SQUARE_NB];
    // static-eval correction history: average (search score - eval) per pawn structure
    int corrHist[COLOR_NB][16384];
    Move prevMoveAtPly[MAX_PLY + 2];
    uint8_t prevPtAtPly[MAX_PLY + 2];
    uint8_t prevToAtPly[MAX_PLY + 2];
    int staticEvalAtPly[MAX_PLY + 2];
    Move pvTable[MAX_PLY + 2][MAX_PLY + 2];
    int pvLen[MAX_PLY + 2];

    bool restrictRoot = false;
    Move rootAllowed[256];
    int nRootAllowed = 0;
};
