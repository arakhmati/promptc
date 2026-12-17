#pragma once

#include <cstdint>
#include <vector>

namespace vectors {
std::int64_t dot(const std::vector<std::int64_t>& left,
                 const std::vector<std::int64_t>& right);

std::vector<std::int64_t> add(const std::vector<std::int64_t>& left,
                              const std::vector<std::int64_t>& right);
} // namespace vectors
