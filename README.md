# Agile NFE Framework

**Make non-functional engineering a continuous delivery pipeline, not a collection of reports.**

Agile NFE is a portable, offline-first continuous quality engineering and evidence coordinator. It sits alongside existing testing, CI and observability tools, rather than replacing them. The implementation validates exact-scope raw JMeter CSV/JTL-compatible result evidence, evaluates approved latency and error-rate criteria, compares scope-matched baseline and candidate revisions, and produces deterministic JSON and HTML decisions. **A green exit code from a runner alone is not a passing gate.**

[Pipeline plan and coordinator](docs/PIPELINE.md) · [Quickstart](#ten-minute-quickstart) · [Actual demo](docs/DEMO.md) · [Regression gates](docs/REGRESSION.md) · [k6](docs/K6.md) · [Email drafts](docs/EMAIL.md) · [Datadog review](docs/DATADOG.md) · [Evidence contract](docs/EVIDENCE.md) · [Roadmap](docs/ROADMAP.md) · [Historical project](legacy/README.md)

## Architecture and direction

```mermaid
flowchart TB
  A["Application / build / environment"] --> P["Reviewed NFR policy and workload"]
  subgraph Existing["Existing engineering tools · outside the gate core"]
    R["Native JMeter or k6"]
    T["Planned: Lighthouse CI, accessibility, static analysis"]
  end
  A --> R
  R --> J["Raw JTL or k6 JSON points + execution metadata"]
  J --> V["Receipt validation<br/>scope, window, completeness, row count, SHA-256"]
  P --> CO["Pipeline coordinator<br/>required/optional stages and dependencies"]
  CO --> G["Deterministic policy evaluator"]
  V --> G
  V --> C["Optional baseline comparison<br/>independent runs + matching context"]
  P --> C
  C --> S
  G --> S{"Required checks assessed?"}
  S -->|Pass| OK["PASS · exit 0"]
  S -->|Threshold breach| F["FAIL · exit 1"]
  S -->|Missing / insufficient / unknown| B["BLOCKED · exit 2"]
  OK --> H["JSON + portable HTML evidence"]
  F --> H
  B --> H
  H --> MAIL["Local stakeholder email draft"]
  H --> CI["Caller-controlled CI gate and accountable review"]
  DD["Optional supplied Datadog v2 export"] --> OBS["Offline scoped telemetry review"]
  OBS --> CI
  T -.-> FUT["Future explicit adapters"]
  FUT -.-> V
  H -.-> AI["Future optional redacted AI explanation<br/>No gate or deployment authority"]
```

The solid paths are implemented in v0.3: pipeline evidence selection and dependency orchestration, JMeter CSV/JTL and k6 raw HTTP quality gates, JMeter-only matched baseline comparison, optional offline Datadog v2 export review and local email draft generation. The Datadog review has synthetic parser qualification only. Dashed paths are planned, not qualified. No server, account, API token, commercial license or model call is needed to run the current demonstration.

## Continuous pipeline plan

Intake → reviewed NFRs and scope → existing CI build/deploy → preflight/smoke evidence → authorized native results → telemetry and baseline checks → quality decision → archived evidence and local email draft. Read the [full pipeline plan, actual orchestrated demo and configuration](docs/PIPELINE.md). The coordinator evaluates scoped evidence; the existing CI owner remains responsible for active deployment, test authorization and execution.

## Ten-minute quickstart

Python 3.11+; the core has no third-party runtime dependencies. Clone this toolkit (the application being tested does not need a Git repository), then run:

```sh
git clone https://github.com/bharathbk07/Agile-NFE-Framework.git
cd Agile-NFE-Framework
python -m agile_nfe doctor
python -m agile_nfe demo --output-dir nfe-output
```

Use `python3` instead of `python` if needed. The demo creates a new output directory, starts an isolated localhost fixture, sends eleven sequential HTTP requests, closes it, and compares three result sets. It does not contact your application or run a load test.

- **Passing:** five successful requests, 0% errors, exit 0.
- **Failing:** one of five requests returns HTTP 503, 20% errors, exit 1.
- **Blocked:** only one result available when five are required, exit 2.

Open `nfe-output/failing/report/gate.html` to see the actual failed check. The demo itself exits 0 only if all expected outcomes are produced, including the deliberately failing and blocked cases. To make CI fail on a real gate, run `gate` (not `demo`).

```sh
python -m agile_nfe gate --policy nfe-output/policy.json --receipt nfe-output/failing/run.json
```

This deliberately exits 1. No credentials, real target, or external notification involved.

**Actual native JMeter qualification:** JMeter 5.6.3 exited 0 for both a passing and a failing isolated test. The new gate correctly returned 1 when one of five requests failed (20%). [Native evidence and how to reproduce](docs/DEMO.md#native-jmeter-qualification).

## Use your own evidence

```sh
python -m agile_nfe init --output-dir my-policy
python -m agile_nfe plan --policy my-policy/policy.json
python -m agile_nfe receipt --metadata results/execution.json --jtl results/samples.jtl --output results/run.json
python -m agile_nfe gate --policy my-policy/policy.json --receipt results/run.json --output-dir gate-report
```

Edit the draft policy with actual application/environment/build/workload labels, exact sampler or parent transaction labels, minimum sample counts and **approved** limits. Draft/unknown targets block; there is no universal NFR. Provide independently reviewed execution metadata (actual time window, exit result, completion and expected row count; see [evidence contract](docs/EVIDENCE.md)). The receipt binds selected file bytes to the declared scope, not authenticity of its caller-supplied metadata. No hidden execution, auto-import or external access.

| Result | Meaning | Exit |
| --- | --- | --- |
| PASS | Every selected approved check is measured and within its limit | 0 |
| FAIL | At least one approved check exceeds its limit (other gaps stay visible) | 1 |
| BLOCKED | Missing, invalid, stale/mismatched or insufficient evidence, or unapproved criterion | 2 |

This gate does not by itself approve a release or certify that all NFRs are covered.

## Baseline regression gates

A candidate may meet its absolute NFR but regress sharply against a qualified baseline. Use the new `nfe compare` command with two independently completed receipts and the same reviewed workload, test plan, environment, dataset, runner and measurement selection. [Regression guide and actual native proof](docs/REGRESSION.md).

Actual native example: baseline 0% errors, candidate 20%. The illustrative 25% absolute cap passes, but the +5 percentage-point regression cap fails. Native JMeter exit 0 does not mask this regression.

## Multiple native runners and stakeholder communication

- [Native k6 gate](docs/K6.md): exact HTTP point evidence, error rate and p95; no claim of business-check success or cross-engine equivalence. Actual k6 v2.1.0 loopback demonstration.
- [Datadog review](docs/DATADOG.md): optional offline v2 query/response pair, run-tag and time-grid validation. No live tenant integrations or secrets.
- [Modern stakeholder email](docs/EMAIL.md): local HTML, plain text and recipient-free EML drafts driven by measured PASS/FAIL/BLOCKED outcomes. Nothing is automatically sent.

## Install and CI

The source works directly via `python -m agile_nfe`. For local packaging, `python -m pip install .` in a virtual environment provides the `nfe` CLI. Build dependencies may need network during package installation; runtime is standard-library only. The project is not yet published to PyPI. No open-source redistribution license has been selected; see [contribution status](CONTRIBUTING.md).

The repository includes GitHub Actions cross-platform regression/demo checks and a simple Jenkins qualification example. Actual project gates should run as a separate stage after the existing runner; preserve its raw files and evaluate them with the reviewed policy. Do not ignore nonzero exit codes. The Jenkins example uses an available Python 3 executable on the node, no application deployment.

## Why this project is different

- [Enterprise QA](https://github.com/bharathbk07/enterprise-qa) discovers application knowledge and plans/selects tests.
- [JMeter MCP](https://github.com/bharathbk07/jmeter-mcp) helps author and execute native JMeter workflows.
- Agile NFE evaluates selected NFR evidence at the CI boundary, preserving measured failures and unknowns.

The original 2025 Jenkins prototype is preserved as [historical reference](legacy/README.md), not a supported deployment workflow. Its integrations, old converter, random sustainability metrics and AI output are not used by the new core. See [audit and roadmap](docs/ROADMAP.md) for the phased replacement strategy.

## Verification and contributions

Run `python -B -m unittest discover -s tests -v`. The qualification tests cover both success and failure paths, tampered results, missing/insufficient samples, stale/mismatched scope, unapproved targets, malformed CSV, HTML escaping and an actual localhost demo. See [demo evidence](docs/DEMO.md) for measured scope and limitations.

See [CONTRIBUTING](CONTRIBUTING.md) and [SECURITY](SECURITY.md). The project builds on existing native runners; no claim of partnership or official vendor approval.
