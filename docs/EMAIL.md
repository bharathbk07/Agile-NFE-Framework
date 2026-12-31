# Stakeholder release-review email

The old success/failure email templates in the original Jenkins workflow are historical references. The new active template is a single evidence-driven, locally generated email with three distinct status states: pass, fail and blocked. It has a decision-focused headline, scope, check outcome counts, prioritized breaches/unknowns, observed values and limits, selected evidence fingerprint, recommended next action and compact evidence limitations.

```sh
nfe email --report nfe-output/failing/report/gate.json --output-dir review-email
```

It accepts an absolute JMeter or k6 report a regression comparison JSON, or a pipeline summary JSON. It refuses inconsistent check states, release-authorization claims, malformed input and existing output folders. The exact selected report bytes are fingerprinted. This is a local draft, not independent attestation of facts.

Files: `subject.txt`, `email.txt`, `email.html` and multipart `email.eml`. The EML has no From, To, Cc or Bcc. All displayed data is escaped. No external scripts, tracking pixels, image hosts, mail server, SMTP or connector are used. At most twelve decision-driving checks are shown (fail then blocked then pass); further checks are counted and the full source report should be reviewed. Use only approved redacted scope and labels. Review recipients and attachments before any separately authorized send.

![Actual generated failing k6 gate email draft](media/email-fail.png)

![Actual generated blocked k6 gate email draft](media/email-blocked.png)

These are actual Chromium renders of local HTML drafts generated from real isolated k6 results; no emails were sent. Email client-specific rendering across Outlook/Gmail/mobile has not yet been qualified.
