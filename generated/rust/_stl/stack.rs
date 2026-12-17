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
