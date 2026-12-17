#include "signal_ops.hpp"

#include <algorithm>
#include <cstdlib>
#include <limits>
#include <stdexcept>

namespace signal_ops {
Metrics analyze(const std::vector<std::int64_t>& samples) {
    if (samples.empty()) return {};
    if (samples.size() > std::numeric_limits<std::int32_t>::max())
        throw std::length_error("Too many PCM samples");

    Metrics result{samples.front(), samples.front(), 0, 0};
    auto previous = samples.front();
    for (auto sample : samples) {
        if (sample < -32768 || sample > 32767)
            throw std::invalid_argument("Expected signed 16-bit PCM");
        result.minimum = std::min(result.minimum, sample);
        result.maximum = std::max(result.maximum, sample);
        result.variation += std::abs(sample - previous);
        result.energy += sample * sample;
        previous = sample;
    }
    return result;
}
} // namespace signal_ops
