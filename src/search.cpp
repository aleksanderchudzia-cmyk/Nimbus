#include "search.h"
#include "eval.h"
#include "nnue.h"
#include "search_params.h"
#include "tb.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <cstdlib>
#include <iostream>

namespace {
constexpr int TB_WIN_SCORE = 20000;

// Draw score from the side-to-move perspective. The root side always sees a
// draw as -contempt, so with contempt > 0 it avoids repetitions/50-move
// draws when it has better options; parity of ply gives the relative sign.
inline int draw_score(int ply) { return (ply & 1) ? sp.contempt : -sp.contempt; }

// History gravity: values converge towards ~16384 instead of saturating, so
// stale entries fade and fresh ones keep their relative weight.
void bump_history(int& h, int bonus) {
    h += bonus - h * std::abs(bonus) / 16384;
    h = std::clamp(h, -16384, 16384);
}
}

Search::Search(TranspositionTable& t, int id) : tt(t), threadId(id) {
    std::memset(history, 0, sizeof(history));
    std::memset(killers, 0, sizeof(killers));
    std::memset(countermove, 0, sizeof(countermove));
    std::memset(contHist, 0, sizeof(contHist));
    std::memset(contHist2, 0, sizeof(contHist2));
    std::memset(pawnHist, 0, sizeof(pawnHist));
    std::memset(corrHist, 0, sizeof(corrHist));
    std::memset(prevMoveAtPly, 0, sizeof(prevMoveAtPly));
    std::memset(prevPtAtPly, 0, sizeof(prevPtAtPly));
    std::memset(prevToAtPly, 0, sizeof(prevToAtPly));
    std::memset(pvLen, 0, sizeof(pvLen));
    std::memset(pvTable, 0, sizeof(pvTable));
}

int64_t Search::elapsed_ms() const {
    return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - startTime).count();
}

bool Search::check_time() {
    if (externalStop && externalStop->load(std::memory_order_relaxed)) {
        stopRequested.store(true, std::memory_order_relaxed);
        return true;
    }
    if (pondering) {
        if (ponderHit && ponderHit->load(std::memory_order_relaxed)) {
            // Ponder move was played: the clock for our own move starts now.
            pondering = false;
            startTime = Clock::now();
            set_time_limits();
        } else {
            return false;  // no time-based stopping while pondering
        }
    }
    if (limits.nodes && nodes >= limits.nodes) {
        stopRequested.store(true, std::memory_order_relaxed);
        return true;
    }
    // Soft deadline enforced inside the search too: a single deep iteration
    // can run 2-4x longer than the previous one, and checking only between
    // iterations lets it overrun the planned budget (the clock then bleeds
    // several seconds per move).
    if (clockBased && !pondering && completedDepth >= 4 && softLimitMs != INT64_MAX &&
        elapsed_ms() >= softLimitMs) {
        stopRequested.store(true, std::memory_order_relaxed);
        return true;
    }
    if (hardLimitMs != INT64_MAX && elapsed_ms() >= hardLimitMs) {
        stopRequested.store(true, std::memory_order_relaxed);
        return true;
    }
    return false;
}

void Search::set_time_limits() {
    const int64_t overhead = limits.overhead;
    clockBased = false;

    if (limits.movetime > 0) {
        softLimitMs = hardLimitMs = std::max<int64_t>(1, limits.movetime - overhead);
        return;
    }
    if (limits.infinite || limits.depth > 0) {
        softLimitMs = hardLimitMs = INT64_MAX;
        return;
    }

    const int64_t time = rootColor == WHITE ? limits.wtime : limits.btime;
    const int64_t inc = rootColor == WHITE ? limits.winc : limits.binc;

    if (time > 0) {
        clockBased = true;
        const int64_t usable = std::max<int64_t>(time - overhead, 1);
        // Assume a long game (~50 moves) rather than ~30: spending usable/30
        // with a small increment drains the clock and forces a scramble around
        // move 35 even when the position is fine.
        const int mtg = limits.movestogo > 0 ? std::clamp(limits.movestogo, 1, 40)
                                             : (inc > 0 ? 70 : 40);
        int64_t opt = usable / mtg + inc / 2;
        // Low-clock reserve: with less than ~20 increments in the pool, lean
        // on the increment instead and stop drawing from the reserve.
        if (inc > 0 && usable < inc * 20)
            opt = std::min(opt, std::max<int64_t>(usable / 25, inc / 2));
        const int64_t cap = std::max<int64_t>(usable * 8 / 10, 1);
        softLimitMs = std::clamp<int64_t>(opt, 1, cap);
        hardLimitMs = std::clamp<int64_t>(softLimitMs * 2, softLimitMs, cap);
        if (time <= overhead)
            softLimitMs = hardLimitMs = 1;
    } else if (inc > 0) {
        softLimitMs = hardLimitMs = std::max<int64_t>(1, inc / 2);
    } else {
        softLimitMs = hardLimitMs = INT64_MAX;
    }
}

