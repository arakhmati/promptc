#pragma once

#include <cstdint>
#include <vector>

namespace signal_ops {
class Metrics {
public:
    std::int64_t minimum;
    std::int64_t maximum;
    std::int64_t variation;
    std::int64_t energy;
};

Metrics analyze(const std::vector<std::int64_t>& samples);
} // namespace signal_ops
