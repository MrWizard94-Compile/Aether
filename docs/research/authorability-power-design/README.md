# Prospective authorability sample-size sensitivity

These are **synthetic design results**. No task outcomes or model calls were
used here. The earlier pilots do not estimate the effect assumed below.

The unit is one independent task cluster, represented by one preselected
task and paired results from the same model. Extra variants and seeds do
not increase the sample size. The simulation uses two disjoint, equal blocks
and retains double failures in the denominator. The difference in success
rates is (semantic-only wins minus text-only wins) / all assigned clusters.
Subtracting simultaneous exact binomial bounds on those two marginal
rates gives a conservative 95% interval. Qualification requires at least
10 percentage points observed, an interval entirely above zero, and a
positive point estimate in each block. This calculation does not freeze
the family-level regression threshold.

Each scenario was run 40,000 times per sample size. The reported sample is
the first tested grid value for which the lower 95% binomial bound on the
simulated qualification probability was at least 80%. It is not an exact
minimum or evidence that any assumed effect exists.

| Assumed effect when available | Paired disagreement | Double-failure outage | Clusters | Trials per model |
| --- | ---: | ---: | ---: | ---: |
| +15 percentage points | 25% | 0% | 192 | 384 |
| +15 percentage points | 40% | 0% | 256 | 512 |
| +15 percentage points | 60% | 0% | 384 | 768 |
| +15 percentage points | 40% | 10% | 320 | 640 |
| +20 percentage points | 40% | 0% | 160 | 320 |

Null, small-positive (+5 points), and opposite-direction scenarios did not
meet the 80% design threshold at any tested size. This does not promise
that a finite experiment can never make a false claim. All simulated sizes
and outcomes are in the accompanying JSON.

Common outages here cause two failures. Asymmetric outages and dependence
between nominally distinct task clusters are not simulated. The precision
calculation assumes independently and identically sampled task clusters
from the target mix. It is not valid for an arbitrary set of related tasks
or fixed unequal family weights without a new analysis. The study still
needs real disjoint tasks, a bounded runner and elapsed-time pilot, a
workload sampling plan, and analysis for any stratification or divergence
from those assumptions. If sample size is infeasible, scope the claim down
or report preliminary results rather than relabeling variants as tasks.

From this directory, using the Python/NumPy/SciPy versions in the receipt:

    python -B power.py --self-test
    python -B power.py --out new-synthetic-power.json

The simulator loads no trial data or credentials and uses no model or
network. See the [prospective claim gates](../AUTHORABILITY-CLAIM-GATES.md).

## Independent deterministic cross-check

`node verify-power.mjs --self-test` checks the exact single-count
endpoints, an exhaustive small assignment space, and the null decision.
`node verify-power.mjs` reproduces [enumerated-power.json](enumerated-power.json)
using only JavaScript arithmetic, without Monte Carlo or study data. It
enumerates both equal blocks, inverts binomial tails for the same marginal
confidence bounds, and sums the probability for outcomes that qualify.
The receipt reports the bound on probability omitted by pruning very
small terms, not a certified bound on floating-point rounding.

Across ten shared rows, the enumerated probabilities differ from the
40,000-draw estimates by at most 0.34 percentage points. At fixed equal
cells, selected design sensitivities are:

| Assumptions | Independent clusters per model | Two attempts per cluster | Qualification probability |
| --- | ---: | ---: | ---: |
| +15 points, 40% paired disagreement, no outage | 240 | 480 | 78.84% |
| Same, with 256 clusters | 256 | 512 | 82.34% |
| +15 points, 40% disagreement, 10% shared outage | 288 | 576 | 81.80% |
| +15 points, 60% disagreement, no outage | 336 | 672 | 80.30% |

These are selected grid points, not certified minima or frozen sample
sizes. Values near 80% are not robust to a misspecified workload. A
higher discordance rate or shared outages can materially increase the
required budget; asymmetric outages and cluster dependence are still
outside this design. None of these computations admits tasks, runs a
model, or supports a claim that Aether improves effectiveness.
