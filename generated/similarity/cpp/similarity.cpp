#include "similarity.hpp"
#include "vectors.hpp"
#include <iostream>
#include <sstream>
#include <string>

std::int64_t squared_distance(const std::vector<std::int64_t>& left,
                              const std::vector<std::int64_t>& right) {
    return vectors::dot(left, left) + vectors::dot(right, right) - 2 * vectors::dot(left, right);
}

static std::vector<std::int64_t> parse_vector(const std::string& text) {
    std::istringstream input(text);
    std::vector<std::int64_t> result;
    for (std::string item; std::getline(input, item, ',');)
        result.push_back(std::stoll(item));
    return result;
}

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << "Usage: similarity LEFT RIGHT\n";
        return 1;
    }
    std::cout << squared_distance(parse_vector(argv[1]), parse_vector(argv[2])) << '\n';
}
