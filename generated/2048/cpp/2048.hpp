#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <random>
#include <string>
#include <utility>
#include <vector>

using Tile = std::uint64_t;
inline constexpr Tile WIN_TILE = 2048;
struct Board {
    std::array<std::array<Tile, 4>, 4> cells{};
};
struct Direction { std::string value; };
struct MoveResult { Board board; bool changed; Tile score_delta; };
struct GameState { Board board; Tile score; bool continued; };

struct Random {
    std::mt19937_64 engine;
    std::optional<std::vector<std::pair<std::size_t, double>>> script;
    std::size_t used = 0;

    explicit Random(Tile seed) : engine(seed) {}
    std::pair<std::size_t, double> pick(std::size_t size) {
        if (script) return script->at(used++);
        auto i = std::uniform_int_distribution<std::size_t>(0, size - 1)(engine);
        return {i, std::generate_canonical<double, 53>(engine)};
    }
};

MoveResult slide(const Board& board, const Direction& direction);
Board spawn(Board board, Random& rng);
GameState reset(Random& rng);
std::string status(const GameState& state);
GameState move(const GameState& state, const Direction& direction, Random& rng);
