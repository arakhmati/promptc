#include "signal_ops.hpp"
#include "signal_kernels.h"

#include <limits>
#include <stdexcept>
#include <string>

namespace signal_ops {
Metrics analyze(const std::vector<std::int64_t>& samples) {
    if (samples.empty()) return {};
    if (samples.size() > std::numeric_limits<std::int32_t>::max())
        throw std::length_error("Expected at most 2147483647 samples");

    Metrics result{};
    const auto* data = samples.data();
    const auto count = samples.size();
    signal_extrema(data, count, &result.minimum, &result.maximum);
    if (result.minimum < -32768 || result.maximum > 32767)
        throw std::invalid_argument("Expected signed 16-bit PCM samples");

    // Each difference fits in 16 unsigned bits and each square is at most 2^30.
    // The sample count bound keeps both sums within a signed 64-bit result.
    result.variation = signal_variation(data, count);
    if (const char* error = signal_energy_cuda(data, count, &result.energy))
        throw std::runtime_error(std::string("CUDA signal energy failed: ") + error);
    return result;
}
} // namespace signal_ops
