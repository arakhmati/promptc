#include "stl.hpp"
#include <cstdint>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

using promptc::BinarySearchTree;
using promptc::Queue;

struct Scheduler {
    BinarySearchTree<std::int64_t, Queue<std::string>> pending;
};

std::vector<std::string> schedule(const std::vector<std::pair<std::int64_t, std::string>>& jobs) {
    Scheduler scheduler;
    for (const auto& [priority, name] : jobs) {
        auto queue = scheduler.pending.remove(priority).value_or(Queue<std::string>{});
        queue.enqueue(name);
        scheduler.pending.insert(priority, std::move(queue));
    }
    std::vector<std::string> names;
    names.reserve(jobs.size());
    for (auto& [priority, queue] : scheduler.pending.items()) {
        while (auto name = queue.dequeue()) names.push_back(std::move(*name));
    }
    return names;
}

int main(int argc, char** argv) {
    if (argc % 2 == 0) {
        std::cerr << "Expected priority and job name pairs\n";
        return 1;
    }
    std::vector<std::pair<std::int64_t, std::string>> jobs;
    for (int i = 1; i < argc; i += 2)
        jobs.emplace_back(std::stoll(argv[i]), argv[i + 1]);
    for (const auto& name : schedule(jobs)) std::cout << name << '\n';
}
