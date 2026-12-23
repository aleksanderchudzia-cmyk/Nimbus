#include "eval.h"
#include "position.h"
#include "search.h"
#include "tt.h"
#include <atomic>
#include <cstdio>

int main() {
    init_bitboards();
    init_zobrist();
    init_eval();

    Position pos;
    TranspositionTable tt(16);
    Search search(tt);

    for (int ply = 0; ply < 120; ply++) {
        if (pos.is_draw()) {
            std::printf("draw detected at ply %d\n", ply);
            break;
        }
        MoveList list;
        pos.generate_pseudo_legal(list);
        int legal = 0;
        for (Move m : list)
            if (pos.is_legal(m))
                legal++;
        if (!legal) {
            std::printf("game over at ply %d (%s)\n", ply, pos.in_check() ? "mate" : "stalemate");
            break;
        }

        SearchLimits lim;
        lim.depth = 6;
        lim.movetime = 60;
        std::atomic<bool> stopFlag{false};
        Move best = search.think(pos, lim, stopFlag);
        if (best == MOVE_NONE) {
            std::printf("ERROR: no move returned\n");
            return 1;
        }
        std::string uci = move_to_uci(best);
        if (!pos.do_move(best)) {
            std::printf("ERROR: illegal move %s at ply %d\n", uci.c_str(), ply);
            return 1;
        }
        if (ply % 10 == 0)
            std::printf("ply %3d: %s\n", ply, uci.c_str());
        std::fflush(stdout);
    }
    std::printf("OK final fen: %s\n", pos.fen().c_str());
    return 0;
}
