# Agile NFE continuous delivery pipeline

## Product plan: keep the original concept, improve the execution

The project is not primarily a dashboard or a collection of integrations. Its purpose is to make non-functional engineering a continuous part of delivery from intake through post-release learning. Existing CI and native tools own active execution; this toolkit supplies a shared result contract, dependency management, reproducible gates and communication.

```mermaid
flowchart TB
  A["Application intake: critical journeys, volume, NFRs, risks"] --> B["Draft/approve environment, workload, limits, stop controls"]
  B --> C["CI build and deploy to approved isolated environment"]
  C --> D["Preflight: readiness, smoke, test data"]
  D --> E["Selected existing native checks"]
  E --> J["JMeter / k6 result artifacts"]
  E --> F["Planned: static code, API/UI, accessibility and resilience adapters"]
  J --> G["Scoped evidence coordinator"]
  F -.-> G
  T["Optional Datadog or other approved telemetry"] --> G
  G --> K["Threshold + comparable baseline gates"]
  K --> L{"Pass / fail / blocked"}
  L --> R["Archive raw verified evidence, stage reports, risks"]
  R --> M["Local stakeholder email draft"]
  R --> H["Accountable release/rollback decision"]
  H --> A
```

### Recommended run tracks

- **Pull request:** fast, deterministic build/unit/smoke checks and small scoped functional/NFE checks where approved. No heavy load or chaos by default.
- **Nightly/regression:** existing preproduction test plan, fixed measurement windows, workload and data; compare against a qualified baseline; retain failure histories.
- **Release rehearsal:** explicit NFRs and workload forecast, permission, target limits, environment readiness, telemetry and stop controls. Optional load/capacity/resilience/accessibility/security extensions are separate stages. Owner reviews unmet criteria, rollback readiness and unverified areas.
- **Shift-right:** use authorized read-only production telemetry and synthetic availability monitoring; do not silently start chaos or load in production. Feed observed evidence back into the next intake.

### v0.3 implementation

The executable pipeline coordinator does **offline evidence orchestration**, not arbitrary command execution, deployment, or target testing. CI owns build/deploy/cleanup, runner process timeouts, authorization and raw evidence acquisition; the native examples operate only on owned loopback fixtures. Stage types currently supported:

| Stage kind | Evidence and decision |
| --- | --- |
| review | Caller-reviewed preflight/smoke/static/etc. status with exact scope, decision reference and SHA-256 of selected local artifact; not independent attestation |
| jmeter-gate | Native JTL-compatible absolute gate |
| k6-gate | Exact raw HTTP point gate |
| regression | Scoped matched baseline/candidate JMeter CSV gate |
| datadog-review | Optional offline telemetry observation; cannot satisfy a required quality gate |

A profile is an ordered list of at most 40 stages. Dependencies must point to earlier stages, required stages cannot be disabled, at least one required native evidence gate must be enabled. Disabled optional stages are explicitly skipped; enabled failures and blockers affect the overall result. Independent stages continue even when one fails, but dependent stages block. No automatic promotion, waiver, retry, cleanup deletion, remote calls or message send. The pipeline always writes a new isolated evidence folder and optionally creates a recipient-free email draft.

## Start with an actual pipeline demo

```sh
python -m agile_nfe pipeline-demo --output-dir nfe-pipeline-output
```

This creates the actual local HTTP fixture and its JTL-compatible data, then generates and runs a selected profile. Observed behavior: smoke evidence passes; performance gate fails; an independent insufficient-evidence check blocks; the dependent retest blocks; optional telemetry is skipped. The demonstration itself succeeds when the expected outcomes are observed, including overall FAIL. Open `nfe-pipeline-output/pipeline/summary/gate.html` and `nfe-pipeline-output/pipeline/email/email.html`.

![Actual orchestrated pipeline report](media/pipeline-result.png)

[Actual demonstration evidence](pipeline-evidence.json). This is a real local sequential fixture, not a native load test, production deployment or end-to-end external integration.

## Adapt to a CI environment

Use the existing CI build, deployment, smoke and native runner steps, configured according to your approved environment. Save reviewed source data and run metadata to a profile directory. Run explicit safe `pipeline-plan` preview and `pipeline-run` against this evidence.

Example profile (paths relative to the profile's directory):
```json
{
  "schema_version":"1",
  "pipeline_id":"release-demo",
  "scope":{"application":"shop","environment":"staging","revision":"build-1","workload":"profile-1"},
  "email_draft":true,
  "stages":[
    {"id":"preflight","kind":"review","enabled":true,"required":true,"depends_on":[],"record":"preflight.json"},
    {"id":"performance","kind":"jmeter-gate","enabled":true,"required":true,"depends_on":["preflight"],"policy":"policy.json","receipt":"run.json"},
    {"id":"optional-telemetry","kind":"datadog-review","enabled":false,"required":false,"depends_on":[]}
  ]
}
```

The reviewed preflight record can be created by an existing CI job or accountable owner using actual artifact evidence:
```json
{
  "schema_version":"1",
  "scope":{"application":"shop","environment":"staging","revision":"build-1","workload":"profile-1"},
  "status":"pass",
  "criterion_state":"approved",
  "decision_ref":"actual-reviewed-smoke-reference",
  "artifact":"smoke-native-result.json",
  "sha256":"REPLACE_WITH_ACTUAL_SHA256"
}
```

Never use placeholder digests or approved status before meeting the actual criterion. A stage record remains caller-reviewed evidence, not cryptographically signed attestation. A required stage with missing evidence blocks. Each native gate uses its own reviewed policy/receipt pair and exact scope.

```sh
nfe pipeline-plan --profile pipeline.json
nfe pipeline-run --profile pipeline.json --output-dir pipeline-report
```

The `pipeline-run` exit code is 0/pass, 1/fail, 2/blocked. Preserve that status in CI and archive the whole report folder even on failure. The root GitHub Actions and Jenkins files qualify the self-contained framework; they do not deploy an application. Real CI adapters should build on these native result and dependency contracts rather than hardcoding one user's environment.

## Planned next increments

1. Add qualified adapters for sandbox deployment/readiness and native runner initiation with explicit approved target/bounds and independently captured provenance. Avoid arbitrary shell commands in profiles.
2. Add reusable CI templates (GitHub Actions, Jenkins, GitLab CI, Azure DevOps), required check enforcement and failure-retaining artifact publication.
3. Add Lighthouse CI budgets, Pa11y/axe evidence, static analysis, resilience run/restore and data checks; each gets explicit adapter tests including intentionally failing and blocked results.
4. Add telemetry timelines, approved NFR decisions and baseline comparability checks. Optional AI must explain sourced evidence; deterministic criteria decide gates.
5. Improve adoption: reproducible demo, docs and versioned interfaces, distribution after license/provenance review.

The framework sits alongside [Enterprise QA](https://github.com/bharathbk07/enterprise-qa) for discovery and test intent, [JMeter MCP](https://github.com/bharathbk07/jmeter-mcp) for native plan and execution, and existing CI and observability tooling. No fully qualified automated integration between these projects is claimed.

## Verification

Apple Silicon local qualification: 49 regression tests passed (no skips), including actual owned-loopback pipeline, phase selection/dependencies, native k6 point validation, synthetic Datadog v2 response parser and no-send EML drafts. Native k6 2.1.0 produced 11 actual requests and pass/fail/blocked results; Datadog evidence is synthetic only. A v0.3 wheel was built and installed in a disposable virtual environment, and the installed pipeline CLI produced all expected outcomes. Chromium rendered the README and pipeline Mermaid diagrams and actual pipeline/email screenshots. Hosted OS CI is tracked separately.
