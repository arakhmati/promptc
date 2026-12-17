#include "relay.hpp"
#include <array>
#include <cstdlib>
#include <deque>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <typeindex>
#include <vector>

namespace relay {
using World = ecs::EntityComponentDatabase;
using Pair = std::array<int, 2>;

static int width(const Room& room) { return static_cast<int>(room.rows.front().size()); }

static char tile(const Room& room, int cell) {
    return room.rows[cell / width(room)][cell % width(room)];
}

static int index(const Room& room, char marker) {
    for (int y = 0; y < int(room.rows.size()); ++y) {
        auto x = room.rows[y].find(marker);
        if (x != std::string::npos) return y * width(room) + int(x);
    }
    throw std::invalid_argument("Missing courier");
}

std::vector<Room> rooms() {
    return {
        {{"..a.b..", "#..#..#", "...#...", ".#...#.", "A.....B"}, "First signal"},
        {{".a...b.", ".......", "##.#...", "A...#.B", "......."}, "Slipstream"},
        {{".a.#..b", ".#.....", ".A#.#.B", ".#...#.", "......."}, "Offset"},
        {{".a..#b.", "....#..", ".+..##=", "..#....", "..A...B"}, "Open circuit"},
        {{"..a.#b.", "..#.##=", "A#..#B.", "..#.#..", "+......"}, "Switchback"},
        {{"a..#..b", "...=...", "##.####", "....B..", ".A+.#.."}, "Last crossing"},
    };
}

World start(const Room& room) {
    auto amber = ecs::add_entity(ecs::create_ecdb(), {Position{index(room, 'A')}, Drive{1}});
    return ecs::add_entity(amber.ecdb, {Position{index(room, 'B')}, Drive{-1}}).ecdb;
}

static Pair positions(const World& world) {
    auto actors = ecs::query(world, std::vector<std::type_index>{typeid(Position)});
    return {std::any_cast<Position>(actors[0].second[0]).cell,
            std::any_cast<Position>(actors[1].second[0]).cell};
}

static Run status(const Room& room, Pair pair, int moves = 0) {
    auto [a, b] = pair;
    char first = tile(room, a), second = tile(room, b);
    return {a, b, moves, first == '+' || second == '+', first == 'a' && second == 'b'};
}

constexpr std::string_view commands = "URDL";

World step(const Room& room, const World& world, char command) {
    auto before = positions(world);
    auto current = status(room, before);
    if (current.won) return world;
    int dx = (command == 'R') - (command == 'L');
    int dy = (command == 'D') - (command == 'U');

    enum class Phase { Amber, Blue, Resolve };
    static const auto schedule = [] {
        auto both = ecs::add_system(ecs::create_systems<Phase>(), Phase::Amber, 0);
        both = ecs::add_system(both, Phase::Blue, 0);
        return ecs::add_system(both, Phase::Resolve, 1);
    }();

    using Action = std::pair<ecs::Entity, std::any>;
    auto plan = [&](const World& db, Phase system) {
        std::vector<Action> actions;
        if (system == Phase::Resolve) {
            auto plans = ecs::query(db, std::vector<std::type_index>{typeid(Intent)});
            int a = std::any_cast<Intent>(plans[0].second[0]).cell;
            int b = std::any_cast<Intent>(plans[1].second[0]).cell;
            bool conflict = a == b || (a == before[1] && b == before[0]);
            Pair next = conflict ? before : Pair{a, b};
            for (int i = 0; i < 2; ++i) {
                actions.emplace_back(plans[i].first, Position{next[i]});
                actions.emplace_back(plans[i].first, std::any{}); // clear the intent
            }
        } else {
            const std::vector<std::type_index> types{typeid(Position), typeid(Drive)};
            for (const auto& [id, row] : ecs::query(db, types)) {
                int sign = std::any_cast<Drive>(row[1]).sign;
                if (sign != (system == Phase::Amber ? 1 : -1)) continue;
                int cell = std::any_cast<Position>(row[0]).cell;
                int x = cell % width(room) + sign * dx;
                int y = cell / width(room) + dy;
                if (x >= 0 && y >= 0 && x < width(room) && y < int(room.rows.size())) {
                    char tile = room.rows[y][x];
                    if (tile != '#' && (tile != '=' || current.gate_open))
                        cell = y * width(room) + x;
                }
                actions.emplace_back(id, Intent{cell});
            }
        }
        return actions;
    };
    auto apply = [](const World& db, Action action) {
        if (!action.second.has_value()) return ecs::remove_component<Intent>(db, action.first);
        return ecs::add_component(db, action.first, std::move(action.second));
    };
    return ecs::process_systems(world, schedule, plan, apply);
}

Run replay(const Room& room, std::string_view directions) {
    World world = start(room);
    int moves = 0;
    for (char command : directions) {
        auto after = step(room, world, command);
        moves += positions(world) != positions(after);
        world = std::move(after);
    }
    return status(room, positions(world), moves);
}

struct State {
    Run run;
    std::array<std::size_t, 4> next{};
    std::string hint = "undo";
};

struct Graph {
    Room room;
    int par;
    std::vector<State> states;
};

static Graph explore(const Room& room) {
    std::vector<World> worlds{start(room)};
    std::map<Pair, std::size_t> ids{{positions(worlds.front()), 0}};
    std::vector<State> states;
    std::vector<std::vector<std::size_t>> incoming(1);
    std::optional<std::size_t> goal;
    for (std::size_t i = 0; i < worlds.size(); ++i) {
        const World world = worlds[i]; // growing the frontier may reallocate worlds
        State state{status(room, positions(world))};
        if (state.run.won) goal = i;
        for (std::size_t k = 0; k < commands.size(); ++k) {
            auto next = step(room, world, commands[k]);
            auto [it, inserted] = ids.emplace(positions(next), worlds.size());
            if (inserted) {
                worlds.push_back(std::move(next));
                incoming.emplace_back();
            }
            state.next[k] = it->second;
            incoming[it->second].push_back(i);
        }
        states.push_back(std::move(state));
    }
    if (!goal) throw std::invalid_argument("No solution for " + room.name);

    // Directed edges require a backwards search. Pick ties in URDL order.
    std::vector<int> distances(states.size(), -1);
    distances[*goal] = 0;
    std::deque<std::size_t> queue{*goal};
    while (!queue.empty()) {
        auto target = queue.front();
        queue.pop_front();
        for (auto source : incoming[target]) {
            if (distances[source] >= 0) continue;
            distances[source] = distances[target] + 1;
            queue.push_back(source);
        }
    }
    states[*goal].hint = "done";
    for (std::size_t i = 0; i < states.size(); ++i) {
        if (distances[i] <= 0) continue;
        for (std::size_t k = 0; k < commands.size(); ++k) {
            if (distances[states[i].next[k]] == distances[i] - 1) {
                states[i].hint = commands[k];
                break;
            }
        }
    }
    return {room, distances[0], std::move(states)};
}

static std::string json(const Run& r) {
    std::ostringstream s;
    s << std::boolalpha << R"({"amber":)" << r.amber << R"(,"blue":)" << r.blue
      << R"(,"moves":)" << r.moves << R"(,"gate_open":)" << r.gate_open
      << R"(,"won":)" << r.won << '}';
    return s.str();
}

static std::string json(const Graph& graph) {
    std::ostringstream s;
    s << std::boolalpha << R"({"name":)" << std::quoted(graph.room.name) << R"(,"rows":[)";
    for (std::size_t i = 0; i < graph.room.rows.size(); ++i)
        s << (i ? "," : "") << std::quoted(graph.room.rows[i]);
    s << R"(],"par":)" << graph.par << R"(,"states":[)";
    for (std::size_t i = 0; i < graph.states.size(); ++i) {
        const auto& state = graph.states[i];
        const auto& r = state.run;
        s << (i ? "," : "") << R"({"amber":)" << r.amber << R"(,"blue":)" << r.blue
          << R"(,"open":)" << r.gate_open << R"(,"next":[)";
        for (std::size_t k = 0; k < state.next.size(); ++k)
            s << (k ? "," : "") << state.next[k];
        s << R"(],"hint":)" << std::quoted(state.hint) << '}';
    }
    s << "]}";
    return s.str();
}

std::string compile_room(const Room& room) {
    return json(explore(room));
}

// Template loading stays in the CLI. The renderer only computes text.
std::string render_game(std::string page) {
    std::string data = "[";
    for (const auto& room : rooms()) {
        if (data.size() > 1) data += ',';
        data += compile_room(room);
    }
    data += ']';
    constexpr std::string_view marker = "__ROOMS__";
    return page.replace(page.find(marker), marker.size(), data);
}
} // namespace relay

