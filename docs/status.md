# Relay implementation status

## Running the application

Start with [the local demo](local-demo.md). The FastAPI service serves both pages. The operations desk uses a bearer token. A customer opens a separate, private link scoped to one conversation. Never publish that link. Open tabs refresh every four seconds.

Apply `alembic upgrade head` before starting the API and worker. Revision 0004 adds the request window and customer matching tag. New and re-ingested shipments use a tenant-specific keyed digest of the phone or, when absent, the AWB. Existing installations need to backfill or re-ingest legacy records before relying on cross-shipment suppression. Keep the Fernet key stable.

## Operational settings

- Leave `RELAY_POLL_KEY` blank in demo and evaluation deployments. Setting it on a worker enables periodic collection for that specific tenant. Run one feed poller per tenant. Each page is persisted and deduplicated. There is no external messaging gateway. Opening a conversation creates its first message in the web chat.
- The API and worker share a PostgreSQL rolling budget of 30 requests per minute per key. Feed reads stop at 24, reserving six calls for interactive work. The worker sends one reminder after 30 minutes of initial silence and escalates after a further 60 minutes.
- The default model mode is `offline-rules`. To enable optional routing suggestions, configure `MODEL_MODE=sarvam` and a server-side `SARVAM_API_KEY`. Only words from a fixed vocabulary are passed on ambiguous turns. The model cannot confirm, write or generate customer-facing text.
- Tenant-specific rows in `brand_settings` restrict languages and confirmed actions. Action names are `reattempt`, `prepaid`, `address` and `rto`. With a policy present, an empty action list blocks all four. STOP is always honoured. Tone settings and voice are not connected.
- The desk spans all tenants, so grant the shared operator credential only to trusted operators. A production deployment needs scoped operator identities, expiring customer links, transcript retention controls and TLS. Raw chat text is retained in PostgreSQL. Address drafts and address write payloads are encrypted.
- **Check delivery** reads the TMS. The verified percentage uses unique delivered shipments divided by unique shipments with a checked terminal status. A successful booking alone is pending. Set `RELAY_TOTAL_COST_INR` only if the cost matches the checked cohort. The desk divides this value by confirmed deliveries after NDR. This is an observed cost per delivery, not an estimate of incremental savings.

## Verification and release

See [the verification record](evidence.md). Before public deployment run the new actions against an authorised sandbox tenant, validate the returned schemas and complete a clean Docker build. Production outbound voice, WhatsApp notifications and hosted deployment are outside the verified local setup.
