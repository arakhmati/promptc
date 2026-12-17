mod battle;

fn main() {
    let a = battle::compute_influence(vec![vec![0,1,2],vec![0,0,0]], vec![vec![0,0,0],vec![1,2,1]]);
    assert_eq!(a, [[[4,1,0],[3,2,1]],[[1,1,0],[2,3,4]]]);
    let b = battle::compute_influence(vec![vec![0,1,0]], vec![vec![1,0,0],vec![1,2,0]]);
    assert_eq!(b, [[[0,0,0]],[[6,3,6]]]);
    let frame = battle::advance(vec![], vec![3,24,16], 1);
    assert_eq!(frame.len(), 922);
    assert_eq!(frame[0], 1);
    assert_eq!(frame[10..16], [24,16,24,16,24,16]);
    println!("ok");
}
