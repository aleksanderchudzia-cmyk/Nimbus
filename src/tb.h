#pragma once

#include "position.h"

#include <string>

namespace tb {

constexpr int UNAVAILABLE = 99;

struct RootMove {
    int from;
    int to;
    int promo;  // PieceType, or -1 if not a promotion
    bool ep;
    int wdl;    // -2..2, side to move POV
    int dtz;    // plies to the next zeroing move (0 for draws)
};

bool init(const std::string& path);
int largest();
bool available(const Position& pos);
int probe_wdl(const Position& pos);

// Thread 0 only (Fathom root probing is not thread safe).
int probe_root_moves(const Position& pos, RootMove* out, int maxMoves);

}  // namespace tb
