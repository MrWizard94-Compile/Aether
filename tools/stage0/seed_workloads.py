"""I01 observer for the checked primitive seed. No guest capabilities."""
from collections import Counter
from hashlib import sha256
import json
from time import perf_counter_ns

from aeth11 import ProfileError, opname
from forge_primitive import bounded_read, forge
from run_primitive import run
from seed_inventory import PINS, ROOT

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


def report():
    seed = bounded_read(ROOT / SEED)
    if sha256(seed).hexdigest() != PINS[SEED]:
        raise ProfileError("seed workload identity changed")
    rows = {}
    for entry, (fixture, expected) in CASES.items():
        source = fixture if isinstance(fixture, bytes) else bounded_read(ROOT / fixture)
        rows[entry] = measure(entry, seed, source, expected)
    return {"schema": "aether.stage0.seed-workloads/v1", "seed_sha256": PINS[SEED],
            "command": "python -B tools/stage0/seed_workloads.py", "workloads": rows,
            "unknown": ["physical copy bytes", "allocator footprint", "host peak RSS"]}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
