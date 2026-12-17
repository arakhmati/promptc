"""Single-engine campaign and unit invariants."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(sys.argv[1]).resolve().parent))
from battle import advance

initial = advance([], [], 0)
assert len(initial) == 922 and initial[:4] == [0,-1,0,0]
assert initial[22:25] == [1,8,5] and initial[-3:] == [37,22,5]
assert advance(initial,[1,15,1],1)[10:16] == initial[10:16]
assert advance(initial,[3,24,16,1,9,6],1)[10:16] == [24,16,9,6,24,16]
assert initial == advance([],[],0)
frame = advance(initial,[0,12,6,1,24,16,2,24,16],4)
while frame[1] == -1 and frame[0] < 800:
    frame = advance(frame, [], 4)
assert frame[1] == 0 and frame[2] >= 450, frame[:4]
assert advance(frame,[3,10,10],2) == frame
print("Tidelock win", frame[:4])
