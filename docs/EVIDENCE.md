# Evidence and quality policy contract

The v0.1 adapter accepts UTF-8 CSV JTL-compatible **raw, individual** samples with header `timeStamp,elapsed,label,success,responseCode`. It can read real JMeter non-GUI raw CSV when these columns are enabled. The local qualification covers both a synthetic Python HTTP fixture and an actual JMeter 5.6.3 non-GUI loopback run using this format. Other versions/save-service options, distributed runs and production use remain unqualified.

## Policy

Use the same application, environment, revision and workload identifiers as the execution. Each check selects an exact label. Do not merge request and parent-transaction counts or compare different load profiles. Each check has a distinct ID, metric, criterion state, numeric maximum or null, and required sample count. The approved policy must reference an accountable decision (a local text reference, not an authentication mechanism).

```json
{
  "schema_version": "1",
  "scope": {"application":"shop","environment":"staging","revision":"build-1","workload":"approved-profile-1"},
  "checks": [
    {"id":"checkout-errors","label":"checkout","metric":"error_rate_pct","criterion_state":"approved","limit":1,"min_samples":100,"decision_ref":"NFR-123"},
    {"id":"checkout-p95","label":"checkout","metric":"p95_ms","criterion_state":"proposed","limit":500,"min_samples":100}
  ]
}
```

The limits above are **illustrative**, not universal recommendations. With the second criterion proposed, the complete gate cannot pass. The engine measures error rate from the native `success` field (HTTP 200 with a failed business assertion is an error) and p95 using the nearest-rank method across all selected elapsed times, including failures. It does not infer throughput, success of a business journey, or significance of regressions from raw request rows.

## Execution metadata and receipt

Create independently reviewed execution metadata beside the raw native result, for example:

```json
{
  "schema_version": "1",
  "format": "jmeter-csv-raw",
  "producer": "native-jmeter",
  "scope": {"application":"shop","environment":"staging","revision":"build-1","workload":"approved-profile-1"},
  "run_id": "run-001",
  "complete": true,
  "runner_exit_code": 0,
  "window_start_ms": 1798732800000,
  "window_end_ms": 1798732860000,
  "expected_rows": 300
}
```

Declare the actual producer (native JMeter or the local HTTP fixture). Use real execution bounds in Unix epoch milliseconds (start through completion), actual exit code, explicit completion and independently expected total row count. The example values are illustrative. Set JMeter CSV timestamp format to milliseconds and preserve start-timestamp semantics for this adapter. Do not mark partial or interrupted runs complete. Run `receipt` with metadata and the actual raw JTL to validate and fingerprint it; it writes a new sibling JSON receipt with artifact filename and SHA-256. A preexisting receipt can also be evaluated directly. The file digest is not a signed runner attestation and does not prevent someone from supplying fabricated metadata and results together.

Bounds: JSON ≤1 MiB, raw CSV ≤32 MiB, ≤250,000 rows, ≤100 checks. No recursive discovery, shell commands, symlink artifact inputs, arbitrary URLs, embedded files, or external calls. Reject malformed headers/rows, inconsistent sample count, aggregated rows, scope mismatch, nonzero runner exit, out-of-window samples, changed hash or insufficient per-label sample counts. Unselected rows are counted explicitly. Unsupported/ambiguous result formats block rather than produce fabricated data.

## Integrating gates

Your existing CI runner/test framework owns target authorization, test execution, timeout, stop controls, artifact acquisition and metadata. Agile NFE owns only deterministic evaluation and local report generation. Archive original results, policy and receipt plus gate JSON/HTML. Exit 0 allows the *selected criterion check* to continue; exit 1 or 2 should stop release promotion unless your accountable owner uses an explicit audited waiver outside the engine. No automated deployment is implemented.

Do not attach private raw outputs to public issues. Use redacted reports and reviewed labels, avoid putting credentials or personal records into labels or decision references. The HTML report escapes all displayed strings and contains no script or external fetches.

For v0.2 scope-matched comparisons, optional `comparison_context` metadata adds reviewed fingerprints and measurement selection; see [regression](REGRESSION.md). Existing receipts remain valid for absolute gates but cannot qualify comparison without this context.
