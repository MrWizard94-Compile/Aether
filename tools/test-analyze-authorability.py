"""Synthetic tests for offline ledger accounting; no providers or live claims."""
import copy
import json
import pathlib
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

analyzer = runpy.run_path(str(pathlib.Path(__file__).with_name("analyze-authorability.py")))
reduction = analyzer["reduction"]


class AuthorabilityAnalysis(unittest.TestCase):
    def setUp(self):
        slots = []
        outcomes = []
        for sequence, arms in enumerate(analyzer["SEQUENCES"], 1):
            for position, condition in enumerate(arms, 1):
                slot = dict(task="example", family="synthetic", sequence=sequence,
                            position=position, condition=condition, initial_source_sha256="d" * 64)
                slots.append(slot)
                passed = condition == "D" or (condition == "C" and sequence == 1)
                outage = condition == "C" and sequence == 2
                outcomes.append(dict(slot, first_pass=passed, final_pass=passed,
                                     stop_reason="passed" if passed else
                                     "provider_unavailable_before_exposure" if outage else "timeout",
                                     input_tokens=None, output_tokens=0, tool_calls=1, elapsed_ms=20))
        self.plan = json.dumps(dict(schema="aether.authorability-allocation/v1",
                                    mode="offline_plan_not_observations", allocation=slots,
                                    family_count=1, variant_count=1, trial_count=16)).encode()
        self.sha = analyzer["digest"](self.plan)
        self.ledger = dict(schema="aether.authorability-outcomes/v1", mode="synthetic_self_test",
                           allocation_sha256=self.sha, outcomes=outcomes)

    def configuration(self):
        return dict(schema="aether.authorability-configuration/v1", allocation_sha256=self.sha,
                    model_revision="fixture-model@2026-12-07", platform="offline test fixture",
                    limits=dict(max_context_tokens=4096, max_output_tokens=512,
                                max_tool_calls=20, max_repairs=0, max_elapsed_ms=60000),
                    arm_reference_sha256={arm: "a" * 64 for arm in analyzer["ARMS"]},
                    **{key: "b" * 64 for key in analyzer["CONFIG_DIGESTS"]})

    def test_recorded_configuration_requires_allocation_and_matched_budget(self):
        def verify(config):
            data = json.dumps(config).encode()
            return analyzer["validate_configuration"](data, analyzer["digest"](data), self.sha)

        self.assertEqual(verify(self.configuration()), self.configuration())
        for label, mutate in (
            ("schema", lambda c: c.update(schema="unknown")),
            ("allocation", lambda c: c.update(allocation_sha256="0" * 64)),
            ("field", lambda c: c.pop("sealed_judge_sha256")),
            ("field", lambda c: c.update(arm_limits={"D": 5})),
            ("model_revision", lambda c: c.update(model_revision=" ")),
            ("max_repairs", lambda c: c["limits"].update(max_repairs=True)),
            ("output budget", lambda c: c["limits"].update(max_output_tokens=5000)),
            ("reference bundle", lambda c: c["arm_reference_sha256"].pop("A")),
        ):
            with self.subTest(reject=label):
                config = self.configuration()
                mutate(config)
                with self.assertRaisesRegex(ValueError, label):
                    verify(config)

    def test_counts_keep_failures_in_the_primary_denominator(self):
        result = reduction(self.plan, self.sha, self.ledger)
        self.assertEqual(result["by_arm"]["C"]["allocated"], 4)
        self.assertEqual(result["by_arm"]["C"]["final_pass"], 1)
        self.assertEqual(result["by_arm"]["C"]["counter_reported"]["input_tokens"], 0)
        self.assertEqual(result["by_arm"]["C"]["counter_reported"]["output_tokens"], 4)
        self.assertEqual(result["paired"]["DC"]["all_allocated"],
                         dict(both_pass=1, left_only=3, right_only=0, neither=0, excluded_pairs=0))
        self.assertEqual(result["paired"]["DC"]["exposed_pairs_only"]["excluded_pairs"], 1)
        self.assertEqual(result["paired"]["DC"]["exposed_pairs_only"]["left_only"], 2)
        self.assertEqual(result["mode"], "synthetic_self_test")

    def test_cli_refuses_partial_ledger_without_emitting_a_report(self):
        with TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            plan, ledger = root / "allocation.json", root / "ledger.json"
            plan.write_bytes(self.plan)
            command = [sys.executable, "-B", str(pathlib.Path(__file__).with_name("analyze-authorability.py")),
                       str(plan), str(ledger), "--allocation-sha256", self.sha]
            ledger.write_text(json.dumps(self.ledger), encoding="utf-8")
            good = subprocess.run(command, check=True, capture_output=True, timeout=10)
            self.assertEqual(json.loads(good.stdout)["by_arm"]["D"]["final_pass"], 4)
            self.ledger["outcomes"].pop()
            ledger.write_text(json.dumps(self.ledger), encoding="utf-8")
            bad = subprocess.run(command, capture_output=True, timeout=10)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, b"")
            self.assertIn(b"retain every allocated outcome", bad.stderr)

    def test_recorded_mode_binds_the_configuration_bytes_not_a_ledger_claim(self):
        config = json.dumps(self.configuration()).encode()
        pin = analyzer["digest"](config)
        ledger = dict(self.ledger, mode="recorded_trial_observations", configuration_sha256=pin)
        kwargs = dict(configuration_bytes=config, configuration_pin=pin)
        self.assertEqual(reduction(self.plan, self.sha, ledger, **kwargs)["configuration_sha256"], pin)
        with self.assertRaisesRegex(ValueError, "independently frozen"):
            reduction(self.plan, self.sha, ledger)
        with self.assertRaisesRegex(ValueError, "configuration does not match"):
            reduction(self.plan, self.sha, ledger, **dict(kwargs, configuration_bytes=config + b" "))
        with self.assertRaisesRegex(ValueError, "ledger not bound"):
            reduction(self.plan, self.sha, dict(ledger, configuration_sha256="0" * 64), **kwargs)
        with self.assertRaisesRegex(ValueError, "synthetic ledger"):
            reduction(self.plan, self.sha, dict(self.ledger, configuration_sha256=pin))

    def test_recorded_mode_cli_needs_an_external_pin_and_exact_file(self):
        with TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            plan, ledger, config = (root / name for name in ("plan.json", "ledger.json", "config.json"))
            plan.write_bytes(self.plan)
            config.write_bytes(json.dumps(self.configuration()).encode())
            pin = analyzer["digest"](config.read_bytes())
            ledger.write_text(json.dumps(dict(self.ledger, mode="recorded_trial_observations",
                                              configuration_sha256=pin)), encoding="utf-8")
            command = [sys.executable, "-B", str(pathlib.Path(__file__).with_name("analyze-authorability.py")),
                       str(plan), str(ledger), "--allocation-sha256", self.sha, "--configuration", str(config)]
            good = subprocess.run(command + ["--configuration-sha256", pin],
                                  check=True, capture_output=True, timeout=10)
            self.assertEqual(json.loads(good.stdout)["configuration_sha256"], pin)
            missing = subprocess.run(command, capture_output=True, timeout=10)
            self.assertNotEqual(missing.returncode, 0)
            self.assertEqual(missing.stdout, b"")
            self.assertIn(b"independently frozen", missing.stderr)
            config.write_bytes(config.read_bytes() + b" ")
            changed = subprocess.run(command + ["--configuration-sha256", pin],
                                     capture_output=True, timeout=10)
            self.assertNotEqual(changed.returncode, 0)
            self.assertEqual(changed.stdout, b"")
            self.assertIn(b"configuration does not match", changed.stderr)

    def test_incomplete_or_contradictory_data_are_refused(self):
        for alter in (
            lambda x: x["outcomes"].pop(),
            lambda x: x["outcomes"].__setitem__(0, x["outcomes"][1]),
            lambda x: x["outcomes"][0].update(initial_source_sha256="0" * 64),
            lambda x: x["outcomes"][0].update(final_pass=True, stop_reason="timeout"),
            lambda x: x["outcomes"][0].update(output_tokens=False),
            lambda x: x.update(mode="recorded_trial_observations"),
        ):
            with self.subTest(alter=alter):
                malformed = copy.deepcopy(self.ledger)
                alter(malformed)
                with self.assertRaises(ValueError):
                    reduction(self.plan, self.sha, malformed)
        with self.assertRaisesRegex(ValueError, "frozen pin"):
            reduction(self.plan + b" ", self.sha, self.ledger)


if __name__ == "__main__":
    unittest.main()
