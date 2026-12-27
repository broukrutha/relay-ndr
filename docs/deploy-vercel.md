# Deploy Relay on Vercel

[Local setup](local-demo.md) · [Settings](#3-set-environment-variables) · [Verify the deployment](#5-verify-from-outside) · [Late reminders](#how-background-work-runs-without-a-worker) · [Troubleshooting](#troubleshooting)

**First deployment.** Use the repository root, connect PostgreSQL and configure the variables below before deploying. The HTTP function serves the customer app, the desk and the evaluator. The optional queue subscriber handles due work while nobody has a page open.

| Link | Who uses it |
| --- | --- |
| `/` and `/desk` | A demo visitor sees their own synthetic shipments in both tabs. |
| `/ops?staff=1` | An operator signs in with the private staff token. |
| `/healthz` | A reviewer checks the database, evaluation flag and delayed work. |

## What gets deployed

| File | Purpose |
| --- | --- |
| `app.py` | Vercel entry point. Imports the ASGI app from `backend/relay/api/serverless.py`. |
| `vercel.json` | Sets the 120-second limit, excludes tests and private data, and schedules a daily maintenance call. |
| `pyproject.toml` | Installs the pinned runtime and registers the Python subscriber. The pins must match `requirements.txt`. |
| `relay_jobs.py` | Advances due work from the private `relay-due` queue in production. |
| `.python-version` | Python 3.12. |
| `.vercelignore` | Keeps `private/`, `.env` files, JSONL and ZIP files out of uploads. |

On the first request the app reads its settings, applies database migrations under a PostgreSQL advisory lock, then builds the application. If a setting is missing or the database is unreachable, every route returns a JSON `503` naming the problem. It names the variable only, never a value. The app retries every five seconds.

## 1. Import the repository

1. In the Vercel dashboard choose **Add New… → Project** and import `broukrutha/relay-ndr`.
2. Use the repository root, the FastAPI preset and default build, install and output settings. Vercel detects the FastAPI app in `app.py`.
3. Don't deploy yet if Vercel offers to, or ignore the first deployment. It returns `503` until steps 2 and 3 are done.

## 2. Add a PostgreSQL database (Neon)

1. Open the project → **Storage** → **Create Database** and choose **Neon** from the Marketplace. The free plan is enough for evaluation. See [what the free plans allow](#what-the-free-plans-allow).
2. Pick AWS Asia Pacific (Singapore). `vercel.json` pins the function to Singapore (`sin1`), which is close to Indian customers. Keeping the database in the same region avoids a long round trip on every query. If your database is elsewhere, change `regions` in `vercel.json` to match.
3. Connect the database to **Production**. If you use **Preview**, give it an isolated test database so preview migrations and test conversations stay separate.

The integration adds `DATABASE_URL` (pooled), which Relay uses for requests, and `DATABASE_URL_UNPOOLED` (direct), which Relay uses for migrations. If you bring another provider, set `DATABASE_URL` yourself. Relay accepts `postgres://`, `postgresql://` and `postgresql+psycopg://` URLs, so you can paste them unchanged.

## 3. Set environment variables

Open **Settings → Environment Variables**, add the following for Production (and Preview if you use it), then redeploy. Vercel only applies changed variables to new deployments.

| Name | Value | Required |
| --- | --- | --- |
| `RELAY_SECRET_KEY` | A random string of at least 32 characters. Generate it locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it stable, because changing it makes stored tenant keys and addresses unreadable. | Yes |
| `OPS_TOKEN` | Another long random value. Operators sign in to the desk with it once every 12 hours, and it also authorises `/api/cron/tick`. | Private desk only |
| `ENABLE_EVAL_ENDPOINTS` | `true` while the deployment is being evaluated. Leave it unset or `false` afterwards. | For evaluation |
| `CRON_SECRET` | A long random value. Vercel Cron sends it as a bearer token to `/api/cron/tick`. | Recommended |
| `RELAY_DELAYED_WORK` | Set to `true` for production queue delivery. Leave unset for local workers and previews. | Recommended on Vercel |
| `RELAY_STOP_ACK` | `silent` (default: STOP gets no reply) or `confirm_once` (one acknowledgement, then nothing). See the note below. | No |
| `RELAY_APP_KEY`, `RELAY_APP_ORIGINS` | Connect the company's own app. See [Relay inside the company's app](your-app.md). | For your own app |
| `SMTP_USER`, `SMTP_PASSWORD` | Turn on email notifications. See [Notifications](#notifications). | For email |
| `TMS_BASE_URL` | Leave unset to use the challenge sandbox, `https://d2fx6o52qv8n2b.cloudfront.net`. | No |

Never put these values in the repository, the browser or a chat. The tenant TMS key always arrives per conversation in the evaluator request, so Relay needs no global TMS key.

**Opt-out policy.** The challenge deployment uses `silent` to follow the written client brief. STOP records the opt-out in the TMS and immediately suppresses further messages, including reminders. The labelled examples allow one acknowledgement. A separate deployment can opt into that behaviour with `confirm_once`.

## 4. Deploy to production

Vercel builds production from the repository's default branch, `main`. Merge the deployment branch into `main` through a pull request.

Check the pull request's base branch before merging. A pull request merged into any other branch does not reach production: the preview deployments show the new version while the production domain keeps the old one.

Prefer merging over promoting a branch deployment. A newer build moves the database schema forward, and a later rebuild of an older `main` (for example **Redeploy** after changing a variable) would then start against a schema it does not know.

Preview deployments are protected by Vercel Authentication by default, so an external evaluator cannot call them. Submit the production domain, `https://<your-project>.vercel.app`. Under **Settings → Deployment Protection**, check that protection covers previews only, or the evaluator will get Vercel's login page instead of JSON.

## 5. Verify from outside

Replace `YOUR-PROJECT` with the public production hostname prefix. Run both checks in the same Bash session from the repository root.

```bash
RELAY_URL='https://YOUR-PROJECT.vercel.app'
curl -fsS "$RELAY_URL/healthz"
```

Expect `"status":"ok"`, `"database":"ok"`, `"schema_revision":"0015"`, `"tms_mode":"sandbox"`, `"serverless":true`, and `"eval_endpoints":true` while evaluation is enabled. The health check reports modes, counters and timings without credentials.

For an authorized sandbox check, use Python with `httpx` installed and run the smoke test from your own machine. It creates a fresh sandbox tenant and its own synthetic shipment, holds a short Hinglish conversation through the public evaluator routes, and reads the TMS timeline directly to confirm exactly one re-attempt carrying Relay's reference.

```bash
python tools/smoke_eval.py --relay "$RELAY_URL" --tms https://d2fx6o52qv8n2b.cloudfront.net
```

Finally, open `https://<your-project>.vercel.app/desk` in a private browser window and choose **New test shipment**. The demo normally creates a synthetic shipment through `POST /v1/sandbox/ndr`. If the sandbox refuses new shipments, the desk labels its own test TMS. This fallback is restricted to practice accounts.

## Language model

Optional. Relay's own rules read messages without it. To let a language model help with messages the rules cannot read, add these for Production in **Settings → Environment Variables**, then redeploy.

| Name | Value |
| --- | --- |
| `MODEL_MODE` | `ai`. The older value `sarvam` means the same |
| `GROQ_API_KEY` | Your Groq key from [console.groq.com/keys](https://console.groq.com/keys). Groq is asked first |
| `GROQ_MODEL` | Optional, `openai/gpt-oss-120b` by default. The two `openai/gpt-oss` models keep to a strict answer format, so prefer them |
| `SARVAM_API_KEY` | Your Sarvam key. It may already be there for voice. Sarvam stands in when Groq is slow, down or over its limit |
| `LLM_PROVIDER` | Optional. `sarvam` asks Sarvam first |
| `RELAY_MODEL_DAILY_LIMIT` | Optional. Messages a model may read in 24 hours, 500 by default. Practice chats share half of it |

One key is enough. Groq's free plan limits requests and tokens per minute and per day. That is about five of Relay's questions a minute with `openai/gpt-oss-120b`; beyond them Relay goes on with Sarvam, or with its rules, and asks Groq again as soon as Groq allows it. A paid Groq plan has higher limits and needs no other setting. Sarvam bills each call. `/healthz` shows under `model_24h` which company is asked first, how many answers each one gave, how fast, and its problems by HTTP status, for example `HTTP 404` for a model name Groq does not know. In a chat, write something unusual and look for **Language model read a message** in the shipment record on the desk. Set `MODEL_MODE` to `offline-rules` to switch it off.

## Speech

In the customer's chat, **Listen** reads the latest reply aloud and the microphone takes a spoken answer. The words appear in the message box to check before sending.

The browser provides recognition and playback. Device support varies and audio may be processed by the browser's speech service. Use fictional details only. Relay receives the submitted transcript.

Address confirmations, operator messages and replies flagged by the privacy filter can only use a local device voice. If none is available the customer can still read the text.

Relay reuses the speech stack of [AI Calling Agent](https://github.com/broukrutha/Ai-Calling-Agent) with Sarvam `saaras:v4` speech-to-text and `bulbul:v4-flash` text-to-speech (`bulbul:v3` for Malayalam and Odia, and when the faster voice is refused). Both providers are off by default and only serve private customer chats.

- **Sarvam directly.** Set `RELAY_SARVAM_SPEECH=true` and a server-side `SARVAM_API_KEY`. Voice notes are transcribed with language auto-detection (WebM or Ogg). **Listen** plays the latest reply through Sarvam, read from the database rather than sent by the browser, so languages play even where the browser has no voice for them. Sarvam has no Assamese or Urdu voice, so those chats use the browser's voice where there is one. Each reply is synthesised once per process and replays come from a small cache.
- **AI Calling Agent.** Set the same server-only `RELAY_VOICE_TOKEN` on both services, `SARVAM_API_KEY` on the calling agent and `RELAY_CALLING_AGENT_ENABLED=true` on Relay. `RELAY_CALLING_AGENT_URL` overrides the agent address and must use https. The agent accepts WebM in English, Hindi or Tamil, so automatic language uses the chat's language.

In a private chat the microphone records a voice note (up to 30 seconds, 1 MB), and the customer reviews the transcript before pressing Send. Only audio, the reply text and a locale leave Relay; never the AWB, conversation id or phone number. A transcript only fills the draft, so speech cannot trigger a write by itself. Practice and evaluator conversations cannot use the paid routes. STOP and human takeover switch voice notes off.

### Voice calls in the app

Relay can ring the customer's open chat or order page. It does so in place of the one reminder when a device can ring (**Brand settings** → **Remind by**), when the customer writes "call me", or when an operator chooses **Start AI call**. The customer can also start a call from the chat. Where Relay's call settled nothing, the customer wants a person, or Relay may not call, an operator can ring with **Call manually**: the two browsers then connect directly. No phone number is dialled and no phone line is needed.

| Setting | What it does |
| --- | --- |
| `RELAY_SARVAM_SPEECH=true`, `SARVAM_API_KEY` | Speech through Sarvam. Without them the call uses the browser's own speech, where the device has it, and the customer can always type |
| `RELAY_CALL_DAILY_LIMIT` | Calls in 24 hours that may use Sarvam, 60 by default. Later calls use the browser's speech. A demo account has 10. Calls by operators do not count: they use no speech service |
| `RELAY_ICE_SERVERS` | For **Call manually** only: how two browsers find each other, as JSON, for example `[{"urls":"turn:turn.example.com:3478","username":"…","credential":"…"}]`. Without it a public STUN server is used, which is enough for most home and mobile networks. Behind a strict company firewall you need a TURN server of your own. The browsers of both sides receive these values |

Calls also work on the public demo, so set the limit to what you are ready to pay for. Sarvam bills about ₹30 per hour of speech to text and ₹20 per 10,000 characters read aloud (₹30 in Malayalam and Odia). While an address is given or read back, no audio is accepted: the customer types it.

### Use my current location

The order page, the chat and the desk can fill in an address from a position. Relay asks OpenStreetMap's public Nominatim server for it, with the position and nothing else, and no key is needed. Ola Maps can be added as a second map.

**That server is a free service with rules.** Its [usage policy](https://operations.osmfoundation.org/policies/nominatim/) allows at most one request a second for the whole application, no bulk use, and asks to name OpenStreetMap next to the result. Relay keeps to it: one request every 1.1 seconds across all instances, answers kept in memory, 2,000 requests a day and 40 for a demo account, and the credit under every form. One address takes two requests, about two seconds. This fits a demo and a pilot. For all customers of a carrier, run your own Nominatim or use a paid map.

| Setting | What it does |
| --- | --- |
| `RELAY_MAPS_URL` | Empty: OpenStreetMap's public server. An address such as `https://nominatim.example.com/reverse`: a Nominatim server of your own. `off`: no map is asked, Ola neither, and only the exact place (DIGIPIN) goes to the TMS |
| `RELAY_OLA_MAPS_KEY` | Optional. The address forms on the order page and the desk ask Ola Maps first, and OpenStreetMap when Ola has no street with a PIN code, refuses the key or does not answer |

**Ola Maps.** The key stays on the server and is never logged. One address takes one request, without a pause between two customers.

1. Sign in to [Krutrim Cloud](https://maps.olakrutrim.com/docs/auth), open **Ola Maps → Maps Credentials** and choose **New Credentials**.
2. Open the new entry and copy the **API Key**. Leave the list of domains empty: Relay asks from its server, not from a web page.
3. In Vercel open **Settings → Environment Variables**, add `RELAY_OLA_MAPS_KEY` for Production and redeploy. `/healthz` then shows `"map":"ola"`. That says the key is there, not that Ola accepts it: "Ola Maps" below the address form says that.

What to know before customers use it:

- **Its [terms](https://maps.olakrutrim.com/legal-docs/terms-conditions-2026.pdf) (section 6) forbid use in connection with an AI system**, unless you agree otherwise with Ola in writing. Relay therefore never asks Ola for the chat, where the address becomes a message to Relay, and no language model ever sees an address. Whether the forms of a product that also has an AI chat are allowed is for Ola to say. Ask them first.
- **The first 100,000 requests a month are [free](https://maps.olakrutrim.com/pricing)**, then ₹0.099 each from credit paid in advance. Relay stops at 3,000 a day, so it stays below, and OpenStreetMap answers for the rest of the day.
- **"Ola Maps" is named beside its answer**, with the link that its terms ask for. One address never mixes two maps.

## Copilot

Answers are read-only snapshots in English, Hindi, Hinglish or Tamil. **Explain last message** estimates intent locally and can be uncertain. Cost per rescued shipment is an estimate until you enter your real spend ([cost model](runbook.md#cost-model)).

With a [language model](#language-model) switched on, it can choose one of eight reports from a limited list of question words. The provider receives no desk records, customer transcripts or shipment identifiers. Relay computes the report itself. Local rules always read questions in Hindi, Hinglish and Tamil. They also take over when the key is missing, a limit is reached or the response is invalid. Set `RELAY_COPILOT_MODEL=off` to keep the desk's questions with the rules only.

## Notifications

**Phone and browser notifications need no settings.** People switch them on in the chat (**Updates**) or on the desk (**Alerts**). On an iPhone the page has to be added to the Home Screen first; the dialog says so.

**Email needs an account to send from.** With Gmail:

1. Use an account made for this, not a personal one: its address is the sender customers see.
2. In that account open **Security → 2-Step Verification** and switch it on. Then open <https://myaccount.google.com/apppasswords> and create an app password. It has 16 letters. The normal Gmail password does not work.
3. In Vercel open **Settings → Environment Variables** and add these two for Production. Then redeploy.

| Name | Value |
| --- | --- |
| `SMTP_USER` | The full Gmail address |
| `SMTP_PASSWORD` | The app password |

Optional: `SMTP_FROM` for another sender address, `SMTP_HOST` and `SMTP_PORT` for another provider (465, or 587 with STARTTLS), and `RELAY_MAIL_DAILY_LIMIT` (200 by default; Gmail itself stops a normal account at about 500 a day). `RELAY_PUBLIC_URL` is needed only when links should not point at the project's production domain.

To check it, open the practice desk, choose **Alerts**, enter your address and type in the code that arrives. `/healthz` shows `"email":true` once both settings are present.

Relay sends an email only to an address whose owner typed in the code, only while they want it, and never after STOP. Every email has a link that ends them.

**Customers can answer these emails.** Each email carries a reply address that belongs to one chat (`name+r…@gmail.com`). Relay looks into the mailbox with the same user and password, through `imap.gmail.com`, and handles an answer like a message typed in the chat. Two things must fit: the secret part of the address, and a sender who confirmed that address with a code.

- Relay reads the address lines of new mail and opens only what was sent to such an address. It changes and deletes nothing in the mailbox. Still, use an account made for this.
- It looks every 10 seconds while someone has a page open, otherwise with the next maintenance run, and only within three days after an email went to a customer.
- Quoted text, signatures and automatic replies are left out.
- With another provider set `IMAP_HOST`. Without it, and without Gmail, emails carry no reply address.

## How background work runs without a worker

Locally `python -m relay.worker` retries writes, reconciles uncertain ones and sends the single silence reminder. On Vercel the following paths share the same PostgreSQL claims and idempotency keys.

1. **Incoming turns.** STOP takes priority. A correction can withdraw an unsent booking before a retry. If the old request could have reached the courier, Relay freezes retries and asks a person to verify it. Other turns try to settle earlier changes first.
2. **While any chat or desk is open.** Open pages hold a request, and a small maintenance pass runs beside it every two seconds per instance. A page that nobody has touched for two hours pauses. That is long enough for the reminder after 30 minutes and the hand-over an hour later.
3. **When a page closes.** The page says so, and Relay first sends what is due within the next eight seconds. A customer who asks for a person and closes the page still alerts the desk.
4. **Delayed work.** With `RELAY_DELAYED_WORK=true` in production, successful mutations and deferred evaluator turns schedule a wake-up for the earliest outstanding reminder, handoff, call deadline or write. The queue receives only a 30-second time bucket. The subscriber reads current database state, advances due work, then schedules the next deadline. With no pending work it stops. A stale or duplicate delivery cannot recreate cancelled work.
5. **Fallbacks.** Vercel Cron calls `/api/cron/tick` daily. The GitHub workflow calls `/api/cron/github` on a separate schedule. Both still run if queue publication fails.

**Check the queue.** Verify `delayed_work.enabled` on `/healthz`. After creating an unanswered synthetic conversation, check `last_publish_s`. After its due time check `last_delivery_s`, the timeline and `background.behind`. Ages are in seconds. A null age means no event of that type has been recorded. Investigate a recent `last_failure_s` or a rising backlog. The queue accepts messages only with the token that Vercel adds to each request, so **Settings → Security → Secure Backend Access with OIDC Federation** must stay on, as it is by default. `background.overdue.first_reminders` and `handoffs` separate the two deadlines. The legacy `reminders` counter is their sum. Do not sum all three.

To disable the subscriber set `RELAY_DELAYED_WORK=false` and redeploy. The database still holds pending work. Use the worker for continuous feed ingestion with a configured `RELAY_POLL_KEY`, or import from the desk. The queue does not poll a tenant's whole feed.

The evaluator waits up to 45 seconds for an unknown write outcome (`EVAL_WRITE_DEADLINE_S`), or up to 61 seconds for a known rate-limit delay (`EVAL_RATE_WAIT_S`). One request to the TMS may take five seconds (`TMS_TIMEOUT_S`). Together that stays inside the 120-second host limit. An unfinished dispatch returns HTTP 503 with `Retry-After`. Retry the same turn on that conversation after the delay. Acknowledged changes can continue verification in the worker.

**Release check.** Revision `0015` follows the demo and maintenance migrations and adds the nullable `tenants.tms_retry_at` column for shared cooldowns. Verify the schema revision on `/healthz` before smoke tests. For strict opt-out set `RELAY_STOP_ACK=silent`. Only enable `ENABLE_EVAL_ENDPOINTS=true` on the evaluation deployment. The scheduled maintenance workflow also calls `/api/cron/github` with a short-lived identity. Verify that it runs on the main branch. An inactive schedule can delay reminders and final status checks while the app is idle.

## Keeping reminders on time when nobody has the app open

A schedule in GitHub Actions can run late. For example, three production runs started at 21:38, 01:44 and 07:49 UTC on 25–26 December. A successful run tells you that one pass completed. Check the age of the last pass on `/healthz` too.

For a pilot with a continuously running worker, use `python -m relay.worker` with the same database, TMS URL and keys as the API. For a serverless pilot with an available Linux host, the optional [timer](../deploy/relay-maintenance.timer) and [service](../deploy/relay-maintenance.service) call the existing authenticated endpoint every two minutes. This second option uses only a maintenance credential. The timer is inactive until installed and enabled.

**Not with a free database.** A call every two minutes never lets it sleep, and a free Neon database would be used up after about 16 days of a month. Use a paid one, or set `OnUnitActiveSec=30min`.

1. Set a separate `CRON_SECRET` on the deployment and confirm the final HTTPS hostname. The endpoint processes real reminders, pending writes and notifications. Start on a test deployment with synthetic data.
2. On a host with systemd credential support and curl at `/usr/bin/curl`, create a root-only `/etc/relay/maintenance.curl` with mode `0600`. Place these two lines in it using a secure editor. Replace both placeholders. Keep this file outside the repository.

```text
url = "https://YOUR-DEPLOYMENT/api/cron/tick"
header = "Authorization: Bearer YOUR-CRON-SECRET"
```

3. From the repository root, install the units. The first start may run immediately on a host that has already been up for a minute.

```bash
sudo install -m 0644 deploy/relay-maintenance.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now relay-maintenance.timer
systemctl list-timers relay-maintenance.timer
```

4. Check `systemctl status relay-maintenance.service` and `background.last_pass_s` on `/healthz`. With a healthy timer the age should normally be under three minutes. Verify one reminder and then one handoff for an unanswered test shipment. If `background.behind` stays true, inspect the overdue counts before retrying. To stop the timer use `sudo systemctl disable --now relay-maintenance.timer`.

## What the free plans allow

Read on 26 December 2026 from the [Neon plans](https://neon.com/docs/introduction/plans) and the [Vercel Hobby plan](https://vercel.com/docs/plans/hobby). When a monthly limit is used up, the site stops until the next month or an upgrade.

| Limit a month | What uses it | What keeps Relay inside it |
| --- | --- | --- |
| Neon: 100 CU-hours, which is 400 hours awake at the smallest size. It sleeps after five minutes without a query | Every open page, every customer turn, each wake-up from the queue, the schedule | A page that nobody has touched for two hours pauses. The schedule asks twice an hour, which is at most 34 CU-hours a month |
| Neon: 5 GB sent | Open pages | A look that finds nothing new reads one line. A desk in use costs about 6 MB an hour (59 MB before 26 December, measured on a local server) |
| Vercel: 4 hours of CPU time and 1 million calls | Requests that do something. Waiting costs no CPU time | 22 minutes of heavy testing used 21 seconds of CPU time and 309 calls |

Look at **Usage** in both dashboards once a week while the site has to stay up, and close desk tabs you no longer need. Neon's pay-per-use plan has no fixed fee and lifts its limits.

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

## Rolling back

Vercel's **Instant Rollback** switches production to an earlier build at once, but the database keeps the schema the newer build applied. Relay's migrations only add (new tables, nullable columns, indexes), so an older build can run on a newer schema:

- **To any build from revision 0006 onwards:** use Instant Rollback. The older build sees a schema newer than itself, leaves it alone and serves.
- **To a build before revision 0006** (such as `ebb6b2e`): that build stops with a `503` on a schema it does not know. First run the downgrade from a checkout of the newer version, then roll back. It drops the two added indexes and the message `client_ref` column. No conversation, booking or audit row changes.

```bash
cd backend && DATABASE_URL='<the Neon direct URL>' alembic downgrade 0004
```

`test_the_production_upgrade_and_its_rollback_keep_every_row` runs this upgrade and downgrade on a database with real conversations. `test_an_older_build_serves_the_schema_a_newer_build_applied` covers the first case.

## Turning evaluation off

After evaluation, set `ENABLE_EVAL_ENDPOINTS=false` and redeploy. The evaluator routes then return `404`. The desk stays protected by `OPS_TOKEN`. To retire the deployment, delete the Vercel project and the Neon database. That removes stored conversations, encrypted tenant keys and the audit trail.
