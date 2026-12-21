---
name: relay-reliability
description: Build or audit the TMS client, ingestion and durable write recovery.
---

Read the integration milestone. Trace two concurrent requests for one proposal. Persist confirmed payload, stable action UUID and outbox row atomically before network I/O. Enforce unique tenant + NDR + proposal version + action. Serialise transitions, use leases with recovery on worker crash and avoid holding DB transactions during network calls. A new confirmed change gets a new key. Keep the exact saved payload across retries. Set Authorization Bearer and Idempotency-Key. Never retry an ambiguous POST with a fresh key.
Test commit then timeout, commit then 500, crash before local acknowledgement, retries after restart, 429, duplicate webhook plus poll, two tabs confirming at once, stale reply after takeover, and cross-tenant isolation. Reconcile against shipment timeline and status. Historical identical slots alone may be unrelated. Escalate unresolved cases with evidence. Verify exactly one logical effect in fake TMS and separately smoke-test a dedicated sandbox case. Never assume webhook authenticity, verify against TMS. Share rate budget and prevent bulk polling from starving active writes.
