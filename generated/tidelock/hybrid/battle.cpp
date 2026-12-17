#include "battle.hpp"
#include "battle.abi.h"

#include <algorithm>
#include <array>
#include <cstdlib>
#include <queue>
#include <stdexcept>
#include <utility>

namespace battle {
namespace {
using Word = std::int64_t;
using Row = std::vector<Word>;
using Grid = std::vector<Row>;
using Planes = std::vector<Grid>;

constexpr Word width = 48, height = 32, side = 150, count = 2 * side;
constexpr Word bases = 4, rallies = bases + 6, roster = rallies + 12, words = roster + 3 * count;
struct Point { Word x, y; };
constexpr std::array<Point, 4> directions{{{0, -1}, {1, 0}, {0, 1}, {-1, 0}}};
constexpr std::array<Point, 3> sites{{{12, 6}, {24, 16}, {35, 25}}};

Grid make_map() {
    Grid terrain(height, Row(width));
    for (Word y = 0; y < height; ++y) {
        const bool ford = (4 <= y && y <= 8) || (14 <= y && y <= 17) || (23 <= y && y <= 27);
        for (Word x = 0; x < width; ++x) {
            const bool river = x == 15 || x == 16 || x == 31 || x == 32;
            const bool ridge = (31*x + 17*y + 7*x*y) % 23 < 3;
            terrain[y][x] = river && !ford ? 2 : ridge ? 1 : 0;
        }
    }
    return terrain;
}

bool inside(Word x, Word y) {
    return x >= 0 && x < width && y >= 0 && y < height;
}

void spawn(Row& frame, Word id) {
    static const auto spawns = [] {
        std::array<std::uint32_t, count> slots{};
        for (Word index = 0; index < count; ++index) {
            const Word i = index % side, x = 1 + i % 10;
            slots[index] = tide_pack(index < side ? x : width - 1 - x, 8 + i / 10, 5);
        }
        return slots;
    }();
    const Word slot = spawns[id], offset = roster + id * 3;
    frame[offset] = slot & 255;
    frame[offset + 1] = (slot >> 8) & 255;
    frame[offset + 2] = (slot >> 16) & 255;
}

Row initial() {
    Row frame{0, -1, 0, 0, -1, 0, -1, 0, -1, 0, 10, 6, 10, 16, 10, 25};
    for (auto [x, y] : sites) frame.insert(frame.end(), {x, y});
    frame.resize(words);
    for (Word id = 0; id < count; ++id) spawn(frame, id);
    return frame;
}

// A reverse flood from each rally point serves every unit in the squad.
using Costs = std::array<Word, width * height>;
Costs distances(const Grid& terrain, Word x, Word y) {
    if (!inside(x, y) || terrain[y][x] == 2) throw std::invalid_argument("Invalid rally");
    Costs cost;
    cost.fill(width * height);
    cost[y * width + x] = 0;
    std::queue<Point> pending;
    pending.push({x, y});
    while (!pending.empty()) {
        auto [a, b] = pending.front();
        pending.pop();
        const Word step = cost[b * width + a] + 1;
        for (auto [dx, dy] : directions) {
            const Word nx = a + dx, ny = b + dy;
            if (!inside(nx, ny) || terrain[ny][nx] == 2) continue;
            auto& next = cost[ny * width + nx];
            if (next <= step) continue;
            next = step;
            pending.push({nx, ny});
        }
    }
    return cost;
}

Planes influence(const Grid& terrain, const Grid& units) {
    if (terrain.empty() || terrain.front().empty()) throw std::invalid_argument("Empty terrain");
    const Word rows = terrain.size(), cols = terrain.front().size();
    Planes result(2, Grid(rows, Row(cols)));
    for (const auto& unit : units) {
        if (unit.size() != 3 || unit[0] < 0 || unit[0] > 1 ||
            unit[1] < 0 || unit[1] >= cols || unit[2] < 0 || unit[2] >= rows)
            throw std::invalid_argument("Invalid influence unit");
        auto& plane = result[unit[0]];
        for (Word dy = -3; dy <= 3; ++dy) {
            const Word y = unit[2] + dy;
            if (y < 0 || y >= rows) continue;
            const Word reach = 3 - std::abs(dy);
            for (Word dx = -reach; dx <= reach; ++dx) {
                const Word x = unit[1] + dx;
                if (x >= 0 && x < cols) plane[y][x] += 1 + reach - std::abs(dx);
            }
        }
    }
    for (Word y = 0; y < rows; ++y) {
        if (terrain[y].size() != terrain.front().size()) throw std::invalid_argument("Ragged terrain");
        for (Word x = 0; x < cols; ++x) {
            for (auto& plane : result) {
                if (terrain[y][x] == 2) plane[y][x] = 0;
                else if (terrain[y][x] == 1) plane[y][x] /= 2;
            }
        }
    }
    return result;
}

void resolve(Row& frame, const Planes& planes) {
    // All damage and capture decisions use the same pre-respawn snapshot.
    for (Word id = 0; id < count; ++id) {
        const Word i = roster + id * 3, team = id / side, x = frame[i], y = frame[i+1];
        const Word enemy = planes[1-team][y][x], friendly = planes[team][y][x];
        const Word damage = tide_damage(friendly, enemy, frame[0]);
        frame[i+2] -= damage;
        if (frame[i+2] == 0) spawn(frame, id);
    }
    for (Word j = 0; j < 3; ++j) {
        auto [x, y] = sites[j];
        auto& owner = frame[bases + 2*j];
        auto& meter = frame[bases + 2*j + 1];
        const Word difference = planes[0][y][x] - planes[1][y][x];
        const Word delta = tide_clamp(difference);
        meter = std::clamp<Word>(meter + delta, -30, 30);
        if (meter == 30) owner = 0;
        else if (meter == -30) owner = 1;
        else if ((owner == 0 && meter <= 0) || (owner == 1 && meter >= 0)) owner = -1;
        if (owner == 0 || owner == 1) ++frame[2 + owner];
    }
    ++frame[0];
    if (std::max(frame[2], frame[3]) >= 450) frame[1] = frame[3] > frame[2] ? 1 : 0;
}
}  // namespace

Planes compute_influence(Grid terrain, Grid units) {
    return influence(terrain, units);
}

Row advance(Row frame, Row orders, Word steps) {
    if (frame.empty()) frame = initial();
    if (frame.size() != words || orders.size() % 3 || steps < 0 || steps > 4)
        throw std::invalid_argument("Expected a 922-word frame, order triples and zero through four steps");
    if (!steps || frame[1] != -1) return frame;
    const Grid terrain = make_map();
    for (std::size_t i = 0; i < orders.size(); i += 3) {
        const Word group = orders[i], x = orders[i+1], y = orders[i+2];
        if (!inside(x, y) || terrain[y][x] == 2) continue;
        for (Word j = 0; j < 3; ++j) {
            if (group == 3 || group == j) {
                frame[rallies + 2*j] = x;
                frame[rallies + 2*j + 1] = y;
            }
        }
    }
    std::array<Costs, 6> paths;
    for (Word j = 0; j < 6; ++j)
        paths[j] = distances(terrain, frame[rallies + 2*j], frame[rallies + 2*j + 1]);

    Grid units(count, Row(3));
    for (Word t = 0; t < steps && frame[1] == -1; ++t) {
        for (Word id = 0; id < count; ++id) {
            const Word team = id / side, group = team * 3 + id % 3;
            const auto& cost = paths[group];
            auto& x = frame[roster + id * 3];
            auto& y = frame[roster + id * 3 + 1];
            if (!inside(x, y)) throw std::invalid_argument("Invalid position");
            const Word a = x - frame[rallies + 2*group], b = y - frame[rallies + 2*group + 1];
            if (a*a + b*b > 4) {
                for (auto [dx, dy] : directions) {
                    const Word nx = x + dx, ny = y + dy;
                    if (inside(nx, ny) && cost[ny*width + nx] < cost[y*width + x]) {
                        x = nx;
                        y = ny;
                        break;
                    }
                }
            }
            units[id] = {team, x, y};
        }
        resolve(frame, influence(terrain, units));
    }
    return frame;
}
}  // namespace battle