namespace fs = std::filesystem;

static std::string load_template(const char* program) {
    for (const auto& dir : {fs::path(__FILE__).parent_path(), fs::path(program).parent_path(),
                            fs::current_path()}) {
        std::ifstream file(dir / "relay.template.html", std::ios::binary);
        std::ifstream script(dir / "relay.js", std::ios::binary);
        if (file && script) {
            std::string page(std::istreambuf_iterator<char>(file), {});
            std::string js(std::istreambuf_iterator<char>(script), {});
            constexpr std::string_view tag = R"(<script src="relay.js"></script>)";
            return page.replace(page.find(tag), tag.size(), "<script>" + js + "</script>");
        }
    }
    throw std::runtime_error("Could not find relay.template.html beside relay.cpp or the executable");
}

int main(int argc, char** argv) try {
    std::string mode = argc == 1 ? "" : argv[1];
    if ((mode == "--replay" && argc == 4) || (mode == "--compile" && argc == 3)) {
        relay::Room room;
        std::istringstream input(argv[2]);
        for (std::string row; std::getline(input, row, '/');) room.rows.push_back(row);
        if (mode == "--replay") std::cout << relay::json(relay::replay(room, argv[3]));
        else std::cout << relay::compile_room(room);
        return 0;
    }
    if (argc != 1 && !(mode == "--export" && argc == 3))
        throw std::invalid_argument("usage: relay [--export FILE | --compile ROWS | --replay ROWS URDL]");
    const fs::path path = argc == 1 ? "relay.html" : argv[2];
    auto html = relay::render_game(load_template(argv[0]));
    std::ofstream output(path, std::ios::binary);
    output << html;
    output.close();
    if (!output) throw std::runtime_error("Could not write " + path.string());
    std::cout << fs::absolute(path).string() << '\n';
    if (argc == 1) {
#if defined(_WIN32)
        int result = std::system("start \"\" relay.html");
#elif defined(__APPLE__)
        int result = std::system("open relay.html");
#else
        int result = std::system("xdg-open relay.html");
#endif
        if (result != 0) std::cerr << "Open the exported file in your browser.\n";
    }
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
