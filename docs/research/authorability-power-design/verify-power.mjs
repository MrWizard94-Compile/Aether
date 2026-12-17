// Independent deterministic check of the published prospective design.
// No stochastic sampling, study inputs, credentials, or network.
const ALPHA = 0.0125;
const CUTOFF = 1e-15;

// Compute a binomial tail relative to the mass at its mode. This avoids
// underflow from starting at P(X=0) or P(X=n) near the opposite endpoint.
function tail(p, n, k, atLeast) {
  const mode = Math.floor((n + 1) * p);
  const inside = (j) => atLeast ? j >= k : j <= k;
  let total = 1;
  let selected = Number(inside(mode));
  let term = 1;
  for (let j = mode; j > 0; --j) {
    term *= (j / (n - j + 1)) * ((1 - p) / p);
    total += term;
    if (inside(j - 1)) selected += term;
  }
  term = 1;
  for (let j = mode; j < n; ++j) {
    term *= ((n - j) / (j + 1)) * (p / (1 - p));
    total += term;
    if (inside(j + 1)) selected += term;
  }
  return selected / total;
}

function bound(n, k, upper) {
  if (upper && k === n) return 1;
  if (!upper && k === 0) return 0;
  let left = 0;
  let right = 1;
  for (let i = 0; i < 47; ++i) {
    const mid = (left + right) / 2;
    const probability = tail(mid, n, k, !upper);
    if (upper ? probability > ALPHA : probability < ALPHA) left = mid;
    else right = mid;
  }
  return (left + right) / 2;
}

function thresholds(n) {
  const lo = Array.from({length: n + 1}, (_, k) => bound(n, k, false));
  const hi = Array.from({length: n + 1}, (_, k) => bound(n, k, true));
  return lo.map((x, w) => {
    let last = -1;
    for (let l = 0; l <= n && 10 * (w - l) >= n && x > hi[l]; ++l) last = l;
    return last;
  });
}

function enumerate(n, effect, disagreement, outage) {
  const m = n / 2;
  const win = (1 - outage) * (disagreement + effect) / 2;
  const loss = (1 - outage) * (disagreement - effect) / 2;
  const tie = 1 - win - loss;
  if (!Number.isInteger(m) || m < 1 || m > 192 ||
      ![win, loss, tie].every(p => p > 0 && p < 1) || !(outage >= 0 && outage < 1)) {
    throw new Error("expected two equal blocks and three positive outcome probabilities");
  }
  const logFactorial = [0];
  for (let i = 1; i <= m; ++i) logFactorial[i] = logFactorial[i - 1] + Math.log(i);
  const [logWin, logLoss, logTie] = [win, loss, tie].map(Math.log);
  const rows = [];
  let omitted = 0;
  let mass = 0;
  for (let w = 0; w <= m; ++w) {
    for (let l = 0; l <= m - w; ++l) {
      const t = m - w - l;
      const probability = Math.exp(logFactorial[m] - logFactorial[w] -
        logFactorial[l] - logFactorial[t] + w * logWin + l * logLoss + t * logTie);
      mass += probability;
      if (w <= l) continue;  // The per-block veto is part of the decision.
      if (probability < CUTOFF) omitted += probability;
      else rows.push([w, l, probability]);
    }
  }
  if (Math.abs(mass - 1) > 1e-10) throw new Error("multinomial failed normalization");
  const maxLoss = thresholds(n);
  let total = 0;
  let correction = 0;
  for (let i = 0; i < rows.length; ++i) {
    const [w, l, p] = rows[i];
    for (let j = 0; j <= i; ++j) {
      const [otherWin, otherLoss, q] = rows[j];
      if (l + otherLoss > maxLoss[w + otherWin]) continue;
      const term = p * q * (i === j ? 1 : 2) - correction;
      const next = total + term;
      correction = (next - total) - term;
      total = next;
    }
  }
  return {
    clusters: n,
    attempts_per_model: 2 * n,
    qualification_probability: Number(total.toFixed(10)),
    omitted_probability_upper_bound: 2 * omitted
  };
}

const scenarios = [
  ["design-moderate-disagreement", 0.15, 0.40, 0, [128, 160, 192, 208, 224, 240, 256]],
  ["design-moderate-with-outage", 0.15, 0.40, 0.10, [256, 272, 288, 304, 320]],
  ["design-high-disagreement", 0.15, 0.60, 0, [320, 336, 352, 384]],
  ["no-effect", 0, 0.40, 0, [192, 224, 256]]
];

function selfTest() {
  const check = (yes, message) => { if (!yes) throw new Error(message); };
  check(Math.abs(bound(1, 1, false) - ALPHA) < 1e-12, "one-win lower bound");
  check(Math.abs(bound(1, 0, true) - (1 - ALPHA)) < 1e-12, "one-loss upper bound");
  const n = 12;
  const seq = Array.from({length: 3 ** 6}, (_, i) => {
    let w = 0;
    let l = 0;
    for (let j = 0; j < 6; ++j, i = Math.floor(i / 3)) {
      w += Number(i % 3 === 0);
      l += Number(i % 3 === 1);
    }
    return [w, l, 0.55 ** w * 0.10 ** l * 0.35 ** (6 - w - l)];
  });
  const maxLoss = thresholds(n);
  let probability = 0;
  for (const [w, l, p] of seq) {
    for (const [c, d, q] of seq) {
      if (w > l && c > d && l + d <= maxLoss[w + c]) probability += p * q;
    }
  }
  check(Math.abs(enumerate(n, .45, .65, 0).qualification_probability - probability) < 1e-9,
    "grouped enumeration disagreed with all 3^12 assignments");
  check(thresholds(64)[0] === -1, "all equal outcomes must not qualify");
  check(enumerate(64, 0, .4, 0).qualification_probability < .01, "null control");
  console.log("PASS: endpoints, sequence enumeration, all-equal refusal, null control");
}

if (process.argv.length === 3 && process.argv[2] === "--self-test") {
  selfTest();
} else if (process.argv.length === 2) {
  console.log(JSON.stringify({
    classification: "synthetic prospective sensitivity only; not a study registration",
    scenarios: scenarios.map(([name, effect, disagreement, outage, sizes]) => ({
      name,
      effect_if_available: effect,
      disagreement_if_available: disagreement,
      paired_outage_probability: outage,
      by_size: sizes.map(n => enumerate(n, effect, disagreement, outage))
    }))
  }, null, 2));
} else {
  console.error("Usage: node verify-power.mjs [--self-test]");
  process.exitCode = 2;
}
