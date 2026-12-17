#include "battle.abi.h"
#include <iostream>

int main() {
    int64_t difference;
    if (!(std::cin >> difference)) return 1;
    std::cout << tide_clamp(difference) << "\n";
}
