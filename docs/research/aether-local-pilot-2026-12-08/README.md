# Aether local authorability pilot, 2026-12-08

**Exploratory local observations, not a general effectiveness or productivity result.** No API spend or external inference. Product development stayed paused.

## Results

Plain editing passed **2/8** and used **1912** total input and output tokens. The Aether semantic arm passed **6/8** and used **3870** tokens. Median end-to-end cold trial times (including process startup and judging where applicable) were **8.320 s** and **14.078 s**. Paired counts: both 0, plain only 2, semantic only 6, neither 0. Eight variants come from two small task families, not eight independently sampled engineering workloads.

All-attempt tokens per verified success were 956 (plain) and 645 (semantic) in this batch. The semantic condition used more tokens and time per attempt. The lower tokens-per-success ratio is descriptive, driven by the additional correct conditional edits, and does not establish a productivity result.

| Task | First arm | Plain text | Aether semantic |
| --- | --- | --- | --- |
| loop-1 | plain | invalid_action; 243 tokens | pass; 424 tokens |
| loop-2 | semantic | pass; 235 tokens | wrong_behavior; 420 tokens |
| loop-4 | plain | pass; 235 tokens | wrong_behavior; 420 tokens |
| branch-1 | plain | invalid_action; 235 tokens | pass; 542 tokens |
| branch-2 | semantic | invalid_action; 244 tokens | pass; 549 tokens |
| branch-4 | plain | invalid_action; 244 tokens | pass; 549 tokens |
| branch-3 | semantic | invalid_action; 237 tokens | pass; 542 tokens |
| loop-3 | semantic | wrong_behavior; 239 tokens | pass; 424 tokens |

- conditional: plain 0/4, semantic 4/4.
- loop-boundary: plain 2/4, semantic 2/4.

## Method

The same pinned Qwen2.5-Coder-3B-Instruct Q4_K_M weights ran on the same Windows CPU with llama.cpp b13075. Both arms got identical numbered Aether source and task instructions. The plain arm returned a line number for a scoped text replacement. The semantic arm got an additional Aether structural view and returned a statement ID for the existing validated edit command. This tests the combined treatment, not the separate contribution of the view, identifier, or writer.

Each attempt used a fresh process and source copy. Both arms had the same paired seed, 4,096 context slots, 128 generated-token cap, one allowed action, and the same inference timeout. The frozen allocation put each arm first twice per family. Actual prompt lengths were different and are counted. No semantic-to-text fallback was permitted.

The scorer received the candidate and the expected behavior, not the model answer or arm label. It compiled and ran the candidate and checked the canonical source against the exact intended edit. Twenty-four authored controls passed their expected dispositions: eight intended edits, eight no-ops, and eight behavior-preserving collateral edits. This is a programmatic judge called by the harness, not an externally installed sealed judge. The expected change is a single integer assignment, not any arbitrary equivalent implementation.

## All attempts and setup failures

1. Offline mechanics, allocation self-test and six reducer tests passed without modeling. Full matched Linux/Rust was not run.
2. Calibration 01: both attempts emitted fenced JSON and were refused. Both responses are retained.
3. Calibration 02 added the same required JSON response schema to both arms. Plain selected line 1 and was refused (293 tokens); semantic selected the correct statement and passed, returning 119 (702 tokens). This is a protocol revision, not a replication.
4. Pilot setup 01 aborted before any model calls because the authored zero-based loop assignment indices 6/9 referred to the previous statements. Pilot 02 corrected the indices to 7/10 before freezing the plan.
5. Pilot 02 includes every allocated attempt. No calibrations are pooled into its result.

## Reproduction and limits

Build the locked CLI from Aether commit 03838058594fd0847b7a2131878922c404bac2fa. Use the exact downloaded Qwen revision f74adce6aa16316c625447af059dbebe4983757c, model SHA-256 724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7, and llama.cpp Windows CPU archive b13075 SHA-256 f4f91398056d28d5259419f683599221972bb3ca5dc062109cccb3e6b003d93b.

    python -B pilot_pair.py --repo <pinned-aether-checkout> --aether <aether.exe> --server <llama-server.exe> --model <pinned.gguf> --out <new-folder>

Pre-observation pilot config SHA-256: c4f4839f80b1b8c971c7a73604ab4248995add759663e67d9ceb9d9ac57cd852.
Pre-observation allocation SHA-256: fe217be41cd99394719dd6dc6034227a4bdd8ce5c2b662de867e23305baeaccb.

The archive keeps prompts, output, usage, timing, and dispositions for every run, plus source, expected outcomes, controls and reproduction scripts. Runtime logs and model response metadata replace only the workstation-specific path prefix; the artifact manifest includes original and published file digests. The logs retain tokenizer and loopback server warnings. The runner binds to 127.0.0.1, bypasses proxies, and closes each process. Do not expose it to a network.

This study tests one small model and two narrow families. It does not measure whole-repository work, prove a productivity boost, estimate a population effect, or compare against modern agents or Rust. A confirmatory run needs withheld tasks, a stronger baseline, and a separate inspection-only arm to localize the effect. Count failures and unequal prompt costs instead of looking only at successful edits.

## Verify the published evidence without running a model

From this directory:

    python -B verify_archive.py .
    python -B test_verify_archive.py

The verifier re-hashes archived bytes and recomputes the paired counts and
usage from recorded dispositions. It does not attest that model execution
occurred or broaden the scope of the result.
