mod signal_ops;

fn main() {
    let samples: Vec<i64> = std::io::read_to_string(std::io::stdin())
        .unwrap()
        .split_whitespace()
        .map(|word| word.parse().expect("expected an integer"))
        .collect();
    let m = signal_ops::analyze(&samples);
    println!("{} {} {} {}", m.minimum, m.maximum, m.variation, m.energy);
}
