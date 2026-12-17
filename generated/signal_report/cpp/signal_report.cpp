#include "signal_report.hpp"
#include "signal_ops.hpp"

#include <iostream>

std::string report(const std::vector<std::int64_t>& samples) {
    const auto metrics = signal_ops::analyze(samples);
    return "min=" + std::to_string(metrics.minimum)
         + " max=" + std::to_string(metrics.maximum)
         + " variation=" + std::to_string(metrics.variation)
         + " energy=" + std::to_string(metrics.energy);
}

int main(int argc, char** argv) {
    std::vector<std::int64_t> samples;
    for (int i = 1; i < argc; ++i) samples.push_back(std::stoll(argv[i]));
    std::cout << report(samples) << '\n';
}
