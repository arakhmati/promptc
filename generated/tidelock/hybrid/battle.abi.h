#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
int64_t tide_damage(int64_t friendly, int64_t enemy, int64_t tick);
int64_t tide_pack(int64_t x, int64_t y, int64_t hp);
int64_t tide_clamp(int64_t difference);
#ifdef __cplusplus
}
#endif
