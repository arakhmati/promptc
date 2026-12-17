//! Generic containers for promptc. Reads return owned snapshots.
use std::cmp::Ordering;
use std::collections::VecDeque;

struct Link<T> {
    value: T,
    next: Option<Box<Link<T>>>,
}

pub struct LinkedList<T> {
    head: Option<Box<Link<T>>>,
    size: usize,
}

impl<T> LinkedList<T> {
    pub fn new() -> Self {
        Self { head: None, size: 0 }
    }

    pub fn push_front(&mut self, value: T) {
        self.head = Some(Box::new(Link { value, next: self.head.take() }));
        self.size += 1;
    }

    pub fn pop_front(&mut self) -> Option<T> {
        let node = self.head.take()?;
        self.head = node.next;
        self.size -= 1;
        Some(node.value)
    }

    pub fn front(&self) -> Option<T> where T: Clone {
        self.head.as_ref().map(|node| node.value.clone())
    }

    pub fn size(&self) -> usize {
        self.size
    }

    pub fn items(&self) -> Vec<T> where T: Clone {
        let mut result = Vec::with_capacity(self.size);
        let mut link = &self.head;
        while let Some(node) = link {
            result.push(node.value.clone());
            link = &node.next;
        }
        result
    }
}

impl<T> Drop for LinkedList<T> {
    fn drop(&mut self) {
        while self.pop_front().is_some() {}
    }
}

impl<T: Clone> Clone for LinkedList<T> {
    fn clone(&self) -> Self {
        let mut copy = Self::new();
        for value in self.items().into_iter().rev() {
            copy.push_front(value);
        }
        copy
    }
}

#[derive(Clone)]
pub struct Stack<T>(Vec<T>);

impl<T> Stack<T> {
    pub fn new() -> Self { Self(Vec::new()) }
    pub fn push(&mut self, value: T) { self.0.push(value); }
    pub fn pop(&mut self) -> Option<T> { self.0.pop() }
    pub fn top(&self) -> Option<T> where T: Clone { self.0.last().cloned() }
    pub fn size(&self) -> usize { self.0.len() }

    pub fn items(&self) -> Vec<T> where T: Clone {
        self.0.iter().rev().cloned().collect()
    }
}

#[derive(Clone)]
pub struct Deque<T>(VecDeque<T>);

impl<T> Deque<T> {
    pub fn new() -> Self { Self(VecDeque::new()) }
    pub fn push_front(&mut self, value: T) { self.0.push_front(value); }
    pub fn push_back(&mut self, value: T) { self.0.push_back(value); }
    pub fn pop_front(&mut self) -> Option<T> { self.0.pop_front() }
    pub fn pop_back(&mut self) -> Option<T> { self.0.pop_back() }
    pub fn front(&self) -> Option<T> where T: Clone { self.0.front().cloned() }
    pub fn back(&self) -> Option<T> where T: Clone { self.0.back().cloned() }
    pub fn size(&self) -> usize { self.0.len() }

    pub fn items(&self) -> Vec<T> where T: Clone {
        self.0.iter().cloned().collect()
    }
}

#[derive(Clone)]
pub struct Queue<T>(Deque<T>);

impl<T> Queue<T> {
    pub fn new() -> Self { Self(Deque::new()) }
    pub fn enqueue(&mut self, value: T) { self.0.push_back(value); }
    pub fn dequeue(&mut self) -> Option<T> { self.0.pop_front() }
    pub fn front(&self) -> Option<T> where T: Clone { self.0.front() }
    pub fn size(&self) -> usize { self.0.size() }
    pub fn items(&self) -> Vec<T> where T: Clone { self.0.items() }
}

type Child<K, V> = Option<Box<Node<K, V>>>;

struct Node<K, V> {
    key: K,
    value: V,
    left: Child<K, V>,
    right: Child<K, V>,
}

/// Unbalanced ordered map, with iterative operations even on sorted input.
pub struct BinarySearchTree<K, V> {
    root: Child<K, V>,
    size: usize,
}

impl<K: Ord, V> BinarySearchTree<K, V> {
    pub fn new() -> Self {
        Self { root: None, size: 0 }
    }

    fn slot(&mut self, key: &K) -> &mut Child<K, V> {
        let mut link = &mut self.root;
        while let Some(node) = link.as_ref() {
            link = match key.cmp(&node.key) {
                Ordering::Less => &mut link.as_mut().unwrap().left,
                Ordering::Greater => &mut link.as_mut().unwrap().right,
                Ordering::Equal => break,
            };
        }
        link
    }

    pub fn insert(&mut self, key: K, value: V) {
        let link = self.slot(&key);
        if let Some(node) = link {
            node.value = value;
        } else {
            *link = Some(Box::new(Node { key, value, left: None, right: None }));
            self.size += 1;
        }
    }

    pub fn get(&self, key: &K) -> Option<V> where V: Clone {
        let mut link = &self.root;
        while let Some(node) = link {
            link = match key.cmp(&node.key) {
                Ordering::Less => &node.left,
                Ordering::Greater => &node.right,
                Ordering::Equal => return Some(node.value.clone()),
            };
        }
        None
    }

    pub fn remove(&mut self, key: &K) -> Option<V> {
        let link = self.slot(key);
        let old = link.take()?;
        *link = match (old.left, old.right) {
            (None, right) => right,
            (left, None) => left,
            (left, Some(right)) => {
                // Replace with the successor. Preserve its right subtree in its old slot.
                let mut branch = Some(right);
                let mut smallest = &mut branch;
                while smallest.as_ref().unwrap().left.is_some() {
                    smallest = &mut smallest.as_mut().unwrap().left;
                }
                let mut successor = smallest.take().unwrap();
                *smallest = successor.right.take();
                successor.left = left;
                successor.right = branch;
                Some(successor)
            }
        };
        self.size -= 1;
        Some(old.value)
    }

    pub fn size(&self) -> usize {
        self.size
    }

    pub fn items(&self) -> Vec<(K, V)> where K: Clone, V: Clone {
        let mut result = Vec::with_capacity(self.size);
        let mut path = Vec::new();
        let mut link = &self.root;
        while link.is_some() || !path.is_empty() {
            while let Some(node) = link {
                path.push(node);
                link = &node.left;
            }
            let node = path.pop().unwrap();
            result.push((node.key.clone(), node.value.clone()));
            link = &node.right;
        }
        result
    }
}

impl<K: Clone, V: Clone> Clone for BinarySearchTree<K, V> {
    fn clone(&self) -> Self {
        let mut copy = Self { root: None, size: self.size };
        let mut todo = vec![(&self.root, &mut copy.root)];
        while let Some((src, dst)) = todo.pop() {
            if let Some(node) = src {
                let target = dst.insert(Box::new(Node {
                    key: node.key.clone(), value: node.value.clone(),
                    left: None, right: None,
                }));
                todo.push((&node.left, &mut target.left));
                todo.push((&node.right, &mut target.right));
            }
        }
        copy
    }
}

impl<K, V> Drop for BinarySearchTree<K, V> {
    fn drop(&mut self) {
        // Rotate left children up until the root can be released without recursion.
        while let Some(mut root) = self.root.take() {
            self.root = if let Some(mut left) = root.left.take() {
                root.left = left.right.take();
                left.right = Some(root);
                Some(left)
            } else {
                root.right.take()
            };
        }
    }
}
