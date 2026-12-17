#pragma once

#include <algorithm>
#include <cstdint>
#include <functional>
#include <numeric>
#include <stdexcept>
#include <vector>

namespace vectors {
namespace detail {
inline void check_size(std::size_t left, std::size_t right) {
    if (left != right) throw std::invalid_argument("Unequal vector lengths");
}
} // namespace detail

inline std::int64_t dot(const std::vector<std::int64_t>& left,
                        const std::vector<std::int64_t>& right) {
    detail::check_size(left.size(), right.size());
    return std::inner_product(left.begin(), left.end(), right.begin(), std::int64_t{0});
}

inline std::vector<std::int64_t> add(const std::vector<std::int64_t>& left,
                                     const std::vector<std::int64_t>& right) {
    detail::check_size(left.size(), right.size());
    std::vector<std::int64_t> result(left.size());
    std::transform(left.begin(), left.end(), right.begin(), result.begin(), std::plus<>{});
    return result;
}
} // namespace vectors
