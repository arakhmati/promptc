#include "wildfire.hpp"
#include "wildfire.abi.h"

#include <cstddef>
#include <stdexcept>

namespace wildfire {
std::vector<std::vector<std::int32_t>> forecast(
    const std::vector<std::vector<std::int32_t>>& heat, std::int64_t wind) {
    const auto height = heat.size();
    const auto width = heat.at(0).size();
    std::vector<std::int32_t> cells;
    if (!width || height > cells.max_size() / width)
        throw std::length_error("Invalid forecast dimensions");
    cells.reserve(height * width);
    for (const auto& row : heat) {
        if (row.size() != width) throw std::invalid_argument("Expected a rectangular map");
        cells.insert(cells.end(), row.begin(), row.end());
    }

    std::vector<std::int32_t> output(cells.size());
    if (const char* error = ember_forecast(cells.data(), height, width, wind, output.data()))
        throw std::runtime_error(error);

    std::vector<std::vector<std::int32_t>> next;
    next.reserve(height);
    for (std::size_t i = 0; i < output.size(); i += width)
        next.emplace_back(output.begin() + i, output.begin() + i + width);
    return next;
}
}  // namespace wildfire
