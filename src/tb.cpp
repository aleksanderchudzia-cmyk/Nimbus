#include "tb.h"

#include "tbprobe.h"

namespace {

unsigned ep_of(const Position& pos) {
    return pos.epSquare == NO_SQ ? 0u : unsigned(pos.epSquare);
}

unsigned probe_raw(const Position& pos) {
    return tb_probe_wdl(pos.pieces(WHITE), pos.pieces(BLACK), pos.pieces(KING),
                        pos.pieces(QUEEN), pos.pieces(ROOK), pos.pieces(BISHOP),
                        pos.pieces(KNIGHT), pos.pieces(PAWN), 0, 0, ep_of(pos),
                        pos.sideToMove == WHITE);
}

}  // namespace

namespace tb {

bool init(const std::string& path) {
    tb_free();
    if (path.empty())
        return false;
    if (!tb_init(path.c_str()))
        return false;
    return TB_LARGEST > 0;
}

int largest() {
    return int(TB_LARGEST);
}

bool available(const Position& pos) {
    return TB_LARGEST > 0 && pos.castlingRights == 0 &&
           __builtin_popcountll(pos.occupied) <= int(TB_LARGEST);
}

int probe_wdl(const Position& pos) {
    if (!available(pos))
        return UNAVAILABLE;
    const unsigned w = probe_raw(pos);
    if (w == TB_RESULT_FAILED)
        return UNAVAILABLE;
    return int(w) - int(TB_DRAW);  // 0..4 -> -2..2
}

int probe_root_moves(const Position& pos, RootMove* out, int maxMoves) {
    if (!available(pos))
        return 0;

    unsigned results[TB_MAX_MOVES];
    const unsigned res = tb_probe_root(
        pos.pieces(WHITE), pos.pieces(BLACK), pos.pieces(KING), pos.pieces(QUEEN),
        pos.pieces(ROOK), pos.pieces(BISHOP), pos.pieces(KNIGHT), pos.pieces(PAWN),
        unsigned(pos.halfmoveClock), 0, ep_of(pos), pos.sideToMove == WHITE, results);
    if (res == TB_RESULT_FAILED || res == TB_RESULT_STALEMATE ||
        res == TB_RESULT_CHECKMATE)
        return 0;

    int n = 0;
    for (int i = 0; i < TB_MAX_MOVES && n < maxMoves && results[i] != TB_RESULT_FAILED; i++) {
        const unsigned r = results[i];
        int promo = -1;
        switch (TB_GET_PROMOTES(r)) {
        case TB_PROMOTES_QUEEN: promo = QUEEN; break;
        case TB_PROMOTES_ROOK: promo = ROOK; break;
        case TB_PROMOTES_BISHOP: promo = BISHOP; break;
        case TB_PROMOTES_KNIGHT: promo = KNIGHT; break;
        default: break;
        }
        out[n++] = {int(TB_GET_FROM(r)), int(TB_GET_TO(r)), promo, TB_GET_EP(r) != 0,
                    int(TB_GET_WDL(r)) - int(TB_DRAW), int(TB_GET_DTZ(r))};
    }
    return n;
}

}  // namespace tb
