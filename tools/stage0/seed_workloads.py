"""I01 observer for the checked primitive seed. No guest capabilities."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from time import perf_counter_ns
import tracemalloc

from aeth11 import ProfileError, opname
from forge_primitive import bounded_read, execute, forge
from run_primitive import run
from seed_inventory import PINS, ROOT
from verify_primitive import verified_program

SEED = "seed/aether_seed.aeth"
CASES = {
    "compile": (b"world witness\n\nweave main [] -> Whole:\n  yield sum 40 2\n", 42),
    "compile_bundle": ("examples/seed-bundle-fanin.aeb", 84),
    "compile_modules": ("examples/seed-modules-general.aem", 85),
}
# Count the logical result once, even for identity slices or empty joins.
PRODUCERS = {16, 19, 20, 27, 28, 31, 32, 33, 36, 37, 40, 41, 42}


class Observer:
    """Track primitive stack/local ownership. Transfers keep existing references."""

    def start(self, arguments, fuel, work, live, slots):
        self.refs = {}
        self.produced = Counter()
        self.fuel, self.work = fuel, work
        self.depth = self.peak_depth = 0
        self.slots = self.peak_slots = 0
        self.current = self.peak = self.largest = 0
        self.peak_charge = live
        self.enter(slots)
        for value in arguments:
            self.retain(value, None, live)

    def enter(self, slots):
        self.depth += 1
        self.slots += slots
        self.peak_depth = max(self.peak_depth, self.depth)
        self.peak_slots = max(self.peak_slots, self.slots)

    def retain(self, value, op, live):
        self.peak_charge = max(self.peak_charge, live)
        if not isinstance(value, (bytes, str)):
            return
        key = id(value)
        if key not in self.refs:
            size = len(value.encode("utf-8")) if isinstance(value, str) else len(value)
            self.refs[key] = [0, size]
            self.current += size
            self.peak = max(self.peak, self.current)
            self.largest = max(self.largest, size)
        self.refs[key][0] += 1
        if op in PRODUCERS:
            self.produced[opname(op)] += self.refs[key][1]

    def release(self, value):
        if isinstance(value, (bytes, str)):
            key = id(value)
            ref = self.refs[key]
            ref[0] -= 1
            if not ref[0]:
                self.current -= ref[1]
                del self.refs[key]

    def leave(self, locals_):
        for value in locals_:
            self.release(value)
        self.depth -= 1
        self.slots -= len(locals_)

    def finish(self, fuel, work, live, locals_, value):
        before = self.current
        self.leave(locals_)
        retained = self.current
        self.release(value)
        if self.refs or self.current or self.slots or self.depth:
            raise ProfileError("unbalanced seed workload observation")
        self.result = {
            "instructions": self.fuel - fuel, "charged_work": self.work - work,
            "peak_charged_live": max(live, self.peak_charge),
            "peak_frames": self.peak_depth, "peak_local_slots": self.peak_slots,
            "peak_unique_payload": self.peak, "largest_value": self.largest,
            "before_root_exit": before, "retained_result": retained,
            "logical_result_bytes": sum(self.produced.values()), "by_opcode": dict(self.produced),
        }


def measure(entry, seed, source, expected):
    if entry not in CASES:
        raise ProfileError("unknown seed workload entry")
    observer = Observer()
    flags = {"bundle": entry == "compile_bundle", "modules": entry == "compile_modules"}
    start = perf_counter_ns()
    artifact = forge(seed, source, **flags)
    elapsed = perf_counter_ns() - start
    observed = forge(seed, source, observer=observer, **flags)
    if observed != artifact or run(artifact) != (expected, b""):
        raise ProfileError(f"{entry} artifact or application result mismatch")
    if observer.result["retained_result"] != len(artifact):
        raise ProfileError(f"{entry} retained output mismatch")
    return dict(observer.result, uninstrumented_forge_ns=elapsed, input_bytes=len(source),
                input_sha256=sha256(source).hexdigest(), output_bytes=len(artifact),
                output_sha256=sha256(artifact).hexdigest(), main=expected)


def scaled(entry, invalid):
    """Extend the last main expression in each reviewed ASCII fixture."""
    fixture, value = CASES[entry]
    raw = fixture if isinstance(fixture, bytes) else bounded_read(ROOT / fixture)
    prefix, marker, last = raw.rpartition(b"  yield ")
    if not marker or not last.endswith(b"\n") or b"\n" in last[:-1]:
        raise ProfileError("expected one final expression")
    tail = b"  bind step0 <- " + last
    for i in range(24):
        tail += f"  bind step{i+1} <- sum step{i} 1\n".encode()
    tail += (b"\t" if invalid else b"  ") + b"yield step24\n"
    if entry != "compile":
        # Bundle v3 separates units with LF. The catalog includes the LF.
        separator = int(entry == "compile_bundle")
        length = len(raw) - raw.rindex(b"world app\n") - separator
        tag = b"unit src/main.ae " + (b"main " if not separator else b"")
        header = tag + str(length).encode() + b"\n"
        if prefix.count(header) != 1:
            raise ProfileError("changed main framing")
        new_length = length + len(tail) - len(marker) - len(last)
        prefix = prefix.replace(header, tag + str(new_length).encode() + b"\n")
    return prefix + tail, value + 24


def traced_execution(weaves, index, arguments):
    if tracemalloc.is_tracing():
        raise ProfileError("allocation sample requires an idle tracer")
    tracemalloc.start()
    try:
        result = execute(weaves, index, arguments)
        current, peak = tracemalloc.get_traced_memory()
        return result, {"after_return": current, "peak": peak}
    finally:
        tracemalloc.stop()


def stress(seed, allocations=False):
    weaves, names, _ = verified_program(seed)
    rows = {}
    for entry in CASES:
        index = names[entry]
        for invalid in (False, True):
            raw, expected = scaled(entry, invalid)
            args = (raw.decode("ascii"),)
            probe = Observer()
            plain = execute(weaves, index, args)
            output, diagnostic = execute(weaves, index, args, observer=probe)
            if plain != (output, diagnostic):
                raise ProfileError("workload observer changed execution")
            code = None
            if invalid:
                code = "AE-SEED-016" if entry == "compile_bundle" else "AE-SEED-003"
                prefix = b"AETHER_SEED_ERROR:"
                if (output or not diagnostic.startswith(prefix)
                        or json.loads(diagnostic[len(prefix):])["code"] != code):
                    raise ProfileError("expected a seed rejection with empty output")
            elif diagnostic or run(output) != (expected, b""):
                raise ProfileError("scaled result mismatch")
            sample = None
            if allocations:
                traced, sample = traced_execution(weaves, index, args)
                if plain != traced:
                    raise ProfileError("allocation tracing changed execution")
            key = entry + ("_rejected" if invalid else "_accepted")
            rows[key] = dict(probe.result, input_bytes=len(raw), input_sha256=sha256(raw).hexdigest(),
                             diagnostic_code=code, diagnostic_sha256=sha256(diagnostic).hexdigest(),
                             output_sha256=sha256(output).hexdigest(), output_bytes=len(output),
                             main=None if invalid else expected, traced_python_bytes=sample)
    return rows


def report(*, extended=False, allocations=False):
    seed = bounded_read(ROOT / SEED)
    if sha256(seed).hexdigest() != PINS[SEED]:
        raise ProfileError("seed workload identity changed")
    rows = {}
    for entry, (fixture, expected) in CASES.items():
        source = fixture if isinstance(fixture, bytes) else bounded_read(ROOT / fixture)
        rows[entry] = measure(entry, seed, source, expected)
    command = "python -B tools/stage0/seed_workloads.py"
    if extended or allocations:
        command += " --allocations" if allocations else " --extended"
    result = {"schema": "aether.stage0.seed-workloads/v1", "seed_sha256": PINS[SEED],
              "command": command, "workloads": rows,
              "unknown": ["physical copy bytes", "allocator footprint", "host peak RSS"]}
    if extended or allocations:
        result["scaled"] = stress(seed, allocations)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="include larger valid and rejected cases")
    parser.add_argument("--allocations", action="store_true", help="include extended cases with Python allocation tracing")
    print(json.dumps(report(**vars(parser.parse_args())), indent=2, sort_keys=True))
