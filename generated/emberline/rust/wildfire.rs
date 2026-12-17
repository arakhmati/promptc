/// Advance one turn. Each neighbor contributes its heat from the original map.
pub fn forecast(heat: &[Vec<i32>], wind: i64) -> Vec<Vec<i32>> {
    let mut next = heat.to_vec();
    for (y, row) in heat.iter().enumerate() {
        for (x, &cell) in row.iter().enumerate() {
            if cell == -1 {
                continue;
            }
            let mut value = if cell >= 4 { cell + 1 } else { (cell - 1).max(0) };
            if y > 0 && heat[y - 1][x] >= 5 {
                value += if wind == 3 { 4 } else { 2 };
            }
            if y + 1 < heat.len() && heat[y + 1][x] >= 5 {
                value += if wind == 1 { 4 } else { 2 };
            }
            if x > 0 && row[x - 1] >= 5 {
                value += if wind == 2 { 4 } else { 2 };
            }
            if x + 1 < row.len() && row[x + 1] >= 5 {
                value += if wind == 4 { 4 } else { 2 };
            }
            next[y][x] = value.min(9);
        }
    }
    next
}
