"""Independent source-centric oracle. Each burning cell heats its neighbors."""
def forecast(heat, wind):
    after = [[-1 if v == -1 else max(0, v - 1) if v < 4 else min(9, v + 1)
              for v in row] for row in heat]
    for y, row in enumerate(heat):
        for x, value in enumerate(row):
            if value < 5:
                continue
            for direction, (r, c) in enumerate(((y-1, x), (y, x+1), (y+1, x), (y, x-1)), 1):
                if 0 <= r < len(after) and 0 <= c < len(row) and after[r][c] != -1:
                    after[r][c] = min(9, after[r][c] + (4 if wind == direction else 2))
    return after