void Search::update_pv(int ply, Move m) {
    pvTable[ply][0] = m;
    int childLen = pvLen[ply + 1];
    if (childLen > MAX_PLY - 2)
        childLen = MAX_PLY - 2;
    for (int i = 0; i < childLen; i++)
        pvTable[ply][i + 1] = pvTable[ply + 1][i];
    pvLen[ply] = childLen + 1;
}

void Search::score_moves(const Position& pos, const MoveList& list, int* scores, int* seeVals,
                         Move ttMove, Move prev, int ply) {
    const Color us = pos.sideToMove;
    const Color them = ~us;
    (void)prev;
    const PieceType prevPt = ply >= 1 ? PieceType(prevPtAtPly[ply]) : NO_PIECE_TYPE;
    const Square prevTo = ply >= 1 ? Square(prevToAtPly[ply]) : NO_SQ;
    const PieceType prev2Pt = ply >= 2 ? PieceType(prevPtAtPly[ply - 1]) : NO_PIECE_TYPE;
    const Square prev2To = ply >= 2 ? Square(prevToAtPly[ply - 1]) : NO_SQ;
    const Move cm = prevPt != NO_PIECE_TYPE ? countermove[them][prevPt][prevTo] : MOVE_NONE;
    const int pawnIdx = int(pos.pawnKey) & 4095;
    const Bitboard theirNonPawns = pos.pieces(them) & ~pos.pieces(them, PAWN) &
                                   ~pos.pieces(them, KING);
    const Bitboard theirKing = pos.pieces(them, KING);
    const Bitboard occ = pos.occupied;
    for (int i = 0; i < list.size; i++) {
        const Move m = list[i];
        seeVals[i] = 0;
        if (m == ttMove && ttMove != MOVE_NONE) {
            scores[i] = 1000000;
        } else if (pos.is_capture(m)) {
            PieceType victim = pos.piece_on(to_sq(m)) != NO_PIECE
                                   ? type_of(pos.piece_on(to_sq(m)))
                                   : PAWN;
            PieceType attacker = type_of(pos.piece_on(from_sq(m)));
            seeVals[i] = pos.see(m);
            // Winning/equal captures first; losing captures deferred below quiets.
            const int base = seeVals[i] >= 0 ? 500000 : 30000;
            scores[i] = base + 100 * PieceValue[victim] - PieceValue[attacker];
            if (is_promo(m))
                scores[i] += 200000;
        } else if (is_promo(m)) {
            scores[i] = 400000;
        } else if (m == killers[ply][0]) {
            scores[i] = 300000;
        } else if (m == killers[ply][1]) {
            scores[i] = 299000;
        } else {
            const Square from = from_sq(m);
            const Square to = to_sq(m);
            const PieceType pt = type_of(pos.piece_on(from));
            int h = history[us][from][to];
            if (prevPt != NO_PIECE_TYPE)
                h += contHist[prevPt][prevTo][pt][to];
#ifndef NIMBUS_NO_ORDER_EXTRA
            if (prev2Pt != NO_PIECE_TYPE)
                h += contHist2[prev2Pt][prev2To][pt][to] / 2;
            h += pawnHist[pawnIdx][pt][to];
            // Quiet moves that give check or threaten a bigger non-pawn piece first.
            const Bitboard occ2 = occ ^ square_bb(from) ^ square_bb(to);
            const Bitboard att = pt == PAWN ? PawnAttacks[us][to]
                                            : attacks_bb(pt, to, occ2);
            if (att & theirKing)
                h += 16384;
            else {
                Bitboard victims = att & theirNonPawns;
                while (victims) {
                    const Square vs = pop_lsb(victims);
                    if (PieceValue[type_of(pos.piece_on(vs))] >= PieceValue[pt]) {
                        h += 8192;
                        break;
                    }
                }
            }
#endif
            scores[i] = std::clamp(h, -150000, 150000);
            if (m == cm)
                scores[i] += 280000;
        }
    }
}

