#!/usr/bin/env python3
"""Strictly equivalent comparative runtime benchmarks across Aether Stage-0, native/Rust CLI, SEF Python, and CGP Node."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT
from cgp_host import CgpAetherRuntime
from sef_host import SefAetherRuntime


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


def _find_rust_cli() -> Path | None:
    exe_name = "aether.exe" if os.name == "nt" else "aether"
    for profile in ("release", "debug"):
        cand = ROOT / "target" / profile / exe_name
        if cand.is_file():
            return cand
    return None


def _time_native_vm_call(native_vm: Path, project_manifest: str, export_name: str, payload: str, iterations: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="aether-bench-vm-") as td:
        tmp = Path(td)
        aeth_path = tmp / "target.aeth"
        in_path = tmp / "input.txt"
        in_path.write_text(payload, encoding="utf-8")
        subprocess.run(
            [sys.executable, "-B", str(HERE / "aether_zero.py"), "project", "build", str(ROOT / project_manifest), "--output", str(aeth_path)],
            check=True,
            capture_output=True,
            timeout=120,
        )
        samples: list[float] = []
        last_out = ""
        for _ in range(iterations + 1):
            t0 = time.perf_counter()
            proc = subprocess.run(
                [str(native_vm), "call", str(aeth_path), export_name, str(in_path)],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            dt = (time.perf_counter() - t0) * 1000.0
            last_out = proc.stdout.strip()
            samples.append(dt)
        return {"stats": _stats_ms(samples[1:]), "output": last_out}


def run_benchmark(iterations: int = 10, *, require_baselines: bool = False, native_vm: Path | None = None) -> dict[str, object]:
    sef = SefAetherRuntime()
    cgp = CgpAetherRuntime(sef)
    cgp.base.load_project("cgp-foundations.project.json")
    cgp.base.load_project("cgp-packages.project.json")

    profile_payload = {
        "profileId": "org.cgp.drill",
        "name": "Drill",
        "modules": [{"moduleId": "org.cgp.drill-core", "version": "1.0.0"}],
    }
    tree_files: list[tuple[str, str | bytes]] = [
        ("assets/chart.json", "line1\r\nline2\n"),
        ("module.wasm", b"\x00asm\x0d\x0a\xff"),
    ]
    json_payload = '{"allowed_targets":["trackforge"],"plan_id":"bench.p","schema":"wpai.declarative_plan.v1","version":"1.0.0"}'

    # Warmup all 3 equivalent Aether Stage-0 workloads
    ae_prof_dig = cgp.compute_profile_digest(profile_payload)
    ae_tree_dig = cgp.hash_and_verify_package_tree(tree_files)
    ae_json_canon = sef.validate_and_canonicalize_json(json_payload)

    prof_samples: list[float] = []
    tree_samples: list[float] = []
    json_samples: list[float] = []
    for _ in range(iterations):
        s = time.perf_counter()
        assert cgp.compute_profile_digest(profile_payload) == ae_prof_dig
        prof_samples.append((time.perf_counter() - s) * 1000.0)

        s = time.perf_counter()
        assert cgp.hash_and_verify_package_tree(tree_files) == ae_tree_dig
        tree_samples.append((time.perf_counter() - s) * 1000.0)

        s = time.perf_counter()
        assert sef.validate_and_canonicalize_json(json_payload) == ae_json_canon
        json_samples.append((time.perf_counter() - s) * 1000.0)

    out: dict[str, Any] = {
        "schema": "aether.platform-benchmark/v2",
        "iterations": iterations,
        "workloads": {
            "cgp_profile_digest": {
                "digest": ae_prof_dig,
                "aether_stage0_vm": _stats_ms(prof_samples),
            },
            "cgp_package_tree_digest": {
                "digest": ae_tree_dig,
                "aether_stage0_vm": _stats_ms(tree_samples),
            },
            "sef_bounded_json_parse": {
                "canonical": ae_json_canon,
                "aether_stage0_vm": _stats_ms(json_samples),
            },
        },
        "baselines_present": {"rust_cli": False, "python_sef": False, "node_cgp": False, "c99_native_vm": False},
    }

    # Equivalent project test comparison: Rust CLI vs Stage-0 Python CLI
    s_z = time.perf_counter()
    subprocess.run(
        [sys.executable, "-B", str(HERE / "aether_zero.py"), "project", "test", str(ROOT / "cgp-runtime.project.json")],
        check=True,
        capture_output=True,
        timeout=120,
    )
    zero_test_ms = round((time.perf_counter() - s_z) * 1000.0, 3)

    rust_cli = _find_rust_cli()
    if rust_cli is not None:
        out["baselines_present"]["rust_cli"] = True
        s_r = time.perf_counter()
        subprocess.run(
            [str(rust_cli), "project", "test", str(ROOT / "cgp-runtime.project.json")],
            check=True,
            capture_output=True,
            timeout=120,
        )
        rust_test_ms = round((time.perf_counter() - s_r) * 1000.0, 3)
        out["workloads"]["cgp_runtime_project_test"] = {
            "aether_stage0_ms": zero_test_ms,
            "rust_cli_ms": rust_test_ms,
            "rust_cli_profile": rust_cli.parent.name,
        }
    elif require_baselines:
        raise RuntimeError("Missing required Rust CLI baseline (target/release or target/debug aether)")

    # Equivalent SEF JSON parse/canonicalize in Python
    sef_env = os.environ.get("AETHER_SEF_CHECKOUT")
    sef_dir = (Path(sef_env) / "work" / "wpai-exec") if sef_env else (ROOT.parent / "WPAI-Shared-Execution-Framework" / "work" / "wpai-exec")
    if sef_dir.is_dir():
        out["baselines_present"]["python_sef"] = True
        sys.path.insert(0, str(sef_dir))
        try:
            import execution_contracts as py_ct  # type: ignore

            py_canon = py_ct.serialize_bounded_json(py_ct.parse_bounded_json(json_payload))
            if py_canon != ae_json_canon:
                raise AssertionError(f"JSON canonical mismatch: Aether={ae_json_canon} vs Python={py_canon}")
            py_samples: list[float] = []
            for _ in range(iterations):
                s = time.perf_counter()
                py_ct.serialize_bounded_json(py_ct.parse_bounded_json(json_payload))
                py_samples.append((time.perf_counter() - s) * 1000.0)
            out["workloads"]["sef_bounded_json_parse"]["python_sef"] = _stats_ms(py_samples)
        finally:
            sys.path.remove(str(sef_dir))
    elif require_baselines:
        raise RuntimeError("Missing required SEF checkout baseline (AETHER_SEF_CHECKOUT)")

    # Equivalent CGP profile & package-tree hashing in Node.js TypeScript
    cgp_env = os.environ.get("AETHER_CGP_CHECKOUT")
    cgp_dir = Path(cgp_env) if cgp_env else (ROOT.parent / "Composable-Game-Platform")
    node_exe = shutil.which("node")
    if cgp_dir.is_dir() and node_exe:
        out["baselines_present"]["node_cgp"] = True
        js_code = (
            "import { computeProjectProfileDigest } from './src/packages/project-lock.ts';"
            "import { computePackageTreeDigest } from './src/packages/package-format.ts';"
            "const iters = Number(process.argv[1]);"
            "const prof = {profileId:'org.cgp.drill',name:'Drill',modules:[{moduleId:'org.cgp.drill-core',version:'1.0.0'}]};"
            "const tree = [{path:'assets/chart.json',bytes:Buffer.from('line1\\r\\nline2\\n','utf8')},{path:'module.wasm',bytes:Uint8Array.from([0x00,0x61,0x73,0x6d,0x0d,0x0a,0xff])}];"
            "const pd = computeProjectProfileDigest(prof);"
            "const td = computePackageTreeDigest(tree);"
            "const ps = [], ts = [];"
            "for (let i = 0; i < iters; i++) {"
            "  let t0 = performance.now(); computeProjectProfileDigest(prof); ps.push(performance.now()-t0);"
            "  t0 = performance.now(); computePackageTreeDigest(tree); ts.push(performance.now()-t0);"
            "}"
            "console.log(JSON.stringify({profile_digest: pd, tree_digest: td, profile_ms: ps, tree_ms: ts}));"
        )
        proc = subprocess.run(
            [node_exe, "--experimental-strip-types", "--input-type=module", "-e", js_code, str(iterations)],
            cwd=cgp_dir,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        node_res = json.loads(proc.stdout)
        if node_res["profile_digest"] != ae_prof_dig:
            raise AssertionError(f"Profile digest mismatch: Aether={ae_prof_dig} vs Node={node_res['profile_digest']}")
        if node_res["tree_digest"] != ae_tree_dig:
            raise AssertionError(f"Tree digest mismatch: Aether={ae_tree_dig} vs Node={node_res['tree_digest']}")
        out["workloads"]["cgp_profile_digest"]["node_ts_cgp"] = _stats_ms([float(x) for x in node_res["profile_ms"]])
        out["workloads"]["cgp_package_tree_digest"]["node_ts_cgp"] = _stats_ms([float(x) for x in node_res["tree_ms"]])
    elif require_baselines:
        raise RuntimeError("Missing required CGP checkout + Node.js baseline (AETHER_CGP_CHECKOUT)")

    if native_vm is not None and native_vm.is_file():
        out["baselines_present"]["c99_native_vm"] = True
        canon_prof = json.dumps(
            {"profileId": "org.cgp.drill", "modules": [{"moduleId": "org.cgp.drill-core", "version": "1.0.0"}]},
            sort_keys=True,
            separators=(",", ":"),
        )
        vm_prof = _time_native_vm_call(native_vm, "cgp-foundations.project.json", "dispatch_foundations", f"OP=profile_digest\n{canon_prof}", iterations)
        if vm_prof["output"] != ae_prof_dig:
            raise AssertionError(f"Native C99 VM profile digest mismatch: {vm_prof['output']} vs {ae_prof_dig}")
        out["workloads"]["cgp_profile_digest"]["aether_c99_native_vm"] = vm_prof["stats"]

        vm_json = _time_native_vm_call(native_vm, "stdlib-layer2.project.json", "canonicalize_json", json_payload, iterations)
        if vm_json["output"] != ae_json_canon:
            raise AssertionError(f"Native C99 VM JSON mismatch: {vm_json['output']} vs {ae_json_canon}")
        out["workloads"]["sef_bounded_json_parse"]["aether_c99_native_vm"] = vm_json["stats"]

    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark SEF/CGP equivalent workloads across Stage-0, native/Rust CLI, and host baselines")
    parser.add_argument("--smoke", action="store_true", help="run fast CI smoke benchmark (5 iterations)")
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--require-baselines", action="store_true", help="fail closed if Rust CLI, SEF Python, or CGP Node baseline is absent")
    parser.add_argument("--native-vm", type=Path, default=None, help="optional path to compiled runtime/aether_vm executable")
    args = parser.parse_args(argv)
    iters = 5 if args.smoke else max(1, args.iterations)
    print(json.dumps(run_benchmark(iters, require_baselines=args.require_baselines, native_vm=args.native_vm), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
