#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Private row-major interface. Both buffers contain height * width cells.
// Return NULL on success or a borrowed error message on failure.
__attribute__((visibility("hidden")))
const char* ember_forecast(const int32_t* heat, size_t height, size_t width,
                           int64_t wind, int32_t* next);

#ifdef __cplusplus
}
#endif
