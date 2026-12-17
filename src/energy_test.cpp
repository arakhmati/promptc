#include "signal_ops.abi.h"
#include <iostream>
#include <vector>

int main() {
    std::vector<int64_t> samples;
    while (std::cin >> std::ws && !std::cin.eof()) {
        int64_t value;
        if (!(std::cin >> value) || value < -32768 || value > 32767) return 1;
        samples.push_back(value);
    }
    if (samples.empty() || !std::cin.eof() || samples.size() > INT32_MAX) return 1;

    int64_t energy;
    if (const char* error = signal_energy_cuda(samples.data(), samples.size(), &energy)) {
        std::cerr << error << '\n';
        return 1;
    }
    std::cout << energy << '\n';
}
