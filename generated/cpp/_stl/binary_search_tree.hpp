#pragma once

#include <cstddef>
#include <memory>
#include <optional>
#include <utility>
#include <vector>

namespace promptc {

// An unbalanced ordered map. An owning link is either the root or a child slot.
template<class Key, class Value>
class BinarySearchTree {
    struct Node;
    using Link = std::unique_ptr<Node>;
    struct Node {
        Key key;
        Value value;
        Link left, right;

        Node(Key k, Value v) : key(std::move(k)), value(std::move(v)) {}
    };
    Link root_;
    std::size_t size_ = 0;

    Link& slot(const Key& key) {
        auto* link = &root_;
        while (*link) {
            if (key < (*link)->key) link = &(*link)->left;
            else if ((*link)->key < key) link = &(*link)->right;
            else break;
        }
        return *link;
    }

public:
    BinarySearchTree() = default;

    BinarySearchTree(const BinarySearchTree& other) : size_(other.size_) {
        if (!other.root_) return;
        std::vector<std::pair<const Node*, Link*>> todo{{other.root_.get(), &root_}};
        while (!todo.empty()) {
            auto [src, dst] = todo.back();
            todo.pop_back();
            *dst = std::make_unique<Node>(src->key, src->value);
            if (src->left) todo.emplace_back(src->left.get(), &(*dst)->left);
            if (src->right) todo.emplace_back(src->right.get(), &(*dst)->right);
        }
    }

    BinarySearchTree(BinarySearchTree&& other) noexcept
        : root_(std::move(other.root_)), size_(std::exchange(other.size_, 0)) {}

    BinarySearchTree& operator=(BinarySearchTree other) noexcept {
        root_.swap(other.root_);
        std::swap(size_, other.size_);
        return *this;
    }

    ~BinarySearchTree() {
        // Rotate left children up until the root can be dropped without recursion.
        while (root_) {
            auto root = std::move(root_);
            if (root->left) {
                root_ = std::move(root->left);
                root->left = std::move(root_->right);
                root_->right = std::move(root);
            } else {
                root_ = std::move(root->right);
            }
        }
    }

    void insert(Key key, Value value) {
        auto& target = slot(key);
        if (target) {
            target->value = std::move(value);
        } else {
            target = std::make_unique<Node>(std::move(key), std::move(value));
            ++size_;
        }
    }

    std::optional<Value> get(const Key& key) const {
        const Node* node = root_.get();
        while (node) {
            if (key < node->key) node = node->left.get();
            else if (node->key < key) node = node->right.get();
            else return node->value;
        }
        return std::nullopt;
    }

    std::optional<Value> remove(const Key& key) {
        auto& target = slot(key);
        if (!target) return std::nullopt;
        auto old = std::move(target);
        if (!old->left) target = std::move(old->right);
        else if (!old->right) target = std::move(old->left);
        else {
            // Detach the smallest right-hand node, keeping its own right child.
            auto* link = &old->right;
            while ((*link)->left) link = &(*link)->left;
            target = std::move(*link);
            *link = std::move(target->right);
            target->left = std::move(old->left);
            target->right = std::move(old->right);
        }
        --size_;
        return std::move(old->value);
    }

    std::size_t size() const { return size_; }

    std::vector<std::pair<Key, Value>> items() const {
        std::vector<std::pair<Key, Value>> result;
        result.reserve(size_);
        std::vector<const Node*> path;
        const Node* node = root_.get();
        while (node || !path.empty()) {
            while (node) {
                path.push_back(node);
                node = node->left.get();
            }
            node = path.back();
            path.pop_back();
            result.emplace_back(node->key, node->value);
            node = node->right.get();
        }
        return result;
    }
};

}  // namespace promptc
