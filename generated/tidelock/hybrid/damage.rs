#![no_std]

#[no_mangle]
pub extern "C" fn tide_damage(friendly: i64, enemy: i64, tick: i64) -> i64 {
    (enemy > 0 && (enemy >= friendly || tick % 3 == 0)) as i64
}
