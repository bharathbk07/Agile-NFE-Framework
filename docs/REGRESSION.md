# Continuous regression checks: baseline vs candidate

An absolute threshold alone does not detect degradation. Agile NFE v0.2 adds a separate offline comparison gate for exact raw CSV result labels. It independently evaluates an approved absolute candidate limit and an approved maximum increase from a known baseline. Both must pass; a threshold breach fails even when the other check passes or is blocked.

## Comparability is explicit

Use separate completed, chronological non-overlapping native runs for distinct application revisions, but the same application, environment and workload. Both receipts require the same reviewed context as the comparison policy:

- workload specification SHA-256;
- exact test plan SHA-256;
- environment configuration SHA-256 (reviewed topology/resources/settings, not the revision being compared);
- test dataset or input specification SHA-256;
- runner version and measurement selection (e.g. steady-state window identifier).

Context fingerprints must reflect the actual reviewed inputs. They are supplied by the caller, not recomputed from remote deployments or yet attested; equality does **not** prove similar achieved workload, topology, cache state, noise, user mix or statistical significance. Review generator health and measurement windows. The minimal adapter does not calculate confidence intervals, compare distributed load generators or enforce requested arrival rate. Any scope, producer, context, digest, chronology or completeness mismatch blocks comparison. A v0.1 receipt without comparison context still works for `gate`, but blocks `compare`; collect proper metadata rather than patching old evidence blindly.

The raw JTL rules from [Evidence](EVIDENCE.md) apply. Both runs must independently meet each check's minimum samples. Select the same exact sampler or parent transaction label and avoid mixing categories. Different achieved sample counts remain visible; not an indication by themselves that comparable load was achieved. Same run ID or same raw evidence digest is rejected.

## Policy structure

Illustrative example only: put actual owner-approved limits and reviewed context into a JSON file. The dummy hashes below are placeholders; compute SHA-256 from your reviewed actual specifications, not invented values. Do not use this example as an approved production target.

```json
{
  "schema_version": "1",
  "baseline_scope": {"application":"shop","environment":"staging","revision":"build-1","workload":"peak-v1"},
  "candidate_scope": {"application":"shop","environment":"staging","revision":"build-2","workload":"peak-v1"},
  "comparison_context": {
    "workload_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "test_plan_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "environment_sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
    "data_sha256":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
    "runner_version":"5.6.3",
    "measurement_selection":"steady-state"
  },
  "checks": [
    {"id":"checkout-errors","label":"checkout","metric":"error_rate_pct","mode":"percentage_points","criterion_state":"approved","decision_ref":"reviewed-NFR-example","max_increase":0.1,"candidate_limit":1,"min_samples":100},
    {"id":"checkout-p95","label":"checkout","metric":"p95_ms","mode":"relative_pct","criterion_state":"approved","decision_ref":"reviewed-NFR-example","max_increase":10,"candidate_limit":500,"min_samples":100}
  ]
}
```

Add the exact `comparison_context` object to each run metadata before creating its receipt alongside its raw result. Then:

```sh
nfe receipt --metadata baseline/execution.json --jtl baseline/samples.jtl --output baseline/run.json
nfe receipt --metadata candidate/execution.json --jtl candidate/samples.jtl --output candidate/run.json
nfe compare --policy regression-policy.json --baseline baseline/run.json --candidate candidate/run.json --output-dir regression-report
```

Or use `python -m agile_nfe compare ...` from the toolkit checkout.

## Calculations and decisions

- Error rate (%) = failed native samples / selected samples × 100. Error regression is a **percentage-point** change, candidate − baseline. From 1% to 2% is +1 percentage point, not +1% relative.
- p95 latency = nearest-rank 95th percentile of all selected elapsed samples, including failed samples. Use `absolute_ms` (candidate − baseline) or `relative_pct` ((candidate − baseline) / baseline × 100). Relative change with a zero baseline is undefined: block the regression criterion and use a reviewed absolute delta mode.
- Numeric gate comparisons use exact rational arithmetic for the rate and relative delta. JSON/HTML display can round values; the decision uses the unrounded calculation.
- For proposed/unknown criteria, show the available observation and block the criterion. A sufficiently sampled candidate absolute breach remains a failure even when the baseline is insufficient.
- Result contains each check's baseline/candidate values and counts, delta and unit, both criterion decisions, unselected row counts, exact run fingerprints, policy fingerprint and explicit limits. Output reports are new directories; no overwrite.
- Overall gate: any fail → 1, otherwise any blocked → 2, otherwise all checks pass → 0. No deployment authority.

## Actual native JMeter proof

[Native regression result evidence](native-regression-evidence.json) from stock JMeter 5.6.3 on Apple Silicon. One thread, five requests to the same owned localhost route per revision. The same exact JMX bytes, input and runner are reused; the fixture changes behavior between independently executed runs. All native JMeter processes returned 0.

| Run comparison | Baseline error | Candidate error | Absolute cap (25%) | Change cap (+5 pp) | Gate |
| --- | ---: | ---: | --- | --- | --- |
| Unchanged | 0% | 0% | Pass | Pass | PASS |
| Regression | 0% | 20% | Pass | Fail | FAIL |

These permissive example thresholds only demonstrate the distinction, not a real application's SLA. The comparison catches degradation from the known baseline even though the absolute limit still passes.

```sh
python examples/native_regression_lab.py --jmeter-home /path/to/apache-jmeter-5.6.3 --java /path/to/java --output-dir nfe-regression-demo
```

![Actual regression report captured from native result](media/native-regression-fail.png)

No commercial service, production target, distributed load, or external model was used. The native lab is opt-in; hosted CI exercises local deterministic tests and package/demo without installing JMeter.

## Verification

26 local regression tests passed on Apple Silicon (11 new comparison tests, no skips). Actual stock JMeter version reported 5.6.3; three independent native loopback runs and current comparison report reproduced the expected pass/fail outcomes. Built and installed v0.2 wheel in a disposable virtual environment; the installed command returned 1 on native regression evidence. Updated Mermaid diagram rendered in Chromium. Hosted cross-platform CI is tracked separately.
