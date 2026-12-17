#pragma once

#include <cstddef>
#include <forward_list>
#include <optional>
#include <utility>
#include <vector>

namespace promptc {

template<class Element>
class LinkedList {
    std::forward_list<Element> links_;
    std::size_t size_ = 0;

public:
    LinkedList() = default;
    LinkedList(const LinkedList&) = default;

    LinkedList(LinkedList&& other) noexcept {
        links_.swap(other.links_);
        size_ = std::exchange(other.size_, 0);
    }

    LinkedList& operator=(LinkedList other) noexcept {
        links_.swap(other.links_);
        std::swap(size_, other.size_);
        return *this;
    }

    void push_front(Element value) {
        links_.push_front(std::move(value));
        ++size_;
    }

    std::optional<Element> pop_front() {
        if (links_.empty()) return std::nullopt;
        Element value = std::move(links_.front());
        links_.pop_front();
        --size_;
        return value;
    }

    std::optional<Element> front() const {
        if (links_.empty()) return std::nullopt;
        return links_.front();
    }

    std::size_t size() const { return size_; }
    std::vector<Element> items() const { return {links_.begin(), links_.end()}; }
};

}  // namespace promptc
