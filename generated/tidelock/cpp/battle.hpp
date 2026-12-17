#pragma once

#include <cstdint>
#include <vector>

namespace battle {

std::vector<std::vector<std::vector<std::int64_t>>> compute_influence(
    std::vector<std::vector<std::int64_t>> terrain,
    std::vector<std::vector<std::int64_t>> units);

std::vector<std::int64_t> advance(std::vector<std::int64_t> frame,
                                  std::vector<std::int64_t> orders,
                                  std::int64_t steps);

}  // namespace battle