int Search::quiesce(Position& pos, int alpha, int beta, int ply) {
    nodes++;
    if ((nodes & 1023) == 0 && check_time())
        return 0;
    if (stopRequested.load(std::memory_order_relaxed))
        return 0;
    if (ply >= MAX_PLY - 2)
        return evaluate(pos);
    seldepth = std::max(seldepth, ply);

    // A repetition needs at least four reversible plies.
    if (pos.halfmoveClock >= 4 && pos.is_draw())
        return draw_score(ply);

#ifndef NIMBUS_NO_QTT
    const int alphaOrig = alpha;
    TranspositionTable::Entry qte;
    Move qTtMove = MOVE_NONE;
    Move qBestMove = MOVE_NONE;
    if (tt.probe(pos.key, qte)) {
        qTtMove = qte.move;
        int s = score_from_tt(qte.score, ply);
        Bound b = Bound(qte.genBound & 3);
        if (b == BOUND_EXACT || (b == BOUND_LOWER && s >= beta) ||
            (b == BOUND_UPPER && s <= alpha))
            return s;
    }
#endif

    const bool inCheck = pos.in_check();
    int stand = 0;
    if (!inCheck) {
        stand = evaluate(pos);
        if (stand >= beta) {
#ifndef NIMBUS_NO_QTT
            tt.store(pos.key, score_to_tt(stand, ply), stand, 0, BOUND_LOWER,
                     MOVE_NONE);
#endif
            return stand;
        }
        if (stand > alpha)
            alpha = stand;
    }

    // In check every evasion matters; otherwise only captures and promotions.
    MoveList list;
    pos.generate_pseudo_legal(list, !inCheck);
    int scores[256];
    for (int i = 0; i < list.size; i++) {
        Move m = list[i];
        if (pos.is_capture(m)) {
            PieceType v = pos.piece_on(to_sq(m)) != NO_PIECE ? type_of(pos.piece_on(to_sq(m)))
                                                             : PAWN;
            PieceType a = type_of(pos.piece_on(from_sq(m)));
            scores[i] = 100 * PieceValue[v] - PieceValue[a] + (is_promo(m) ? 10000 : 0);
        } else if (is_promo(m)) {
            scores[i] = 9000 + PieceValue[promo_type(m)];
        } else {
            scores[i] = 0;
        }
#ifndef NIMBUS_NO_QTT
        if (m == qTtMove)
            scores[i] = 1000000;
#endif
    }

    int bestScore = inCheck ? -VALUE_INFINITE : stand;
    int legal = 0;

    for (int i = 0; i < list.size; i++) {
        int bi = i;
        for (int j = i + 1; j < list.size; j++)
            if (scores[j] > scores[bi])
                bi = j;
        if (bi != i) {
            std::swap(scores[i], scores[bi]);
            std::swap(list.moves[i], list.moves[bi]);
        }
        Move m = list[i];
        bool isCap = pos.is_capture(m);
        bool isProm = is_promo(m);

        if (!inCheck && !isCap && !isProm)
            continue;

        if (!inCheck && isCap) {
            // Delta pruning refined by SEE: skip losing captures that cannot
            // raise alpha even if the victim is won.
            const int seeVal = pos.see(m);
            if (seeVal < 0 && stand + seeVal <= alpha)
                continue;
        }

        if (!pos.do_move(m))
            continue;
        legal++;
        int s = -quiesce(pos, -beta, -alpha, ply + 1);
        pos.undo_move(m);
        if (stopRequested.load(std::memory_order_relaxed))
            return 0;

        if (s > bestScore) {
            bestScore = s;
#ifndef NIMBUS_NO_QTT
            qBestMove = m;
#endif
            if (s > alpha) {
                alpha = s;
                if (s >= beta)
                    break;
            }
        }
    }

    if (inCheck && legal == 0)
        return mated_in(ply);
#ifndef NIMBUS_NO_QTT
    {
        Bound b = bestScore >= beta ? BOUND_LOWER
                                    : (bestScore > alphaOrig ? BOUND_EXACT : BOUND_UPPER);
        tt.store(pos.key, score_to_tt(bestScore, ply), stand, 0, b, qBestMove);
    }
#endif
    return bestScore;
}

