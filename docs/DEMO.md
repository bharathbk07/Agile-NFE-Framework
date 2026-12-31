# Actual local demo evidence

Use `python -m agile_nfe demo --output-dir nfe-output` in a clean folder. The demo starts its own localhost server and sends eleven actual sequential HTTP requests, writes raw JTL-compatible CSV, validates receipts, and renders pass, fail and blocked reports. It uses an illustrative synthetic zero-error criterion, not a real customer's approved NFR.

- [Structured result summary](demo-evidence.json)
- The actual regression suite checks CLI exit codes 0/1/2 for the corresponding evidence, not just printed strings.
- Fresh reports are separate and no previous run directories are overwritten.

## Passing: 5 of 5 responses successful, 0% error rate

![Actual passing report](media/gate-passing.png)

## Failing: 1 of 5 responses failed, 20% error rate

![Actual threshold failure report](media/gate-failing.png)

## Blocked: 1 sample instead of the required 5

![Actual insufficient evidence report](media/gate-insufficient.png)

The three report screenshots were captured from the actual generated HTML in Chromium on Apple Silicon. The demonstration is not a native JMeter execution, load test, real business transaction, production readiness assessment or external AI workflow. The core's producer field distinguishes this fixture from caller-declared native JMeter metadata. No external target, live credential, chaos experiment or notification was used.

## Native JMeter qualification

An additional opt-in [native JMeter lab](../examples/native_jmeter_lab.py) ran stock JMeter 5.6.3 with JDK 21 on Apple Silicon in non-GUI mode, one virtual user and five loopback requests per case. The fixture counted all ten requests independently. Native JMeter exited 0 for both runs; the NFE gate independently returned 0 for the five successful requests and 1 for the run with one failed request (20% errors). This demonstrates the false-green pipeline problem and the new gate's correction.

```sh
python examples/native_jmeter_lab.py --jmeter-home /path/to/apache-jmeter-5.6.3 --java /path/to/java --output-dir nfe-native-output
```

[Actual native summary](native-jmeter-evidence.json). This opt-in fixture does not attach to an existing GUI, use any real target, or run load. Other JMeter versions, distributed execution, and running the optional fixture on Windows/Linux remain unverified.

## Local packaging and verification

On Apple Silicon, Python 3.15.3: **15 regression tests passed, no skips**. Built a pure Python wheel and installed it into a fresh temporary virtual environment. From outside the checkout, the installed `nfe --version` returned 0.1.0, `nfe doctor` succeeded, and `nfe demo` produced all three expected outcomes. The detailed README Mermaid architecture was parsed and rendered in Chromium. No PyPI or external release was published. Hosted Windows/Linux/macOS checks are tracked separately.
