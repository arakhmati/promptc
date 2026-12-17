#pragma once

#include <cstdint>
#include <variant>
#include <vector>

// Found carries a value. Missing has no payload.
template <class Value>
using Lookup = std::variant<Value, std::monostate>;

Lookup<std::int64_t> lookup(const std::vector<std::int64_t>& values, std::int64_t index);
