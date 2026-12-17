#include "emberline.hpp"
#include "wildfire.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <iostream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
using Grid = std::vector<std::vector<std::int32_t>>;

bool on_land(const Grid& heat, std::int64_t y, std::int64_t x) {
    return y >= 0 && y < std::ssize(heat) && x >= 0 && x < std::ssize(heat[y]) && heat[y][x] != -1;
}
}  // namespace

Grid emberline::step(const Grid& heat, std::int64_t wind, std::int64_t row, std::int64_t column) {
    if (wind < 0 || wind > 4) throw std::invalid_argument("Wind must be between 0 and 4");
    if (!on_land(heat, row, column)) throw std::invalid_argument("Choose a cell on land");
    Grid cooled = heat;
    auto cool = [&](auto y, auto x, std::int32_t amount) {
        if (on_land(heat, y, x)) cooled[y][x] = std::max<std::int32_t>(0, heat[y][x] - amount);
    };
    cool(row, column, 6);
    cool(row - 1, column, 3);
    cool(row + 1, column, 3);
    cool(row, column - 1, 3);
    cool(row, column + 1, 3);
    return wildfire::forecast(cooled, wind);
}

namespace {
struct Level {
    std::string_view title;
    int wind;
    int drops;
    std::array<std::string_view, 7> rows;
};

constexpr Level levels[] = {
    {"Pine Hollow", 2, 5, {".~.....", "~~65..~", "~.4..~~", "~....H~", "..46...", "H...H..", "......."}},
    {"Fox River",   1, 7, {".H..~..", "....~~H", ".....~.", "~45..5.", "~~...4.", "..~.H..", "H.~..46"}},
    {"Cinder Peak", 4, 8, {"..~..46", "H.~~..4", "....~..", ".45.~.H", "H..~~..", "...~.44", "..H..45"}},
};

Grid initial(const Level& level) {
    Grid heat;
    for (auto row : level.rows) {
        auto& line = heat.emplace_back();
        for (char c : row) line.push_back(c == '~' ? -1 : c >= '0' && c <= '9' ? c - '0' : 0);
    }
    return heat;
}

bool show(const Level& level, const Grid& heat, int drops) {
    constexpr const char* winds[] = {"Calm", "North", "East", "South", "West"};
    std::cout << "\nEmberline   " << level.title << "   Wind " << winds[level.wind]
              << "   Drops " << drops << "\n    1  2  3  4  5  6  7\n";
    int homes = 0;
    bool lost = false, active = false;
    for (std::size_t y = 0; y < heat.size(); ++y) {
        std::cout << y + 1 << ' ';
        for (std::size_t x = 0; x < heat[y].size(); ++x) {
            const int cell = heat[y][x];
            const bool home = level.rows[y][x] == 'H';
            homes += home;
            if (home && cell >= 5) lost = true;
            if (cell >= 4) active = true;
            if (cell == -1) std::cout << "  ~";
            else if (home) std::cout << " H" << cell;
            else if (cell == 0) std::cout << "  .";
            else std::cout << (cell >= 4 ? " !" : "  ") << cell;
        }
        std::cout << '\n';
    }
    if (!active) std::cout << "Contained! Score " << 100 * homes + 25 * drops << '\n';
    else if (lost) std::cout << "A home caught fire. Score 0\n";
    else if (!drops) std::cout << "Out of water. Score 0\n";
    return !active || lost || !drops;
}

void play(const Level& level) {
    std::cout << "Cool all ! fires below 4. Keep H homes below 5. ~ marks water.\n"
                 "Each drop cools the target by 6 and adjacent cells by 3.\n"
                 "Heat 5+ spreads to adjacent cells, adding 4 downwind and 2 elsewhere.\n";
    auto heat = initial(level);
    int drops = level.drops;
    while (!show(level, heat, drops)) {
        std::cout << "Row column (1-7), r to restart, q to quit > " << std::flush;
        std::string line;
        if (!std::getline(std::cin, line) || line == "q") return;
        if (line == "r") {
            heat = initial(level);
            drops = level.drops;
            continue;
        }
        std::istringstream input(line);
        int y, x;
        std::string extra;
        if (!(input >> y >> x) || (input >> extra) || y < 1 || x < 1 || !on_land(heat, y - 1, x - 1)) {
            std::cout << "Choose a row and column on land.\n";
            continue;
        }
        heat = emberline::step(heat, level.wind, y - 1, x - 1);
        --drops;
    }
}

int number(std::string_view text) {
    int value;
    auto end = text.data() + text.size();
    auto [ptr, ec] = std::from_chars(text.data(), end, value);
    if (ec != std::errc{} || ptr != end) throw std::invalid_argument("Expected an integer");
    return value;
}

Grid read_map() {
    Grid heat;
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream input(line);
        std::vector<std::int32_t> row;
        std::string token;
        while (input >> token) {
            int value = number(token);
            if (value < -1 || value > 9) throw std::invalid_argument("Heat must be in -1..9");
            row.push_back(value);
        }
        if (row.empty()) continue;
        if (!heat.empty() && heat[0].size() != row.size()) throw std::invalid_argument("Unequal row sizes");
        heat.push_back(row);
    }
    return heat;
}

void print_map(const Grid& heat) {
    std::cout << '[';
    for (std::size_t y = 0; y < heat.size(); ++y) {
        std::cout << (y ? ",[" : "[");
        for (std::size_t x = 0; x < heat[y].size(); ++x)
            std::cout << (x ? "," : "") << heat[y][x];
        std::cout << ']';
    }
    std::cout << "]\n";
}
}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc == 5 && std::string_view(argv[1]) == "--step") {
            print_map(emberline::step(read_map(), number(argv[2]), number(argv[3]), number(argv[4])));
        } else if (argc == 1) {
            play(levels[0]);
        } else if (argc == 3 && std::string_view(argv[1]) == "--level") {
            int index = number(argv[2]);
            if (index < 1 || index > std::ssize(levels)) throw std::invalid_argument("Choose level 1, 2 or 3");
            play(levels[index - 1]);
        } else {
            throw std::invalid_argument("Usage: emberline [--level 1|2|3 | --step WIND ROW COLUMN]");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
