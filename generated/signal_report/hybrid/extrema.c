#include "signal_ops.abi.h"

void signal_extrema(const int64_t* samples, size_t count, int64_t* minimum, int64_t* maximum) {
    int64_t low = samples[0];
    int64_t high = samples[0];
    for (size_t i = 1; i < count; ++i) {
        const int64_t value = samples[i];
        if (value < low) low = value;
        if (value > high) high = value;
    }
    *minimum = low;
    *maximum = high;
}
