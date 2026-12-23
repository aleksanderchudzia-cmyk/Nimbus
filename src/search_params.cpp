#include "search_params.h"

#include <algorithm>
#include <fstream>
#include <sstream>

SearchParams sp;

namespace {

struct Key {
    const char* name;
    int* field;
    int lo, hi;
};

Key keys[] = {
    {"razor_margin", &sp.razor_margin, 0, 2000},
    {"razor_max_depth", &sp.razor_max_depth, 0, 10},
    {"rfp_margin", &sp.rfp_margin, 0, 400},
    {"rfp_max_depth", &sp.rfp_max_depth, 0, 12},
    {"nmp_min_depth", &sp.nmp_min_depth, 2, 10},
    {"nmp_base", &sp.nmp_base, 0, 10},
    {"nmp_div", &sp.nmp_div, 1, 12},
    {"nmp_eval_div", &sp.nmp_eval_div, 50, 1000},
    {"nmp_eval_cap", &sp.nmp_eval_cap, 0, 8},
    {"futility_margin", &sp.futility_margin, 0, 1000},
    {"futility_max_depth", &sp.futility_max_depth, 0, 10},
    {"lmp_base", &sp.lmp_base, 0, 20},
    {"probcut_margin", &sp.probcut_margin, 0, 600},
    {"quiet_see_margin", &sp.quiet_see_margin, 0, 600},
    {"se_margin_base", &sp.se_margin_base, 0, 200},
    {"se_margin_depth", &sp.se_margin_depth, 0, 10},
    {"contempt", &sp.contempt, 0, 300},
};

}  // namespace

bool search_params_load(const std::string& path) {
    std::ifstream f(path);
    if (!f)
        return false;
    std::string line;
    while (std::getline(f, line)) {
        const auto hash = line.find('#');
        if (hash != std::string::npos)
            line.erase(hash);
        std::istringstream is(line);
        std::string name;
        long long value = 0;
        if (!(is >> name >> value))
            continue;
        for (const Key& k : keys) {
            if (name != k.name)
                continue;
            *k.field = int(std::clamp<long long>(value, k.lo, k.hi));
            break;
        }
    }
    return true;
}
