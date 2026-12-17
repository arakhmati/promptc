#include "wildfire.abi.h"
#include <cuda_runtime.h>

namespace {
constexpr unsigned tile = 16;

__global__ void advance(const int32_t* heat, size_t height, size_t width,
                        int64_t wind, int32_t* next) {
    const size_t x = size_t(blockIdx.x) * blockDim.x + threadIdx.x;
    const size_t y = size_t(blockIdx.y) * blockDim.y + threadIdx.y;
    if (x >= width || y >= height) return;

    const size_t i = y * width + x;
    const int32_t cell = heat[i];
    if (cell == -1) {
        next[i] = -1;
        return;
    }
    int32_t value = cell >= 4 ? cell + 1 : max(0, cell - 1);
    if (y > 0 && heat[i - width] >= 5) value += wind == 3 ? 4 : 2;
    if (y + 1 < height && heat[i + width] >= 5) value += wind == 1 ? 4 : 2;
    if (x > 0 && heat[i - 1] >= 5) value += wind == 2 ? 4 : 2;
    if (x + 1 < width && heat[i + 1] >= 5) value += wind == 4 ? 4 : 2;
    next[i] = min(9, value);
}
}  // namespace

extern "C" const char* ember_forecast(const int32_t* heat, size_t height, size_t width,
                                      int64_t wind, int32_t* next) {
    if (!height || !width || height > SIZE_MAX / width / (2 * sizeof(int32_t)))
        return "Invalid forecast dimensions";
    const size_t columns = (width - 1) / tile + 1;
    const size_t rows = (height - 1) / tile + 1;
    if (columns > 2147483647 || rows > 65535) return "Forecast exceeds CUDA grid limits";

    // Two disjoint buffers share an allocation, so every failure has one cleanup path.
    const size_t count = height * width;
    const size_t bytes = count * sizeof(int32_t);
    void* storage = nullptr;
    cudaError_t status = cudaMalloc(&storage, 2 * bytes);
    if (status != cudaSuccess) return cudaGetErrorString(status);
    auto* input = static_cast<int32_t*>(storage);
    auto* output = input + count;

    status = cudaMemcpy(input, heat, bytes, cudaMemcpyHostToDevice);
    if (status == cudaSuccess) {
        const dim3 grid(static_cast<unsigned>(columns), static_cast<unsigned>(rows));
        advance<<<grid, dim3(tile, tile)>>>(input, height, width, wind, output);
        status = cudaGetLastError();
    }
    if (status == cudaSuccess)
        status = cudaMemcpy(next, output, bytes, cudaMemcpyDeviceToHost);
    const cudaError_t cleanup = cudaFree(storage);
    if (status != cudaSuccess) return cudaGetErrorString(status);
    return cleanup == cudaSuccess ? nullptr : cudaGetErrorString(cleanup);
}
