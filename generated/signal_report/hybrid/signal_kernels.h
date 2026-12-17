#pragma once

#include <stddef.h>
#include <stdint.h>

// Private ABI shared by C, C++, x86-64 assembly and the CUDA host adapter.
// The caller handles empty buffers and checks the range before reduction.
#ifdef __cplusplus
extern "C" {
#endif

__attribute__((visibility("hidden")))
void signal_extrema(const int64_t* samples, size_t count, int64_t* minimum, int64_t* maximum);

__attribute__((visibility("hidden")))
int64_t signal_variation(const int64_t* samples, size_t count);

// Return NULL on success or an error string owned by the CUDA runtime.
__attribute__((visibility("hidden")))
const char* signal_energy_cuda(const int64_t* samples, size_t count, int64_t* energy);

#ifdef __cplusplus
}
#endif
