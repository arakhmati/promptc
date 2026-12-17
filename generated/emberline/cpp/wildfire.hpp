#pragma once

#include <cstdint>
#include <vector>

namespace wildfire {
std::vector<std::vector<std::int32_t>> forecast(
    const std::vector<std::vector<std::int32_t>>& heat, std::int64_t wind);
}  // namespace wildfire
