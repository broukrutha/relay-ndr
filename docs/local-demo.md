# Run a delivery recovery locally

The local stack uses a simulated transport management system (TMS), PostgreSQL 16, the RELAY API and a background worker. It uses synthetic shipments and offline language rules. No external account, model key or customer messaging service is needed.

## Start the stack

From the repository root, with Docker Compose v2 installed, copy the example settings to a new local file. Keep an existing `.env` if you already have one.

```powershell
Copy-Item .env.example .env
docker compose build
docker compose run --rm --no-deps api python -c "import secrets; from cryptography.fernet import Fernet; print('RELAY_SECRET_KEY='+Fernet.generate_key().decode()); print('OPS_TOKEN='+secrets.token_urlsafe(32))"
```

On macOS or Linux use `cp .env.example .env` for the first command. Replace the two placeholders in `.env` with the generated values and set `ENABLE_EVAL_ENDPOINTS=true` for this local run. Keep these values private. Compose points the API and worker at the simulator.

```sh
docker compose up -d
docker compose ps
```

Wait for migrations to finish and check [API health](http://127.0.0.1:8000/healthz). See the [route definitions](../backend/relay/api/routes/) for the API contracts.

## Try both sides of a delivery

1. Open [the desk](http://127.0.0.1:8000/ops) and enter the generated `OPS_TOKEN`. This is a shared desk credential. Never send it to a customer.
2. Choose **New test shipment**, a reason and a language. The button appears with the local simulator, and with the Dellivery sandbox unless `RELAY_SANDBOX_DEMO=false`. It never appears for any other TMS.
3. Choose **Customer's chat**, then **Open here**. The link opens that single conversation. (The code in the dialog is for a phone and needs an address the phone can reach, such as the Vercel deployment.) Treat the whole link as a secret.
4. For an address case try “Flat 9, Example Road, near Central Park, 560034”. Check the summary before confirming. For payment try “Can I pay online?” and then “Yes”.
5. On a fresh case, write "Can a person help me?" as the customer. The case moves to **Needs action** on the desk. Pick a ready reply, or choose **Book a delivery**, a day and a time. The customer sees the result in their chat at once.
6. **Take over** keeps Relay silent. **Hand back to Relay** lets it answer the next message. Enter STOP as the customer to verify suppression.
7. **Check in TMS** reads the shipment status. A scheduled booking alone leaves verified rescue pending.

## Verify one booking

Copy the script into the running API container and execute it there. These commands work from PowerShell or Bash.

```sh
docker compose cp tools/smoke_eval.py api:/tmp/smoke_eval.py
docker compose exec -T api python /tmp/smoke_eval.py --relay http://127.0.0.1:8000 --tms http://faketms:8100
```

The script creates a synthetic tenant and shipment, opens a conversation, proposes a morning slot and confirms it in Hinglish. It reads the shipment timeline independently and exits unsuccessfully if the booking is missing, duplicated or lacks the RELAY reference.

| Symptom | Check |
| --- | --- |
| API returns 404 on conversation start | Check the evaluation flag in `.env` and recreate the API with `docker compose up -d api`. |
| API fails at startup | Check `docker compose logs migrate api` and the Fernet key format. |
| No booking appears | Inspect `docker compose logs worker api` and confirm both services use the same database and encryption key. |

Stop with `docker compose down`. This keeps the database volume. Disable the evaluation flag before exposing the application to other users.

## Test recovery under failure

Use Python 3.12 and an isolated PostgreSQL database named `relay_test`. The test fixture **drops and recreates the public schema**. Never use a shared or production database. Set `RELAY_TEST_DATABASE_URL` to the SQLAlchemy connection string for this disposable database, preferably through your shell’s secret manager.

```sh
cd backend
python -m pip install -e ".[dev]"
python -m pytest tests/integration/test_writeback.py -v
python -m pytest
ruff check .
```

The write-back suite simulates a committed write followed by a lost response, a worker restart and concurrent confirmations. These are offline checks. A passing run does not establish live delivery rates.
