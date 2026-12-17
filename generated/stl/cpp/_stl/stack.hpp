#pragma once

#include <cstddef>
#include <optional>
#include <utility>
#include <vector>

namespace promptc {

template<class Element>
class Stack {
    std::vector<Element> data_;

public:
    void push(Element value) { data_.push_back(std::move(value)); }

    std::optional<Element> pop() {
        if (data_.empty()) return std::nullopt;
        Element value = std::move(data_.back());
        data_.pop_back();
        return value;
    }

    std::optional<Element> top() const {
        if (data_.empty()) return std::nullopt;
        return data_.back();
    }

    std::size_t size() const { return data_.size(); }
    std::vector<Element> items() const { return {data_.rbegin(), data_.rend()}; }
};

}  // namespace promptc
