# Deploy Relay on Vercel

Relay runs on Vercel as a single Python function backed by a Neon PostgreSQL database. The same function serves the evaluator API, the customer chat and the operations desk, and it uses the same conversation engine as local runs and tests.

> **Status of this guide.** The serverless entry point has been checked locally under Vercel-style settings: `VERCEL=1`, a `postgres://` URL, migrations applied on cold start and the black-box smoke test against the local simulated TMS. It has **not** yet been deployed to Vercel or run against the live TMS sandbox from this revision. Follow the verification steps below after your first deploy.

## What gets deployed

| File | Purpose |
| --- | --- |
| `api/index.py` | Vercel entry point. Imports the ASGI app from `backend/relay/api/serverless.py`. |
| `vercel.json` | Sends every path to that function, sets the 60-second limit, excludes tests and private data, and schedules a daily maintenance call. |
| `requirements.txt` | Pinned runtime dependencies, the same versions the test suite runs against. |
| `.python-version` | Python 3.12. |
| `.vercelignore` | Keeps `private/`, `.env` files, JSONL and ZIP files out of uploads. |

On the first request the app reads its settings, applies database migrations under a PostgreSQL advisory lock, then builds the application. If a setting is missing or the database is unreachable, every route returns a JSON `503` naming the problem. It names the variable only, never a value. The app retries every five seconds.

## 1. Import the repository

1. In the Vercel dashboard choose **Add New… → Project** and import `broukrutha/relay-ndr`.
2. Keep the **root directory** as the repository root and leave the build and output settings empty. `vercel.json` selects the **Other** framework preset (`"framework": null`). Vercel's FastAPI preset only looks for an app at the repository root or in `src/` or `app/`, so it would not find `api/index.py`.
3. Don't deploy yet if Vercel offers to, or ignore the first deployment. It returns `503` until steps 2 and 3 are done.

## 2. Add a PostgreSQL database (Neon)

1. Open the project → **Storage** → **Create Database** and choose **Neon** from the Marketplace. The free plan is enough for evaluation.
2. Pick AWS Asia Pacific (Singapore). `vercel.json` pins the function to Singapore (`sin1`), which is close to Indian customers. Keeping the database in the same region avoids a long round trip on every query. If your database is elsewhere, change `regions` in `vercel.json` to match.
3. Connect the database to the project for **Production** and **Preview**.

The integration adds `DATABASE_URL` (pooled), which Relay uses for requests, and `DATABASE_URL_UNPOOLED` (direct), which Relay uses for migrations. If you bring another provider, set `DATABASE_URL` yourself. Relay accepts `postgres://`, `postgresql://` and `postgresql+psycopg://` URLs, so you can paste them unchanged.

## 3. Set environment variables

Open **Settings → Environment Variables**, add the following for Production (and Preview if you use it), then redeploy. Vercel only applies changed variables to new deployments.

| Name | Value | Required |
| --- | --- | --- |
| `RELAY_SECRET_KEY` | A random string of at least 32 characters. Generate it locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it stable, because changing it makes stored tenant keys and addresses unreadable. | Yes |
| `OPS_TOKEN` | Another long random value. Operators enter it in the desk, and it also authorises `/api/cron/tick`. | Yes, for the desk |
| `ENABLE_EVAL_ENDPOINTS` | `true` while the deployment is being evaluated. Leave it unset or `false` afterwards. | For evaluation |
| `CRON_SECRET` | A long random value. Vercel Cron sends it as a bearer token to `/api/cron/tick`. | Recommended |
| `RELAY_STOP_ACK` | `silent` (default: STOP gets no reply) or `confirm_once` (one acknowledgement, then nothing). See the note below. | No |
| `TMS_BASE_URL` | Leave unset to use the challenge sandbox, `https://d2fx6o52qv8n2b.cloudfront.net`. | No |

Never put these values in the repository, the browser or a chat. The tenant TMS key always arrives per conversation in the evaluator request, so Relay needs no global TMS key.

