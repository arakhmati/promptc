#pragma once

#include "ecs.hpp"
#include <string>
#include <string_view>
#include <vector>

namespace relay {
struct Room {
    std::vector<std::string> rows;
    std::string name = "Practice";
};

struct Position { int cell; };
struct Drive { int sign; };
struct Intent { int cell; };
struct Run { int amber, blue, moves; bool gate_open, won; };

std::vector<Room> rooms();
ecs::EntityComponentDatabase start(const Room& room);
ecs::EntityComponentDatabase step(const Room& room, const ecs::EntityComponentDatabase& world, char command);
Run replay(const Room& room, std::string_view directions);
std::string compile_room(const Room& room);
std::string render_game(std::string page);
} // namespace relay
