# Nimbus

Nimbus is a UCI chess engine written in C++20 with a neural-network evaluation
(NNUE). It runs standalone as a UCI engine for any GUI or match runner and has
no network access or online integration of any kind.

## Features

- **Search**: principal variation search, transposition table, iterative
  deepening with aspiration windows, late move reductions, null-move pruning
  with verification, ProbCut, razoring, singular and double extensions, SEE,
  killer/history/countermove ordering, lazy SMP multithreading (UCI `Threads`),
  adaptive time management, pondering.
- **Evaluation**: quantized NNUE (kp768 input features, 512x64 hidden layers,
  4 output buckets by piece count) with incremental accumulators, plus a
  classical PeSTO-style evaluation (material, piece-square tables, king safety,
  pawn structure, threats, mobility, endgame terms) used when NNUE is not
  loaded or disabled.
- **Opening book**: simple text book (`FEN | move:weight ...`).
- **Tablebases**: Syzygy probing via the bundled [Fathom](src/third_party/fathom)
  code with DTZ-aware root move filtering.

## Repository layout

```
src/        engine sources (C++20, Fathom in src/third_party)
tools/      Python tooling: NNUE data generation and training, matches, tuning
tests/      small C++ test programs (perft, self-play)
books/      opening book files
params/     evaluation/search parameter files (name value pairs)
build/      build output directory; holds two match-report helpers
build.sh    one-shot g++ build script
Makefile    alternative build (all, perft, STATIC=1)
```

## Building

Requires a C++20 compiler (GCC 10+ / Clang 12+ / MSVC 19.29+). On Windows use
an MSYS2/UCRT64 shell or any environment providing `g++`.

```
./build.sh              # -> build/nimbus.exe
make                    # equivalent
make STATIC=1           # static link
make perft              # perft test harness
```

The binary is named `build/nimbus.exe`; rename it to `nimbus` on Linux if you
like. Builds use `-march=native`, so rebuild on the machine that will run the
engine.

## Running as a UCI engine

Point your GUI (or any UCI match runner) at the built binary. The engine
supports the standard protocol (`uci`, `isready`, `position`, `go`, `stop`,
`ponderhit`, `quit`) and declares the following options:

| Option | Default | Notes |
|---|---|---|
| `Hash` | 64 | transposition table size in MB (1..4096) |
| `Threads` | 1 | lazy SMP threads (1..64) |
| `Clear Hash` | | button |
| `OwnBook` | true | use the opening book |
| `BookFile` | `books/nimbus_book.txt` | text book path |
| `BookMaxPly` | 24 | maximum book ply |
| `Ponder` | false | |
| `Move Overhead` | 30 | ms subtracted from time management |
| `UseNNUE` | false | enable NNUE evaluation |
| `EvalFile` | `nets/nimbus.nnue` | NNUE network file (see below) |
| `NNUEScale` | 100 | NNUE output scale 50..200 |
| `EvalParams` | | optional classical eval parameter overrides |
| `SearchParams` | | optional search parameter overrides |
| `SyzygyPath` | | directory with Syzygy tablebases (optional) |

### NNUE network

Network weights are not stored in this repository. Without a network file the
engine plays with the classical evaluation. To use NNUE, put a trained `.nnue`
file at `nets/nimbus.nnue` (relative to the working directory) or set
`EvalFile` to an absolute path and enable `UseNNUE`:

```
setoption name UseNNUE value true
setoption name EvalFile value /path/to/network.nnue
```

`nnuecheck` verifies the incremental accumulator against a fresh evaluation
and `eval` prints the current evaluation.

## Training your own network

The full data and training pipeline is included:

1. `tools/gen_nnue_data.py` plays self-play games with Nimbus and labels the
   positions with Stockfish at a fixed depth (`--label-depth`), writing text
   position files.
2. `tools/train_nnue.py` trains a quantized network (`--features kp768 --h2 64
   --buckets 4`), with Adam, cosine/geometric learning-rate schedule, mirror
   augmentation, SWA averaging (`--swa-epochs`) and per-epoch checkpointing.
   It exports the engine `.nnue` file and a float `.float.npz` checkpoint.
3. `tools/check_nnue_parity.py` compares the engine's integer evaluation with
   the trainer's quantized prediction bit-for-bit.

Python 3.10+ and NumPy are required for the tools.

## Testing changes

`tools/fishtest.py` runs paired self-play A/B matches between engine binaries
or networks; `tools/match_summary.py` prints W-L-D, score, Elo estimate and a
95% confidence interval. `build/match_csv.py`, `tools/make_match_png.ps1` and
`build/make_games_full.py` produce per-game tables, a PNG summary and full
game exports.

## License

MIT — see [LICENSE](LICENSE). The Syzygy probing code in
`src/third_party/fathom` is by Ronald de Man and contributors (MIT license).
