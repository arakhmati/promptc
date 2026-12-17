#include "wildfire.hpp"

#include <cstddef>
#include <iostream>

int main() {
    std::size_t height, width;
    if (!(std::cin >> height >> width) || !height || !width) return 1;
    std::vector<std::vector<std::int32_t>> heat(height, std::vector<std::int32_t>(width));
    for (auto& row : heat)
        for (auto& cell : row)
            if (!(std::cin >> cell)) return 1;
    std::int64_t wind;
    if (!(std::cin >> wind)) return 1;

    const auto next = wildfire::forecast(heat, wind);
    std::cout << '[';
    for (std::size_t y = 0; y < next.size(); ++y) {
        std::cout << (y ? ",[" : "[");
        for (std::size_t x = 0; x < next[y].size(); ++x)
            std::cout << (x ? "," : "") << next[y][x];
        std::cout << ']';
    }
    std::cout << "]\n";
}
