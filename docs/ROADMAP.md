# Roadmap and evidence-first product direction

## Audit of the original implementation

The baseline 97272ae (January 2025) was a single Jenkins pipeline with hardcoded Mac and Wordsmith configuration. Offline audit reproduced:
- Ordinary hostname: converter returned success and, after ignoring one leading whitespace byte, produced zero HTTP samplers. A parameterized hostname produced one sampler, but the XML declaration still had leading whitespace. A header with an ampersand produced invalid XML with exit 0.
- Empty statistics report: error reported but exit 0 and unchanged template. Raw markup was not escaped.
- Static review found ignored accessibility failures, no explicit Sonar quality gate, no NFR threshold evaluation of JMeter results, default enabled chaos/notifications, unvalidated shell path deletion, unbounded AI source directory transfer and randomly simulated power/temperature/idle time.

No remote integration or production pipeline was executed. These problems motivate replacement, not claims that all legacy features are now fixed. Legacy source is preserved and disconnected from the default execution path.

## Milestones

1. **v0.1 foundation (candidate):** schema-validated local policy, receipt binding, exact raw JTL label evaluation, explicit pass/fail/blocked statuses, self-contained report, actual loopback demo, unit tests and hosted OS CI. No external targets or runtime dependency. Local native JMeter 5.6.3 pass/fail fixture also qualified.
2. **v0.2 regression (candidate):** matched-context baseline and candidate evidence, absolute and delta gates, real three-run JMeter fixture. Next extend native qualification to additional versions and parent transaction coverage; validated adapter metadata, legacy converter repair or reuse existing JMeter MCP importer; compare equivalent workloads, native baseline and regression checks. Add existing CI adapters rather than invent runners.
3. **v0.3 richer NFE (candidate):** native k6 JSON-point gate, evidence-based email drafts and optional Datadog v2 export observation. Next Lighthouse CI budgets, accessibility findings with explicit human review, static quality gate, telemetry correlation, resilience recovery and rollback evidence. Default no active load/chaos/publishing.
4. **v0.4 adoption:** OS-qualified downloadable wheel/release, stable configuration examples, reusable GitHub Action/Jenkins/GitLab/Azure examples with real qualification, versioned docs, sample application, public demo report/video. Establish license and third-party provenance before distribution as open source. PyPI publication and marketplace submissions separately verified.
5. **v0.5 intelligent evidence:** reuse Enterprise QA knowledge and JMeter MCP, draft missing NFRs, compare exact known scope and correlate validated telemetry. Optional AI only on explicitly approved redacted evidence; no automatic gate override. For sustainability, label resource observations honestly and use measured energy/carbon data or documented estimation, not randomness.

## Reference tools

- [Apache JMeter](https://jmeter.apache.org/) native runner and result formats.
- [Grafana k6 thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/) and [Lighthouse CI](https://github.com/GoogleChrome/lighthouse-ci) demonstrate measurable gate patterns; avoid reimplementing their native capabilities.
- [Green Software Foundation Software Carbon Intensity specification](https://sci.greensoftware.foundation/) for scope, energy, carbon and functional units.
- [Enterprise QA](https://github.com/bharathbk07/enterprise-qa) and [JMeter MCP](https://github.com/bharathbk07/jmeter-mcp) are complementary projects maintained by Bharath; current integration is a roadmap objective, not tested interoperability.

The project has no demonstrated partnership or endorsement by these tools.
