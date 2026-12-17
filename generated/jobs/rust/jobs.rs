#[allow(dead_code, unused_imports)]
mod stl;
use stl::{BinarySearchTree, Queue};

pub struct Scheduler {
    pub pending: BinarySearchTree<i64, Queue<String>>,
}

pub fn schedule(jobs: &[(i64, String)]) -> Vec<String> {
    let mut scheduler = Scheduler { pending: BinarySearchTree::new() };
    for (priority, name) in jobs {
        let mut queue = scheduler.pending.remove(priority).unwrap_or_else(Queue::new);
        queue.enqueue(name.clone());
        scheduler.pending.insert(*priority, queue);
    }
    let mut names = Vec::with_capacity(jobs.len());
    for (_, mut queue) in scheduler.pending.items() {
        while let Some(name) = queue.dequeue() {
            names.push(name);
        }
    }
    names
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mut jobs = Vec::new();
    while let Some(priority) = args.next() {
        let priority = priority.parse().expect("expected an integer priority");
        jobs.push((priority, args.next().expect("expected a job name")));
    }
    for name in schedule(&jobs) {
        println!("{name}");
    }
}
