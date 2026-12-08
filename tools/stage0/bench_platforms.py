#!/usr/bin/env python3
"""Comparative runtime benchmark: Aether Stage-0 Python VM vs Rust VM vs host SEF/CGP baselines."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT
from cgp_host import CgpAetherRuntime
from sef_host import EMPTY_SHA256, SefAetherRuntime


def _stats_ms(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    p95_idx = min(len(ordered) - 1, int(0.95 * len(ordered)))
    return {
        "runs": len(ordered),
        "min_ms": round(ordered[0], 3),
        "median_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[p95_idx], 3),
        "max_ms": round(ordered[-1], 3),
    }


def run_benchmark(iterations: int = 10) -> dict[str, object]:
    sef = SefAetherRuntime()
    t0 = time.perf_counter()
    sef.load_project("sef-core.project.json")
    sef_cold_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    cgp = CgpAetherRuntime(sef)
    t1 = time.perf_counter()
    cgp.base.load_project("cgp-foundations.project.json")
    cgp_cold_ms = round((time.perf_counter() - t1) * 1000.0, 3)

    sef_samples: list[float] = []
    for _ in range(iterations):
        s = time.perf_counter()
        res = sef.verify_write_envelope(
            {
                "schema": "wpai.write_envelope.v1",
                "target_root": "bench_ws",
                "rel_path": "bench/file.txt",
                "expected_base_sha256": EMPTY_SHA256,
                "proposed_content": "abc",
            }
        )
        assert res["status"] == "OK"
        sef_samples.append((time.perf_counter() - s) * 1000.0)

    cgp_samples: list[float] = []
    prof = {
        "profileId": "org.cgp.drill",
        "modules": [{"moduleId": "org.cgp.drill-core", "version": "1.0.0"}],
    }
    for _ in range(iterations):
        s = time.perf_counter()
        dig = cgp.compute_profile_digest(prof)
        assert dig.startswith("sha256:")
        cgp_samples.append((time.perf_counter() - s) * 1000.0)

    out: dict[str, object] = {
        "schema": "aether.platform-benchmark/v1",
        "iterations": iterations,
        "aether_stage0_vm": {
            "sef_core_load_ms": sef_cold_ms,
            "cgp_foundations_load_ms": cgp_cold_ms,
            "sef_write_envelope_eval": _stats_ms(sef_samples),
            "cgp_profile_digest": _stats_ms(cgp_samples),
        },
        "baselines": {},
    }

    rust_release = ROOT / "target" / "release" / ("aether.exe" if os.name == "nt" else "aether")
    if rust_release.is_file():
        s = time.perf_counter()
        subprocess.run(
            [str(rust_release), "project", "test", str(ROOT / "cgp-runtime.project.json")],
            check=True,
            capture_output=True,
            timeout=60,
        )
        out["baselines"]["rust_release_cgp_runtime_test_ms"] = round((time.perf_counter() - s) * 1000.0, 3)

    sef_env = os.environ.get("AETHER_SEF_CHECKOUT")
    sef_dir = (Path(sef_env) / "work" / "wpai-exec") if sef_env else (ROOT.parent / "WPAI-Shared-Execution-Framework" / "work" / "wpai-exec")
    if sef_dir.is_dir():
        sys.path.insert(0, str(sef_dir))
        try:
            import execution_contracts as py_ct  # type: ignore

            py_samples: list[float] = []
            payload = '{"schema":"wpai.declarative_plan.v1","plan_id":"bench.p"}'
            for _ in range(iterations):
                s = time.perf_counter()
                py_ct.parse_bounded_json(payload)
                py_samples.append((time.perf_counter() - s) * 1000.0)
            out["baselines"]["python_sef_parse_bounded_json"] = _stats_ms(py_samples)
        finally:
            sys.path.remove(str(sef_dir))

    cgp_env = os.environ.get("AETHER_CGP_CHECKOUT")
    cgp_dir = Path(cgp_env) if cgp_env else (ROOT.parent / "Composable-Game-Platform")
    node_exe = shutil.which("node")
    if cgp_dir.is_dir() and node_exe:
        js_code = (
            "import { computeProjectProfileDigest } from './src/packages/project-lock.ts';"
            "const t0 = performance.now();"
            "computeProjectProfileDigest({profileId:'org.cgp.drill',name:'Drill',modules:[{moduleId:'org.cgp.drill-core',version:'1.0.0'}]});"
            "console.log((performance.now()-t0).toFixed(3));"
        )
        proc = subprocess.run(
            [node_exe, "--experimental-strip-types", "--input-type=module", "-e", js_code],
            cwd=cgp_dir,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            out["baselines"]["node_ts_profile_digest_ms"] = float(proc.stdout.strip())

    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark SEF/CGP Aether Stage-0 vs baselines")
    parser.add_argument("--smoke", action="store_true", help="run fast CI smoke benchmark (5 iterations)")
    parser.add_argument("--iterations", type=int, default=10)
    args = parser.parse_args(argv)
    iters = 5 if args.smoke else max(1, args.iterations)
    print(json.dumps(run_benchmark(iters), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
