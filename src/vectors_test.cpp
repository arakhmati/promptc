#include "vectors.hpp"
#include <iostream>
#include <string>

int main() {
    std::string operation;
    std::size_t size;
    if (!(std::cin >> operation >> size)) return 1;
    std::vector<std::int64_t> left(size), right(size);
    for (auto& x : left) std::cin >> x;
    for (auto& y : right) std::cin >> y;
    if (operation == "dot") {
        std::cout << vectors::dot(left, right) << '\n';
    } else if (operation == "add") {
        for (auto x : vectors::add(left, right)) std::cout << x << '\n';
    } else {
        return 1;
    }
}
