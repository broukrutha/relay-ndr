---
name: relay-verify
description: Run the 300-sample harness and the 120 independent acceptance scenarios.
---

Read acceptance.csv as test specifications. Implement executable parameterised tests with natural customer utterances in each language, independent expected dates and assertions on actual effects. Freeze time and advance reminder jobs. Include spelling noise, code switching, contradictory confirmations and mock failures. Mark any untranslated or unexecuted case explicitly. Do not count matrix rows as passes.
Replay each private sample customer_turns in order through the shared engine and fake TMS. Empty turns advance virtual time. Hold gold outside runtime. Score exact action and structured fields including rejected pincodes, reminder counts, refusal, unwanted writes and language behaviour. Report separately label mismatches caused by Sunday or STOP policy conflicts, with raw totals preserved. Use a fixed documented reference date. Show accuracy by language and action, safety violations, latency, model mode, usage and redacted failures. Never inflate results with fake model outputs. Distinguish offline, real-model and live-sandbox coverage. Add regression tests for failures and rerun. No customer data in CI.