int Search::negamax(Position& pos, int depth, int alpha, int beta, int ply, bool isPV,
                    bool nullAllowed, Move excluded) {
    pvLen[ply] = 0;

    if (stopRequested.load(std::memory_order_relaxed))
        return 0;
    nodes++;
    if ((nodes & 1023) == 0 && check_time())
        return 0;

    if (ply >= MAX_PLY - 2)
        return evaluate(pos);
    seldepth = std::max(seldepth, ply);

    // Mate-distance pruning: bounds tighter than any mate from here are useless.
    if (ply > 0) {
        alpha = std::max(alpha, mated_in(ply));
        beta = std::min(beta, mate_in(ply));
        if (alpha >= beta)
            return alpha;
    }

    if (ply > 0 && pos.halfmoveClock >= 4 && pos.is_draw())
        return draw_score(ply);

    const bool inCheck = pos.in_check();

    if (depth <= 0)
        return quiesce(pos, alpha, beta, ply);

    const int alphaOrig = alpha;

    TranspositionTable::Entry tte;
    Move ttMove = MOVE_NONE;
    if (tt.probe(pos.key, tte)) {
        ttMove = tte.move;
        if (!isPV && excluded == MOVE_NONE && tte.depth >= depth) {
            int s = score_from_tt(tte.score, ply);
            Bound b = Bound(tte.genBound & 3);
            if (b == BOUND_EXACT || (b == BOUND_LOWER && s >= beta) ||
                (b == BOUND_UPPER && s <= alpha))
                return s;
        }
    }

    if (ply > 0 && tb::available(pos)) {
        const int wdl = tb::probe_wdl(pos);
        // Cursed wins/blessed losses still leave the search in charge.
        if (wdl == 2 || wdl == -2 || wdl == 0)
            return wdl > 0 ? TB_WIN_SCORE - ply
                           : (wdl < 0 ? -TB_WIN_SCORE + ply : draw_score(ply));
    }

    // Internal iterative reduction: with no tt move to start from, search this
    // node one ply shallower instead of burning the full depth blindly.
#ifndef NIMBUS_NO_IIR
    if (!isPV && ttMove == MOVE_NONE && depth >= 4)
        depth--;
#endif

    int staticEval = evaluate(pos);
    staticEvalAtPly[ply] = staticEval;
#ifndef NIMBUS_NO_CORR
    // Correction is a small bias on top of the static eval, never a rewrite of it.
    staticEval += std::clamp(
        corrHist[pos.sideToMove][int(pos.pawnKey) & 16383] / 256, -64, 64);
#endif
#ifndef NIMBUS_NO_FUT_IMPROVING
    // "Improving" compares the static eval with our own eval two plies ago;
    // the stack may hold values from the previous iteration, which is fine.
    const bool improving = ply < 2 || staticEval > staticEvalAtPly[ply - 2];
#endif

    // Singular extension: if every alternative fails clearly below the transposition
    // move's score, the tt move is forced and gets extra plies.
    int extension = 0;
#ifndef NIMBUS_NO_SE
    if (ply > 0 && excluded == MOVE_NONE && ttMove != MOVE_NONE && depth >= 8 &&
        tte.depth >= depth - 3 && (tte.genBound & 3) != BOUND_UPPER &&
        !pos.is_capture(ttMove) && !is_promo(ttMove)) {
        const int ttScore = score_from_tt(tte.score, ply);
        const int seMargin = sp.se_margin_base + sp.se_margin_depth * depth;
        const int rBeta = ttScore - seMargin;
        int s = negamax(pos, (depth - 1) / 2, rBeta - 1, rBeta, ply, false, false, ttMove);
        if (stopRequested.load(std::memory_order_relaxed))
            return 0;
        if (s < rBeta - seMargin)
            extension = 2;
        else if (s < rBeta)
            extension = 1;
    }
#endif

    if (!isPV && !inCheck) {
#ifndef NIMBUS_NO_RAZOR
        // Razoring: if even a generous static estimate falls well below alpha,
        // drop to quiescence and trust it only when it also fails low.
        if (depth <= sp.razor_max_depth &&
            staticEval + sp.razor_margin * depth <= alpha) {
            int s = quiesce(pos, alpha, beta, ply);
            if (stopRequested.load(std::memory_order_relaxed))
                return 0;
            if (s <= alpha)
                return s;
        }
#endif

        // Reverse futility (static null move pruning)
        if (depth <= sp.rfp_max_depth && staticEval - sp.rfp_margin * depth >= beta)
            return staticEval;

        // Null move pruning
        if (nullAllowed && excluded == MOVE_NONE && depth >= sp.nmp_min_depth &&
            staticEval >= beta && pos.has_non_pawn_material(pos.sideToMove)) {
            int R;
#ifndef NIMBUS_NO_NMP_ADAPT
            // Adaptive null-move: reduce deeper when eval already beats beta.
            R = sp.nmp_base + depth / sp.nmp_div +
                std::min((staticEval - beta) / sp.nmp_eval_div, sp.nmp_eval_cap);
#else
            R = 3 + depth / 5;
#endif
            prevMoveAtPly[ply + 1] = MOVE_NONE;
            prevPtAtPly[ply + 1] = uint8_t(NO_PIECE_TYPE);
            prevToAtPly[ply + 1] = uint8_t(NO_SQ);
            pos.do_null_move();
            int s = -negamax(pos, depth - 1 - R, -beta, -beta + 1, ply + 1, false, false);
            pos.undo_null_move();
            if (stopRequested.load(std::memory_order_relaxed))
                return 0;
            if (s >= beta) {
                if (depth >= 12) {
                    // Verification search: direct zugzwang-ish positions are rare,
                    // but at high depth a second null-blocked search is cheap.
                    pos.do_null_move();
                    int v = -negamax(pos, depth - 1 - R, -beta, -beta + 1, ply + 1,
                                     false, false);
                    pos.undo_null_move();
                    if (stopRequested.load(std::memory_order_relaxed))
                        return 0;
                    if (v >= beta)
                        return v >= MATE_IN_MAX_PLY ? beta : v;
                } else {
                    return s >= MATE_IN_MAX_PLY ? beta : s;
                }
            }
        }

        // ProbCut: a good capture that beats beta by a wide margin at reduced
        // depth very likely also beats it in the full search.
#ifndef NIMBUS_NO_PROBCUT
        if (depth >= 5) {
            const int pcBeta = beta + sp.probcut_margin;
            MoveList pcList;
            pos.generate_pseudo_legal(pcList);
            for (int i = 0; i < pcList.size; i++) {
                const Move m = pcList.moves[i];
                if (!pos.is_capture(m) || is_promo(m))
                    continue;
                if (pos.see(m) < 0)
                    continue;
                if (!pos.do_move(m))
                    continue;
                int s = -quiesce(pos, -pcBeta, -pcBeta + 1, ply + 1);
                pos.undo_move(m);
                if (s < pcBeta)
                    continue;
                if (!pos.do_move(m))
                    continue;
                s = -negamax(pos, depth - 4, -pcBeta, -pcBeta + 1, ply + 1, false, true);
                pos.undo_move(m);
                if (stopRequested.load(std::memory_order_relaxed))
                    return 0;
                if (s >= pcBeta)
                    return s;
            }
        }
#endif
    }

    MoveList list;
    pos.generate_pseudo_legal(list);
    int scores[256];
    int seeVals[256];
    const Move prevMove = ply > 0 ? prevMoveAtPly[ply] : MOVE_NONE;
    const PieceType prevPt = ply >= 1 ? PieceType(prevPtAtPly[ply]) : NO_PIECE_TYPE;
    const Square prevTo = ply >= 1 ? Square(prevToAtPly[ply]) : NO_SQ;
    const PieceType prev2Pt = ply >= 2 ? PieceType(prevPtAtPly[ply - 1]) : NO_PIECE_TYPE;
    const Square prev2To = ply >= 2 ? Square(prevToAtPly[ply - 1]) : NO_SQ;
    score_moves(pos, list, scores, seeVals, ttMove, prevMove, ply);

    Move bestMove = MOVE_NONE;
    int bestScore = -VALUE_INFINITE;
    int legal = 0;
    Move quietsTried[64];
    int nQuietsTried = 0;
    const Color us = pos.sideToMove;
#ifndef NIMBUS_NO_FUT_IMPROVING
    const bool futility = !inCheck && depth <= sp.futility_max_depth && !improving &&
                          staticEval + sp.futility_margin * depth <= alpha;
#else
    const bool futility = !inCheck && depth <= sp.futility_max_depth &&
                          staticEval + sp.futility_margin * depth <= alpha;
#endif
    const bool lmp = !inCheck && depth <= 3 && beta < MATE_IN_MAX_PLY;
#ifndef NIMBUS_NO_LMP_SQ
    const int lmpLimit = (sp.lmp_base + depth * depth) / 2;
#else
    const int lmpLimit = 4 + 2 * depth;
#endif

    for (int i = 0; i < list.size; i++) {
        int bi = i;
        for (int j = i + 1; j < list.size; j++)
            if (scores[j] > scores[bi])
                bi = j;
        if (bi != i) {
            std::swap(scores[i], scores[bi]);
            std::swap(seeVals[i], seeVals[bi]);
            std::swap(list.moves[i], list.moves[bi]);
        }

        const Move m = list[i];
        const bool isCap = pos.is_capture(m);
        const bool isProm = is_promo(m);

        if (m == excluded)
            continue;

        if (ply == 0 && restrictRoot && !root_allowed(m))
            continue;

        if (futility && legal > 0 && !isCap && !isProm)
            continue;

        if (lmp && legal > lmpLimit && !isCap && !isProm)
            continue;

        // SEE pruning: clearly losing captures are not worth searching at low depth.
        if (!inCheck && legal > 0 && isCap && !isProm && depth <= 5 &&
            seeVals[i] < -120 * depth)
            continue;

#ifndef NIMBUS_NO_QUIET_SEE
        // Quiet SEE pruning: a quiet move that loses material outright even in
        // the best case is not worth a search at shallow depth.
        if (!inCheck && legal > 0 && !isCap && !isProm && depth <= 4 &&
            pos.see(m) < -sp.quiet_see_margin * depth)
            continue;
#endif

        prevPtAtPly[ply + 1] = uint8_t(type_of(pos.piece_on(from_sq(m))));
        prevToAtPly[ply + 1] = uint8_t(to_sq(m));
        if (!pos.do_move(m))
            continue;
        legal++;
        prevMoveAtPly[ply + 1] = m;

        const bool givesCheck = pos.in_check();
        const bool quiet = !isCap && !isProm;
        int quietIdx = -1;
        if (quiet && nQuietsTried < 64) {
            quietIdx = nQuietsTried;
            quietsTried[nQuietsTried++] = m;
        }
        const int newDepth = depth - 1 + (givesCheck ? 1 : 0) +
                             (m == ttMove ? extension : 0);
        int s;

        if (legal == 1) {
            s = -negamax(pos, newDepth, -beta, -alpha, ply + 1, isPV, true);
        } else {
            int R = 0;
            if (depth >= 3 && legal > 2 && quiet && !givesCheck && !inCheck) {
                // Log-formula LMR (Stockfish-style): reductions grow with depth
                // and move count, shrunk by history and PV status.
                int adj = 0;
                if (isPV)
                    adj -= 1;
                adj -= std::clamp(history[us][from_sq(m)][to_sq(m)] / 8192, -2, 2);
                R = int(0.77 + std::log(double(depth)) * std::log(double(legal)) / 1.8);
                R = std::clamp(R + adj, 1, std::max(1, newDepth - 1));
            }
            s = -negamax(pos, newDepth - R, -alpha - 1, -alpha, ply + 1, false, true);
            if (s > alpha)
                s = -negamax(pos, newDepth, -beta, -alpha, ply + 1, isPV, true);
        }
        pos.undo_move(m);

        if (stopRequested.load(std::memory_order_relaxed))
            return 0;

        if (s > bestScore) {
            bestScore = s;
            bestMove = m;
            if (s > alpha) {
                alpha = s;
                update_pv(ply, m);
                if (s >= beta) {
                    if (quiet) {
                        if (killers[ply][0] != m) {
                            killers[ply][1] = killers[ply][0];
                            killers[ply][0] = m;
                        }
                        const int bonus = std::min(16 * depth * depth, 1200);
                        for (int k = 0; k < nQuietsTried; k++)
                            if (k != quietIdx)
                                bump_history(history[us][from_sq(quietsTried[k])]
                                                    [to_sq(quietsTried[k])],
                                             -bonus);
                        bump_history(history[us][from_sq(m)][to_sq(m)], bonus);
                        const PieceType curPt = type_of(pos.piece_on(from_sq(m)));
                        const Square curTo = to_sq(m);
                        const int pk = int(pos.pawnKey) & 4095;
                        {
                            int& ph = pawnHist[pk][curPt][curTo];
                            ph = std::clamp(ph + bonus, -8192, 8192);
                            for (int k = 0; k < nQuietsTried; k++)
                                if (k != quietIdx) {
                                    const PieceType ptk = type_of(
                                        pos.piece_on(from_sq(quietsTried[k])));
                                    int& phk = pawnHist[pk][ptk][to_sq(quietsTried[k])];
                                    phk = std::clamp(phk - bonus, -8192, 8192);
                                }
                        }
                        if (prevPt != NO_PIECE_TYPE) {
                            countermove[~us][prevPt][prevTo] = m;
                            int& ch = contHist[prevPt][prevTo][curPt][curTo];
                            ch = std::clamp(ch + bonus, -16384, 16384);
                            for (int k = 0; k < nQuietsTried; k++)
                                if (k != quietIdx) {
                                    const PieceType ptk = type_of(
                                        pos.piece_on(from_sq(quietsTried[k])));
                                    int& chk = contHist[prevPt][prevTo][ptk]
                                                       [to_sq(quietsTried[k])];
                                    chk = std::clamp(chk - bonus, -16384, 16384);
                                }
                            if (prev2Pt != NO_PIECE_TYPE) {
                                int& ch2 = contHist2[prev2Pt][prev2To][curPt][curTo];
                                ch2 = std::clamp(ch2 + bonus / 2, -16384, 16384);
                                for (int k = 0; k < nQuietsTried; k++)
                                    if (k != quietIdx) {
                                        const PieceType ptk = type_of(
                                            pos.piece_on(from_sq(quietsTried[k])));
                                        int& c2k = contHist2[prev2Pt][prev2To][ptk]
                                                             [to_sq(quietsTried[k])];
                                        c2k = std::clamp(c2k - bonus / 2, -16384, 16384);
                                    }
                            }
                        }
                    }
                    break;
                }
            }
        }
    }

    if (legal == 0)
        return inCheck ? mated_in(ply) : draw_score(ply);

    // Correction history: learn how far the static eval tends to deviate from
    // the search score for this pawn structure and colour. Only exact scores
    // are trusted (fail-low/high scores are window artefacts).
#ifndef NIMBUS_NO_CORR
    if (excluded == MOVE_NONE && depth >= 4 && bestScore > alphaOrig &&
        bestScore < beta && std::abs(bestScore) < MATE_IN_MAX_PLY) {
        const int delta = std::clamp(bestScore - staticEval, -256, 256);
        const int w = std::min(depth + 1, 16);
        int& c = corrHist[us][int(pos.pawnKey) & 16383];
        c += (delta * 256 - c) / w;
    }
#endif

    Bound b = bestScore >= beta ? BOUND_LOWER
                                : (bestScore > alphaOrig ? BOUND_EXACT : BOUND_UPPER);
    if (excluded == MOVE_NONE)
        tt.store(pos.key, score_to_tt(bestScore, ply), staticEval, depth, b, bestMove);
    return bestScore;
}

