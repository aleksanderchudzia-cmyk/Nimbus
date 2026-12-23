#include "book.h"

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <sstream>

namespace {

std::string trim(const std::string& s) {
    const char* ws = " \t\r\n";
    size_t begin = s.find_first_not_of(ws);
    if (begin == std::string::npos)
        return "";
    size_t end = s.find_last_not_of(ws);
    return s.substr(begin, end - begin + 1);
}

}  // namespace

bool OpeningBook::load(const std::string& path) {
    entries.clear();
    std::ifstream in(path);
    if (!in)
        return false;

    std::string line;
    while (std::getline(in, line)) {
        size_t comment = line.find('#');
        if (comment != std::string::npos)
            line = line.substr(0, comment);
        line = trim(line);
        if (line.empty())
            continue;

        size_t bar = line.find('|');
        if (bar == std::string::npos)
            continue;
        std::string fen = trim(line.substr(0, bar));
        if (fen.empty())
            continue;

        std::vector<BookMove>& moves = entries[fen];
        std::istringstream is(line.substr(bar + 1));
        std::string token;
        while (is >> token) {
            size_t colon = token.find(':');
            std::string uci = token.substr(0, colon);
            int weight = 1;
            if (colon != std::string::npos)
                weight = std::max(1, std::atoi(token.c_str() + colon + 1));

            auto it = std::find_if(moves.begin(), moves.end(),
                                   [&](const BookMove& m) { return m.uci == uci; });
            if (it != moves.end())
                it->weight += weight;
            else
                moves.push_back({uci, weight});
        }
        if (moves.empty())
            entries.erase(fen);
    }
    return !entries.empty();
}

std::string OpeningBook::normalized_key(Position& pos) {
    std::istringstream is(pos.fen());
    std::string board, side, castling, ep;
    is >> board >> side >> castling >> ep;

    if (ep != "-") {
        bool capturable = false;
        MoveList list;
        pos.generate_pseudo_legal(list);
        for (Move m : list) {
            if (is_ep(m) && pos.is_legal(m)) {
                capturable = true;
                break;
            }
        }
        if (!capturable)
            ep = "-";
    }
    return board + " " + side + " " + castling + " " + ep;
}

bool OpeningBook::probe(Position& pos, Move& out) {
    if (entries.empty())
        return false;

    auto it = entries.find(normalized_key(pos));
    if (it == entries.end())
        return false;

    MoveList list;
    pos.generate_pseudo_legal(list);
    std::vector<Move> legal;
    for (Move m : list)
        if (pos.is_legal(m))
            legal.push_back(m);

    std::vector<std::pair<Move, int>> candidates;
    for (const BookMove& bm : it->second) {
        for (Move m : legal) {
            if (move_to_uci(m) == bm.uci) {
                candidates.push_back({m, bm.weight});
                break;
            }
        }
    }
    if (candidates.empty())
        return false;

    int total = 0;
    for (const auto& c : candidates)
        total += c.second;
    std::uniform_int_distribution<int> dist(1, total);
    int pick = dist(rng);
    for (const auto& c : candidates) {
        pick -= c.second;
        if (pick <= 0) {
            out = c.first;
            return true;
        }
    }
    out = candidates.back().first;
    return true;
}
