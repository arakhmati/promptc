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
