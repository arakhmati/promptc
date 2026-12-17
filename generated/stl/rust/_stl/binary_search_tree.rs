use std::cmp::Ordering;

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
