CXX ?= g++
CXXFLAGS ?= -std=c++20 -O3 -march=native -DNDEBUG -Wall -Wextra
LDFLAGS ?=
STATIC ?= 0

SRC := src/bitboard.cpp src/position.cpp src/eval.cpp src/nnue.cpp src/search.cpp \
       src/search_params.cpp src/book.cpp src/tb.cpp src/uci.cpp \
       src/third_party/fathom/tbprobe.c
INCLUDES := -Isrc -Isrc/third_party/fathom
TARGET := build/nimbus.exe

ifeq ($(STATIC),1)
LDFLAGS += -static
endif

all: $(TARGET)

$(TARGET): $(SRC) | build
	$(CXX) $(CXXFLAGS) $(INCLUDES) $(SRC) -o $@ $(LDFLAGS)

build:
	mkdir -p build

perft: | build
	$(CXX) $(CXXFLAGS) $(INCLUDES) $(SRC) tests/perft_test.cpp -o build/perft_test.exe $(LDFLAGS)

clean:
	rm -rf build

.PHONY: all clean perft