**STOP wording.** The written brief and the dialogue skill ask for silence after STOP. The labelled samples expect "confirm opt-out once, send nothing more". Both modes record the opt-out in the TMS and suppress everything afterwards. Choose `confirm_once` only if you accept the sample behaviour over the brief. The challenge deployment uses `confirm_once` (the owner's decision, recorded in [the status page](status.md)).

## 4. Deploy to production

Vercel builds production from the repository's default branch, `main`. Merge the deployment branch into `main` through a pull request, or promote a deployment in the dashboard.

Preview deployments are protected by Vercel Authentication by default, so an external evaluator cannot call them. Submit the production domain, `https://<your-project>.vercel.app`. Under **Settings → Deployment Protection**, check that protection covers previews only, or the evaluator will get Vercel's login page instead of JSON.

## 5. Verify from outside

Replace the placeholder with your production domain.

```bash
curl -s https://<your-project>.vercel.app/healthz
```

Expect `"status":"ok"`, `"database":"ok"`, `"schema_revision":"0004"`, `"tms_mode":"sandbox"`, `"serverless":true`, and `"eval_endpoints":true` while evaluation is enabled. The health check reports modes only, never keys or URLs.

Then run the black-box smoke test from your own machine. It creates a fresh sandbox tenant and its own synthetic shipment, holds a short Hinglish conversation through the public evaluator routes, and reads the TMS timeline directly to confirm exactly one re-attempt carrying Relay's reference.

```bash
python tools/smoke_eval.py --relay https://<your-project>.vercel.app --tms https://d2fx6o52qv8n2b.cloudfront.net
```

Finally, open `https://<your-project>.vercel.app/`, enter `OPS_TOKEN`, and choose **New demo**. Against the sandbox this creates a synthetic shipment through `POST /v1/sandbox/ndr`. It is refused for any other TMS URL.

## How background work runs without a worker

Locally `python -m relay.worker` retries writes, reconciles uncertain ones and sends the single silence reminder. Vercel keeps no process running, so the same work runs from three places, all using the same leased database claims. Concurrent passes therefore cannot send a write twice.

1. **Start of every customer turn.** Before reading a new message, Relay finishes any earlier write in that conversation that is still unconfirmed, using the same key and payload, with timeline reconciliation first. Whatever that settlement tells the customer leads the reply.
2. **While the desk is open.** Desk polling runs a small maintenance pass at most every 20 seconds per instance.
3. **`/api/cron/tick`.** Vercel Cron calls it once a day (`17 3 * * *` UTC), the most frequent schedule the Hobby plan allows. For timely 30-minute reminders, have an uptime monitor or scheduled job call it every few minutes with `Authorization: Bearer <OPS_TOKEN>` or `Bearer <CRON_SECRET>`.

The evaluator path does not depend on any of these. Each evaluator request waits for its own write-back, up to 20 seconds, before replying.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| Deployment fails at once with `git_info_fail` | Vercel cannot read the GitHub repository: the project was created without importing it, or the Vercel GitHub app has no access to it. Open **Settings → Git → Connect Git Repository**, choose GitHub, allow access to `relay-ndr` and connect it. Then deploy again. |
| `503` `configuration incomplete` | The listed variables are missing. Add them and redeploy. |
| `503` `configuration invalid` | `RELAY_SECRET_KEY` is shorter than 32 characters, or a numeric setting is not a number. |
| `503` `database unavailable` | Neon is not connected to this environment, or the URL is wrong. The response names only the error type. Check the Storage tab and redeploy. |
| `404` on `/api/eval/...` | `ENABLE_EVAL_ENDPOINTS` is not `true` in the environment that served the request. Redeploy after changing it. |
| Evaluator receives an HTML login page | Deployment Protection covers the domain being called. Use the production domain or relax protection for production. |
| `401` or `503` from `/api/cron/tick` | Send `Authorization: Bearer <CRON_SECRET or OPS_TOKEN>`. `503` means neither is configured. |
| Slow first request | Cold start plus Neon waking from auto-suspend, usually a few seconds. Later requests are fast. |

## Turning evaluation off

After evaluation, set `ENABLE_EVAL_ENDPOINTS=false` and redeploy. The evaluator routes then return `404`. The desk stays protected by `OPS_TOKEN`. To retire the deployment, delete the Vercel project and the Neon database. That removes stored conversations, encrypted tenant keys and the audit trail.
