#pragma once

#include "position.h"

#include <random>
#include <string>
#include <unordered_map>
#include <vector>

// Text-format opening book. Each line maps a position (FEN without the
// halfmove/fullmove counters) to a set of weighted UCI moves:
//
//   rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - | e2e4:24 d2d4:18
//
// Positions are matched by exact FEN, so transpositions share entries.
class OpeningBook {
public:
    bool load(const std::string& path);
    bool empty() const { return entries.empty(); }
    size_t size() const { return entries.size(); }

    // Picks a weighted-random move for the current position. Returns false
    // when the position is not in the book or no stored move is legal.
    bool probe(Position& pos, Move& out);

    static std::string normalized_key(Position& pos);

private:
    struct BookMove {
        std::string uci;
        int weight;
    };

    std::unordered_map<std::string, std::vector<BookMove>> entries;
    std::mt19937 rng{std::random_device{}()};
};
