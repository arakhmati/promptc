// C++17 implementation of quine_mccluskey.prompt.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

using Rows = std::vector<std::uint64_t>;
using Masks = std::vector<std::string>;

struct Problem {
    std::size_t width;
    Rows ones, dont_cares;
};

struct Solution {
    Masks primes, essentials, terms;
    std::string expression;
    std::size_t term_count() const { return terms.size(); }
    std::size_t literal_count() const {
        std::size_t count = 0;
        for (auto& term : terms)
            count += term.size() - std::count(term.begin(), term.end(), '-');
        return count;
    }
};

static std::string bits(std::uint64_t n, std::size_t width) {
    std::string result(width, '0');
    for (auto i = width; i > 0 && n; --i, n >>= 1)
        if (n & 1) result[i - 1] = '1';
    if (n) throw std::invalid_argument("Minterm outside the specified width");
    return result;
}

Masks prime_implicants(const Problem& problem) {
    if (problem.ones.empty()) return {};
    // The flag tracks whether the cube includes any required one.
    std::map<std::string, bool> layer;
    for (auto n : problem.dont_cares) layer[bits(n, problem.width)] = false;
    for (auto n : problem.ones) layer[bits(n, problem.width)] = true;
    if (problem.width < 64 && layer.size() == (UINT64_C(1) << problem.width))
        return {std::string(problem.width, '-')};
    std::set<std::string> primes;
    while (!layer.empty()) {
        std::map<std::string, bool> next;
        std::set<std::string> combined;
        for (auto& [cube, useful] : layer) {
            auto other = cube;
            for (std::size_t i = 0; i < cube.size(); ++i) {
                if (cube[i] != '0') continue;
                other[i] = '1';
                auto match = layer.find(other);
                if (match != layer.end()) {
                    combined.insert(cube);
                    combined.insert(other);
                    other[i] = '-';
                    next[other] = useful || match->second;
                }
                other[i] = '0';
            }
        }
        for (auto& [cube, useful] : layer)
            if (useful && !combined.count(cube)) primes.insert(cube);
        layer.swap(next);
    }
    return {primes.begin(), primes.end()};
}

std::string format_sop(const Masks& terms) {
    std::string sum;
    for (auto& mask : terms) {
        std::string product;
        for (std::size_t i = 0; i < mask.size(); ++i) {
            if (mask[i] == '-') continue;
            product += i < 26 ? std::string(1, char('A' + i)) : "X" + std::to_string(i);
            if (mask[i] == '0') product += '\'';
        }
        if (product.empty()) return "1";
        if (!sum.empty()) sum += " + ";
        sum += product;
    }
    return sum.empty() ? "0" : sum;
}

using Indices = std::vector<std::size_t>;
using Chart = std::vector<Indices>;
using Cost = std::tuple<std::size_t, std::size_t, Indices>;

static bool contains(const Indices& column, std::size_t index) {
    return std::binary_search(column.begin(), column.end(), index);
}

// Prime indices have the same ordering as their masks. Memoize the set of
// remaining columns, which is not restricted to fit in a machine word.
static Cost cover(const Masks& primes, const Chart& columns, const Indices& remaining,
                  std::map<Indices, Cost>& memo) {
    if (remaining.empty()) return {};
    if (auto hit = memo.find(remaining); hit != memo.end()) return hit->second;
    Cost best;
    for (auto p : columns[remaining.front()]) {
        Indices next;
        for (auto c : remaining) if (!contains(columns[c], p)) next.push_back(c);
        auto [n, literals, chosen] = cover(primes, columns, next, memo);
        chosen.insert(std::lower_bound(chosen.begin(), chosen.end(), p), p);
        literals += primes[p].size() - std::count(primes[p].begin(), primes[p].end(), '-');
        Cost candidate{n + 1, literals, std::move(chosen)};
        if (std::get<0>(best) == 0 || candidate < best) best = std::move(candidate);
    }
    memo.emplace(remaining, best);
    return best;
}

