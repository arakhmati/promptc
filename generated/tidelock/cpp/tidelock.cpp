#include "tidelock.hpp"
#include "battle.hpp"

#include <exception>
#include <iostream>
#include <stdexcept>
#include <utility>

int main() {
    using Word = std::int64_t;
    try {
        Word steps, count;
        if (!(std::cin >> steps >> count) || count < 0)
            throw std::invalid_argument("Expected ticks and order count");
        std::vector<Word> orders, frame;
        for (Word i = 0; i < count; ++i) {
            Word group, x, y;
            if (!(std::cin >> group >> x >> y))
                throw std::invalid_argument("Expected group, x and y");
            orders.insert(orders.end(), {group, x, y});
        }
        Word value;
        while (std::cin >> value) frame.push_back(value);
        if (!std::cin.eof()) throw std::invalid_argument("Expected integer frame values");

        auto result = battle::advance(std::move(frame), std::move(orders), steps);
        std::cout << '[';
        for (std::size_t i = 0; i < result.size(); ++i)
            std::cout << (i ? "," : "") << result[i];
        std::cout << "]\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
