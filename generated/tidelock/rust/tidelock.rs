mod battle;

use std::io::{self, Read};

fn main() {
    let mut request = String::new();
    io::stdin().read_to_string(&mut request).expect("read battle request");
    let mut words = request.split_whitespace().map(|word| word.parse::<i64>().expect("integer"));
    let steps = words.next().expect("step count");
    let count = words.next().expect("order count");
    let orders = words.by_ref().take(3 * count as usize).collect();
    let frame = words.collect();
    let result = battle::advance(frame, orders, steps);
    println!("{result:?}");
}