void Search::apply_tb_root(Position& pos) {
    restrictRoot = false;
    nRootAllowed = 0;
    if (threadId != 0)
        return;

    tb::RootMove rm[192];
    const int n = tb::probe_root_moves(pos, rm, 192);
    if (n == 0)
        return;

    int best = -3;
    for (int i = 0; i < n; i++)
        best = std::max(best, rm[i].wdl);

    // Restrict only on a clear verdict: a win, or a draw where some moves
    // lose. In lost positions normal search still plays better moves.
    if (best < 0)
        return;
    const int threshold = best == 2 ? 2 : 0;

    // Every WDL win scores the same and search is truncated at TB leaves, so
    // without a progress tie-break the root pick degenerates into shuffling
    // (threefold repetition in won endgames). Keep only winning moves with
    // the minimal DTZ, i.e. the shortest path to the next zeroing move.
    int minDtz = 4097;
    if (best == 2)
        for (int i = 0; i < n; i++)
            if (rm[i].wdl == 2 && rm[i].dtz < minDtz)
                minDtz = rm[i].dtz;

    MoveList list;
    pos.generate_pseudo_legal(list);
    for (Move m : list) {
        if (!pos.is_legal(m))
            continue;
        for (int i = 0; i < n; i++) {
            if (rm[i].from != int(from_sq(m)) || rm[i].to != int(to_sq(m)))
                continue;
            if (rm[i].wdl < threshold)
                continue;
            if (best == 2 && rm[i].dtz > minDtz)
                continue;
            const bool promoOk = rm[i].promo < 0
                                     ? !is_promo(m)
                                     : (is_promo(m) && int(promo_type(m)) == rm[i].promo);
            if (!promoOk || rm[i].ep != is_ep(m))
                continue;
            if (nRootAllowed < 256)
                rootAllowed[nRootAllowed++] = m;
            break;
        }
    }
    restrictRoot = nRootAllowed > 0;
}

