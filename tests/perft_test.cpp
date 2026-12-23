#include "position.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <chrono>

struct PerftCase {
    const char* fen;
    uint64_t expected[6];
};

static const PerftCase Cases[] = {
    {"rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
     {0, 20, 400, 8902, 197281, 4865609}},
    {"r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
     {0, 48, 2039, 97862, 4085603, 0}},
    {"8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
     {0, 14, 191, 2812, 43238, 674624}},
    {"r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
     {0, 6, 264, 9467, 422333, 0}},
    {"rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
     {0, 44, 1486, 62379, 2103487, 0}},
    {"r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
     {0, 46, 2079, 89890, 3894594, 0}},
};

int main(int argc, char** argv) {
    init_bitboards();
    init_zobrist();

    int maxDepth = argc > 1 ? atoi(argv[1]) : 4;
    int failures = 0;

    for (const auto& tc : Cases) {
        Position pos;
        pos.set(tc.fen);
        for (int d = 1; d <= maxDepth; d++) {
            if (tc.expected[d] == 0)
                break;
            auto t0 = std::chrono::steady_clock::now();
            uint64_t n = pos.perft(d);
            auto t1 = std::chrono::steady_clock::now();
            double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
            bool ok = n == tc.expected[d];
            if (!ok) failures++;
            std::printf("%-6s d%d nodes=%llu expected=%llu  %.1fms (%s)\n",
                        ok ? "OK" : "FAIL", d, (unsigned long long)n,
                        (unsigned long long)tc.expected[d], ms, tc.fen);
        }
    }
    if (failures)
        std::printf("\n%d FAILURES\n", failures);
    else
        std::printf("\nALL PERFT TESTS PASSED\n");
    return failures != 0;
}
