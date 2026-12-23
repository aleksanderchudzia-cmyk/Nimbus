#pragma once

#include "position.h"

#include <string>

// Loads a quantized network file (see tools/train_nnue.py for the format).
// Returns false and leaves the engine on PeSTO eval when the file is missing
// or has an incompatible layout.
bool nnue_load(const std::string& path);
void nnue_set_enabled(bool on);
bool nnue_enabled();
std::string nnue_description();

// Centipawns from the side to move's point of view.
int nnue_evaluate(const Position& pos);

// Recomputes both accumulators from scratch (used after Position::set).
void nnue_refresh(Position& pos);

// Rebuilds one side's accumulator; needed by halfkp nets when a king moves.
void nnue_refresh_color(Position& pos, Color c);

// Eval output scaling in percent (NNUEScale option), default 100.
void nnue_set_scale(int percent);

// Incremental accumulator updates, called by Position::do_move.
void nnue_add_piece(Position& pos, Piece pc, Square s);
void nnue_remove_piece(Position& pos, Piece pc, Square s);

// Debug: checks that the incremental accumulators match a full refresh.
bool nnue_verify(const Position& pos);