bool Search::root_allowed(Move m) const {
    for (int i = 0; i < nRootAllowed; i++)
        if (rootAllowed[i] == m)
            return true;
    return false;
}

void Search::print_info(int depth, int score) {
    if (threadId != 0)
        return;
    int64_t ms = elapsed_ms();
    uint64_t nps = ms > 0 ? nodes * 1000 / uint64_t(ms) : nodes * 1000;
    std::string s = "info depth " + std::to_string(depth) + " seldepth " +
                    std::to_string(seldepth);
    if (score > MATE_IN_MAX_PLY)
        s += " score mate " + std::to_string((VALUE_MATE - score + 1) / 2);
    else if (score < -MATE_IN_MAX_PLY)
        s += " score mate " + std::to_string(-(VALUE_MATE + score + 1) / 2);
    else
        s += " score cp " + std::to_string(score);
    s += " nodes " + std::to_string(nodes) + " nps " + std::to_string(nps);
    s += " time " + std::to_string(ms) + " hashfull " + std::to_string(tt.hashfull());
    s += " pv";
    for (int i = 0; i < pvLen[0]; i++)
        s += " " + move_to_uci(pvTable[0][i]);
    std::cout << s << std::endl;
}

Move Search::think(Position& pos, const SearchLimits& lim, std::atomic<bool>& ext,
                   std::atomic<bool>& ph) {
    limits = lim;
    externalStop = &ext;
    ponderHit = &ph;
    stopRequested.store(false, std::memory_order_relaxed);
    nodes = 0;
    seldepth = 0;
    startTime = Clock::now();
    pvLen[0] = 0;
    completedDepth = 0;
    std::memset(killers, 0, sizeof(killers));
    for (auto& c : history)
        for (auto& f : c)
            for (auto& t : f)
                t /= 2;
    for (auto& a : contHist)
        for (auto& b : a)
            for (auto& c : b)
                for (auto& t : c)
                    t /= 2;
    if (threadId == 0)
        tt.new_search();

    rootColor = pos.sideToMove;
    pondering = lim.ponder && !ph.load(std::memory_order_relaxed);
    if (pondering)
        softLimitMs = hardLimitMs = INT64_MAX;
    else
        set_time_limits();

    Move fallback = MOVE_NONE;
    {
        MoveList list;
        pos.generate_pseudo_legal(list);
        for (Move m : list)
            if (pos.is_legal(m)) {
                fallback = m;
                break;
            }
    }
    if (fallback == MOVE_NONE)
        return MOVE_NONE;

    apply_tb_root(pos);

    Move best = fallback;
    int prevScore = VALUE_ZERO;
    int lastScore = VALUE_ZERO;
    int extensions = 0;
    int64_t lastIterMs = 0;
    const int maxDepth = lim.depth > 0 ? lim.depth : MAX_PLY - 2;
    // Lazy SMP: helpers skip the first iterations so threads diverge right
    // away and fill the shared TT with different subtrees.
    const int skipDepth = (threadId > 0 && maxDepth > threadId) ? threadId : 0;

    for (int depth = 1; depth <= maxDepth; depth++) {
        if (depth <= skipDepth)
            continue;
        // With a chess clock, do not start an iteration that will likely
        // overrun the target: a new depth costs ~1.5-4x the previous one, and
        // checking only the hard limit lets a tactical re-search eat 3-4x the
        // planned time in a single depth.
        if (clockBased && !pondering && depth > 1 && lastIterMs > 0 &&
            (elapsed_ms() + lastIterMs >= softLimitMs ||
             elapsed_ms() + lastIterMs * 2 >= hardLimitMs))
            break;

        const auto iterStart = Clock::now();
        int alpha = -VALUE_INFINITE;
        int beta = VALUE_INFINITE;
        int delta = 16;
        if (depth >= 4) {
            alpha = std::max(prevScore - delta, -VALUE_INFINITE);
            beta = std::min(prevScore + delta, VALUE_INFINITE);
        }
        int score = 0;
        while (true) {
            score = negamax(pos, depth, alpha, beta, 0, true, true);
            if (stopRequested.load(std::memory_order_relaxed))
                break;
            if (score <= alpha && alpha > -VALUE_INFINITE) {
                alpha = std::max(score - delta, -VALUE_INFINITE);
                delta *= 2;
                continue;
            }
            if (score >= beta && beta < VALUE_INFINITE) {
                beta = std::min(score + delta, VALUE_INFINITE);
                delta *= 2;
                continue;
            }
            break;
        }
        if (stopRequested.load(std::memory_order_relaxed))
            break;

        lastIterMs = std::max<int64_t>(
            1, std::chrono::duration_cast<std::chrono::milliseconds>(
                   Clock::now() - iterStart).count());
        prevScore = score;
        if (pvLen[0] > 0) {
            const Move newBest = pvTable[0][0];
            // More time when the position is unstable (best move changed) or
            // when the score just dropped sharply (a tactic may have appeared).
            const bool unstable = depth >= 8 && newBest != best;
            const bool dropped = depth >= 6 && score < lastScore - 25;
            if (softLimitMs != INT64_MAX && (unstable || dropped) && extensions < 2) {
                softLimitMs = std::min<int64_t>(hardLimitMs, softLimitMs * 6 / 5);
                extensions++;
            }
            best = newBest;
        }
        lastScore = score;
        completedDepth = depth;
        print_info(depth, score);

        if (!pondering && elapsed_ms() >= softLimitMs)
            break;
    }

    return best;
}
