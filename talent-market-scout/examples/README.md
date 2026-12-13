# Phase 4 Examples

Run:

```powershell
python -m examples.phase4_samples
```

These scenarios use synthetic postings and scripted provider/model behavior.
They make no live Adzuna or Gemini requests.

- `sample-success/`: successful discovery, deduplication, missing-salary handling,
  skill analysis, and report generation.
- `sample-failure-recovery/`: first provider failure, successful bounded recovery,
  retained postings, and missing-salary handling.
