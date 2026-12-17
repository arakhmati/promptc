mod stl;
use std::collections::BTreeMap;
use stl::{BinarySearchTree, Deque, LinkedList, Queue, Stack};

#[test]
fn sequences_and_snapshots() {
    let mut links = LinkedList::<String>::new();
    let mut stack = Stack::<String>::new();
    let mut queue = Queue::<String>::new();
    for word in ["first", "second"] {
        links.push_front(word.to_owned());
        stack.push(word.to_owned());
        queue.enqueue(word.to_owned());
    }
    assert_eq!((links.size(), stack.size(), queue.size()), (2, 2, 2));
    assert_eq!(links.front().as_deref(), Some("second"));
    assert_eq!(stack.top().as_deref(), Some("second"));
    assert_eq!(queue.front().as_deref(), Some("first"));
    assert_eq!(links.items(), stack.items());
    assert_eq!(links.items(), ["second", "first"]);
    let snapshot = queue.items();
    assert_eq!(links.pop_front().as_deref(), Some("second"));
    assert_eq!(stack.pop().as_deref(), Some("second"));
    assert_eq!(queue.dequeue().as_deref(), Some("first"));
    assert_eq!(snapshot, ["first", "second"]);
    assert_eq!(queue.items(), ["second"]);
}

#[test]
fn nested_types_and_both_ends() {
    let mut ends = Deque::<i32>::new();
    ends.push_back(3);
    ends.push_front(2);
    assert_eq!((ends.front(), ends.back(), ends.size()), (Some(2), Some(3), 2));
    let mut nested = BinarySearchTree::<String, Deque<i32>>::new();
    let key = "work".to_owned();
    nested.insert(key.clone(), ends);
    assert_eq!(nested.get(&key).unwrap().items(), [2, 3]);
    let mut stored = nested.remove(&key).unwrap();
    assert_eq!(stored.pop_back(), Some(3));
    assert_eq!(stored.pop_front(), Some(2));
    assert_eq!(stored.pop_front(), None);
}

#[test]
fn ordered_map_against_btreemap() {
    let mut tree = BinarySearchTree::<i32, String>::new();
    let mut model = BTreeMap::new();
    // Remove a two-child root whose successor has a right child.
    for key in [8, 3, 14, 10, 11, 17, 3] {
        tree.insert(key, key.to_string());
        model.insert(key, key.to_string());
    }
    let original = tree.clone();
    assert_eq!(tree.remove(&8), model.remove(&8));
    assert_eq!(original.get(&8).as_deref(), Some("8"));
    assert_eq!(tree.items(), model.clone().into_iter().collect::<Vec<_>>());

    let mut seed = 7;
    for i in 0..500 {
        seed = (seed * 109 + 89) % 65536;
        let key = seed % 41;
        if i % 3 == 0 {
            assert_eq!(tree.remove(&key), model.remove(&key));
        } else {
            tree.insert(key, i.to_string());
            model.insert(key, i.to_string());
        }
        assert_eq!(tree.get(&key), model.get(&key).cloned());
        assert_eq!(tree.size(), model.len());
        assert_eq!(tree.items(), model.clone().into_iter().collect::<Vec<_>>());
    }
}
