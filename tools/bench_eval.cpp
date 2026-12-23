// Micro-benchmark for the NNUE hot paths (forward pass, accumulator updates,
// full refresh). Not part of the engine build.
#include "nnue.h"
#include "position.h"

#include <chrono>
#include <cstdio>
#include "eval.h"

void init_zobrist();

static double ms_since(std::chrono::steady_clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(
               std::chrono::steady_clock::now() - t0).count();
}

int main(int argc, char** argv) {
    const char* net = argc > 1 ? argv[1] : "nets/nimbus_v10_halfkp.nnue";
    const char* fen = argc > 2 ? argv[2]
        : "r1bq1rk1/pp2ppbp/2np1np1/8/3NP3/2N1BP2/PPPQ2PP/R3KB1R w KQ - 0 9";

    Position pos;
    init_bitboards();
    init_zobrist();
    init_eval();
    pos.set(fen);
    if (!nnue_load(net)) {
        std::printf("net load failed\n");
        return 1;
    }
    nnue_set_enabled(true);
    nnue_refresh(pos);

    volatile int sink = 0;

    const int N = 200000;
    auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < N; i++)
        sink += nnue_evaluate(pos);
    double t_eval = ms_since(t0) / N * 1e6;  // ns

    const int R = 20000;
    t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < R; i++)
        sink += nnue_verify(pos);  // full refresh + compare
    double t_refresh = ms_since(t0) / R * 1e6;

    const Move m = make_move(SQ_C3, SQ_D5);  // quiet knight move
    const int M = 100000;
    t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < M; i++) {
        pos.do_move(m);
        pos.undo_move(m);
    }
    double t_move = ms_since(t0) / M * 1e6;

    const int K = 100000;  // king move: king bookkeeping + per-persp refresh
    const Move km = make_move(SQ_E1, SQ_D1);
    t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < K; i++) {
        pos.do_move(km);
        pos.undo_move(km);
    }
    double t_kmove = ms_since(t0) / K * 1e6;

    std::printf("net %s\n  eval %.3f us | refresh %.3f us | move %.3f us | kingmove %.3f us  (sink %d)\n",
                net, t_eval / 1e3, t_refresh / 1e3, t_move / 1e3, t_kmove / 1e3, sink);
    return 0;
}
