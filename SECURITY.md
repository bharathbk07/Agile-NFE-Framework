# Security and safety

The new core reads explicitly selected local policy, metadata and JTL inputs; it does not execute application-supplied shell commands, open external connectors, send notifications, perform chaos, or deploy. The demo starts only its own loopback HTTP fixture. Run active tools separately with explicit target scope and approval.

Report suspected vulnerabilities privately to the maintainer through GitHub's private vulnerability reporting feature if enabled. If not enabled, use a minimal non-sensitive issue asking for a private contact. Never publish secrets or exploit details.

Historical source is retained for migration, but not supported and must not be executed as-is. Review legacy credentials/references with your own security policy. Fingerprints detect changed bytes, not forged policies, receipt metadata or results. The gate does not establish external trust or authorization.
