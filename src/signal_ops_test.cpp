#include "signal_ops.hpp"

#include <iostream>

int main() {
    std::vector<std::int64_t> samples;
    std::int64_t value;
    while (std::cin >> value) samples.push_back(value);
    if (!std::cin.eof()) return 1;
    const auto m = signal_ops::analyze(samples);
    std::cout << m.minimum << ' ' << m.maximum << ' ' << m.variation << ' ' << m.energy << '\n';
}
