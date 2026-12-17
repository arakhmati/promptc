#pragma once

#include <cstddef>
#include <deque>
#include <optional>
#include <utility>
#include <vector>

namespace promptc {

template<class Element>
class Deque {
    std::deque<Element> data_;

public:
    void push_front(Element value) { data_.push_front(std::move(value)); }
    void push_back(Element value) { data_.push_back(std::move(value)); }

    std::optional<Element> pop_front() {
        if (data_.empty()) return std::nullopt;
        Element value = std::move(data_.front());
        data_.pop_front();
        return value;
    }

    std::optional<Element> pop_back() {
        if (data_.empty()) return std::nullopt;
        Element value = std::move(data_.back());
        data_.pop_back();
        return value;
    }

    std::optional<Element> front() const {
        if (data_.empty()) return std::nullopt;
        return data_.front();
    }

    std::optional<Element> back() const {
        if (data_.empty()) return std::nullopt;
        return data_.back();
    }

    std::size_t size() const { return data_.size(); }
    std::vector<Element> items() const { return {data_.begin(), data_.end()}; }
};

}  // namespace promptc
