#!/usr/bin/env python3
"""Closed-loop zero-Rust self-improvement proof across selfhost/authoring and seed/aether_seed.ae."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aeth11 import ProfileError
from aether_zero import (
    ROOT,
    SEED_PATH,
    SEED_SOURCE_PATH,
    SELFHOST_PROJECT,
    build_project_units_artifact,
    invoke_authoring_weave,
    load_project_units,
    load_selfhost_authoring,
)
from forge_primitive import bounded_read, execute, forge
from run_whole import run as run_whole
from verify_primitive import verified_program


def require(cond: bool, message: str) -> None:
    if not cond:
        raise ValueError(message)


def run_self_improvement_proof(*, with_seed_fixpoint: bool = False) -> dict:
    seed = bounded_read(SEED_PATH)
    seed_src = bounded_read(SEED_SOURCE_PATH).decode("utf-8")

    # Loop 1: Aether inspecting, editing, renaming, rebuilding, and running selfhost/authoring.
    engine = load_selfhost_authoring(seed)
    weaves, names, baseline_sa = engine
    require(execute(weaves, names["main"], ()) == (0, b""), "baseline selfhost/authoring self-test failed")

    _, _, units = load_project_units(SELFHOST_PROJECT)
    src_map = {path: source for path, _, source, _ in units}

    inspect_rep = invoke_authoring_weave(engine, "inspect_source", (src_map["selfhost/authoring/inspect.ae"],))
    require("world selfhost_inspect " in inspect_rep and "export_record unit_summary " in inspect_rep,
            "missing inspect.ae summary")

    edited_ins = invoke_authoring_weave(
        engine,
        "edit_weave_line",
        (
            src_map["selfhost/authoring/inspect.ae"],
            "inspect_unit",
            '  bind mutable report <- "schema aether.selfhost-inspect/v1\\n"',
            '  bind mutable report <- "schema aether.selfhost-inspect/v1+self-edited\\n"',
        ),
    )
    require(edited_ins.startswith("OK\n"), f"edit_weave_line on inspect.ae failed: {edited_ins}")
    ins_after_edit = edited_ins[3:]

    renamed_ins = invoke_authoring_weave(
        engine, "rename_record", (ins_after_edit, "unit_summary", "unit_inventory", "", True)
    )
    require(renamed_ins.startswith("OK\n"), f"declaring rename_record failed: {renamed_ins}")
    renamed_main = invoke_authoring_weave(
        engine, "rename_record", (src_map["selfhost/authoring/main.ae"], "unit_summary", "unit_inventory", "ins", False)
    )
    require(renamed_main.startswith("OK\n"), f"consumer rename_record failed: {renamed_main}")

    upgraded_units = [
        ("selfhost/authoring/main.ae", "main", renamed_main[3:]),
        ("selfhost/authoring/syntax.ae", "lib", src_map["selfhost/authoring/syntax.ae"]),
        ("selfhost/authoring/inspect.ae", "lib", renamed_ins[3:]),
        ("selfhost/authoring/edit.ae", "lib", src_map["selfhost/authoring/edit.ae"]),
    ]
    upgraded_sa = build_project_units_artifact(seed, "selfhost/authoring/main.ae", upgraded_units, record_values=True)
    require(upgraded_sa != baseline_sa, "upgraded selfhost/authoring must differ from baseline")
    up_w, up_n, _ = verified_program(upgraded_sa, record_values=True)
    require(execute(up_w, up_n["main"], ()) == (0, b""), "upgraded selfhost/authoring self-test failed")

    sample_cf = bounded_read(ROOT / "examples" / "control-flow.ae").decode("utf-8")
    cf_report = invoke_authoring_weave((up_w, up_n), "inspect_source", (sample_cf,))
    require(cf_report.startswith("schema aether.selfhost-inspect/v1+self-edited\n"),
            f"unexpected upgraded inspect output: {cf_report!r}")

    # Negative controls on selfhost/authoring fail-closed paths.
    require(invoke_authoring_weave(engine, "edit_weave_line", (sample_cf, "missing", "a", "b")).startswith("ERR AE-SELF-001:"),
            "expected AE-SELF-001")
    require(invoke_authoring_weave(engine, "edit_weave_line", (sample_cf, "main", "  missing_line", "  yield 0")).startswith("ERR AE-SELF-002:"),
            "expected AE-SELF-002")
    dup_src = "world dup\n\nweave main [] -> Whole:\n  bind a <- 1\n  bind a <- 1\n  yield 0\n"
    require(invoke_authoring_weave(engine, "edit_weave_line", (dup_src, "main", "  bind a <- 1", "  bind a <- 2")).startswith("ERR AE-SELF-003:"),
            "expected AE-SELF-003")
    require(invoke_authoring_weave(engine, "rename_record", (src_map["selfhost/authoring/inspect.ae"], "unit_summary", "inspect_unit", "", True)).startswith("ERR AE-SELF-004:"),
            "expected AE-SELF-004")

    broken_edit = invoke_authoring_weave(
        engine,
        "edit_weave_line",
        (src_map["selfhost/authoring/inspect.ae"], "inspect_unit", "  yield move res", "  yield unknown_broken"),
    )
    require(broken_edit.startswith("OK\n"), "line replacement expected to succeed before verifier gate")
    broken_refused = False
    try:
        build_project_units_artifact(
            seed,
            "selfhost/authoring/main.ae",
            [
                ("selfhost/authoring/main.ae", "main", src_map["selfhost/authoring/main.ae"]),
                ("selfhost/authoring/syntax.ae", "lib", src_map["selfhost/authoring/syntax.ae"]),
                ("selfhost/authoring/inspect.ae", "lib", broken_edit[3:]),
                ("selfhost/authoring/edit.ae", "lib", src_map["selfhost/authoring/edit.ae"]),
            ],
            record_values=True,
        )
    except ProfileError:
        broken_refused = True
    require(broken_refused, "seed compiler must refuse semantically invalid self-edit before writing artifact")

    # Loop 2: Aether inspecting and structurally editing seed/aether_seed.ae without Rust.
    seed_report = invoke_authoring_weave((up_w, up_n), "inspect_source", (seed_src,))
    require("world seed line 1 " in seed_report and "summary " in seed_report and " weaves 90\n" in seed_report,
            f"unexpected seed inspection report tail: {seed_report[-200:]!r}")

    seed_edit = invoke_authoring_weave(
        (up_w, up_n), "edit_weave_line", (seed_src, "main", "  yield 0", "  yield 7")
    )
    require(seed_edit.startswith("OK\n"), f"seed self-edit failed: {seed_edit[:200]}")
    variant_src = seed_edit[3:].encode("utf-8")
    gen1 = forge(seed, variant_src)
    require(gen1 != seed, "self-edited compiler variant must differ from checked-in seed")
    require(run_whole(gen1) == 7, "self-edited compiler main must exit 7")

    welcome_art = forge(gen1, bounded_read(ROOT / "examples" / "welcome.ae"))
    w_weaves, w_names, _ = verified_program(welcome_art)
    welcome_exit, _ = execute(w_weaves, w_names["main"], ())
    require(welcome_exit == 73, f"expected welcome exit 73 from self-edited seed, got {welcome_exit}")

    gen2_sha = None
    if with_seed_fixpoint:
        gen2 = forge(gen1, variant_src)
        require(gen2 == gen1, "two-generation fixed point of self-edited compiler must match")
        gen2_sha = sha256(gen2).hexdigest()

    return {
        "schema": "aether.self-improve-proof/v1",
        "baseline_selfhost_sha256": sha256(baseline_sa).hexdigest(),
        "upgraded_selfhost_sha256": sha256(upgraded_sa).hexdigest(),
        "seed_weaves_detected": 90,
        "improved_seed_gen1_sha256": sha256(gen1).hexdigest(),
        "improved_seed_gen2_sha256": gen2_sha,
        "improved_seed_welcome_exit": welcome_exit,
        "negative_controls": ["AE-SELF-001", "AE-SELF-002", "AE-SELF-003", "AE-SELF-004", "verifier-refused-broken-edit"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-seed-fixpoint", action="store_true",
                        help="also compile the self-edited seed compiler with itself (gen1 -> gen2)")
    args = parser.parse_args(argv)
    try:
        report = run_self_improvement_proof(with_seed_fixpoint=args.with_seed_fixpoint)
    except (OSError, ValueError, ProfileError, UnicodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
