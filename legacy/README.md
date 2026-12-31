# Original pipeline (historical reference)

The previous project was a machine-specific Jenkins integration demonstration. Its configuration, converter, report generation, AI and sustainability historical helpers remain visible for migration and attribution; the new core **does not import or execute any of them**.

- [Historical documentation](README-original.md), [pipeline source](Jenkinsfile.reference), [config reference](configfile.yml.reference).
- The reference pipeline used hardcoded machine/environment details, swallowed some failures, performed remote effects and lacked deterministic quality gates. Its simulated metrics were not measured energy. Do not run those files as-is. Flags in the reference config have been switched off, but the legacy pipeline also contained unconditional effects; disabling flags alone is not sufficient.
- The original Python helpers remain at their historical paths. They are unsupported pending replacement or independently tested repairs. The native JMeter integration should consume validated result artifacts, not depend on the legacy Postman converter.
- New root Jenkinsfile is an isolated qualification pipeline, not an application deployment pipeline.

See the original repository commit for exact historical material. No API credentials, external targets, commercial accounts, notifications, chaos or deployment are required by the new framework.
