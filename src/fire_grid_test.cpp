#include "wildfire.abi.h"

#include <iostream>
#include <vector>

int main() {
    size_t height, width;
    if (!(std::cin >> height >> width) || !height || !width || height > SIZE_MAX / width) return 1;
    std::vector<int32_t> heat(height * width), next(heat.size());
    for (auto& cell : heat)
        if (!(std::cin >> cell)) return 1;
    int64_t wind;
    if (!(std::cin >> wind)) return 1;

    if (const char* error = ember_forecast(heat.data(), height, width, wind, next.data())) {
        std::cerr << error << '\n';
        return 1;
    }
    std::cout << '[';
    for (size_t y = 0; y < height; ++y) {
        std::cout << (y ? ",[" : "[");
        for (size_t x = 0; x < width; ++x)
            std::cout << (x ? "," : "") << next[y * width + x];
        std::cout << ']';
    }
    std::cout << "]\n";
}