Solution minimize(const Problem& problem) {
    auto primes = prime_implicants(problem);
    Chart columns;
    std::set<std::size_t> essentials;
    for (auto n : std::set<std::uint64_t>(problem.ones.begin(), problem.ones.end())) {
        auto row = bits(n, problem.width);
        auto& col = columns.emplace_back();
        for (std::size_t p = 0; p < primes.size(); ++p) {
            auto match = [](char mask, char bit) { return mask == '-' || mask == bit; };
            if (std::equal(primes[p].begin(), primes[p].end(), row.begin(), match))
                col.push_back(p);
        }
        if (col.size() == 1) essentials.insert(col.front());
    }
    Indices remaining;
    for (std::size_t c = 0; c < columns.size(); ++c) {
        auto essential = [&](auto p) { return essentials.count(p) != 0; };
        if (std::none_of(columns[c].begin(), columns[c].end(), essential)) remaining.push_back(c);
    }
    std::stable_sort(remaining.begin(), remaining.end(), [&](auto a, auto b) {
        return columns[a].size() < columns[b].size();
    });
    std::map<Indices, Cost> memo;
    auto extra = std::get<2>(cover(primes, columns, remaining, memo));
    Masks required;
    for (auto p : essentials) required.push_back(primes[p]);
    Masks terms = required;
    for (auto p : extra) terms.push_back(primes[p]);
    std::sort(terms.begin(), terms.end());
    return {std::move(primes), std::move(required), terms, format_sop(terms)};
}

static std::string show(const Masks& values, bool json) {
    if (!json && values.empty()) return "(none)";
    std::string out = json ? "[" : "";
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (i) out += ", ";
        if (json) out += '"';
        out += values[i];
        if (json) out += '"';
    }
    return out + (json ? "]" : "");
}

// The test adapter submits one ordinary command per line. Masks and
// expressions contain no JSON escapes and are emitted directly.
static void run(const Masks& args, bool json) {
    if (json && args.at(0) == "format_sop") {
        std::cout << '"' << format_sop({args.begin() + 1, args.end()}) << "\"\n";
        return;
    }
    auto start = json ? 1u : 0u;
    Problem problem{std::stoull(args.at(start)), {}, {}};
    Rows* target = nullptr;
    bool details = false;
    for (std::size_t i = start + 1; i < args.size(); ++i) {
        auto& token = args[i];
        if (token == "--ones") target = &problem.ones;
        else if (token == "--dc") target = &problem.dont_cares;
        else if (token == "--details") details = true;
        else if (target) target->push_back(std::stoull(token));
        else throw std::invalid_argument("Expected --ones or --dc");
    }
    if (json && args.front() == "prime_implicants") {
        std::cout << show(prime_implicants(problem), true) << '\n';
        return;
    }
    auto s = minimize(problem);
    if (json) {
        std::cout << "{\"primes\":" << show(s.primes, true)
                  << ",\"essentials\":" << show(s.essentials, true)
                  << ",\"terms\":" << show(s.terms, true)
                  << ",\"term_count\":" << s.term_count()
                  << ",\"literal_count\":" << s.literal_count()
                  << ",\"expression\":\"" << s.expression << "\"}\n";
    } else {
        std::cout << s.expression << '\n';
        if (details)
            std::cout << "Primes: " << show(s.primes, false)
                      << "\nEssentials: " << show(s.essentials, false)
                      << "\nSelected: " << show(s.terms, false) << '\n';
    }
}

int main(int argc, char** argv) try {
    if (argc < 2) throw std::invalid_argument("Use WIDTH --ones ... --dc ... [--details]");
    if (std::string(argv[1]) == "--batch") {
        for (std::string line; std::getline(std::cin, line);) {
            std::istringstream tokens(line);
            Masks args;
            for (std::string token; tokens >> token;) args.push_back(token);
            run(args, true);
        }
    } else run(Masks(argv + 1, argv + argc), false);
    return 0;
} catch (const std::exception& err) {
    std::cerr << err.what() << '\n';
    return 2;
}
