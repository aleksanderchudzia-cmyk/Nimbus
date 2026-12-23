#pragma once

#include <string>

// Runtime-tunable search margins, loaded from a plain-text file of
// "name value" lines (see params/search.txt). Defaults reproduce the
// built-in behaviour exactly, so the file only matters for SPSA tuning.
struct SearchParams {
    int razor_margin = 180;
    int razor_max_depth = 3;
    int rfp_margin = 90;
    int rfp_max_depth = 6;
    int nmp_min_depth = 3;
    int nmp_base = 4;
    int nmp_div = 6;
    int nmp_eval_div = 200;
    int nmp_eval_cap = 3;
    int futility_margin = 120;
    int futility_max_depth = 4;
    int lmp_base = 3;
    int probcut_margin = 160;
    int quiet_see_margin = 80;
    int se_margin_base = 16;
    int se_margin_depth = 2;
    // Draw scored as -contempt for the side to move (0 = real draw value).
    int contempt = 0;
};

extern SearchParams sp;

// Applies known keys from the file; unknown keys are ignored. Returns false
// only when the file cannot be opened.
bool search_params_load(const std::string& path);
