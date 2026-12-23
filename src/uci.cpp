#include "book.h"
#include "eval.h"
#include "nnue.h"
#include "position.h"
#include "search.h"
#include "search_params.h"
#include "tb.h"
#include "tt.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace {

const char* StartFEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

Position pos;
TranspositionTable tt(64);
std::vector<std::unique_ptr<Search>> workers;
int numThreads = 1;
OpeningBook book;
bool ownBook = true;
std::string bookFile = "books/nimbus_book.txt";
int bookMaxPly = 24;
std::string evalFile = "nets/nimbus.nnue";
bool useNnue = false;
std::string syzygyPath;
int moveOverhead = 30;

std::thread searchThread;
std::atomic<bool> stopFlag{false};
std::atomic<bool> searching{false};
std::atomic<bool> ponderHitFlag{false};

void rebuild_workers() {
    std::vector<std::unique_ptr<Search>> next;
    next.reserve(size_t(numThreads));
    for (int i = 0; i < numThreads; i++)
        next.push_back(std::make_unique<Search>(tt, i));
    workers.swap(next);
}

void stop_and_join() {
    stopFlag.store(true, std::memory_order_relaxed);
    if (searchThread.joinable())
        searchThread.join();
    stopFlag.store(false, std::memory_order_relaxed);
    searching.store(false, std::memory_order_relaxed);
}

void print_board() {
    std::cout << "\n";
    for (int r = 7; r >= 0; r--) {
        std::cout << " " << (r + 1) << " ";
        for (int f = 0; f < 8; f++) {
            Piece pc = pos.piece_on(make_square(f, r));
            std::cout << " " << (pc == NO_PIECE ? '.' : " PNBRQK  pnbrqk"[pc]) << " ";
        }
        std::cout << "\n";
    }
    std::cout << "    a  b  c  d  e  f  g  h\n\n";
    std::cout << "Fen: " << pos.fen() << "\n";
    std::cout << "Key: " << pos.key << "\n\n";
}

Move parse_move(Position& p, const std::string& str) {
    if (str.size() < 4)
        return MOVE_NONE;
    Square from = str_to_sq(str.substr(0, 2));
    Square to = str_to_sq(str.substr(2, 2));
    PieceType promo = NO_PIECE_TYPE;
    if (str.size() > 4) {
        switch (str[4]) {
        case 'n': promo = KNIGHT; break;
        case 'b': promo = BISHOP; break;
        case 'r': promo = ROOK; break;
        case 'q': promo = QUEEN; break;
        default: break;
        }
    }

    MoveList list;
    p.generate_pseudo_legal(list);
    for (Move m : list) {
        if (from_sq(m) != from || to_sq(m) != to)
            continue;
        if (is_promo(m)) {
            if (promo == NO_PIECE_TYPE)
                promo = QUEEN;
            if (promo_type(m) != promo)
                continue;
        }
        if (p.is_legal(m))
            return m;
    }
    return MOVE_NONE;
}

void cmd_position(std::istringstream& is) {
    stop_and_join();
    std::string token;
    is >> token;

    if (token == "startpos") {
        pos.set(StartFEN);
        is >> token;  // may be "moves"
    } else if (token == "fen") {
        std::string fen;
        while (is >> token && token != "moves")
            fen += token + " ";
        pos.set(fen);
    }

    if (token == "moves") {
        std::string mv;
        while (is >> mv) {
            Move m = parse_move(pos, mv);
            if (m == MOVE_NONE)
                break;
            if (!pos.do_move(m))
                break;
        }
    }
}

