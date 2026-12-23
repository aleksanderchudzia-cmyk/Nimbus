#pragma once

#include "types.h"
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <memory>

// Lockless transposition table shared by all search threads.
// Each 16-byte slot packs (move, depth, genBound) and (score, eval) into two
// 32-bit words; the third word holds key32 ^ w0 ^ w1. A torn write therefore
// fails the checksum instead of handing out a score for the wrong position.
class TranspositionTable {
public:
    struct Entry {
        uint32_t key = 0;
        int16_t score = 0;
        int16_t eval = 0;
        uint16_t move = MOVE_NONE;
        uint8_t depth = 0;
        uint8_t genBound = 0;  // generation << 2 | bound
    };

    explicit TranspositionTable(size_t mb = 64) { resize(mb); }

    void resize(size_t mb) {
        size_t bytes = mb * 1024ULL * 1024ULL;
        size_t n = bytes / sizeof(Raw);
        size_t p = 1;
        while (p * 2 <= n) p *= 2;
        if (p < 1024) p = 1024;
        table = std::make_unique<Raw[]>(p);
        for (size_t i = 0; i < p; i++)
            table[i] = Raw{};
        slots = p;
        mask = p - 1;
    }

    void clear() {
        for (size_t i = 0; i <= mask; i++)
            table[i] = Raw{};
    }

    void new_search() { generation = (generation + 1) & 63; }

    bool probe(Key k, Entry& e) {
        Raw& r = table[k & mask];
        const uint32_t w0 = word(r.w0).load(std::memory_order_relaxed);
        const uint32_t w1 = word(r.w1).load(std::memory_order_relaxed);
        const uint32_t w2 = word(r.w2).load(std::memory_order_relaxed);
        const uint32_t key32 = uint32_t(uint64_t(k) >> 32);
        if ((w2 ^ w0 ^ w1) != key32)
            return false;
        e.key = key32;
        e.move = uint16_t(w0 & 0xFFFF);
        e.depth = uint8_t(w0 >> 16);
        e.genBound = uint8_t(w0 >> 24);
        e.score = int16_t(w1 & 0xFFFF);
        e.eval = int16_t(uint16_t(w1 >> 16));
        return true;
    }

    void store(Key k, int score, int eval, int depth, Bound b, Move m) {
        Raw& r = table[k & mask];
        const uint32_t key32 = uint32_t(uint64_t(k) >> 32);

        const uint32_t w0 = word(r.w0).load(std::memory_order_relaxed);
        const uint32_t w1 = word(r.w1).load(std::memory_order_relaxed);
        const uint32_t w2 = word(r.w2).load(std::memory_order_relaxed);
        const bool sameKey = (w2 ^ w0 ^ w1) == key32;
        const uint8_t oldDepth = uint8_t(w0 >> 16);
        const uint8_t oldGen = uint8_t(w0 >> 24);

        if (sameKey || depth + 2 >= oldDepth || (oldGen >> 2) != generation) {
            const uint32_t n0 = uint32_t(m) | (uint32_t(std::min(depth, 255)) << 16) |
                                (uint32_t((generation << 2) | b) << 24);
            const uint32_t n1 = uint32_t(uint16_t(int16_t(score))) |
                                (uint32_t(uint16_t(int16_t(eval))) << 16);
            const uint32_t n2 = key32 ^ n0 ^ n1;
            word(r.w1).store(n1, std::memory_order_relaxed);
            word(r.w0).store(n0, std::memory_order_relaxed);
            word(r.w2).store(n2, std::memory_order_relaxed);
        }
    }

    int hashfull() {
        size_t n = std::min<size_t>(1000, slots);
        int filled = 0;
        for (size_t i = 0; i < n; i++) {
            const uint32_t w0 = word(table[i].w0).load(std::memory_order_relaxed);
            if (((w0 >> 24) >> 2) == generation)
                filled++;
        }
        return int(filled * 1000 / n);
    }

    size_t size_mb() const { return slots * sizeof(Raw) / (1024 * 1024); }

private:
    struct Raw {
        uint32_t w0, w1, w2, pad;
    };

    static std::atomic_ref<uint32_t> word(uint32_t& w) {
        return std::atomic_ref<uint32_t>(w);
    }

    std::unique_ptr<Raw[]> table;
    size_t slots = 0;
    size_t mask = 0;
    uint8_t generation = 0;
};
