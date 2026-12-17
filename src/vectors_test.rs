mod vectors;

fn main() {
    let input = std::io::read_to_string(std::io::stdin()).unwrap();
    let mut words = input.split_whitespace();
    let operation = words.next().unwrap();
    let size: usize = words.next().unwrap().parse().unwrap();
    let values: Vec<i64> = words.map(|x| x.parse().unwrap()).collect();
    let (left, right) = values.split_at(size);
    match operation {
        "dot" => println!("{}", vectors::dot(left, right)),
        "add" => {
            for x in vectors::add(left, right) {
                println!("{x}");
            }
        }
        _ => panic!("unknown operation"),
    }
}