void cmd_go(std::istringstream& is) {
    SearchLimits lim;
    std::string token;
    while (is >> token) {
        if (token == "wtime") is >> lim.wtime;
        else if (token == "btime") is >> lim.btime;
        else if (token == "winc") is >> lim.winc;
        else if (token == "binc") is >> lim.binc;
        else if (token == "movestogo") is >> lim.movestogo;
        else if (token == "depth") is >> lim.depth;
        else if (token == "movetime") is >> lim.movetime;
        else if (token == "nodes") is >> lim.nodes;
        else if (token == "infinite") lim.infinite = true;
        else if (token == "ponder") lim.ponder = true;
    }

    lim.overhead = moveOverhead;
    stop_and_join();

    if (ownBook && !lim.infinite && !lim.ponder && bookMaxPly > 0 &&
        pos.gamePly < bookMaxPly) {
        Move bm;
        if (book.probe(pos, bm)) {
            std::cout << "info string book move " << move_to_uci(bm) << std::endl;
            std::cout << "bestmove " << move_to_uci(bm) << std::endl;
            return;
        }
    }

    ponderHitFlag.store(false, std::memory_order_relaxed);
    stopFlag.store(false, std::memory_order_relaxed);
    searching.store(true, std::memory_order_relaxed);
    searchThread = std::thread([lim]() {
        const int n = int(workers.size());
        std::vector<std::unique_ptr<Position>> positions;
        positions.reserve(size_t(n));
        for (int i = 0; i < n; i++)
            positions.push_back(std::make_unique<Position>(pos));

        Move best = MOVE_NONE;
        std::thread mainWorker([&] {
            best = workers[0]->think(*positions[0], lim, stopFlag, ponderHitFlag);
        });
        std::vector<std::thread> helpers;
        helpers.reserve(size_t(n > 0 ? n - 1 : 0));
        for (int i = 1; i < n; i++)
            helpers.emplace_back([&, i] {
                workers[size_t(i)]->think(*positions[size_t(i)], lim, stopFlag, ponderHitFlag);
            });
        mainWorker.join();
        // The main worker is done (or the GUI stopped us): release the helpers.
        stopFlag.store(true, std::memory_order_relaxed);
        for (auto& h : helpers)
            h.join();

        // While pondering, stay silent until the GUI decides (ponderhit/stop).
        while (lim.ponder && !stopFlag.load(std::memory_order_relaxed) &&
               !ponderHitFlag.load(std::memory_order_relaxed))
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        std::cout << "bestmove " << move_to_uci(best);
        Move pm = workers[0]->ponder_move();
        if (pm != MOVE_NONE && pm != best)
            std::cout << " ponder " << move_to_uci(pm);
        std::cout << std::endl;
        searching.store(false, std::memory_order_relaxed);
    });
}

void cmd_perft(std::istringstream& is) {
    int depth = 1;
    is >> depth;
    stop_and_join();
    auto t0 = std::chrono::steady_clock::now();
    uint64_t nodes = pos.perft(depth);
    auto t1 = std::chrono::steady_clock::now();
    double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    std::cout << "perft " << depth << " nodes " << nodes << " time " << ms << "ms" << std::endl;
}

void cmd_setoption(std::istringstream& is) {
    std::string token, name, value;
    is >> token;  // "name"
    while (is >> token && token != "value")
        name += token + " ";
    while (is >> token)
        value += token + " ";
    while (!name.empty() && name.back() == ' ')
        name.pop_back();
    while (!value.empty() && value.back() == ' ')
        value.pop_back();

    if (name == "Hash") {
        stop_and_join();
        int mb = std::max(1, std::min(4096, std::atoi(value.c_str())));
        tt.resize(size_t(mb));
    } else if (name == "Threads") {
        stop_and_join();
        numThreads = std::max(1, std::min(64, std::atoi(value.c_str())));
        rebuild_workers();
    } else if (name == "Clear Hash") {
        stop_and_join();
        tt.clear();
    } else if (name == "OwnBook") {
        ownBook = (value == "true" || value == "1");
    } else if (name == "BookFile") {
        stop_and_join();
        bookFile = value;
        book.load(bookFile);
    } else if (name == "BookMaxPly") {
        bookMaxPly = std::max(0, std::min(60, std::atoi(value.c_str())));
    } else if (name == "Move Overhead") {
        moveOverhead = std::max(0, std::min(5000, std::atoi(value.c_str())));
    } else if (name == "SyzygyPath") {
        stop_and_join();
        syzygyPath = value;
        if (tb::init(syzygyPath))
            std::cout << "info string syzygy: tables up to " << tb::largest()
                      << " men\n";
        else
            std::cout << "info string syzygy: no tables loaded\n";
    } else if (name == "Ponder") {
        // Pondering is driven by the GUI via "go ponder"/"ponderhit".
    } else if (name == "UseNNUE") {
        stop_and_join();
        useNnue = (value == "true" || value == "1");
        nnue_set_enabled(useNnue);
        // Accumulators are only maintained while NNUE is enabled, so rebuild
        // them when switching on.
        if (useNnue)
            nnue_refresh(pos);
    } else if (name == "EvalFile") {
        stop_and_join();
        evalFile = value;
        if (!nnue_load(evalFile))
            std::cerr << "info string NNUE not loaded (" << nnue_description() << ")\n";
        nnue_set_enabled(useNnue);
        nnue_refresh(pos);
    } else if (name == "NNUEScale") {
        stop_and_join();
        nnue_set_scale(std::atoi(value.c_str()));
    } else if (name == "EvalParams") {
        stop_and_join();
        if (value.empty() || value == "<empty>")
            std::cout << "info string eval params: built-in defaults\n";
        else if (eval_load_params(value))
            std::cout << "info string eval params loaded: " << value << "\n";
        else
            std::cerr << "info string eval params not loaded: " << value << "\n";
    } else if (name == "SearchParams") {
        stop_and_join();
        if (value.empty() || value == "<empty>")
            std::cout << "info string search params: built-in defaults\n";
        else if (search_params_load(value))
            std::cout << "info string search params loaded: " << value << "\n";
        else
            std::cerr << "info string search params not loaded: " << value << "\n";
    }
    // Other options (Threads, etc.) are accepted and ignored.
}

