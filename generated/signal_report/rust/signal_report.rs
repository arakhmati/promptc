mod signal_ops;

pub fn report(samples: &[i64]) -> String {
    let m = signal_ops::analyze(samples);
    format!(
        "min={} max={} variation={} energy={}",
        m.minimum, m.maximum, m.variation, m.energy
    )
}

fn main() {
    let samples: Vec<i64> = std::env::args()
        .skip(1)
        .map(|word| word.parse().expect("expected an integer"))
        .collect();
    println!("{}", report(&samples));
}
