mod wildfire;

fn main() {
    let input = std::io::read_to_string(std::io::stdin()).unwrap();
    let mut words = input.split_whitespace();
    let height: usize = words.next().unwrap().parse().unwrap();
    let width: usize = words.next().unwrap().parse().unwrap();
    assert!(height > 0 && width > 0);
    let mut heat = vec![vec![0_i32; width]; height];
    for row in &mut heat {
        for cell in row {
            *cell = words.next().unwrap().parse().unwrap();
        }
    }
    let wind: i64 = words.next().unwrap().parse().unwrap();
    println!("{:?}", wildfire::forecast(&heat, wind));
}
