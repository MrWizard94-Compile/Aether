"""Offline audit for deliberately visible examples and separate scored probes.

Input is a trusted, pre-inference authoring receipt, not a grader, assertion
about equivalence, or proof that expected values were independently sourced.
"""
from __future__ import annotations

import hashlib
import json
import re

from authorability_model_port import unique_object, refuse_constant


MAX_BYTES = 128 * 1024
MAX_CASES = 512
NAMES = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")
CONTROLS = ("baseline", "hardcoded", "wrong")
OUTPUTS = {"reference", *CONTROLS}
WHOLE_MIN, WHOLE_MAX = -(2**63), 2**63 - 1


def whole(value):
    if type(value) is not int or not WHOLE_MIN <= value <= WHOLE_MAX:
        raise ValueError("expected a Whole value")
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":"), sort_keys=True).encode("ascii")


def verify_partition(raw):
    """Return (model_safe_public_bytes, separate_private_receipt).

    Both arms get the exact same public bytes. Only trusted study tooling
    gets the receipt or raw input. This function has no I/O.
    """
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
        raise ValueError("expected a bounded receipt")
    try:
        receipt = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                             parse_constant=refuse_constant)
    except RecursionError as exc:
        raise ValueError("receipt nesting too deep") from exc
    if (type(receipt) is not dict or set(receipt) != {"schema", "arity", "probes"}
            or receipt["schema"] != "aether.public-example-audit/v1"):
        raise ValueError("wrong receipt schema")
    arity = receipt["arity"]
    if (type(arity) is not dict or not 1 <= len(arity) <= 8
            or any(not NAMES.fullmatch(name) or type(n) is not int or not 1 <= n <= 4
                   for name, n in arity.items())):
        raise ValueError("invalid interface arity")
    cases = receipt["probes"]
    if type(cases) is not list or not 4 <= len(cases) <= MAX_CASES:
        raise ValueError("wrong number of probe rows")
    keys = set()
    score = {surface: {part: {label: 0 for label in CONTROLS}
                       for part in ("public", "scored")} for surface in arity}
    counts = {surface: {"public": 0, "scored": 0} for surface in arity}
    public = []
    for row in cases:
        if type(row) is not dict or set(row) != {"surface", "split", "args", "expected", "outputs"}:
            raise ValueError("incorrect probe fields")
        surface, part, args = (row[name] for name in ("surface", "split", "args"))
        if (type(surface) is not str or surface not in arity or type(part) is not str
                or part not in ("public", "scored") or type(args) is not list
                or len(args) != arity[surface]):
            raise ValueError("invalid probe interface")
        key = (surface, tuple(whole(arg) for arg in args))
        if key in keys:
            raise ValueError("duplicate input on the same surface")
        keys.add(key)
        expected = whole(row["expected"])
        observed = row["outputs"]
        if type(observed) is not dict or set(observed) != OUTPUTS:
            raise ValueError("missing or unknown control observation")
        for result in observed.values():
            whole(result)
        if observed["reference"] != expected:
            raise ValueError("correct control failed a probe")
        counts[surface][part] += 1
        for name in CONTROLS:
            score[surface][part][name] += observed[name] != expected
        if part == "public":
            public.append({"surface": surface, "args": args, "expected": expected})
    for surface, by_split in counts.items():
        if any(count < 2 for count in by_split.values()):
            raise ValueError("each surface needs two probes per split")
    for part in ("public", "scored"):
        for control in CONTROLS:
            if not any(score[surface][part][control] for surface in arity):
                raise ValueError(f"{part} probes miss {control} control")
    public.sort(key=lambda row: (row["surface"], row["args"]))
    model_bytes = encode({"schema": "aether.public-examples/v1", "examples": public})
    return model_bytes, {
        "schema": "aether.public-example-audit-receipt/v1",
        "public_sha256": hashlib.sha256(model_bytes).hexdigest(),
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "counts": counts, "control_misses": score,
    }
