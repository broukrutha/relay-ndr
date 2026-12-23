# Relay architecture

```mermaid
flowchart TD
  A[Sandbox NDR] --> B[Evaluator API]
  C[Customer chat] --> E[Conversation engine]
  D[Desk] --> E
  B --> E
  E --> F{Customer confirmed?}
  F -->|No| G[Clarify or hand over]
  F -->|Yes| H[Persist action and retry key]
  H --> J[TMS write and reconciliation]
  J --> L[Shipment timeline]
  G --> L
  L --> M[Live pages and notifications]
```

## Data model

A tenant owns non-delivery reports. A shipment can have several attempts, so the unique report key combines the tenant and NDR ID. A conversation links a report to messages and tracks the proposed action, language, takeover and opt-out state. Actions retain retry state and a stable idempotency key. Events record changes for the timeline.

## Trade-offs

- PostgreSQL persists conversations across function restarts. Cold starts check migrations under an advisory lock.
- The evaluator waits for a bounded write attempt. Ambiguous results are reconciled before a retry. The production GitHub schedule, daily cron and active sessions share leased database work. A resident worker covers continuous ingestion. The scheduler only advances existing cases and can run late.
- The practice desk uses a random browser capability and shipments created in the TMS sandbox. Its writes are real sandbox writes. No parcel moves, so it cannot measure real rescue rates.
- Pages stay live with one held request each instead of a socket. It works on Vercel and behind any proxy, and one database reader per process serves every open page.
- The private desk requires a separate bearer token. Tenant credentials stay encrypted on the server. The default language rules work without a model subscription.

[Detailed design and state transitions](docs/architecture.md) · [Deployment](docs/deploy-vercel.md)
