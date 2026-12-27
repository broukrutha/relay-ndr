# Run Relay locally

[Back to the README](../README.md) · [Evaluator API](../README.md#evaluator-api) · [Live deployment guide](deploy-vercel.md)

The demo runs on your computer with PostgreSQL, a simulated courier system, an API and a background worker. It needs no external account, API key or customer data.

## Start the stack

Install Docker with Compose 2.24 or newer. From the repository root, run the following commands.

```sh
docker compose up --build -d
docker compose ps -a
```

The `migrate` container should exit with code 0 after setting up the database. The `postgres`, `faketms`, `api` and `worker` containers should stay up. Check [health](http://localhost:8000/healthz) for `status: ok`, `database: ok`, `tms_mode: simulator` and `eval_endpoints: true`.

Compose supplies defaults for a fresh checkout. If you have a local `.env`, check its overrides. In particular, [.env.example](../.env.example) sets `ENABLE_EVAL_ENDPOINTS=false` for safety. Set it to `true` before running the evaluator check below. After changing an environment variable, run `docker compose up -d api worker`.

## Try both sides of a delivery

Open the [desk](http://localhost:8000/desk) and [customer app](http://localhost:8000/) in the same browser profile. Neither needs a login. Choose **New test shipment** on the desk, then **Answer as the customer**. If you see a link dialog, choose **Open here**. Treat the chat link as private.

Use a fresh shipment for each check.

| Check | Try this | Expected result |
| --- | --- | --- |
| Reschedule | Choose an available day. Ask for morning, change to evening, then confirm. | **How it was booked** shows the evening slot. |
| Incomplete PIN | Send `Flat 9, Example Road, near Central Park, Bengaluru, 56003`. | Relay asks for a valid PIN. No address is saved to the TMS yet. |
| Cash unavailable | Ask “Can I pay online?” and confirm the offer. | The timeline shows a prepaid link request. No money changes hands. |
| Human help | Ask for a person. On the desk choose **Take over**. | An operator can reply while Relay stays silent. **Hand back to Relay** resumes automation. |
| Opt-out | Send `STOP`, then `hello`. | With the default silent policy, both replies are empty and the reminder is cancelled. |

## Verify one booking

Run these commands from the repository root in Bash or PowerShell. The check creates a synthetic account and shipment, calls both evaluation endpoints, then queries the simulated TMS independently.

```sh
docker compose cp tools/smoke_eval.py api:/tmp/smoke_eval.py
docker compose exec -T api python /tmp/smoke_eval.py --relay http://127.0.0.1:8000 --tms http://faketms:8100
```

Look for **PASS** and one re-attempt on the timeline with a `Ref RL-` reference. The [script](../tools/smoke_eval.py) picks a valid weekday so it also works on Saturdays.

| Symptom | Check |
| --- | --- |
| App unavailable | Run `docker compose logs migrate api` and check that migrations succeeded. |
| Evaluator returns 404 | Verify the flag on `/healthz`. Check that the shipment has an open report under the supplied key. |
| No result appears | Check `docker compose logs worker api` and verify both services use the same database and secret. |

Run `docker compose down` to stop the stack and keep its database volume.

## Test recovery under failure

The Python tests use a **separate disposable PostgreSQL database**. The [fixture](../backend/tests/conftest.py) drops and recreates its public schema. Never point tests at a shared or production database.

With Python 3.12 and PostgreSQL available on the host, create an empty database named `relay_test`. In an activated virtual environment set `RELAY_TEST_DATABASE_URL` to its SQLAlchemy connection string. The database name must end in `_test`. The following Bash example assumes a local server and a user with permission to create the database schema.

```sh
cd backend
python -m pip install -e ".[dev]"
export RELAY_TEST_DATABASE_URL='postgresql+psycopg://localhost:5432/relay_test'
ruff check .
python -m pytest tests/integration/test_writeback.py tests/integration/test_pilot_scenarios.py
python -m pytest
```

The focused tests cover retries, worker crashes, repeated confirmations and four-language scenarios. The full suite skips the two private replays when the sample file is absent.

## Replay the pilot

If you have the challenge pack, keep `sample_conversations.jsonl` in the ignored `private/pilot/` directory at the repository root. Continue from `backend/` with the disposable test database above.

```sh
RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl RELAY_MIN_ACCURACY=1 python -m pytest -s tests/test_replay.py
```

This runs the samples normally and then simulates a lost reply after successful writes. The command sets a 100% threshold for these known cases. See [recorded results and limitations](evidence.md#submission-checks).
