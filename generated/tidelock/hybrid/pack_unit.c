#include "battle.abi.h"

int64_t tide_pack(int64_t x, int64_t y, int64_t hp) {
    return (x & 255) | ((y & 255) << 8) | ((hp & 255) << 16);
}
