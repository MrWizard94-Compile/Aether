#!/usr/bin/env python3
"""Zero-Rust Stage-0 Aether developer CLI powered by seed/aether_seed.aeth and selfhost/authoring."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aeth11 import MAX_ARTIFACT, ProfileError
from forge_primitive import bounded_read, execute, forge
from verify_primitive import verified_program

ROOT = HERE.parents[1]
SEED_PATH = ROOT / "seed" / "aether_seed.aeth"
SEED_SOURCE_PATH = ROOT / "seed" / "aether_seed.ae"
SELFHOST_PROJECT = ROOT / "selfhost-authoring.project.json"
COMPILER_FUEL_BUDGET = 250_000_000
COMPILER_WORK_BUDGET = 256 * 1024**3
HEX64 = re.compile(r"[0-9a-f]{64}")
IMPORT_RE = re.compile(r'^import unit "([^"]+)" as ([a-z_][a-z0-9_]*)\s*$')


class ZeroCliError(ValueError):
    """Fail-closed validation or execution refusal in the zero-Rust CLI."""


def resolve_project_unit(project_root: Path, rel_path: str) -> Path:
    if not isinstance(rel_path, str) or not rel_path or "\\" in rel_path or ":" in rel_path:
        raise ZeroCliError(f"invalid project unit path: {rel_path!r}")
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or ".." in posix.parts or posix.suffix != ".ae":
        raise ZeroCliError(f"unsafe or non-.ae unit path: {rel_path!r}")
    base = project_root.resolve(strict=True)
    candidate = base
    for part in posix.parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ZeroCliError(f"symlinks are forbidden inside project units: {rel_path!r}")
    resolved = candidate.resolve(strict=True)
    if base not in resolved.parents or not resolved.is_file():
        raise ZeroCliError(f"unit escapes project root or is not a file: {rel_path!r}")
    return resolved


def frame_modules_catalog(entry: str, units: list[tuple[str, str, str]]) -> bytes:
    header = f"aether.seed-modules/v1\nentry {entry}\npackages 0\nunits {len(units)}\n"
    meta = "".join(f"unit {path} {role} {len(source)}\n" for path, role, source in units)
    return (header + meta + "source\n" + "".join(source for _, _, source in units)).encode("utf-8")


def load_project_units(manifest_path: Path) -> tuple[Path, dict, list[tuple[str, str, str, bytes]]]:
    manifest_raw = bounded_read(manifest_path)
    doc = json.loads(manifest_raw.decode("utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "aether.project/v1":
        raise ZeroCliError("unsupported or invalid project manifest schema")
    units_meta = doc.get("units")
    if not isinstance(units_meta, list) or not units_meta:
        raise ZeroCliError("project manifest requires a nonempty units list")
    project_root = manifest_path.resolve(strict=True).parent
    lock_hashes = None
    if doc.get("lock") is not None:
        lock_units = doc["lock"].get("units") if isinstance(doc["lock"], dict) else None
        if not isinstance(lock_units, list):
            raise ZeroCliError("invalid project lock section")
        lock_hashes = {item["path"]: item["sha256"] for item in lock_units}
    seen: set[str] = set()
    units: list[tuple[str, str, str, bytes]] = []
    for row in units_meta:
        rel_path = row.get("path")
        role = row.get("role")
        if role not in ("main", "lib", "test"):
            raise ZeroCliError(f"unsupported unit role: {role!r}")
        if rel_path in seen:
            raise ZeroCliError(f"duplicate project unit: {rel_path!r}")
        seen.add(rel_path)
        full_path = resolve_project_unit(project_root, rel_path)
        raw = bounded_read(full_path)
        if lock_hashes is not None and lock_hashes.get(rel_path) != sha256(raw).hexdigest():
            raise ZeroCliError(f"stale project lock for {rel_path}")
        units.append((rel_path, role, raw.decode("utf-8"), raw))
    return project_root, doc, units


def reachable_project_units(entry: str, units: list[tuple[str, str, str, bytes]]) -> list[tuple[str, str, str]]:
    by_path = {path: (path, role, src) for path, role, src, _ in units}
    needed: set[str] = {entry}
    stack = [entry]
    while stack:
        current = stack.pop()
        _, _, src = by_path[current]
        for target in parse_local_imports(src):
            if target in by_path and target not in needed:
                needed.add(target)
                stack.append(target)
    return [(p, r, s) for p, r, s, _ in units if p in needed]


def build_project_catalog(
    manifest_path: Path, *, entry_override: str | None = None
) -> tuple[dict, bytes, str, list[tuple[str, str, str, bytes]]]:
    _, doc, units = load_project_units(manifest_path)
    if entry_override is not None:
        selected = reachable_project_units(entry_override, units)
        entry = entry_override
    else:
        mains = [p for p, r, _, _ in units if r == "main"]
        if len(mains) != 1:
            raise ZeroCliError(f"expected exactly 1 main unit, found {len(mains)}")
        entry = mains[0]
        selected = [(p, r, s) for p, r, s, _ in units if r != "test"]
    return doc, frame_modules_catalog(entry, selected), entry, units


def load_selfhost_authoring(
    seed_bytes: bytes | None = None, *, project_path: Path = SELFHOST_PROJECT
) -> tuple[tuple, dict[str, int], bytes]:
    seed = seed_bytes if seed_bytes is not None else bounded_read(SEED_PATH)
    _, catalog, _, _ = build_project_catalog(project_path)
    artifact = forge(seed, catalog, modules=True, record_values_output=True)
    weaves, names, _ = verified_program(artifact, record_values=True)
    return weaves, names, artifact


def invoke_authoring_weave(
    engine: tuple[tuple, dict[str, int]], weave_name: str, args: tuple
) -> str:
    weaves, names = engine[0], engine[1]
    key = f"m_selfhost_authoring_main_{weave_name}"
    if key not in names:
        raise ZeroCliError(f"missing authoring weave export: {key}")
    value, _ = execute(weaves, names[key], args)
    if not isinstance(value, str):
        raise ZeroCliError(f"authoring weave {weave_name} did not yield Text")
    return value


def build_project_units_artifact(
    seed_bytes: bytes,
    entry: str,
    units: list[tuple[str, str, str]],
    *,
    record_values: bool = False,
    text_input: bool = False,
    arena_buffers: bool = False,
) -> bytes:
    catalog = frame_modules_catalog(entry, units)
    return forge(
        seed_bytes,
        catalog,
        modules=True,
        record_values_output=record_values,
        text_input_output=text_input,
        arena_buffers_output=arena_buffers,
        fuel=COMPILER_FUEL_BUDGET,
        work=COMPILER_WORK_BUDGET,
    )


def parse_local_imports(source: str) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for line in source.splitlines():
        if line.startswith("weave ") or line.startswith("export ") or line.startswith("record "):
            break
        match = IMPORT_RE.match(line)
        if match:
            path, alias = match.groups()
            aliases[path] = alias
    return aliases


def has_record_decls(units: list[tuple[str, str, str, bytes]]) -> bool:
    for _, _, source, _ in units:
        for line in source.splitlines():
            if line.startswith("record ") or line.startswith("export record "):
                return True
    return False


def resolve_text_input_arg(raw_arg: str) -> str:
    if raw_arg.startswith("@"):
        return bounded_read(Path(raw_arg[1:])).decode("utf-8")
    return raw_arg


def cmd_check(args) -> int:
    seed = bounded_read(SEED_PATH)
    source = bounded_read(args.source)
    artifact = forge(
        seed,
        source,
        record_values_output=args.record_values,
        arena_buffers_output=args.arena_buffers,
    )
    print(f"PASS: check verified {len(artifact)} bytes for {args.source}")
    return 0


def cmd_compile(args) -> int:
    seed = bounded_read(SEED_PATH)
    source = bounded_read(args.source)
    artifact = forge(
        seed,
        source,
        record_values_output=args.record_values,
        arena_buffers_output=args.arena_buffers,
    )
    with args.output.open("xb") as handle:
        handle.write(artifact)
    print(f"Aether Zero wrote {len(artifact)} verified bytes to {args.output}")
    return 0


def cmd_run(args) -> int:
    raw = bounded_read(args.artifact)
    entry = args.entry
    text_port = entry == "main" and args.text_input is not None
    weaves, names, _ = verified_program(
        raw,
        record_values=args.record_values,
        text_input_port=text_port,
        arena_buffers=args.arena_buffers,
    )
    if entry not in names:
        raise ZeroCliError(f"entry weave {entry} not found in artifact")
    run_args = (
        (resolve_text_input_arg(args.text_input),)
        if (entry != "main" and args.text_input is not None)
        else ()
    )
    result, spoken = execute(weaves, names[entry], run_args)
    if spoken:
        sys.stdout.write(spoken.decode("utf-8"))
    if isinstance(result, str):
        sys.stdout.write(result)
        if not result.endswith("\n"):
            sys.stdout.write("\n")
    else:
        print(f"Aether Zero exited with {result}")
    return 0


def cmd_project_build(args) -> int:
    seed = bounded_read(SEED_PATH)
    doc, catalog, _, units = build_project_catalog(args.manifest)
    use_records = args.record_values or has_record_decls(units)
    artifact = forge(
        seed,
        catalog,
        modules=True,
        record_values_output=use_records,
        text_input_output=args.text_input,
        arena_buffers_output=args.arena_buffers,
        fuel=COMPILER_FUEL_BUDGET,
        work=COMPILER_WORK_BUDGET,
    )
    with args.output.open("xb") as handle:
        handle.write(artifact)
    print(
        f"Aether Zero project {doc['name']}@{doc['version']} built {args.output} "
        f"({len(artifact)} bytes)"
    )
    return 0


def cmd_project_test(args) -> int:
    seed = bounded_read(SEED_PATH)
    _, _, units = load_project_units(args.manifest)
    tests = [path for path, role, _, _ in units if role == "test"]
    if not tests:
        raise ZeroCliError("project has no role=test units")
    use_records = args.record_values or has_record_decls(units)
    for test_path in tests:
        _, catalog, _, _ = build_project_catalog(args.manifest, entry_override=test_path)
        artifact = forge(
            seed,
            catalog,
            modules=True,
            record_values_output=use_records,
            fuel=COMPILER_FUEL_BUDGET,
            work=COMPILER_WORK_BUDGET,
        )
        weaves, names, _ = verified_program(artifact, record_values=use_records)
        exit_code, _ = execute(weaves, names["main"], ())
        if exit_code != 0:
            raise ZeroCliError(f"test unit {test_path} exited with {exit_code}")
        print(f"  PASS {test_path} (exit 0)")
    print(f"PASS: {len(tests)} project test unit(s) passed")
    return 0


def cmd_inspect(args) -> int:
    source = bounded_read(args.source).decode("utf-8")
    engine = load_selfhost_authoring()
    report = invoke_authoring_weave(engine, "inspect_source", (source,))
    sys.stdout.write(report)
    return 0


def cmd_edit_line(args) -> int:
    if not HEX64.fullmatch(args.expect_sha256):
        raise ZeroCliError("--expect-sha256 requires 64 lowercase hex digits")
    raw = bounded_read(args.source)
    actual = sha256(raw).hexdigest()
    if actual != args.expect_sha256:
        raise ZeroCliError(f"AE-ZERO-STALE: expected {args.expect_sha256}, observed {actual}")
    source = raw.decode("utf-8")
    engine = load_selfhost_authoring()
    reply = invoke_authoring_weave(
        engine, "edit_weave_line", (source, args.weave, args.old, args.new)
    )
    if not reply.startswith("OK\n"):
        raise ZeroCliError(reply.strip())
    updated = reply[3:]
    if args.verify_compile:
        seed = bounded_read(SEED_PATH)
        forge(
            seed,
            updated.encode("utf-8"),
            record_values_output=args.record_values,
            arena_buffers_output=args.arena_buffers,
        )
    with args.output_new.open("xb") as handle:
        handle.write(updated.encode("utf-8"))
    print(f"Aether Zero wrote edited candidate {args.output_new}")
    return 0


def cmd_rename_record_plan(args) -> int:
    seed = bounded_read(SEED_PATH)
    _, doc, units = load_project_units(args.manifest)
    active_units = [(p, r, s) for p, r, s, _ in units if r != "test"]
    entry = next(p for p, r, _ in active_units if r == "main")
    declaring = [s for p, r, s in active_units if p == args.declaring_unit and r == "lib"]
    if not declaring:
        raise ZeroCliError(f"{args.declaring_unit} is not a library unit in {args.manifest}")
    engine = load_selfhost_authoring(seed)
    baseline = build_project_units_artifact(
        seed,
        entry,
        active_units,
        record_values=args.record_values,
        text_input=args.text_input,
    )
    candidate_units: list[tuple[str, str, str]] = []
    file_rows = []
    for path, role, src in active_units:
        aliases = parse_local_imports(src)
        alias = aliases.get(args.declaring_unit, "")
        is_decl = path == args.declaring_unit
        if is_decl or alias:
            reply = invoke_authoring_weave(
                engine, "rename_record", (src, args.old, args.new, alias, is_decl)
            )
            if not reply.startswith("OK\n"):
                raise ZeroCliError(f"{path}: {reply.strip()}")
            new_src = reply[3:]
        else:
            new_src = src
        candidate_units.append((path, role, new_src))
        file_rows.append(
            {
                "unit": path,
                "changed": new_src != src,
                "before_sha256": sha256(src.encode("utf-8")).hexdigest(),
                "after_sha256": sha256(new_src.encode("utf-8")).hexdigest(),
            }
        )
    candidate = build_project_units_artifact(
        seed,
        entry,
        candidate_units,
        record_values=args.record_values,
        text_input=args.text_input,
    )
    payload = {
        "schema": "aether.zero-record-rename-plan/v1",
        "project": doc["name"],
        "declaring_unit": args.declaring_unit,
        "from": args.old,
        "to": args.new,
        "baseline_aeth_sha256": sha256(baseline).hexdigest(),
        "candidate_aeth_sha256": sha256(candidate).hexdigest(),
        "files": file_rows,
    }
    digest = sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    payload["plan_sha256"] = digest
    print(json.dumps(payload, sort_keys=True))
    return 0


def cmd_self_host_verify(_args) -> int:
    seed = bounded_read(SEED_PATH)
    seed_source = bounded_read(SEED_SOURCE_PATH)
    gen1 = forge(seed, seed_source)
    if gen1 != seed:
        raise ZeroCliError("generation 1 differs from seed/aether_seed.aeth")
    gen2 = forge(gen1, seed_source)
    if gen2 != seed:
        raise ZeroCliError("generation 2 differs from seed/aether_seed.aeth")
    digest = sha256(seed).hexdigest()
    print(f"PASS: zero-Rust two-generation seed fixed point verified (sha256={digest})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="verify one single-file .ae program with seed")
    p_check.add_argument("source", type=Path)
    p_check.add_argument("--record-values", action="store_true")
    p_check.add_argument("--arena-buffers", action="store_true")
    p_check.set_defaults(func=cmd_check)

    p_compile = sub.add_parser("compile", help="compile one single-file .ae program with seed")
    p_compile.add_argument("source", type=Path)
    p_compile.add_argument("--output", type=Path, required=True)
    p_compile.add_argument("--record-values", action="store_true")
    p_compile.add_argument("--arena-buffers", action="store_true")
    p_compile.set_defaults(func=cmd_compile)

    p_run = sub.add_parser("run", help="verify and run an AETH artifact in Stage-0")
    p_run.add_argument("artifact", type=Path)
    p_run.add_argument("--entry", default="main", help="weave entry name to invoke (default: main)")
    p_run.add_argument("--record-values", action="store_true")
    p_run.add_argument("--text-input", default=None, help="Text payload or @path for non-main entry")
    p_run.add_argument("--arena-buffers", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_project = sub.add_parser("project", help="project build/test without Rust")
    proj_sub = p_project.add_subparsers(dest="project_cmd", required=True)

    p_pb = proj_sub.add_parser("build", help="build project manifest with seed GSM-001")
    p_pb.add_argument("manifest", type=Path)
    p_pb.add_argument("--output", type=Path, required=True)
    p_pb.add_argument("--record-values", action="store_true")
    p_pb.add_argument("--text-input", action="store_true")
    p_pb.add_argument("--arena-buffers", action="store_true")
    p_pb.set_defaults(func=cmd_project_build)

    p_pt = proj_sub.add_parser("test", help="run role=test entries in a project manifest")
    p_pt.add_argument("manifest", type=Path)
    p_pt.add_argument("--record-values", action="store_true")
    p_pt.set_defaults(func=cmd_project_test)

    p_inspect = sub.add_parser("inspect", help="inspect .ae source using Aether selfhost/authoring")
    p_inspect.add_argument("source", type=Path)
    p_inspect.set_defaults(func=cmd_inspect)

    p_edit = sub.add_parser("edit-line", help="digest-pinned weave-line edit in Aether")
    p_edit.add_argument("source", type=Path)
    p_edit.add_argument("--weave", required=True)
    p_edit.add_argument("--old", required=True)
    p_edit.add_argument("--new", required=True)
    p_edit.add_argument("--expect-sha256", required=True)
    p_edit.add_argument("--output-new", type=Path, required=True)
    p_edit.add_argument("--verify-compile", action="store_true")
    p_edit.add_argument("--record-values", action="store_true")
    p_edit.add_argument("--arena-buffers", action="store_true")
    p_edit.set_defaults(func=cmd_edit_line)

    p_ren = sub.add_parser("rename-record-plan", help="plan record rename via selfhost/authoring")
    p_ren.add_argument("manifest", type=Path)
    p_ren.add_argument("declaring_unit")
    p_ren.add_argument("old")
    p_ren.add_argument("new")
    p_ren.add_argument("--record-values", action="store_true")
    p_ren.add_argument("--text-input", action="store_true")
    p_ren.set_defaults(func=cmd_rename_record_plan)

    p_self = sub.add_parser("self-host-verify", help="verify two-gen seed fixed point without Rust")
    p_self.set_defaults(func=cmd_self_host_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ZeroCliError, ProfileError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Aether Zero refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
