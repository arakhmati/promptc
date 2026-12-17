#pragma once

#include <cstdint>
#include <vector>

namespace emberline {

std::vector<std::vector<std::int32_t>> step(
    const std::vector<std::vector<std::int32_t>>& heat,
    std::int64_t wind, std::int64_t row, std::int64_t column);

}  // namespace emberline
