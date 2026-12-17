#include "battle.abi.h"
#include <iostream>

int main() {
    int64_t friendly, enemy, tick;
    if (!(std::cin >> friendly >> enemy >> tick)) return 1;
    std::cout << tide_damage(friendly, enemy, tick) << "\n";
}
