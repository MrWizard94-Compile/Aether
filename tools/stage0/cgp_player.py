#!/usr/bin/env python3
"""Zero-Rust, zero-Electron CMSP interactive (tkinter), SVG, & headless player powered by Aether .aeth."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import SEED_PATH
from cgp_host import CgpAetherRuntime
from forge_primitive import bounded_read, forge

_CACHED_PLAYER_MODULE_AETH: bytes | None = None


def _real_player_module_aeth() -> bytes:
    """Compile a genuine verified AETH-v11 player module via aether_seed.aeth."""
    global _CACHED_PLAYER_MODULE_AETH
    if _CACHED_PLAYER_MODULE_AETH is None:
        src = b"world cgp_player_module\n\nweave main [] -> Whole:\n  yield 1\n"
        _CACHED_PLAYER_MODULE_AETH = forge(bounded_read(SEED_PATH), src)
    return _CACHED_PLAYER_MODULE_AETH


def render_game_svg(game: str, state: dict[str, str]) -> str:
    """Render deterministic 2D tilemap/harbor scene SVG for any CMSP game state from .aeth."""
    phase = escape(state.get("PHASE", "unknown"))
    cue = escape(state.get("LAST_CUE", ""))
    shapes: list[str] = [
        '<rect x="0" y="0" width="360" height="390" fill="#10151f"/>',
    ]
    if game == "drill":
        cell, ox, oy = 96, 36, 24
        for gy in range(1, 4):
            for gx in range(1, 4):
                x, y = ox + (gx - 1) * cell, oy + (gy - 1) * cell
                fill = "#1b2434"
                if (gx, gy) == (2, 2):
                    fill = "#5a1d27"
                elif (gx, gy) == (3, 3):
                    fill = "#1c4b36"
                shapes.append(f'<rect x="{x}" y="{y}" width="{cell-4}" height="{cell-4}" rx="6" fill="{fill}" stroke="#334155"/>')
                if (gx, gy) == (2, 2):
                    shapes.append(f'<text x="{x+46}" y="{y+52}" fill="#fca5a5" text-anchor="middle" font-size="14">PIT</text>')
                if (gx, gy) == (3, 3):
                    shapes.append(f'<text x="{x+46}" y="{y+52}" fill="#86efac" text-anchor="middle" font-size="14">GATE</text>')
        px, py = int(state.get("X", "1")), int(state.get("Y", "1"))
        cx, cy = ox + (px - 1) * cell + 46, oy + (py - 1) * cell + 46
        shapes.append(f'<circle cx="{cx}" cy="{cy}" r="22" fill="#facc15" stroke="#fef08a" stroke-width="2"/>')
        hud = f"DRILL | phase={phase} pos=({px},{py}) ticks={escape(state.get('TICKS', '0'))} cue={cue}"
    elif game == "lantern":
        cell, ox, oy = 58, 35, 24
        walls = {(2, 2), (3, 2), (4, 2), (2, 4), (4, 4)}
        lamps = {(1, 5), (3, 3), (5, 3)}
        for gy in range(1, 6):
            for gx in range(1, 6):
                x, y = ox + (gx - 1) * cell, oy + (gy - 1) * cell
                fill = "#334155" if (gx, gy) in walls else ("#164e63" if (gx, gy) == (5, 1) else "#1b2434")
                shapes.append(f'<rect x="{x}" y="{y}" width="{cell-4}" height="{cell-4}" rx="4" fill="{fill}" stroke="#475569"/>')
                if (gx, gy) in lamps:
                    shapes.append(f'<circle cx="{x+27}" cy="{y+27}" r="8" fill="#fde047"/>')
                if (gx, gy) == (5, 1):
                    shapes.append(f'<text x="{x+27}" y="{y+32}" fill="#67e8f9" text-anchor="middle" font-size="11">EXIT</text>')
        px, py = int(state.get("X", "1")), int(state.get("Y", "1"))
        wx, wy = int(state.get("WARDEN_X", "5")), int(state.get("WARDEN_Y", "5"))
        shapes.append(f'<rect x="{ox+(wx-1)*cell+11}" y="{oy+(wy-1)*cell+11}" width="32" height="32" rx="4" fill="#ef4444"/>')
        shapes.append(f'<circle cx="{ox+(px-1)*cell+27}" cy="{oy+(py-1)*cell+27}" r="14" fill="#22c55e" stroke="#bbf7d0" stroke-width="2"/>')
        hud = f"LANTERN | phase={phase} pos=({px},{py}) warden=({wx},{wy}) lamps={escape(state.get('COLLECTED', '0'))}/3"
    elif game == "moor":
        shapes.append('<rect x="20" y="20" width="320" height="300" rx="8" fill="#0c2d48" stroke="#1e3a5f"/>')
        # Scale harbor [0..200] x [0..180] into canvas [20..340] x [20..320]
        sx, sy = 1.6, 1.66
        # Rock AABB (16, 140, 24, 24), Dock AABB (150, 36, 36, 20), Boat (X, Y, 28, 12)
        shapes.append(f'<rect x="{20+16*sx:.1f}" y="{20+140*sy:.1f}" width="{24*sx:.1f}" height="{24*sy:.1f}" fill="#7f1d1d" stroke="#fca5a5"/>')
        shapes.append(f'<rect x="{20+150*sx:.1f}" y="{20+36*sy:.1f}" width="{36*sx:.1f}" height="{20*sy:.1f}" fill="#14532d" stroke="#86efac"/>')
        bx, by = int(state.get("X", "20")), int(state.get("Y", "40"))
        shapes.append(f'<rect x="{20+bx*sx:.1f}" y="{20+by*sy:.1f}" width="{28*sx:.1f}" height="{12*sy:.1f}" rx="4" fill="#facc15"/>')
        hud = f"MOOR | phase={phase} boat=({bx},{by}) ticks={escape(state.get('TICKS', '0'))} cue={cue}"
    else:
        cell, ox, oy = 36, 36, 24
        for gy in range(8):
            for gx in range(8):
                x, y = ox + gx * cell, oy + gy * cell
                shapes.append(f'<rect x="{x}" y="{y}" width="{cell-2}" height="{cell-2}" fill="#1e293b" stroke="#334155"/>')
        ent = max(1, int(state.get("ENTITIES", "2")))
        for idx in range(min(ent, 8)):
            shapes.append(f'<circle cx="{ox + idx*cell + 17}" cy="{oy + 17}" r="10" fill="#38bdf8"/>')
        hud = f"RELAY | phase={phase} tick={escape(state.get('TICK', '0'))} entities={escape(state.get('ENTITIES', '2'))}"
    shapes.append(f'<text x="180" y="362" fill="#e2e8f0" text-anchor="middle" font-family="monospace" font-size="12">{hud}</text>')
    return '<svg xmlns="http://www.w3.org/2000/svg" width="360" height="390" viewBox="0 0 360 390">\n' + "\n".join(shapes) + "\n</svg>\n"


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
    desc_spec = {
        "formatVersion": 1,
        "kind": "aether-v11",
        "entry": "module.aeth",
        "trust": "class_c_verified_aether_guest",
    }
    desc_status = rt.validate_package_descriptor(desc_spec)
    if desc_status != "OK:aether-v11":
        raise RuntimeError(f"invalid player package descriptor: {desc_status}")
    module_aeth = _real_player_module_aeth()
    pkg_json = json.dumps(
        {
            "formatVersion": 1,
            "runtime": {
                "kind": "aether-v11",
                "entry": "module.aeth",
                "trust": "class_c_verified_aether_guest",
            },
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    manifest_json = json.dumps(
        {
            "moduleId": f"org.cgp.{game}",
            "version": "1.0.0",
            "moduleApi": "1.0.0",
            "slotKind": "pipeline",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    pkg_files: list[tuple[str, str | bytes]] = [
        ("cgp-package.json", pkg_json),
        ("manifest.json", manifest_json),
        ("module.aeth", module_aeth),
    ]
    tree_digest = rt.hash_and_verify_package_tree(pkg_files)
    sealed = rt.seal_export(profile_digest, tree_digest, ["org.cgp.runtime-shell", f"org.cgp.{game}"])
    outcome = rt.play_game(game, moves)
    return {
        "schema": "cgp.player.receipt/v1",
        "game": game,
        "moves": moves,
        "profile_digest": profile_digest,
        "descriptor_status": desc_status,
        "package_file_count": len(pkg_files),
        "package_bytes": sum(len(v.encode("utf-8") if isinstance(v, str) else v) for _, v in pkg_files),
        "module_aeth_bytes": len(module_aeth),
        "tree_digest": tree_digest,
        "sealed_export": sealed,
        "outcome": outcome,
    }


def run_tkinter_player(initial_game: str = "lantern") -> int:
    import tkinter as tk  # Lazy import so headless CI never requires a display

    rt = CgpAetherRuntime()
    root = tk.Tk()
    root.title(f"Aether CMSP Player ({initial_game})")
    moves_buf: list[str] = []
    status_var = tk.StringVar(value="Ready")

    canvas = tk.Canvas(root, width=360, height=360, bg="#10151f")
    canvas.pack(padx=8, pady=8)
    label = tk.Label(root, textvariable=status_var)
    label.pack(pady=4)

    def redraw(step_ch: str = "") -> None:
        if step_ch:
            moves_buf.append(step_ch)
        res = rt.play_game(initial_game, "".join(moves_buf))
        status_var.set(f"{initial_game}: {res}")
        canvas.delete("all")
        if initial_game == "lantern":
            cell, ox, oy = 58, 35, 24
            walls = {(2, 2), (3, 2), (4, 2), (2, 4), (4, 4)}
            lamps = {(1, 5), (3, 3), (5, 3)}
            for gy in range(1, 6):
                for gx in range(1, 6):
                    x, y = ox + (gx - 1) * cell, oy + (gy - 1) * cell
                    fill = "#334155" if (gx, gy) in walls else ("#164e63" if (gx, gy) == (5, 1) else "#1b2434")
                    canvas.create_rectangle(x, y, x + cell - 4, y + cell - 4, fill=fill, outline="#475569")
                    if (gx, gy) in lamps:
                        canvas.create_oval(x + 19, y + 19, x + 35, y + 35, fill="#fde047")
            wx, wy = int(res.get("WARDEN_X", "5")), int(res.get("WARDEN_Y", "5"))
            canvas.create_rectangle(ox + (wx - 1) * cell + 11, oy + (wy - 1) * cell + 11, ox + (wx - 1) * cell + 43, oy + (wy - 1) * cell + 43, fill="#ef4444")
            px, py = int(res.get("X", "1")), int(res.get("Y", "1"))
            canvas.create_oval(ox + (px - 1) * cell + 13, oy + (py - 1) * cell + 13, ox + (px - 1) * cell + 41, oy + (py - 1) * cell + 41, fill="#22c55e")
        elif initial_game == "drill":
            cell, ox, oy = 96, 36, 24
            for gy in range(1, 4):
                for gx in range(1, 4):
                    x, y = ox + (gx - 1) * cell, oy + (gy - 1) * cell
                    fill = "#5a1d27" if (gx, gy) == (2, 2) else ("#1c4b36" if (gx, gy) == (3, 3) else "#1b2434")
                    canvas.create_rectangle(x, y, x + cell - 4, y + cell - 4, fill=fill, outline="#334155")
            px, py = int(res.get("X", "1")), int(res.get("Y", "1"))
            canvas.create_oval(ox + (px - 1) * cell + 24, oy + (py - 1) * cell + 24, ox + (px - 1) * cell + 68, oy + (py - 1) * cell + 68, fill="#facc15")
        elif initial_game == "moor":
            sx, sy = 1.6, 1.66
            canvas.create_rectangle(20, 20, 340, 320, fill="#0c2d48", outline="#1e3a5f")
            canvas.create_rectangle(20 + 16 * sx, 20 + 140 * sy, 20 + 40 * sx, 20 + 164 * sy, fill="#7f1d1d")
            canvas.create_rectangle(20 + 150 * sx, 20 + 36 * sy, 20 + 186 * sx, 20 + 56 * sy, fill="#14532d")
            bx, by = int(res.get("X", "20")), int(res.get("Y", "40"))
            canvas.create_rectangle(20 + bx * sx, 20 + by * sy, 20 + (bx + 28) * sx, 20 + (by + 12) * sy, fill="#facc15")
        else:
            cell, ox, oy = 36, 36, 24
            for gy in range(8):
                for gx in range(8):
                    x, y = ox + gx * cell, oy + gy * cell
                    canvas.create_rectangle(x, y, x + cell - 2, y + cell - 2, fill="#1e293b", outline="#334155")

    btn_frame = tk.Frame(root)
    btn_frame.pack(pady=4)
    for txt, ch in (("N", "n"), ("S", "s"), ("W", "w"), ("E", "e")):
        tk.Button(btn_frame, text=txt, width=4, command=lambda c=ch: redraw(c)).pack(side="left", padx=2)
    redraw()
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-Electron CMSP Aether Player")
    parser.add_argument("--headless", action="store_true", help="run headless deterministic verification")
    parser.add_argument("--game", default="drill", choices=("drill", "lantern", "moor", "relay"))
    parser.add_argument("--moves", default="eess", help="move sequence (or steps for relay)")
    parser.add_argument("--render-svg", type=Path, default=None, help="write headless rendered SVG scene frame")
    args = parser.parse_args(argv)
    if args.headless:
        receipt = run_headless(args.game, args.moves)
        if args.render_svg is not None:
            args.render_svg.write_text(render_game_svg(args.game, receipt["outcome"]), encoding="utf-8")
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0
    return run_tkinter_player(args.game)


if __name__ == "__main__":
    raise SystemExit(main())