void cmd_nnuecheck(std::istringstream& is) {
    stop_and_join();
    int steps = 200;
    is >> steps;
    if (!nnue_enabled()) {
        std::cout << "nnuecheck no-net" << std::endl;
        return;
    }

    std::mt19937 rng(1234567);
    std::vector<Move> played;
    bool ok = nnue_verify(pos);
    int done = 0;

    for (int i = 0; i < steps && ok; i++) {
        MoveList list;
        pos.generate_pseudo_legal(list);
        std::vector<Move> legal;
        for (Move m : list)
            if (pos.is_legal(m))
                legal.push_back(m);
        if (legal.empty())
            break;

        if (i % 7 == 0 && !pos.in_check()) {
            pos.do_null_move();
            ok = nnue_verify(pos);
            pos.undo_null_move();
            ok = ok && nnue_verify(pos);
            if (!ok)
                break;
        }

        Move m = legal[rng() % legal.size()];
        if (!pos.do_move(m))
            break;
        played.push_back(m);
        done++;
        ok = nnue_verify(pos);
    }

    while (!played.empty()) {
        pos.undo_move(played.back());
        played.pop_back();
    }
    ok = ok && nnue_verify(pos);

    std::cout << "nnuecheck " << (ok ? "ok" : "FAIL") << " moves " << done << std::endl;
}

}  // namespace

