"""Tk display for the native 2048 executable. The subprocess owns every turn."""

import json
import subprocess
import sys
import tkinter as tk


def main(executable):
    root = tk.Tk()
    root.title("2048")
    paper, ink = "#faf7f1", "#413a34"
    root.configure(bg=paper, padx=20, pady=16)
    header = tk.Frame(root, bg=paper)
    header.pack(fill="x")
    tk.Label(header, text="2048", bg=paper, fg=ink, font=("Segoe UI", 32, "bold")).pack(side="left")
    points = tk.Label(header, bg=paper, fg=ink, font=("Segoe UI", 14))
    points.pack(side="right")
    panel = tk.Frame(root, bg="#b6a799", padx=4, pady=4)
    panel.pack()
    palette = ["#d6cbc0", "#eee5db", "#ebdabc", "#ffc18c", "#ffac73", "#ff986d",
               "#ff8761", "#f4d06c", "#ebc454", "#e2b844", "#d9ac35", "#cca026"]
    tiles = []
    for index in range(16):
        tile = tk.Label(panel, width=5, height=2, font=("Segoe UI", 20, "bold"))
        tile.grid(row=index // 4, column=index % 4, padx=3, pady=3)
        tiles.append(tile)
    message = tk.Label(root, bg=paper, fg=ink, font=("Segoe UI", 11))
    message.pack(pady=8)
    actions = tk.Frame(root, bg=paper)
    actions.pack()

    def frame(command=None):
        if command:
            engine.stdin.write(command + "\n")
            engine.stdin.flush()
        state = json.loads(engine.stdout.readline())
        for tile, value in zip(tiles, (v for row in state["board"]["cells"] for v in row)):
            color = min(len(palette) - 1, max(0, value.bit_length() - 1))
            tile.config(text=value or "", fg=ink, bg=palette[color])
        points.config(text=f"Score  {state['score']}")
        phase = state["status"]
        message.config(text={"playing": "Move with arrows or WASD",
                             "won": "2048! Continue to keep playing.", "lost": "No moves left"}[phase])
        more.config(state="normal" if phase == "won" else "disabled")

    def key(event):
        aliases = dict(a="left", d="right", w="up", s="down")
        name = event.keysym.lower()
        direction = aliases.get(name, name)
        if direction in aliases.values():
            frame(direction)
            return "break"

    tk.Button(actions, text="Restart", command=lambda: frame("restart")).pack(side="left", padx=4)
    more = tk.Button(actions, text="Continue", command=lambda: frame("continue"))
    more.pack(side="left", padx=4)
    root.bind("<KeyPress>", key)
    # Closing the pipes on window exit signals EOF to the engine.
    with subprocess.Popen([executable, "--play"], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as engine:
        frame()
        root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1])
