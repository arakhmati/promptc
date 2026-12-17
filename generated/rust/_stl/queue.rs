use std::collections::VecDeque;

#[derive(Clone)]
pub struct Queue<T>(VecDeque<T>);

impl<T> Queue<T> {
    pub fn new() -> Self { Self(VecDeque::new()) }
    pub fn enqueue(&mut self, value: T) { self.0.push_back(value); }
    pub fn dequeue(&mut self) -> Option<T> { self.0.pop_front() }
    pub fn front(&self) -> Option<T> where T: Clone { self.0.front().cloned() }
    pub fn size(&self) -> usize { self.0.len() }
    pub fn items(&self) -> Vec<T> where T: Clone { self.0.iter().cloned().collect() }
}
