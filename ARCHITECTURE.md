# Relay architecture

```mermaid
flowchart TD
  A[Sandbox NDR] --> B[Evaluator API]
  C[Practice desk] --> D[Isolated simulator]
  B --> E[Conversation engine]
  D --> E
  E --> F{Customer confirmed?}
  F -->|No| G[Clarify or hand over]
  F -->|Yes| H[Persist action and retry key]
  H --> I{Source}
  I -->|Sandbox| J[TMS write and reconciliation]
  I -->|Practice| K[Simulated response]
  J --> L[Shipment timeline]
  K --> L
  G --> L
```

## Data model

A tenant owns non-delivery reports. A shipment can have several attempts, so the unique report key combines the tenant and NDR ID. A conversation links a report to messages and tracks the proposed action, language, takeover and opt-out state. Actions retain retry state and a stable idempotency key. Events record changes for the timeline.

## Trade-offs

- PostgreSQL persists conversations across function restarts. Cold starts check migrations under an advisory lock.
- The evaluator waits for a bounded write attempt. Ambiguous results are reconciled before a retry. Scheduled work can lag on a daily cron. The local worker supports more frequent checks.
- The public desk uses a random browser capability and synthetic shipments. Its simulated courier resets on each request. The conversation and action history persist. Practice sessions cannot verify a delivery or measure real rescue rates.
- The private desk requires a separate bearer token. Tenant credentials stay encrypted on the server. The default language rules work without a model subscription.

[Detailed design and state transitions](docs/architecture.md) · [Deployment](docs/deploy-vercel.md)