int main(int argc, char** argv) {
    init_bitboards();
    init_zobrist();
    init_eval();
    rebuild_workers();
    pos.set(StartFEN);

    std::string dir = ".";
    if (argc > 0) {
        std::string exePath = argv[0];
        size_t sep = exePath.find_last_of("/\\");
        dir = sep == std::string::npos ? "." : exePath.substr(0, sep);
    }

    if (!nnue_load(evalFile)) {
        for (const std::string& candidate : {dir + "/nets/nimbus.nnue",
                                             dir + "/../nets/nimbus.nnue"}) {
            if (nnue_load(candidate)) {
                evalFile = candidate;
                break;
            }
        }
    }
    if (!syzygyPath.empty())
        tb::init(syzygyPath);
    else
        for (const std::string& candidate : {dir + "/syzygy", dir + "/../syzygy"}) {
            if (tb::init(candidate)) {
                syzygyPath = candidate;
                break;
            }
        }

    nnue_set_enabled(useNnue);
    nnue_refresh(pos);
    std::string features = "lazy SMP (Threads), TM v3, SEE, singular+double ext, ";
#ifndef NIMBUS_NO_PROBCUT
    features += "ProbCut, ";
#endif
    features += "razoring, NMP-verify, IIR, MDP, log-LMR, pawn+contHist2, threat/quiet-check ordering";
#ifndef NIMBUS_NO_CORR
    features += ", correction hist";
#endif
    auto printBanner = [&]() {
        std::string evalInfo = "PeSTO (+king safety, threats, pawn hash, space, imbalance, rook7/phalanx/bad-bishop/hanging, endgame conversion)";
        if (nnue_enabled()) {
            std::string ver;
            size_t sep = evalFile.find_last_of("/\\");
            std::string base = sep == std::string::npos ? evalFile : evalFile.substr(sep + 1);
            size_t pos = base.rfind("_e");
            if (pos != std::string::npos) {
                size_t i = pos + 2;
                while (i < base.size() && base[i] >= '0' && base[i] <= '9') ++i;
                if (i > pos + 2) ver = " (v" + base.substr(pos + 2, i - pos - 2) + ")";
            }
            evalInfo = "NNUE" + ver;
        }
        std::cerr << "info string Nimbus v4.0 (nnue 1.0) | search: " << features << " | eval: "
                  << evalInfo << " | tb: "
                  << (tb::largest() > 0 ? std::to_string(tb::largest()) + "-men" : "off")
                  << "\n";
    };

    if (!book.load(bookFile)) {
        for (const std::string& candidate : {dir + "/books/nimbus_book.txt",
                                             dir + "/../books/nimbus_book.txt"}) {
            if (book.load(candidate)) {
                bookFile = candidate;
                break;
            }
        }
    }

    std::string line;
    bool bannerPrinted = false;
    while (std::getline(std::cin, line)) {
        std::istringstream is(line);
        std::string cmd;
        is >> cmd;

        if (cmd == "uci") {
            std::cout << "id name Nimbus v4.0 (nnue 1.0)" << std::endl;
            std::cout << "id author Qoder" << std::endl;
            std::cout << "option name Hash type spin default 64 min 1 max 4096" << std::endl;
            std::cout << "option name Threads type spin default 1 min 1 max 64" << std::endl;
            std::cout << "option name Clear Hash type button" << std::endl;
            std::cout << "option name OwnBook type check default true" << std::endl;
            std::cout << "option name BookFile type string default books/nimbus_book.txt" << std::endl;
            std::cout << "option name BookMaxPly type spin default 24 min 0 max 60" << std::endl;
            std::cout << "option name Ponder type check default false" << std::endl;
            std::cout << "option name Move Overhead type spin default 30 min 0 max 5000" << std::endl;
            std::cout << "option name UseNNUE type check default false" << std::endl;
            std::cout << "option name EvalFile type string default nets/nimbus.nnue" << std::endl;
            std::cout << "option name NNUEScale type spin default 100 min 50 max 200" << std::endl;
            std::cout << "option name EvalParams type string default" << std::endl;
            std::cout << "option name SearchParams type string default <empty>" << std::endl;
            std::cout << "option name SyzygyPath type string default <empty>" << std::endl;
            std::cout << "uciok" << std::endl;
        } else if (cmd == "isready") {
            if (!bannerPrinted) {
                printBanner();
                bannerPrinted = true;
            }
            std::cout << "readyok" << std::endl;
        } else if (cmd == "ucinewgame") {
            stop_and_join();
            tt.clear();
            for (auto& w : workers)
                w->clear_state();
            pos.set(StartFEN);
        } else if (cmd == "position") {
            cmd_position(is);
        } else if (cmd == "go") {
            cmd_go(is);
        } else if (cmd == "stop") {
            stopFlag.store(true, std::memory_order_relaxed);
        } else if (cmd == "ponderhit") {
            ponderHitFlag.store(true, std::memory_order_relaxed);
        } else if (cmd == "quit") {
            stopFlag.store(true, std::memory_order_relaxed);
            if (searchThread.joinable())
                searchThread.join();
            break;
        } else if (cmd == "setoption") {
            cmd_setoption(is);
        } else if (cmd == "san") {
            stop_and_join();
            std::string mv;
            is >> mv;
            Move m = parse_move(pos, mv);
            std::cout << "san " << (m == MOVE_NONE ? "?" : pos.to_san(m)) << std::endl;
        } else if (cmd == "status") {
            stop_and_join();
            MoveList list;
            pos.generate_pseudo_legal(list);
            int legal = 0;
            std::string legalMoves;
            for (Move m : list) {
                if (pos.is_legal(m)) {
                    legal++;
                    legalMoves += " " + move_to_uci(m);
                }
            }
            std::cout << "status fen " << pos.fen() << " legal " << legal
                      << " incheck " << (pos.in_check() ? 1 : 0)
                      << " moves" << legalMoves << std::endl;
        } else if (cmd == "d") {
            print_board();
        } else if (cmd == "perft") {
            cmd_perft(is);
        } else if (cmd == "eval") {
            std::cout << "static eval: " << evaluate(pos) << " cp" << std::endl;
            if (nnue_enabled())
                std::cout << "nnue eval: " << nnue_evaluate(pos) << " cp" << std::endl;
        } else if (cmd == "terms") {
            std::cout << "terms";
            for (int v : eval_terms(pos))
                std::cout << ' ' << v;
            std::cout << std::endl;
        } else if (cmd == "see") {
            stop_and_join();
            std::string mv;
            is >> mv;
            Move m = parse_move(pos, mv);
            if (m == MOVE_NONE)
                std::cout << "see " << mv << " illegal" << std::endl;
            else
                std::cout << "see " << mv << " " << pos.see(m) << std::endl;
        } else if (cmd == "nnuecheck") {
            cmd_nnuecheck(is);
        } else if (cmd == "tb") {
            int w = tb::probe_wdl(pos);
            std::cout << "tb " << (w == tb::UNAVAILABLE ? std::string("na")
                                                        : std::to_string(w))
                      << std::endl;
        }
    }

    stopFlag.store(true, std::memory_order_relaxed);
    if (searchThread.joinable())
        searchThread.join();
    return 0;
}
