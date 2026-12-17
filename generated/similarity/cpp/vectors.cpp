#include "vectors.hpp"
#include <algorithm>
#include <cstddef>
#include <functional>
#include <numeric>
#include <stdexcept>

namespace vectors {
namespace {
void check_size(std::size_t left, std::size_t right) {
    if (left != right) throw std::invalid_argument("Unequal vector lengths");
}
} // namespace

std::int64_t dot(const std::vector<std::int64_t>& left,
                 const std::vector<std::int64_t>& right) {
    check_size(left.size(), right.size());
    return std::inner_product(left.begin(), left.end(), right.begin(), std::int64_t{0});
}

std::vector<std::int64_t> add(const std::vector<std::int64_t>& left,
                              const std::vector<std::int64_t>& right) {
    check_size(left.size(), right.size());
    std::vector<std::int64_t> result(left.size());
    std::transform(left.begin(), left.end(), right.begin(), result.begin(), std::plus<>{});
    return result;
}
} // namespace vectors
