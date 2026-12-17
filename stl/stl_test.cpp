#include "stl.hpp"

#include <cassert>
#include <map>
#include <string>

using namespace promptc;

int main() {
    LinkedList<std::string> links;
    Stack<std::string> stack;
    Queue<std::string> queue;
    for (const auto* word : {"first", "second"}) {
        links.push_front(word);
        stack.push(word);
        queue.enqueue(word);
    }
    assert(links.size() == 2 && stack.size() == 2 && queue.size() == 2);
    assert(links.front() == "second" && stack.top() == "second" && queue.front() == "first");
    assert(links.items() == stack.items());
    assert((links.items() == std::vector<std::string>{"second", "first"}));
    auto snapshot = queue.items();
    assert(links.pop_front() == "second" && stack.pop() == "second" && queue.dequeue() == "first");
    assert((snapshot == std::vector<std::string>{"first", "second"}));
    assert(queue.items() == std::vector<std::string>{"second"});

    Deque<int> ends;
    ends.push_back(3);
    ends.push_front(2);
    assert(ends.front() == 2 && ends.back() == 3 && ends.size() == 2);
    BinarySearchTree<std::string, Deque<int>> nested;
    nested.insert("work", ends);
    assert((nested.get("work")->items() == std::vector<int>{2, 3}));
    auto stored = nested.remove("work").value();
    assert(stored.pop_back() == 3 && stored.pop_front() == 2 && !stored.pop_front());

    BinarySearchTree<int, std::string> tree;
    std::map<int, std::string> model;
    auto check = [&] {
        assert(tree.size() == model.size());
        const std::vector<std::pair<int, std::string>> sorted(model.begin(), model.end());
        assert(tree.items() == sorted);
    };
    // Remove a two-child root whose successor has a right child.
    for (int key : {8, 3, 14, 10, 11, 17, 3}) {
        tree.insert(key, std::to_string(key));
        model[key] = std::to_string(key);
    }
    auto original = tree;
    assert(tree.remove(8) == "8" && original.get(8) == "8");
    model.erase(8);
    check();

    int seed = 7;
    for (int i = 0; i < 500; ++i) {
        seed = (seed * 109 + 89) % 65536;
        const int key = seed % 41;
        if (i % 3 == 0) {
            auto found = model.find(key);
            auto removed = tree.remove(key);
            if (found == model.end()) assert(!removed);
            else {
                assert(removed == found->second);
                model.erase(found);
            }
            assert(!tree.get(key));
        } else {
            tree.insert(key, std::to_string(i));
            model[key] = std::to_string(i);
            assert(tree.get(key) == model.at(key));
        }
        check();
    }
}
