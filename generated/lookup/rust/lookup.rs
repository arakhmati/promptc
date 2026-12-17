pub enum Lookup<Value> {
    Found(Value),
    Missing,
}

pub fn lookup(values: &[i64], index: i64) -> Lookup<i64> {
    usize::try_from(index)
        .ok()
        .and_then(|position| values.get(position))
        .copied()
        .map_or(Lookup::Missing, Lookup::Found)
}

fn main() {
    let mut args = std::env::args().skip(1);
    let text = args.next().expect("expected a list");
    let index = args
        .next()
        .expect("expected an index")
        .parse()
        .expect("expected an integer");
    let values: Vec<i64> = if text.is_empty() {
        Vec::new()
    } else {
        text.split(',')
            .map(|value| value.parse().expect("expected an integer"))
            .collect()
    };
    match lookup(&values, index) {
        Lookup::Found(value) => println!("{{\"Found\": {value}}}"),
        Lookup::Missing => println!("{{\"Missing\": null}}"),
    }
}
