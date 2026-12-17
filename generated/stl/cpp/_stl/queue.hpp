#pragma once

#include <cstddef>
#include <deque>
#include <optional>
#include <utility>
#include <vector>

namespace promptc {

template<class Element>
class Queue {
    std::deque<Element> data_;

public:
    void enqueue(Element value) { data_.push_back(std::move(value)); }
    std::optional<Element> dequeue() {
        if (data_.empty()) return std::nullopt;
        Element value = std::move(data_.front());
        data_.pop_front();
        return value;
    }
    std::optional<Element> front() const { if (data_.empty()) return std::nullopt; return data_.front(); }
    std::size_t size() const { return data_.size(); }
    std::vector<Element> items() const { return {data_.begin(), data_.end()}; }
};

}  // namespace promptc
