// Rust 2021 implementation of quine_mccluskey.prompt.
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::io::{self, BufRead};

pub struct Problem {
    pub width: usize,
    pub ones: Vec<u64>,
    pub dont_cares: Vec<u64>,
}

pub struct Solution {
    pub primes: Vec<String>,
    pub essentials: Vec<String>,
    pub terms: Vec<String>,
    pub expression: String,
}

impl Solution {
    pub fn term_count(&self) -> usize {
        self.terms.len()
    }
    pub fn literal_count(&self) -> usize {
        self.terms.iter().map(|term| literals(term)).sum()
    }
}

fn literals(term: &str) -> usize {
    term.bytes().filter(|&b| b != b'-').count()
}

pub fn prime_implicants(problem: &Problem) -> Vec<String> {
    if problem.ones.is_empty() {
        return vec![];
    }
    // The boolean marks cubes containing at least one required minterm.
    let width = problem.width;
    let mut layer = BTreeMap::new();
    for (&row, useful) in problem.dont_cares.iter().map(|x| (x, false))
        .chain(problem.ones.iter().map(|x| (x, true))) {
        let mask = format!("{row:0width$b}");
        assert_eq!(mask.len(), width, "Minterm outside specified width");
        layer.insert(mask.into_bytes(), useful);
    }
    if width < usize::BITS as usize && layer.len() == 1 << width {
        return vec!["-".repeat(width)];
    }
    let mut primes = BTreeSet::new();
    while !layer.is_empty() {
        let mut combined = BTreeSet::new();
        let mut next = BTreeMap::new();
        for (cube, &useful) in &layer {
            let mut other = cube.clone();
            for i in 0..width {
                if cube[i] != b'0' {
                    continue;
                }
                other[i] = b'1';
                if let Some(&neighbor) = layer.get(&other) {
                    combined.insert(cube.clone());
                    combined.insert(other.clone());
                    other[i] = b'-';
                    next.insert(other.clone(), useful || neighbor);
                }
                other[i] = b'0';
            }
        }
        for (cube, useful) in layer {
            if useful && !combined.contains(&cube) {
                primes.insert(String::from_utf8(cube).unwrap());
            }
        }
        layer = next;
    }
    primes.into_iter().collect()
}

pub fn format_sop(terms: &[String]) -> String {
    if terms.is_empty() {
        return "0".into();
    }
    let mut products = Vec::new();
    for term in terms {
        let mut product = String::new();
        for (i, bit) in term.bytes().enumerate() {
            if bit == b'-' {
                continue;
            }
            if i < 26 {
                product.push((b'A' + i as u8) as char);
            } else {
                product.push_str(&format!("X{i}"));
            }
            if bit == b'0' {
                product.push('\'');
            }
        }
        if product.is_empty() {
            return "1".into();
        }
        products.push(product);
    }
    products.join(" + ")
}

// Ordering the cost tuple implements the tie-breaks in the specification.
// Sorted prime indices give the same lexicographic order as the masks.
type Cost = (usize, usize, Vec<usize>);

fn cover(
    primes: &[String], columns: &[Vec<usize>], remaining: Vec<usize>,
    memo: &mut HashMap<Vec<usize>, Cost>,
) -> Cost {
    if remaining.is_empty() {
        return (0, 0, vec![]);
    }
    if let Some(answer) = memo.get(&remaining) {
        return answer.clone();
    }
    let answer = columns[remaining[0]].iter().map(|&prime| {
        let next = remaining.iter().copied()
            .filter(|&i| !columns[i].contains(&prime)).collect();
        let (count, cost, mut chosen) = cover(primes, columns, next, memo);
        chosen.insert(chosen.partition_point(|&index| index < prime), prime);
        (count + 1, cost + literals(&primes[prime]), chosen)
    }).min().unwrap();
    memo.insert(remaining, answer.clone());
    answer
}

pub fn minimize(problem: &Problem) -> Solution {
    let primes = prime_implicants(problem);
    let mut columns = Vec::new();
    let mut required = BTreeSet::new();
    let width = problem.width;
    for row in problem.ones.iter().collect::<BTreeSet<_>>() {
        let bits = format!("{row:0width$b}");
        let mut column = Vec::new();
        for (p, cube) in primes.iter().enumerate() {
            if cube.bytes().zip(bits.bytes()).all(|(c,b)| c == b'-' || c == b) {
                column.push(p);
            }
        }
        if column.len() == 1 {
            required.insert(column[0]);
        }
        columns.push(column);
    }
    let mut remaining: Vec<_> = (0..columns.len())
        .filter(|&i| !columns[i].iter().any(|p| required.contains(p))).collect();
    remaining.sort_by_key(|&i| columns[i].len());
    let extra = cover(&primes, &columns, remaining, &mut HashMap::new()).2;
    let essentials: Vec<_> = required.iter().map(|&i| primes[i].clone()).collect();
    let mut terms = essentials.clone();
    terms.extend(extra.iter().map(|&i| primes[i].clone()));
    terms.sort();
    Solution { primes, essentials, expression: format_sop(&terms), terms }
}

fn masks(values: &[String]) -> String {
    if values.is_empty() { "(none)".to_string() } else { values.join(", ") }
}

fn run(args: &[String], json: bool) {
    if json && args[0] == "format_sop" {
        println!("{:?}", format_sop(&args[1..]));
        return;
    }
    let index = usize::from(json);
    let mut problem = Problem {
        width: args[index].parse().expect("Expected width"),
        ones: vec![], dont_cares: vec![],
    };
    let mut details = false;
    let mut target = &mut problem.ones;
    for arg in &args[index + 1..] {
        match arg.as_str() {
            "--ones" => target = &mut problem.ones,
            "--dc" => target = &mut problem.dont_cares,
            "--details" => details = true,
            _ => target.push(arg.parse().expect("Expected minterm")),
        }
    }
    if json && args[0] == "prime_implicants" {
        println!("{:?}", prime_implicants(&problem));
        return;
    }
    let s = minimize(&problem);
    if json {
        // Masks and generated sum-of-products expressions need no special escaping.
        println!(concat!(
            "{{\"primes\":{:?},\"essentials\":{:?},\"terms\":{:?},",
            "\"term_count\":{},\"literal_count\":{},\"expression\":{:?}}}"
        ), s.primes, s.essentials, s.terms, s.term_count(), s.literal_count(), s.expression);
    } else {
        println!("{}", s.expression);
        if details {
            println!("Primes: {}", masks(&s.primes));
            println!("Essentials: {}", masks(&s.essentials));
            println!("Selected: {}", masks(&s.terms));
        }
    }
}

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("--batch") => {
            for line in io::stdin().lock().lines() {
                let args: Vec<_> = line.unwrap().split_whitespace().map(str::to_string).collect();
                run(&args, true);
            }
        }
        Some(_) => run(&args, false),
        None => {
            eprintln!("Use WIDTH --ones ... --dc ... [--details]");
            std::process::exit(2);
        }
    }
}
