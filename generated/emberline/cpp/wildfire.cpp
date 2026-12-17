#include "wildfire.hpp"

#include <algorithm>
#include <cstddef>
#include <stdexcept>

namespace wildfire {
std::vector<std::vector<std::int32_t>> forecast(
    const std::vector<std::vector<std::int32_t>>& heat, std::int64_t wind) {
    const auto height = heat.size();
    const auto width = heat.at(0).size();
    for (const auto& row : heat)
        if (row.size() != width) throw std::invalid_argument("Expected a rectangular map");

    auto next = heat;
    for (std::size_t y = 0; y < height; ++y) {
        for (std::size_t x = 0; x < width; ++x) {
            const auto cell = heat[y][x];
            if (cell == -1) continue;
            auto value = cell >= 4 ? cell + 1 : std::max(0, cell - 1);
            // A south wind carries extra heat from the row directly north.
            if (y > 0 && heat[y - 1][x] >= 5) value += wind == 3 ? 4 : 2;
            if (y + 1 < height && heat[y + 1][x] >= 5) value += wind == 1 ? 4 : 2;
            if (x > 0 && heat[y][x - 1] >= 5) value += wind == 2 ? 4 : 2;
            if (x + 1 < width && heat[y][x + 1] >= 5) value += wind == 4 ? 4 : 2;
            next[y][x] = std::min(9, value);
        }
    }
    return next;
}
}  // namespace wildfire
