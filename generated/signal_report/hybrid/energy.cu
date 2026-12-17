#include "signal_ops.abi.h"
#include <cuda_runtime.h>

namespace {
using Sum = unsigned long long;
constexpr unsigned threads = 256;
constexpr unsigned max_blocks = 4096;

__device__ Sum warp_sum(Sum value) {
    for (int offset = 16; offset != 0; offset /= 2)
        value += __shfl_down_sync(0xffffffffu, value, offset);
    return value;
}

__global__ void sum_squares(const int64_t* samples, size_t count, Sum* output) {
    // Every lane participates in the reduction, even in a partial input block.
    Sum local = 0;
    for (size_t i = blockIdx.x * blockDim.x + threadIdx.x; i < count;
         i += gridDim.x * blockDim.x) {
        const int64_t sample = samples[i];
        local += static_cast<Sum>(sample * sample);
    }

    __shared__ Sum partials[threads / 32];
    const unsigned lane = threadIdx.x % 32;
    const unsigned warp = threadIdx.x / 32;
    local = warp_sum(local);
    if (lane == 0) partials[warp] = local;
    __syncthreads();

    if (warp == 0) {
        const Sum total = warp_sum(lane < threads / 32 ? partials[lane] : 0);
        if (lane == 0) atomicAdd(output, total);
    }
}
} // namespace

extern "C" const char* signal_energy_cuda(const int64_t* samples, size_t count, int64_t* energy) {
    // Reserve one extra aligned word for the sum in the same allocation.
    const size_t bytes = count * sizeof(int64_t);
    void* storage = nullptr;
    cudaError_t status = cudaMalloc(&storage, bytes + sizeof(Sum));
    if (status != cudaSuccess) return cudaGetErrorString(status);
    auto* input = static_cast<int64_t*>(storage);
    auto* output = reinterpret_cast<Sum*>(input + count);
    Sum result = 0;

    status = cudaMemcpy(input, samples, bytes, cudaMemcpyHostToDevice);
    if (status == cudaSuccess) status = cudaMemset(output, 0, sizeof(Sum));
    if (status == cudaSuccess) {
        const size_t needed = (count + threads - 1) / threads;
        const unsigned blocks = needed > max_blocks ? max_blocks : static_cast<unsigned>(needed);
        sum_squares<<<blocks, threads>>>(input, count, output);
        status = cudaGetLastError();
    }
    if (status == cudaSuccess)
        status = cudaMemcpy(&result, output, sizeof(result), cudaMemcpyDeviceToHost);
    const cudaError_t cleanup = cudaFree(storage);
    if (status != cudaSuccess) return cudaGetErrorString(status);
    if (cleanup != cudaSuccess) return cudaGetErrorString(cleanup);
    *energy = static_cast<int64_t>(result);
    return nullptr;
}
