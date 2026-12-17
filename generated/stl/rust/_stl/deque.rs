use std::collections::VecDeque;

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
