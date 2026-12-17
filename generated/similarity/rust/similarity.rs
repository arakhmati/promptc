#[allow(dead_code, unused_imports)]
mod vectors;

pub fn squared_distance(left: &[i64], right: &[i64]) -> i64 {
    vectors::dot(left, left) + vectors::dot(right, right) - 2 * vectors::dot(left, right)
}

fn parse_vector(text: &str) -> Vec<i64> {
    if text.is_empty() {
        return Vec::new();
    }
    text.split(',').map(|item| item.parse().expect("expected an integer")).collect()
}

fn main() {
    let mut args = std::env::args().skip(1);
    let left = parse_vector(&args.next().expect("expected a left vector"));
    let right = parse_vector(&args.next().expect("expected a right vector"));
    println!("{}", squared_distance(&left, &right));
}
