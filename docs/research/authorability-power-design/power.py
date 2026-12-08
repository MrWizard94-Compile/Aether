"""Prospective sensitivity analysis; synthetic draws, no Aether trial input."""
import argparse
import json
import math
import platform
from functools import lru_cache

import numpy as np
from scipy import __version__ as scipy_version
from scipy.stats import beta

SCENARIOS = (
    ("no-effect", 0.00, 0.40, 0.00),
    ("small-positive", 0.05, 0.40, 0.00),
    ("opposite-direction", -0.15, 0.40, 0.00),
    ("design-low-disagreement", 0.15, 0.25, 0.00),
    ("design-moderate-disagreement", 0.15, 0.40, 0.00),
    ("design-high-disagreement", 0.15, 0.60, 0.00),
    ("design-moderate-with-outage", 0.15, 0.40, 0.10),
    ("large-positive", 0.20, 0.40, 0.00),
)
SIZES = (32, 48, 64, 96, 128, 160, 192, 256, 320, 384, 512, 640, 768)
SEED = 3257368
REPLICATES = 40000

@lru_cache(maxsize=None)
def binomial_bounds(n):
    if n < 1:
        raise ValueError("at least one independent task cluster is required")
    # Two marginal exact 97.5% intervals; union bound yields at least 95%
    # simultaneous coverage without requiring the marginals to be independent.
    x = np.arange(n+1)
    lo = np.r_[0.0, beta.ppf(0.0125, x[1:], n-x[1:]+1)]
    hi = np.r_[beta.ppf(0.9875, x[:-1]+1, n-x[:-1]), 1.0]
    lo.flags.writeable = False
    hi.flags.writeable = False
    return lo, hi

def decision(n, wins_1, losses_1, wins_2, losses_2):
    if n < 2 or n % 2:
        raise ValueError("use two equal nonempty blocks of independent clusters")
    vectors = [np.asarray(k) for k in (wins_1, losses_1, wins_2, losses_2)]
    if any(k.dtype.kind != "i" or np.any((k < 0) | (k > n//2)) for k in vectors):
        raise ValueError("invalid cluster counts")
    a, b, c, d = vectors
    if np.any(a+b > n//2) or np.any(c+d > n//2):
        raise ValueError("more discordances than allocated clusters")
    w, l = a+c, b+d
    lo, hi = binomial_bounds(n)
    lower, upper = lo[w]-hi[l], hi[w]-lo[l]
    # 10 percentage points, exact integer comparison, plus positive direction
    # in each preassigned block. Neither wins nor losses omits double failures.
    passes = (10*(w-l) >= n) & (lower > 0) & (a>b) & (c>d)
    return (w-l)/n, lower, upper, passes

def estimate(n, effect, discordance, outage, rng):
    if not 0 <= outage <= 1 or not abs(effect) <= discordance <= 1:
        raise ValueError("incoherent simulated effect")
    win = (1-outage)*(discordance+effect)/2
    loss = (1-outage)*(discordance-effect)/2
    draws = rng.multinomial(n//2, [win, loss, 1-win-loss],
                            size=(2, REPLICATES))
    _, lower, upper, passed = decision(
        n, draws[0,:,0], draws[0,:,1], draws[1,:,0], draws[1,:,1])
    k = int(passed.sum())
    coverage_count = int(((lower <= (win-loss)) & (upper >= (win-loss))).sum())
    # Conservative numerical requirement: lower binomial bound on simulation
    # frequency, not the point estimate alone, must reach the 80% target.
    simulation_lower = float(beta.ppf(0.025, k, REPLICATES-k+1)) if k else 0.0
    return {"clusters":n,"attempts_per_model":2*n,"qualified":k,
            "qualification_probability":k/REPLICATES,
            "qualification_simulation_lower_95":simulation_lower,
            "nominal_interval_covered":coverage_count,
            "worst_case_binomial_mc_se":math.sqrt(0.25/REPLICATES)}

def run():
    entries=[]
    for i,(label,effect,discordance,outage) in enumerate(SCENARIOS):
        rows=[estimate(n,effect,discordance,outage,
              np.random.default_rng(np.random.SeedSequence([SEED,i,n]))) for n in SIZES]
        enough=[r["clusters"] for r in rows if r["qualification_simulation_lower_95"]>=0.8]
        entries.append({"name":label,"effect_if_available":effect,"discordance_if_available":discordance,
                        "paired_outage_probability":outage,
                        "all_allocated_effect":effect*(1-outage),
                        "first_tested_size_meeting_rule":min(enough,default=None),"by_size":rows})
    return {"classification":"synthetic prospective sensitivity only","seed":SEED,
            "replicates_per_scenario_size":REPLICATES,"sizes":SIZES,
            "python":platform.python_version(),"numpy":np.__version__,"scipy":scipy_version,
            "scenarios":entries}

def self_test():
    lo, hi = binomial_bounds(1)
    assert abs(lo[1]-0.0125) < 1e-12 and abs(hi[0]-0.9875) < 1e-12
    assert lo[0] == 0 and hi[1] == 1
    a = decision(128, 35, 3, 32, 1)
    b = decision(128, 3, 35, 1, 32)
    assert bool(a[3]) and not bool(b[3])
    assert np.allclose(a[:3],[-b[0],-b[2],-b[1]])
    assert not bool(decision(128,32,1,3,5)[3])
    # Balanced all-null: interval includes zero, no positive qualification.
    assert decision(64,0,0,0,0)[1] < 0 < decision(64,0,0,0,0)[2]
    assert not bool(decision(64,0,0,0,0)[3])
    for args in ((3,1,0,1,0),(10,6,0,0,0),(10,-1,0,0,0),(10,0.5,0,0,0)):
        try:
            decision(*args)
        except ValueError:
            continue
        raise AssertionError("accepted invalid allocation")
    print("PASS: exact endpoint controls, symmetry, block veto, null and input rejection")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--out",type=argparse.FileType("xb"))
    args = p.parse_args()
    if args.self_test == (args.out is not None):
        p.error("choose exactly one of --self-test and --out")
    if args.self_test:
        self_test()
    else:
        with args.out as f:
            f.write((json.dumps(run(),indent=2,sort_keys=True)+"\n").encode("utf-8"))
