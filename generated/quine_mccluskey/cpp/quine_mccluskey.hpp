#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

class Problem {
public:
    std::size_t width;
    std::vector<std::uint64_t> ones, dont_cares;
};

class Solution {
public:
    std::vector<std::string> primes, essentials, terms;
    std::string expression;
    std::size_t term_count() const;
    std::size_t literal_count() const;
};

std::vector<std::string> prime_implicants(const Problem& problem);
std::string format_sop(const std::vector<std::string>& terms);
Solution minimize(const Problem& problem);
