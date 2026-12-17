#include "battle.abi.h"
#include <iostream>

int main() {
    int64_t x, y, hp;
    if (!(std::cin >> x >> y >> hp)) return 1;
    std::cout << tide_pack(x, y, hp) << "\n";
}
