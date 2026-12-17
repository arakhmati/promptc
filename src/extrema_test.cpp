#include "signal_ops.abi.h"
#include <iostream>
#include <vector>

int main() {
    std::vector<int64_t> samples;
    while (std::cin >> std::ws && !std::cin.eof()) {
        int64_t value;
        if (!(std::cin >> value)) return 1;
        samples.push_back(value);
    }
    if (samples.empty() || !std::cin.eof() || samples.size() > INT32_MAX) return 1;

    int64_t low, high;
    signal_extrema(samples.data(), samples.size(), &low, &high);
    std::cout << '[' << low << ',' << high << "]\n";
}
