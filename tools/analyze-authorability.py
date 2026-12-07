#!/usr/bin/env python3
"""Offline analysis of one complete, frozen Aether authorability pilot ledger."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ARMS = "ABCD"
CONTRASTS = ("BA", "CB", "DC")
SEQUENCES = ("ABDC", "BCAD", "CDBA", "DACB")
STOP_REASONS = ("passed", "attempts_exhausted", "timeout", "unsupported",
                "provider_unavailable_before_exposure", "provider_error", "intervened")
KEYS = ("task", "sequence", "condition")
COUNTERS = ("input_tokens", "output_tokens", "tool_calls", "elapsed_ms")
HEX = re.compile(r"[0-9a-f]{64}\Z")
LIMIT = 1_000_000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    with path.open("rb") as handle:
        data = handle.read(LIMIT + 1)
    require(len(data) <= LIMIT, "JSON exceeds byte limit")
    return data


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError("non-finite JSON number")


CONFIG_DIGESTS = ("request_parameters_sha256", "neutral_prompt_sha256",
                  "adapter_sha256", "sealed_judge_sha256")
CONFIG_LIMITS = ("max_context_tokens", "max_output_tokens", "max_tool_calls",
                 "max_repairs", "max_elapsed_ms")


def validate_configuration(data, pin, allocation_pin):
    require(type(data) is bytes and 0 < len(data) <= LIMIT
            and type(pin) is str and HEX.fullmatch(pin),
            "configuration file and independently frozen SHA-256 required")
    require(digest(data) == pin, "configuration does not match frozen pin")
    config = json.loads(data, object_pairs_hook=unique, parse_constant=invalid_constant)
    require(type(config) is dict and config.get("schema") == "aether.authorability-configuration/v1",
            "unsupported study configuration schema")
    required = {"schema", "allocation_sha256", "model_revision", "platform", "limits",
                "arm_reference_sha256", *CONFIG_DIGESTS}
    require(set(config) == required, "missing or unexpected configuration field")
    require(type(allocation_pin) is str and HEX.fullmatch(allocation_pin)
            and config["allocation_sha256"] == allocation_pin,
            "configuration not bound to frozen allocation")
    for key in ("model_revision", "platform"):
        value = config[key]
        require(type(value) is str and 0 < len(value) <= 256 and value.strip() == value
                and value.isprintable(), f"invalid configuration {key}")
    for key in CONFIG_DIGESTS:
        require(type(config[key]) is str and HEX.fullmatch(config[key]),
                f"invalid configuration {key}")
    limits = config["limits"]
    require(type(limits) is dict and set(limits) == set(CONFIG_LIMITS),
            "configuration must declare one shared set of limits")
    for key in CONFIG_LIMITS:
        floor = 0 if key == "max_repairs" else 1
        require(type(limits[key]) is int and floor <= limits[key] <= 2**53 - 1,
                f"invalid configuration limit {key}")
    require(limits["max_output_tokens"] <= limits["max_context_tokens"],
            "output budget exceeds context budget")
    arms = config["arm_reference_sha256"]
    require(type(arms) is dict and set(arms) == set(ARMS)
            and all(type(value) is str and HEX.fullmatch(value) for value in arms.values()),
            "configuration must pin one reference bundle per arm")
    return config


def reduction(allocation_bytes, pinned_sha256, ledger, *,
              configuration_bytes=None, configuration_pin=None):
    require(digest(allocation_bytes) == pinned_sha256, "allocation does not match frozen pin")
    plan = json.loads(allocation_bytes, object_pairs_hook=unique, parse_constant=invalid_constant)
    require(type(plan) is dict and plan.get("schema") == "aether.authorability-allocation/v1"
            and plan.get("mode") == "offline_plan_not_observations", "unsupported allocation")
    trials = plan.get("allocation")
    require(type(trials) is list and 16 <= len(trials) <= 256 and len(trials) == plan.get("trial_count"),
            "mismatched trial count")
    index = {}
    task_family = {}
    for slot in trials:
        require(type(slot) is dict, "invalid allocation slot")
        task, seq, arm = (slot.get(key) for key in KEYS)
        pos, family, fixture = (slot.get(key) for key in ("position", "family", "initial_source_sha256"))
        require(type(task) is str and task and type(family) is str and family
                and type(seq) is int and 1 <= seq <= 4
                and type(pos) is int and 1 <= pos <= 4 and SEQUENCES[seq - 1][pos - 1] == arm
                and type(fixture) is str and HEX.fullmatch(fixture), "bad allocation slot")
        key = (task, seq, arm)
        require(key not in index and task_family.get(task, family) == family, "duplicate/inconsistent slot")
        index[key] = fixture
        task_family[task] = family
    variants = sorted(task_family)
    require(len(variants) == plan.get("variant_count")
            and len(set(task_family.values())) == plan.get("family_count")
            and set(index) == {(task, seq, arm) for task in variants for seq in range(1, 5) for arm in ARMS},
            "unbalanced task allocation")

    require(type(ledger) is dict and ledger.get("schema") == "aether.authorability-outcomes/v1"
            and ledger.get("allocation_sha256") == pinned_sha256, "ledger not bound to allocation")
    mode = ledger.get("mode")
    require(mode in ("synthetic_self_test", "recorded_trial_observations"), "invalid ledger mode")
    verified_configuration = None
    if mode == "recorded_trial_observations":
        validate_configuration(configuration_bytes, configuration_pin, pinned_sha256)
        require(ledger.get("configuration_sha256") == configuration_pin,
                "ledger not bound to frozen configuration")
        verified_configuration = configuration_pin
    else:
        require(configuration_bytes is None and configuration_pin is None
                and "configuration_sha256" not in ledger,
                "synthetic ledger must not identify a recorded trial configuration")
    results = ledger.get("outcomes")
    require(type(results) is list and len(results) == len(index), "must retain every allocated outcome")
    observed = {}
    for row in results:
        require(type(row) is dict, "invalid outcome record")
        task, seq, arm = (row.get(key) for key in KEYS)
        require(type(task) is str and type(seq) is int and type(arm) is str, "invalid outcome key")
        key = (task, seq, arm)
        require(key in index and key not in observed
                and row.get("initial_source_sha256") == index[key], "duplicate, unmatched or drifted outcome")
        success, first = row.get("final_pass"), row.get("first_pass")
        stop = row.get("stop_reason")
        require(type(success) is bool and type(first) is bool
                and stop in STOP_REASONS and (stop == "passed") == success, "contradictory judge outcome")
        for name in COUNTERS:
            require(name in row and (row[name] is None or type(row[name]) is int and row[name] >= 0),
                    "missing or invalid counter")
        observed[key] = row

    def count_pair(tasks, left, right, exposed_only):
        totals = dict(both_pass=0, left_only=0, right_only=0, neither=0, excluded_pairs=0)
        for task in tasks:
            for seq in range(1, 5):
                a, b = observed[task, seq, left], observed[task, seq, right]
                if exposed_only and any(r["stop_reason"] == "provider_unavailable_before_exposure" for r in (a, b)):
                    totals["excluded_pairs"] += 1
                    continue
                bucket = ("neither", "right_only", "left_only", "both_pass")[2 * a["final_pass"] + b["final_pass"]]
                totals[bucket] += 1
        return totals

    families = sorted(set(task_family.values()))
    by_arm = {}
    for arm in ARMS:
        rows = [row for key, row in observed.items() if key[2] == arm]
        by_arm[arm] = dict(allocated=len(rows), final_pass=sum(r["final_pass"] for r in rows),
                           first_pass=sum(r["first_pass"] for r in rows),
                           stop_reasons=dict(Counter(r["stop_reason"] for r in rows)),
                           counter_reported={name: sum(r[name] is not None for r in rows) for name in COUNTERS})
    return dict(schema="aether.authorability-analysis/v1", mode=mode, allocation_sha256=pinned_sha256,
                configuration_sha256=verified_configuration, by_arm=by_arm,
                paired={pair: dict(
                    all_allocated=count_pair(variants, *pair, False),
                    exposed_pairs_only=count_pair(variants, *pair, True),
                    by_family={f: count_pair([t for t in variants if task_family[t] == f], *pair, False)
                               for f in families},
                ) for pair in CONTRASTS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("allocation", type=Path)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--allocation-sha256", required=True)
    parser.add_argument("--configuration", type=Path)
    parser.add_argument("--configuration-sha256")
    args = parser.parse_args()
    try:
        ledger = json.loads(read(args.ledger), object_pairs_hook=unique, parse_constant=invalid_constant)
        config = read(args.configuration) if args.configuration is not None else None
        report = reduction(read(args.allocation), args.allocation_sha256, ledger,
                           configuration_bytes=config, configuration_pin=args.configuration_sha256)
    except (ValueError, OSError, RecursionError) as error:
        parser.exit(1, f"Authorability analysis refused: {error}\n")
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
