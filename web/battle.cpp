#include "battle.hpp"

#include <cstddef>

namespace {
using Row = std::vector<std::int64_t>;
using Grid = std::vector<Row>;
std::vector<std::int32_t> words;

Grid rows(std::size_t start, std::size_t count, std::size_t width) {
    Grid result;
    auto row = words.begin() + start;
    for (std::size_t i = 0; i < count; ++i, row += width)
        result.emplace_back(row, row + width);
    return result;
}
}  // namespace

// A zero-size request only retrieves the pointer, including after a resize.
extern "C" __attribute__((export_name("pc_buffer")))
std::int32_t* pc_buffer(std::size_t size) {
    if (size) words.resize(size);
    return words.data();
}

extern "C" __attribute__((export_name("pc_advance")))
std::size_t pc_advance(std::size_t frame, std::size_t orders, int steps) {
    auto split = words.begin() + frame;
    auto result = battle::advance(Row(words.begin(), split), Row(split, split + orders), steps);
    words.assign(result.begin(), result.end());
    return words.size();
}

extern "C" __attribute__((export_name("pc_influence")))
std::size_t pc_influence(std::size_t height, std::size_t width, std::size_t units) {
    auto planes = battle::compute_influence(rows(0, height, width), rows(height * width, units, 3));
    words.clear();
    for (const auto& plane : planes)
        for (const auto& row : plane)
            words.insert(words.end(), row.begin(), row.end());
    return words.size();
}

// Zig's WASI libc++ has no exception runtime. The engine only throws on
// invalid inputs. Trap immediately rather than unwinding into JavaScript.
#ifdef __wasi__
extern "C" void* __cxa_allocate_exception(std::size_t) noexcept {
    __builtin_trap();
}
extern "C" void __cxa_throw(void*, void*, void (*)(void*)) {
    __builtin_trap();
}
#endif
