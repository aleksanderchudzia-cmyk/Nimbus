#pragma once

#include "position.h"

#include <vector>

void init_eval();
int evaluate(const Position& pos);
// Debug: PeSTO breakdown terms (side to move relative, without tempo),
// order: mat, pawns, passed, mobility, threats, king, positional.
std::vector<int> eval_terms(const Position& pos);
// Load tunable PeSTO weights from a text file (see tools/pesto_tune.py).
// Returns false (and leaves the current weights untouched) on any error.
bool eval_load_params(const std::string& path);
