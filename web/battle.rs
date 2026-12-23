mod battle;

use std::cell::RefCell;

thread_local! {
    static WORDS: RefCell<Vec<i32>> = const { RefCell::new(Vec::new()) };
}

// A zero-size request only retrieves the pointer, including after a resize.
#[unsafe(no_mangle)]
pub extern "C" fn pc_buffer(size: usize) -> *mut i32 {
    WORDS.with_borrow_mut(|words| {
        if size != 0 {
            words.resize(size, 0);
        }
        words.as_mut_ptr()
    })
}

fn row(words: &[i32]) -> Vec<i64> {
    words.iter().copied().map(i64::from).collect()
}

#[unsafe(no_mangle)]
pub extern "C" fn pc_advance(frame: usize, orders: usize, steps: i32) -> usize {
    WORDS.with_borrow_mut(|words| {
        let result = battle::advance(
            row(&words[..frame]),
            row(&words[frame..frame + orders]),
            i64::from(steps),
        );
        words.clear();
        words.extend(result.into_iter().map(|n| n as i32));
        words.len()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn pc_influence(height: usize, width: usize, units: usize) -> usize {
    WORDS.with_borrow_mut(|words| {
        let end = height * width;
        let terrain = words[..end].chunks_exact(width).map(row).collect();
        let players = words[end..end + 3 * units].chunks_exact(3).map(row).collect();
        let planes = battle::compute_influence(terrain, players);
        words.clear();
        words.extend(planes.into_iter().flatten().flatten().map(|n| n as i32));
        words.len()
    })
}
