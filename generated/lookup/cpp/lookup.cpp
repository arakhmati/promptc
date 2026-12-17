#include "lookup.hpp"

#include <cstddef>
#include <iostream>
#include <sstream>
#include <string>
#include <utility>

Lookup<std::int64_t> lookup(const std::vector<std::int64_t>& values, std::int64_t index) {
    if (index < 0 || std::cmp_greater_equal(index, values.size()))
        return std::monostate{};
    return values[static_cast<std::size_t>(index)];
}

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << "Usage: lookup VALUES INDEX\n";
        return 1;
    }
    std::istringstream input{argv[1]};
    std::vector<std::int64_t> values;
    for (std::string item; std::getline(input, item, ',');)
        values.push_back(std::stoll(item));

    const auto result = lookup(values, std::stoll(argv[2]));
    if (const auto* value = std::get_if<std::int64_t>(&result))
        std::cout << "{\"Found\": " << *value << "}\n";
    else
        std::cout << "{\"Missing\": null}\n";
}
