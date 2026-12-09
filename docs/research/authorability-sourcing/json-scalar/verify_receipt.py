"""Verify the public authored JSON calibration receipt without running Aether."""
import hashlib
import json
from pathlib import Path

p = Path(__file__).parent
report = json.loads((p / "fixture-receipt.json").read_bytes())
assert report["classification"] == "public-authored-calibration-only"
assert report["git"] == report["semantic"]
assert "1 passed; 0 failed" in report["git"]["test_output"]
assert report["scope"] == {"semantic_edits": 3, "diagnostic_exclusions": 1}
assert report["all_matches"]["scope_rejected"]
assert report["missing_caller"]["exit"] != 0 and not report["missing_caller"]["artifact_exists"]
assert "AE-RENAME-001" in report["full_manifest_semantic_setup_refusal"]["stderr"]
failures = json.loads((p / "setup-failures.json").read_bytes())
assert len(failures) == 3
for item, message in zip(failures, ("no test entry", "at least one unit with role test",
                                   "differs from independent intended edits"), strict=True):
    assert message in item["stderr"]
    assert item["redactions"] > 0
    source = (p / "json_scalar_preflight.py").read_bytes().decode("utf-8").splitlines(keepends=True)
    for op in reversed(item["source_rollback"]):
        source[op["start"]:op["end"]] = op["lines"]
    assert hashlib.sha256("".join(source).encode()).hexdigest() == item["script_sha256"]
print("PASS: deterministic authored JSON receipt and all three setup refusals")
