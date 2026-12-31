# Datadog: optional modern telemetry, not a gate dependency

The historical pipeline injected Datadog configuration into generated JMX and assumed a particular agent, report path and setup. That wiring is unsupported; no live tenant verification has been performed. Datadog itself still documents its [JMeter Backend Listener integration](https://docs.datadoghq.com/integrations/jmeter/) and [current v2 timeseries API](https://docs.datadoghq.com/api/latest/metrics/query-timeseries-data-across-multiple-products/). You do not need Datadog to execute NFE gates.

## Recommended flow

- Use native JMeter or k6 locally with approved load profiles. Keep native result evidence independent of optional telemetry.
- For an explicitly authorized Datadog tenant, install/configure the official supported listener/provider outside this framework. Use its correct regional site, secret management and organization permissions. Do not write API credentials into generated JMX, reports, source control or email. Verify actual delivery during a local test and correlate by a unique `test_run_id` plus environment/build and exact time window. Never assume the listener works because a screenshot exists.
- For read-only telemetry, the provider's [v2 query timeseries API](https://docs.datadoghq.com/api/latest/metrics/query-timeseries-data-across-multiple-products/) is the modern path. Query under scoped permission with the [official credential workflow](https://docs.datadoghq.com/api/latest/authentication/), not from a public client-side page. Select one metric query grouped by `test_run_id` and any explicitly required service tags; select a reviewed interval aligned to the test window. Store a reviewed/redacted exact query and response JSON locally.
- Review telemetry separately from the raw load gate: no synthetic p95 from aggregated point averages, no missing-point zero-fill, no assumed causal diagnosis.

## Offline v2 export review

```sh
nfe datadog-review --metadata telemetry/review.json --query telemetry/query.json --response telemetry/response.json
```

The metadata binds query/response file SHA-256, application/environment/revision/workload, run ID, exact expected time window and interval, first point, count, exact series group tags, primary unit name and scale. Requires exactly one metrics query, no arbitrary formula transformations or limits, one exact grouped response series and every planned grid point within the window. Null values or mismatched tags, digests, units and rollup intervals block. Valid review provides minimum, average and maximum of the returned rollup points in the declared unit with status observed, not a release decision. No automatic units conversion, external requests, credentials or transmission are implemented. An actual rollup may differ from the requested interval; review and revise the scope rather than hide the difference.

```sh
python examples/datadog_mock_lab.py --output-dir dd-mock-demo
```

The example creates synthetic documented v2-shaped data and complete/missing-point cases, with matching metadata; use its files to understand the exact shape. [Mock verification](datadog-mock-evidence.json): complete 25/50/75 values yield average 50 and max 75; missing point returns blocked instead of zero. This verifies local parser behavior only, not actual Datadog authentication, schema variants, metric availability or compatibility with any real tenant. Other observability providers can use separate reviewed adapters without changing the local gate.

**Legacy note:** old Datadog HTML templates and plugin wiring are retained for provenance only and are not used or modified by the new framework. Native collection or live query integrations require explicit qualification against the user's approved tenant.
