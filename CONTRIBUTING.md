# Contributing and distribution status

The framework is publicly readable. A redistribution license and third-party provenance review are still pending maintainer decision; do not assume a permissive open-source license. No PyPI publication or Marketplace listing is claimed.

For review, report exact version, environment, minimal redacted reproduction, expected outcome, observed outcome and failure exit code. Do not attach real credentials, private application source, unredacted result files or target data.

For changes, keep native runner responsibilities separate from evidence evaluation. Add regression tests including fail/blocked cases and run `python -B -m unittest discover -s tests -v` and the isolated demo. A new integration must have a documented authorization boundary, evidence schema, and positive/negative reproducible fixture. Do not silently turn missing evidence into a pass. Do not run the historical pipeline as a test.
