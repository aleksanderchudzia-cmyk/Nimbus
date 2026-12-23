#!/usr/bin/env sh
set -e
cd "$(dirname "$0")"
CXX="${CXX:-g++}"
CXXFLAGS="${CXXFLAGS:--std=c++20 -O3 -march=native -DNDEBUG -Wall -Wextra}"
LDFLAGS="${LDFLAGS:--static}"

mkdir -p build
$CXX $CXXFLAGS -Isrc -Isrc/third_party/fathom \
    src/bitboard.cpp src/position.cpp src/eval.cpp src/nnue.cpp src/search.cpp \
    src/search_params.cpp src/book.cpp src/tb.cpp src/uci.cpp \
    src/third_party/fathom/tbprobe.c \
    -o build/nimbus.exe $LDFLAGS

echo "Built build/nimbus.exe (Nimbus 2.0: lazy SMP/Threads, history gravity, smarter TM, SEE, Syzygy)"
