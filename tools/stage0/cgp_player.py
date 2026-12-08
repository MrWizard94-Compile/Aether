#!/usr/bin/env python3
"""Zero-Node, zero-Electron CGP interactive (tkinter) & headless player powered by Aether .aeth."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from cgp_host import CgpAetherRuntime


def run_headless(game: str, moves: str, runtime: CgpAetherRuntime | None = None) -> dict[str, Any]:
    rt = runtime if runtime is not None else CgpAetherRuntime()
    profile = {
        "profileId": f"org.cgp.{game}-player",
        "modules": [
            {"moduleId": "org.cgp.runtime-shell", "version": "1.0.0"},
            {"moduleId": f"org.cgp.{game}", "version": "1.0.0"},
        ],
    }
    profile_digest = rt.compute_profile_digest(profile)
    tree_digest = rt.hash_and_verify_package_tree(
        [
            ("cgp-package.json", '{"formatVersion":1}'),
            ("module.aeth", "AETH"),
        ]
    )
    sealed = rt.seal_export(profile_digest, tree_digest, ["org.cgp.runtime-shell", f"org.cgp.{game}"])
    outcome = rt.play_game(game, moves)
    return {
        "schema": "cgp.player.receipt/v1",
        "game": game,
        "moves": moves,
        "profile_digest": profile_digest,
        "tree_digest": tree_digest,
        "sealed_export": sealed,
        "outcome": outcome,
    }


def run_tkinter_player(initial_game: str = "lantern") -> int:
    import tkinter as tk  # Lazy import so headless CI never requires a display

    rt = CgpAetherRuntime()
    root = tk.Tk()
    root.title(f"Aether CGP Player ({initial_game})")
    moves_buf: list[str] = []
    status_var = tk.StringVar(value="Ready")

    canvas = tk.Canvas(root, width=350, height=350, bg="#141820")
    canvas.pack(padx=8, pady=8)
    label = tk.Label(root, textvariable=status_var)
    label.pack(pady=4)

    def redraw(step_ch: str = "") -> None:
        if step_ch:
            moves_buf.append(step_ch)
        res = rt.play_game(initial_game, "".join(moves_buf))
        status_var.set(f"{initial_game}: {res}")
        canvas.delete("all")
        cell = 45
        for r in range(7):
            for c in range(7):
                x0, y0 = 15 + c * cell, 15 + r * cell
                canvas.create_rectangle(x0, y0, x0 + cell, y0 + cell, outline="#2e3848")
        px = int(res.get("X", "1"))
        py = int(res.get("Y", "1"))
        canvas.create_oval(
            20 + px * cell,
            20 + py * cell,
            20 + px * cell + 35,
            20 + py * cell + 35,
            fill="#e7c664",
        )

    btn_frame = tk.Frame(root)
    btn_frame.pack(pady=4)
    for txt, ch in (("N", "n"), ("S", "s"), ("W", "w"), ("E", "e")):
        tk.Button(btn_frame, text=txt, width=4, command=lambda c=ch: redraw(c)).pack(side="left", padx=2)
    redraw()
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-Electron CGP Aether Player")
    parser.add_argument("--headless", action="store_true", help="run headless deterministic verification")
    parser.add_argument("--game", default="drill", choices=("drill", "lantern", "moor", "relay"))
    parser.add_argument("--moves", default="eess", help="move sequence (or steps for relay)")
    args = parser.parse_args(argv)
    if args.headless:
        receipt = run_headless(args.game, args.moves)
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0
    return run_tkinter_player(args.game)


if __name__ == "__main__":
    raise SystemExit(main())
