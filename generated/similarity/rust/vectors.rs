pub fn dot(left: &[i64], right: &[i64]) -> i64 {
    assert_eq!(left.len(), right.len());
    left.iter().zip(right).map(|(x, y)| x * y).sum()
}

pub fn add(left: &[i64], right: &[i64]) -> Vec<i64> {
    assert_eq!(left.len(), right.len());
    left.iter().zip(right).map(|(x, y)| x + y).collect()
}
