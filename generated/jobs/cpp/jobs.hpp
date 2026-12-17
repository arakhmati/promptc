#pragma once

#include "stl.hpp"
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

class Scheduler {
public:
    promptc::BinarySearchTree<std::int64_t, promptc::Queue<std::string>> pending;
};

std::vector<std::string> schedule(const std::vector<std::pair<std::int64_t, std::string>>& jobs);
