# Verification record

Status values: **PASS** means executed here and the result was observed. **FAIL** means executed and did not meet the requirement. **BLOCKED** means it needs an external dependency or permission this environment does not have. **UNTESTED** means not built or not run. Offline rows use the fake TMS behind real HTTP semantics and a frozen IST clock. A green offline row says nothing about live behaviour unless a live row says so.

## Submission checks

**27 December 2026 · Local recheck of [61339ad](https://github.com/broukrutha/relay-ndr/commit/61339ad5c87fcbb92c44c0e9bd305f9332ee4833).** On a disposable PostgreSQL database, all 300 development cases passed normally and all 300 passed with 224 successful write responses dropped. The local HTTP [smoke test](../tools/smoke_eval.py) found one booking carrying Relay’s reference. It used the Python API and simulated TMS directly. The Docker Compose launch was not exercised in this check.

The write-back, four-language pilot scenarios, lost-reply demo, delayed-work and page suites passed **66 tests** in total. Ruff passed. The full suite of the release that followed ([68f91bd](https://github.com/broukrutha/relay-ndr/commit/68f91bd)) passed **8,831 tests** and skipped the two private replays, which were run separately with 300 of 300 right. [Reproduce the checks](local-demo.md#test-recovery-under-failure).

Rechecked 26 December on a disposable PostgreSQL database using the evaluator API. These figures describe local tests. They cannot predict the hidden score or a real delivery rate.

| Check | Observed result |
| --- | --- |
| Pilot replay | **300/300** outcomes matched with the model off and the IST clock fixed. The sample contains 130 distinct customer-turn sequences. |
| Simulated lost replies | **300/300** on the same set after dropping 224 successful write replies. Recovery is checked against the simulated TMS. |
| New scripted chats | **16/16** on their first run across English, Hindi, Hinglish and Tamil. Each language covers a corrected slot with repeated confirmation, a conditional yes, Sunday and opt-out followed by silence. These are now regression cases. |
| Consent and write-back | **66 tests passed** across the submission review, correction and lost-answer suites. Includes withdrawal during a rate limit, a change during a preflight read, an expired slot and an incomplete address receipt. |
| Scheduled work | **55 tests passed** across the five suites below. A simulated delayed message led to one reminder and one handoff. A duplicate caused no second reminder. A failed publish kept the deadline in PostgreSQL. |

From `backend/` with a disposable `RELAY_TEST_DATABASE_URL` ending in `_test`, run the following checks. Only the replay requires the private sample file.

```bash
RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl RELAY_MIN_ACCURACY=1 pytest -s tests/test_replay.py
pytest tests/integration/test_pilot_scenarios.py tests/integration/test_submission_review.py tests/integration/test_corrections_and_stop.py tests/integration/test_lost_answers.py
pytest tests/integration/test_delayed_work.py tests/integration/test_scheduler.py tests/integration/test_background_work.py tests/integration/test_operational_visibility.py tests/integration/test_serverless.py
```

For a live check, use a new sandbox shipment. Request one slot, change it, and verify the shipment has no booking. Confirm twice. Verify the TMS has one booking for the revised slot, including its Relay reference. Use another shipment to check STOP. For a separate unattended reminder test, see [deployment checks](deploy-vercel.md#how-background-work-runs-without-a-worker).

## Recovery checks, 26 December 2026

The replay and import use a disposable PostgreSQL database, the FastAPI evaluator routes and the local TMS simulator. A separate live check connects the same application to the hosted sandbox. All public test messages are invented. The pilot files stay outside version control.

| Check | Observed result |
| --- | --- |
| Normal HTTP replay | **300/300** labelled outcomes matched. English 94, Hindi 69, Hinglish 88, Tamil 49. |
| Same cases with a lost response | **300/300** matched. The simulator dropped the first write response in 224 cases after applying the write. Each produced one expected timeline effect. Retries had to keep the original key, route and payload. |
| Outcome mix | 97 re-attempts, 55 address corrections, 31 switches to prepaid, 26 returns and 15 opt-outs. The other 76 cases required no write. |
| Cost model | 831 messages, 47 handoffs, 97 bookings and zero observed deliveries. At the assumed 70% completion rate, the estimate is ₹5.93 per rescue. Actual cost per delivery remains unknown. |
| Full pilot import | **2,000/2,000** synthetic records stored with the 30/minute cap, two feed errors and a concurrent customer booking whose response was lost. One booking, 1,999 still awaiting contact, zero 429s from the simulator. |
| Additional multilingual checks | **12/12** passed. Each of the four languages ran with a post-commit 500, a lost response and a 429. The test checks the date and slot, withdraws consent and advances a day. |
| TMS response privacy | Invented private details in a nested receipt and a free-text rejection previously reached the desk. Both are now excluded. Retry-After accepts a number or HTTP date. |
| Concurrent and stale updates | A second writer, a delayed timeline, a newer NDR, STOP during a read and concurrent maintenance are exercised by `test_booking_conflicts.py` and `test_operational_visibility.py`. |
| Desk layout | Chromium with synthetic cases at 1440, 1220, 880, 390 and 320 CSS pixels. The queue fits the viewport and the history for a second attempt opens. |
| Idle reminder recovery | Four concurrent passes against the same queue cleared nine overdue chats with one reminder each, followed by nine handoffs. A tenth chat had opted out and received no reminder. |
| Optional timer | `systemd-analyze verify` accepted both units. The service command reached the local HTTPS app on schema 0015. A wrong credential left the heartbeat unchanged. An authorized request advanced it. The timer was not enabled on a production host. |
| Deployment entry point | A cold start through `app.py` applied schema 0015 on a disposable database. Both evaluator routes worked over HTTP in a Hinglish conversation. The hosted sandbox showed one re-attempt with the application reference. |
| Hosted TMS | **13/13 passed** after the earlier HTTP 500 responses on tenant creation cleared. The lost-reply scenario dropped the response after commit, recovered the reference from the live timeline and counted one booking after a single dispatch. One verification read across the suite needed a retry. |

To reproduce the live check, use a disposable migrated database, set `DATABASE_URL` and `RELAY_SECRET_KEY`, then run `python tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net`. It creates synthetic sandbox tenants and shipments. It exercises the app in-process and the real TMS over HTTP. It does not test the deployed website.

The replay has 130 distinct ordered customer-turn sequences across 300 development cases. Repetition, the fixed Monday clock and the absence of a live model limit what this measures. The second run tests transport recovery on the same messages. Neither run estimates hidden-set accuracy or incremental deliveries.

From `backend/`, point `RELAY_TEST_DATABASE_URL` at a disposable PostgreSQL database ending in `_test`. The suite recreates its schema. Keep the private JSONL outside tracked paths.

```bash
RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl RELAY_MIN_ACCURACY=1 pytest -s tests/test_replay.py
pytest tests/integration/test_booking_conflicts.py tests/integration/test_operational_visibility.py
pytest tests/acceptance/test_delivery_drill.py tests/integration/test_feed.py::test_full_pilot_import_with_two_feed_errors_and_a_lost_booking_reply
pytest tests/integration/test_eval_budget.py tests/integration/test_corrections_and_stop.py tests/integration/test_boundaries.py
```

## The brief, item by item (25 December 2026)

"Live" is https://relay-ndr.vercel.app on 25 December, with new browsers and new TMS sandbox accounts, at `e6dae9d`, 14:04 to 14:08 UTC. The import of the feed was checked at 14:10 UTC: 2,000 failed deliveries in 118 seconds, 6 pages asked for again, 15 / 15.

| Item | Result | Evidence |
| --- | --- | --- |
| M1 Discovery note | **PASS** | [discovery.md](discovery.md), under two pages: users, process, metrics, scope, risks |
| M2 TMS client | **PASS** | Retries, rate limit, pages and one key per write: `pytest tests/contract tests/integration/test_writeback.py`. Sandbox 13 / 13, one of them with a lost reply. Restarts and crashes in the tests |
| M3 Conversation agent | **PASS** | Live: 32 customers through the evaluator routes, result read from the TMS, **32 / 32**, slowest reply 3.4 s, and **94 / 94** in 14 languages with all five failure reasons. One reminder, then silence: seen live on an earlier version, not repeated in this run |
| M4 Write-back and timeline | **PASS** | Each of the 32 ended with at most one write of each kind in the TMS. The desk shows every step |
| M5 Operations console | **PASS** | Live: 37 / 37 buttons, 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11, filters, chat view, takeover, figures. "Rescued" stays empty until the TMS reports a final outcome. No sandbox shipment was reported as delivered in these runs |
| M6 Safety | **PASS** | Live: STOP silent afterwards, no refund promised, nothing written for abuse or an attack on the instructions. Masking: `pytest tests/integration/test_privacy.py tests/integration/test_model_reading.py` |
| G1 Evaluation and cost | **PASS**, cost is an **estimate** | 300 / 300 sample conversations, used during development. Shown live on the desk and by the Copilot. Estimated ₹5.93 per rescued shipment on the same set. The real figure needs real spend and real deliveries |
| G2 Brand settings | **PASS** | Live: **6 / 6**. With prepaid switched off it is not offered, and a request for it goes to a person at once. The version before still offered it. Languages, reminder time and quiet hours: `pytest tests/integration/test_brand_settings.py` |
| Bonus: PIN code check | **PASS** | Checked with the TMS before an address is offered in the chat, and on the desk while it is typed. Live: 509203 refused, 411014 accepted |
| Bonus: Hindi and Tamil script | **PASS** | And ten more Indian languages. Not reviewed by native speakers |
| Bonus: voice call to people who do not reply | **PASS** | Rings in the customer's open app, not over a phone line. Live with real Sarvam speech: bookings in English and Hindi on 25 December, in Tamil and STOP on 24 December. Broken for customers who began with "Hello" until 25 December, 12:00 UTC. See the next table |

## An outside audit, point by point (run on 2026-12-26)

A review of commit `0ad7874`, made with a second AI assistant, listed seven critical and six further points. Each was first reproduced on the code of the day. Offline rows, unless they say live.

| Point | What was seen before | Command | Observed now |
| --- | --- | --- | --- |
| A second visit beside a booking of another channel | Two bookings in the TMS | `pytest tests/integration/test_booked_elsewhere.py` | One booking. A different day goes to the desk and the customer is told what stands. Two systems booking in the same second can only be seen, not prevented |
| Somebody else's booking taken for Relay's own | An entry up to two minutes older than the write counted | The same file and `test_writeback.py` | Only the reference counts, or an entry without any note made after the first send |
| "Yes, call me first before you book it" | Booked | `pytest tests/unit/test_opt_outs_and_corrections.py` | Not booked. Relay asks |
| Opt-outs in ordinary words, and words that are none | 47 of 115 sentences wrong: 39 opt-outs missed, 8 taken for one | The same file | 0 of 115 wrong. These sentences were used to fix it |
| STOP as the 21st message in a minute | Refused by the message limit | `pytest tests/integration/test_stop_past_the_limit.py` | Heard, and silent afterwards |
| "500085 is wrong, use 500081" | Took 500085 | `pytest tests/unit/test_opt_outs_and_corrections.py` | Takes 500081. Two PINs without a hint get a question |
| Numbers written in words, and error reports in the log | Passed to the model, and a traceback was not masked | `pytest tests/unit/test_spelled_numbers.py` | Masked, in the languages of the word lists |
| "You get half off" as a kind opening | Shown | `pytest tests/unit/test_opening.py` | Left out. The sentence may only hold listed kind words |
| Evaluator reply while the TMS says "wait 35 seconds" | Answered "we're confirming" before the booking was made | `pytest tests/integration/test_evaluator_waits.py` | Waits, books, then answers. Chats of one key share the wait |
| Results of booked deliveries | Only when an operator pressed **Check in TMS** | `pytest tests/integration/test_background_work.py` | Read by itself after the booked time |
| Background work that stops | Nobody was told | The same file | `/healthz`, the desk and a failing scheduled job |
| Deliveries nobody has written to yet, and earlier attempts of the same parcel | Not on the desk | The same file, and 13 checks in Chromium on a computer and a phone | Shown |
| An operator's change against a brand's rule | Made without a word | The same file | Needs a name and a reason |
| A lost reply can only be shown with a test in the terminal | No number of bookings on the desk | `pytest tests/integration/test_lost_reply_demo.py`, and in Chromium on a computer and a phone (5 / 5 each, local server), and once on the **live** site by a new visitor (5 / 5, 08:12 UTC, `3e43d97`) | The demo loses one reply on request, in Relay's own test TMS. Each of the four kinds of change is in the TMS once, and **How it was booked** shows one booking |
| A demo order made before the sandbox went out cannot be changed (reported by the user) | Address, booking, payment link, return and opt-out refused, then sent to the desk | `pytest tests/integration/test_sandbox_out.py` | Verified inside the reply, once. Not moved: a booking the sandbox did make, an account with a key, a shipment that cannot be read |

**Not taken over:** the review also proposed a choice of fixed kind sentences in place of the model's own (the list of allowed words does the same and keeps the chat natural), a loop of several hours in the scheduled job, and calls over the phone network.

## 371 chats in wording Relay was not built for (run on 2026-12-26)

The 300 sample chats repeat themselves: they hold 130 different message sequences. So whole chats were written without a look at Relay's word lists, scored once, and only then used to fix what was wrong. Reproduce: `pytest tests/acceptance/test_unseen_chats.py`.

| Set | First score, before any change | After the fixes |
| --- | --- | --- |
| First set: 208 chats in 8 groups (corrections, days, address, conditions, STOP, not a STOP, promises, a person) | **173 of 208 (83%)**. 4 of the 35 were wrong expectations in the test, 31 real misses | 208 of 208 |
| Second set: 52 chats, written after the first was fixed | **46 of 52 (88%)** | 52 of 52 |
| Third set: 71 chats, written in the evening, for all five failure reasons and the four languages of the brief | **63 of 71 (89%)** | 71 of 71 |
| Fourth set: 40 chats of customers who want two things, "I'll pay online, bring it tomorrow evening" | **2 of 40 (5%)** | 40 of 40 |

- **The first scores are the honest ones.** The later ones only show that the fixes hold.
- The fourth set tests one ability that was missing: Relay did the first thing and forgot the second. The other three sets are ordinary chats.
- The 8 misses of the third set: "the address is right, nobody came" (2), a wrong PIN code together with a new house number (2), "the rest of the address is right", "the next day" after a Sunday, a yes with "send me the link", and an order made by mistake.
- Of the 6 misses in the second set, 4 ended in a question or with the team and nothing was written. Two were opt-outs that got a question instead of silence. None of the six booked or changed anything wrong.
- One sentence of the first set was reworded after scoring, because it happened to equal a sentence of the private samples.
- Written by the author's coding assistant, not by customers and not by native speakers.
- What cannot be written as a list of messages is in the ordinary tests: lost replies and 500s (`test_writeback.py`), the request limit (`test_evaluator_waits.py`), simultaneous confirmations, takeover and silence.

## Machines that Vercel starts and pauses (run on 2026-12-27)

| Check | Command | Observed |
| --- | --- | --- |
| 60 requests at once to the live site, so that it starts new machines | `curl` in a loop on `/healthz` | **Found:** one answer was 503 "starting". A machine younger than five seconds took its own short uptime for a failed start a moment ago and refused without trying |
| The first request of a fresh machine, and a start that did fail | `pytest tests/integration/test_serverless.py -k just_started` | PASS. Failed before the fix |
| Time from sending a change to storing the TMS's answer, for every change on the live site since 22 December | SQL on the event log | 1,793 changes that needed one attempt, until 26 December: 1.5 seconds at most. 27 December: one of 21 took **16.3 seconds**, until the next visitor came |
| The cause, rebuilt: three server processes, each stopped when its last request is over, two open pages per customer, and a wider gap between the yes and the booking so that it shows often | A local script, the same for both versions | Before the fix 4 of 37 bookings stayed on a stopped machine, for up to 8.3 seconds. After it none of 110, 0.3 seconds at most |
| A request ends only when the pass beside it has ended, and the customer's answer does not wait for that | `pytest tests/integration/test_serverless.py -k pass_beside` | PASS. Failed before the fix |
| **The live site with both fixes**, 05:44 to 05:58 UTC | Three bursts of 80 requests at once, and SQL on the event log | All 240 were answered. 28 of 29 changes were stored within 0.23 seconds of being sent. The other one was the demo's lost reply, found again on the timeline |
| The [two-minute demo](../README.md#try-it-in-two-minutes) word for word, the examples of the [local guide](local-demo.md#try-both-sides-of-a-delivery) and eight customers in four languages, on the live site | A browser and the evaluator routes | All 10 steps and 14 chats ended as described, in the chat and in the TMS. The slowest answer took 0.9 seconds |

## Follow-ups while nobody has a page open (run on 2026-12-27)

| Check | Command | Observed |
| --- | --- | --- |
| Does a request arm the queue on Vercel? Relay's serverless app, its queue subscriber and the queue package's own local server, on one machine | A local script with `vercel.queue.embedded` | **Found before the release:** no. `TokenResolutionError`, nothing was sent, and only `last_failure_s` showed it. The token arrives as a header of the request and nothing handed it on |
| The same after the fix, with a customer who says nothing and no page open | The same script | The reminder went out 24 seconds after it was due and the next deadline was armed. The messages hold a time and nothing else |
| **The live site**, 03:24 to 04:58 UTC: four customers who say nothing, and nobody on the site when anything was due | Times read from the database afterwards | All four got the reminder 3 to 19 seconds after its time, and the desk got the case 29 to 31 seconds after its time. The queue works in steps of 30 seconds |
| The token of a request reaches the queue and is not kept for the next one | `pytest tests/integration/test_delayed_work.py` | PASS, with the real package |
| A time taken back, changed or only repeated while the TMS has not answered yet, and an address that is still being written | `pytest tests/integration/test_submission_review.py` | PASS. The old time is never sent, the same time stays booked, the address is finished first |
| **Check the TMS again** after the customer took a booking back, once with a booking the TMS had made and once without | The same file | It finds the first and only reports the second. Nothing is sent |
| A lost reply to an address change in the demo's own TMS, and what is stored there | `pytest tests/integration/test_lost_reply_demo.py` | Settled by reading the shipment. The street is encrypted at rest |

## Another address in any case (run on 2026-12-27)

| Check | Command | Observed |
| --- | --- | --- |
| 45 new chats that name another place in a case that is not about the address, first score | `pytest tests/integration/test_another_address.py` on the version before | 38 of 45 went wrong there, for example a booking for the old address |
| The same file now, with taking it back, "right here at home", a street without its PIN code, floors and gates that are no other address, and where somebody is | The same command | 124 passed |
| "I'm at Flat 12B, ask him to call before coming" and "we are at my sister's place, send it on the 16th" | The full check before the release | **Found there:** the first version took both for another address. Fixed, with 29 more tests around them |
| Words around an address ("please send it to my office at ...") in 264 typed addresses | A local script on both versions | The street line had missing or extra words in 84 before, in 25 now |
| Yes, no and doubt after the change: 390 answers and 65 traps | A local script | 8 were asked again, none booked by mistake |
| Random conversations | `RELAY_FUZZ_RUNS=60 pytest tests/integration/test_fuzz.py` with two seeds | 120 conversations, all passed |
| An address change on the TMS sandbox with an own test shipment | A local script | The shipment shows street, landmark, city and PIN code exactly as sent, and the timeline has `ADDRESS_UPDATED` |

## A yes in the customer's own words (run on 2026-12-27)

| Check | Command | Observed |
| --- | --- | --- |
| 98 clear yeses with something beside them, and 40 answers that leave the question open, in English, Hinglish, Hindi and Tamil | A local script on the version before and on this one | Asked again: 47 before, 3 now. Open answers booked: 0 and 0 |
| The first attempt, which only made the word lists longer | 78 new sentences, written after it | **It helped none of them:** 51 asked again before and after. It was replaced by topics with closed word lists (`consent.py`, `_ADDED`) |
| 50 more new sentences, written after the topics, first score | The same script | Asked again: 45 before, 3 now. Those 3 were read after one more change |
| 136 traps: another house, a doubt, a question, a complaint, cash that is missing | The same script | 8 were booked by the version before, for example "haan, papa ke ghar bhej do". Now none |
| All these sentences for good, together with the older ones: 1370 replies in 14 languages, each through the whole engine and the simulated TMS | `pytest tests/unit/test_consent.py tests/integration/test_confirmations.py` | PASS |
| "Yes, flat no 14, 2nd floor" books, and the desk shows the door as a note for the delivery team | `pytest tests/integration/test_yes_means_this.py` | PASS. Before, "no 14" was read as a no and Relay asked for a landmark |
| "H.No 14", "near Apna Bazaar" or "Mera Ghar Society" in an English chat | `pytest tests/unit/test_nlu.py` | The chat stays English. **Found on the live site:** one address with "H.No" was answered in Hinglish |
| Two house numbers ("14/2 not 14", "12 nahi 21"), and a street sent after the house number | `pytest tests/unit/test_address.py` | The number the customer means is kept, and no part of the address is lost |
| The release before this one on the live site, played as the evaluator plays it, against the TMS sandbox | Six synthetic chats, read back from the TMS | Payment, address, day and slot right in all six. The "H.No" chat had the fault above |

## Two wishes in one message (run on 2026-12-26)

| Check | Command | Observed |
| --- | --- | --- |
| The payment and a time, an address and a time, a time and then the payment, all three at once, "yes, and bring it tomorrow morning". A no to one of them, cash after all, a Sunday, "not tomorrow", silence, a complaint, a person who takes over. In 14 languages where the wording matters | `pytest tests/integration/test_two_wishes.py` | 127 passed. Each change is read back and needs a yes of its own |
| "Tomorrow", said at half past midnight | The same file | Relay asks which day is meant when its turn comes. **Found in a browser at 00:48 IST:** the wish was dropped there, while every test passed, because the test clock says 10:30 |
| A yes written before Relay's newest question was on the screen, or sent as an answer to an older email | The same file, `pytest tests/integration/test_answers_by_email.py` | It changes nothing, the question is asked again |
| "No cash right now. Come on Monday evening" | The same file, `pytest tests/acceptance/test_acceptance.py -k test_21` | The evening is booked and nobody is asked to pay online. **Found by the full check before the release:** the first version read "no cash" as a wish to pay online |
| An evaluator that repeats its yes after a lost answer | `pytest tests/integration/test_recovery.py` | It hears the outcome again. Also found by the full check: the first version only asked for the day |
| Both wishes in a voice call | `pytest tests/integration/test_calls.py -k two_wishes` | Heard in one sentence, asked one after the other, both in the TMS |
| Random conversations, now with two wishes and with answers that come too early | `RELAY_FUZZ_RUNS=60 pytest tests/integration/test_fuzz.py` with three seeds | 180 conversations. One stopped at a rule of the test, which did not know a booking that was replaced after its time. The rule was corrected and the conversation passed. 120 more with two other seeds on the final code: all passed |
| The page | Chromium, phone and computer, local server | Payment, then the evening. Two quick yeses: the second one booked nothing. The same in Telugu with an address. **How it was booked** shows the first message, what was read back and the yes to it |

## An address that is right, and addresses as people type them (run on 2026-12-26)

| Check | Command | Observed |
| --- | --- | --- |
| "The address is correct, nobody came" | `pytest tests/acceptance/test_same_address.py` | The address stays and Relay asks for a day. Before, it asked for the whole address again |
| Newly typed addresses with "H.No", "pin code is", "near", a state, "please deliver to" | `pytest tests/unit/test_address.py` | Label words were left in 30 of 52 street lines before, in none now |
| A whole sentence around the address: "we shifted last week, now at 301 Orchid Towers, ...", "12 MG Road is wrong, it is 21 MG Road, ...", "aap 22, Gandhi Road par aa jao, ..." | 66 sentences in the four languages of the brief, written for this check. 37 of this kind are in the same file | Street line and landmark exact in 21 of 66 on the version before, in 60 now. The other six keep an extra word such as "house" |
| 153 ways to begin ("that's", "send it to", "bhai ye lo", "என்னோட அட்ரஸ்"), each with four ways to write the house number | The same file has 284 of them | 234 of 612 exact before, 609 now |
| Names and labels made of everyday words: "Flat 3, 12 Old Airport Road", "Old No 5, New No 7", "Pocket 4", "My Home Bhooja" | 34 in the same file | Kept whole. **Found while testing:** the first rule for old addresses cut "Old Airport Road" and "Room 45", so it was replaced |
| Messages of 4,000 characters without meaning | Ten kinds in the same file | Under 0.5 seconds each, where some took 4. The slowest kind found, "(1)(1)(1)", takes 1.3 |
| Answers to "which landmark is near you?", written after the rule for them | Local script, whole engine | 76 of 97 right on the version before, **93 of 97** at the first try of the new one, 96 of 97 now |
| Every sentence of the tests, sent as the answer to the landmark question | Local script, 3,205 sentences | 222 were stored as a landmark before, 82 now, and most of these name a place |

## A TMS that fails and loses its replies (simulation, run on 2026-12-26)

40 chats each time through the evaluator routes, against the simulated TMS. "Wrong" means that the TMS does not hold what the chat agreed on at the end, for example a booking, a return or an opt-out that is missing. A smaller run of this is a permanent test: `pytest tests/integration/test_lost_answers.py`.

| The TMS | Before | Now |
| --- | --- | --- |
| 30% of requests fail, half of the changes get no reply | 226 answers, 54 times HTTP 503, 24 wrong | 300 answers, no 503, 0 wrong |
| No change gets a reply | 160 answers, 140 times HTTP 503, 40 wrong | 300 answers, no 503, 0 wrong |
| Half of all requests fail | not measured | 285 answers, 9 times HTTP 503, 8 wrong, longest answer 58 seconds |

A page that nobody uses stops asking after 120 minutes, so that the free database can sleep: 44 / 44 checks in Chromium. A desk in use sent 59 MB an hour before and about 6 MB now.

## An address holds only the address (run on 2026-12-26)

| Check | Command | Observed |
| --- | --- | --- |
| "I was at home, nobody came" and a day while Relay collects an address, in 14 languages, and house numbers that look like a time | `pytest tests/integration/test_address_words.py` | 73 passed. Both faults were seen first: the sentence in 10 languages, the day in all 14 |
| "On the 11th" typed in English letters, in 10 languages | `pytest tests/unit/test_reading_rules.py -k typed_date` | 27 passed. 20 spellings were seen to be missed first |
| Whole chats with random answers in 12 languages: one language in each message, English in the desk's line, no remark in an address | Local script, 48 chats in each language | About 6,200 messages by Relay, no fault |
| The same on the live site at `4031035` | New demo accounts, 20:34 UTC on 25 December: "nobody came", an address, a day, a landmark in 5 languages. A typed date in 3 languages | 5 / 5 and 3 / 3. Evaluator 32 / 32 |

## A missed booking is booked again (run on 2026-12-26)

| Check | Command | Observed |
| --- | --- | --- |
| "That time has passed, which other day?" in 14 languages, 20 wordings in English and in English letters, a named day, a tapped day, a call, the order page, the desk, a case that waited for the team, a person who has the chat, a parcel delivered or booked elsewhere meanwhile, a lost reply, a double yes, silence | `pytest tests/integration/test_book_again.py` | 58 passed. On the version before, all 14 languages and all 20 wordings ended with the team |
| What earlier tests expected: a person takes over | `pytest tests/integration/test_offer_has_passed.py` | Changed to the new rule, all passed |
| The Telugu chat with taps on a day, a time and yes | Chromium, local server, the booked day moved back in the database and in the test TMS | 7 / 7 on a phone, 7 / 7 for a case that waited for the team, 7 / 7 on a computer. First run failed: only the database had been moved, the TMS still held a later booking, and Relay refused to book beside it |
| The order page after the booked time, in 14 languages | Chromium, local server | 36 / 36, the form for a new time is open |
| Live site, `b6efd5e`, 09:57 UTC | An own demo order booked for 25 December evening, opened a day later on a phone screen, in Telugu | 5 / 5. Days offered after 1.2 s, booked 3.7 s after the yes, the old booking `lapsed`, the new one `verified` in Relay's own test TMS, because the sandbox still refused the write |

## The demo while the TMS sandbox is out (run on 2026-12-26)

| Check | Command | Observed |
| --- | --- | --- |
| The sandbox itself | `POST /v1/sandbox/tenants`, `POST /v1/sandbox/ndr` and one booking on an own demo shipment, 07:03 to 07:15 UTC | HTTP 500 `INTERNAL` each time. Reads and `/health` answer 200. Relay marked the booking `uncertain` and did not call it booked |
| All five changes, a second visit, an account that moves to the sandbox later, an account whose sandbox goes out, no wait of five tries for the next visitor, and the evaluator's key never reaching the stand-in | `pytest tests/integration/test_practice.py` | 29 passed |
| Every button of the desk with a sandbox that refuses all writes | Local server, Chromium | 37 / 37 |

## The AI call always comes first (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Order of the two calls: AI first, manual only after it, a customer who wants a person, a language Relay may not use, two calls already, the next day, after a booking | `pytest tests/integration/test_person_calls.py tests/integration/test_calls.py` | 34 and 177 passed |
| The first message's English line | `pytest tests/integration/test_english_lines.py` | 57 passed. The Telugu one was seen to fail before the fix |
| The flow in the browser, with windows and Windows-style scroll bars | Local server, stand-in speech | 24 / 24 |
| Which window is in front after each press, and after the desk is loaded again | A plain Chromium without test helpers, which report every tab as visible | 6 / 6 with windows, 6 / 6 with tabs |
| The same on the live site at `b953f30` | New browsers, new demo accounts, 20:05 UTC | Call flow 24 / 24, window in front 6 / 6, guide 18 / 18, evaluator 32 / 32, no error in the live log |
| Other browsers | Safari and Firefox on a computer | **Not run** |

## Mailbox and Ola key on the live site (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Gmail sign-in and sending | **Email** in a new test chat, address at `.invalid` | 200 after 3.5 s: signed in, mail accepted, received by nobody |
| Real mailbox: code arrives, answer is read | Needs a person's mailbox | **Not run** |
| Ola with the owner's key | **Use my current location** on the live order page, four public places | Ola: 401 four times. OpenStreetMap filled in all four |

## Ola Maps as a second map (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Address, landmark, one place and no mixture, fallback in 14 cases, daily limits, key and position never logged, chat without Ola | `pytest tests/integration/test_ola_maps.py tests/integration/test_where.py` | 55 passed, stand-in answers |
| Order page and chat with both maps, then a refused key | Chromium, laptop and phone, local server, stand-ins for both maps | **7 / 7** and **7 / 7** |
| The real services with a wrong key | `maps.address_at` for a public place in Bengaluru | Ola: 401. OpenStreetMap: street, city and PIN code. 4.2 s together |
| An address from the real Ola Maps | Needs a key | **BLOCKED** |

## Nobody needs a key to look at Relay (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Start from a clean copy, without `.env`, key or token | `git clone`, `docker compose up --build`, Docker 29.9, Compose 5.7. The base image had this machine's proxy certificate added | Healthy, all migrations applied, no value asked for |
| First visit there: app, desk, `/ops`, `/ops?staff=1`, a chat address without its key | Chromium, http://localhost:8000 | **9 / 9** |
| The ten steps of the guide, pressed one after another | Chromium, http://localhost:8000, simulated TMS, no language model | **18 / 18** |
| First visit and the ten steps on the live site, release `911023a` | Chromium, live site, new sandbox account | First visit **9 / 9**. The steps **failed** at number 5: the contact button could be pressed before its list had come |
| The ten steps on the live site, release `bae6bef` | The same | **18 / 18** |
| Open pages, closed staff desk, the names in the guide, no key asked on the desk | `pytest tests/integration/test_open_without_a_token.py tests/integration/test_pages.py` | Pass |

## The import goes on by itself (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Import on the live site, release `a2a8780` | Chromium, live site, new sandbox account | **Failed:** stopped at 1,050 of 2,002 after one 503. A second run ended after 68 s, 4 pages asked for again |
| Two failures and on to the end, a pause during the wait, a refused key, six failures | Chromium, laptop and phone, local server, stand-in answers for the import | **7 / 7** and **7 / 7** after the change |
| Import on the live site, release `6266d05` | Chromium, live site, new sandbox account | All 2,002 in 70 s, 3 pages asked for again |
| A refused key and the daily limit are told apart from "no answer" | `pytest tests/integration/test_feed.py` | Pass, 25 in the file |

## How it was booked (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Corrections, a day and a time in two messages, a question before the yes, all 14 languages, order page, operator, changed in the TMS by somebody else, a fault in Relay put in by hand, lost answer, TMS down, the courier has come since, another account | `pytest tests/integration/test_proof.py`, simulated TMS | Pass, 34 in the file |
| The dialog on laptop and phone, the copied text, the rarer results, a server error | Chromium, local server | **15 / 15** and **15 / 15** |
| The dialog on the live site, release `a2a8780` | Chromium, live site, a booking in the TMS sandbox | **14 / 14** |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **5,873 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |

## Write English, the customer reads their own language (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| What is hidden from the model, a lost, doubled or invented placeholder, limits, a model that is down, what the customer's page receives | `pytest tests/integration/test_reply_in_english.py`, against a stand-in | Pass, 54 in the file |
| Translate, read the line back, change the text, change the case, send, send as it is | Chromium, laptop and phone, local server, stand-in for the model | **25 / 25** and **25 / 25** |
| The same sentences with the real models, first live run, release `54f0869` | Own script, live site, sentences written for this run | **Failed:** refused after about twelve translations in a minute, half of them needed the second model, one line came back in Telugu |
| The same after the corrections, release `a2a8780` | Own script, live site | **20 / 20** in Telugu, Hindi, Tamil and Kannada. 1.4 s in the middle, 1.5 s at most |
| Is a read-back really English? Share of words on the English list, sentences from the live runs and seven Indian languages in Latin letters | Own script | English 67 to 100%, the others 8 to 38%. Half is required |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **5,836 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |

## Use my current location fills in the address (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Address from a position: fields, PIN code not served, map down or slow, limits, pace, what is sent to the map, positions outside India | `pytest tests/integration/test_where.py`, against a stand-in | Pass, 24 in the file |
| Chat, order page and desk: fill in, correct, send, read-back, yes; refused permission; no map | Chromium, local server, stand-in for the map | **22 / 22**, **12 / 12** and **3 / 3** |
| The real map through Relay: public places in Bengaluru, Hyderabad, Chennai and Delhi | Own script, local server, OpenStreetMap | **4 / 4** with the right city and a PIN code, in 1.7 to 2.2 s. A second request for the same place 0.06 s. London is refused |
| The map alone: seven public places | Own script, OpenStreetMap | Street and city right in 7 of 7, the PIN code wrong in 2 of 7 |
| Time until the desk shows that the customer has opened the chat, 300 ms per request | Chromium, local server | Telugu **26.8 s** before the fix, **1.8 s** after. English 1.5 s in both |
| The same on the live site, release `54f0869` | Own script and Chromium, live site | **4 / 4** in 2.1 to 2.6 s. The desk shows the customer after 1.9 s (Telugu), 1.6 s (Hindi) and 1.2 s (English) |
| Evaluator routes and all languages, release `54f0869` | Own scripts, live site, new sandbox accounts | **32 / 32** and **94 / 94** |

## Relay calls first, then a person (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Who may ring and when, takeover, STOP during the call, microphone refused, app closed, networks that cannot reach each other, the encrypted offer and its deletion | `pytest tests/integration/test_person_calls.py` | Pass, 23 in the file |
| One contact only: a ring that was sent to the phone as a notification, and no reminder after it | `pytest tests/integration/test_alerts.py -k "reminder"` | Failed before the fix: the customer got the ring and then the reminder. Pass now |
| A call between two browsers with real sound: connected, heard on both sides, mute, a booking during the call, decline, give up, hang up, STOP, closed page | Chromium, two browsers, local server | **29 / 29**. Connected 0.4 to 0.8 s after the customer answered. **Both ran on one machine**, so no strict network was in between |
| The brief, both sides on one computer, no microphone, no connection | Chromium, local server | **19 / 19** |
| The same call on the live site, release `2f6db1a` | Chromium, two browsers, live site | **29 / 29**, connected 1.1 s after the answer. **Both ran on one machine** |
| Ordinary words that may be sent for translation, against 5,000 public Indian names | Own script | Four matches, all ordinary words. Of 1,058 test messages in Indian languages 977 may be sent, 724 of them whole |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **5,771 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |

## A chat every operator can read (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| English lines: what is hidden, what stays here, a changed placeholder, limits, a model that is down | `pytest tests/integration/test_english_lines.py`, against a stand-in | Pass |
| Height of the conversation in the case "The customer asked for a person" at 1279 × 676 | Chromium | 209 px before, **291 px** after |
| English lines with the real model, release `5ccbfa0` | Chromium, live site, sentences written for this run | **9 / 9**: Telugu 1.3 s, Tamil 1.4 s, Hindi 0.9 s, Bengali 1.6 s |

## Every language heard in a call, and a desk that fits a laptop (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Nothing heard in the chat's language: Telugu, Tamil and Hindi in an English chat | `pytest tests/integration/test_calls.py -k "misses_in"`, against a stand-in | Failed before the fix, pass now |
| A noise heard as "yes" in four languages after a silence books nothing | `pytest tests/integration/test_calls.py -k "never_taken_for_a_yes"` | Three of four failed on the first version of the fix, pass now |
| An address nobody can find names the wrong field; short real addresses pass; the PIN code while typing; the TMS limit | `pytest tests/integration/test_desk_actions.py` | Pass, 38 in the file |
| Height of the conversation on the desk, in a new Telugu case | Chromium, seven window sizes from 1100 × 560 to 1920 × 950 | 16 px before at 1279 × 676, **212 px** now. The others: 100 px at 1100 × 560, 182 px or more elsewhere |
| Both sides by one person at 1279 × 676: refused PIN code, corrected address, call, ring, answer, language changed in the call | Chromium, local server, then the live site | **14 / 14** and **14 / 14** |
| Telugu speech in an English and in a Tamil chat, live | One spoken sentence with a day and a time | Understood in both. Relay went on in Telugu in the first, in Tamil in the second |
| Loudness of the voices | `ffmpeg` on two sentences in twelve languages | -12.8 to -17.4 LUFS. Telugu is in the middle, so nothing was changed |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **5,706 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |

## Picking up a call, and quicker first answers (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| The error log of the live site | Vercel runtime errors | `KeyError: 'brand'` three times at 11:11 UTC, in a call. None from 12:00 to 12:58 UTC |
| "Hello" as the first words of a call, 14 languages; every spoken sentence needs only what the written one needs | `pytest tests/integration/test_calls.py -k "hello or spoken_sentence"` | All failed before the fix, pass now |
| "Yes, tell me", "say that again", "one minute", "call me later" in 14 languages; a repeated offer books nothing; "bye" beside a wish ends no call | `pytest tests/integration/test_calls.py` | Pass, 162 in the file |
| Three empty answers in a chat bring a person; a customer who asks for a moment keeps the chat | `pytest tests/integration/test_confirmations.py tests/integration/test_whole_chats.py` | Pass. The first full run had three failures here and in the masking of the place name Kothapet, caused by the new words. Fixed before the release |
| Who speaks which language, and what happens when the faster voice is refused | `pytest tests/unit/test_sarvam_client.py`, against a stand-in | Pass |
| Time to make one spoken sentence, live, from the metering | 144 sentences before, 18 after, about 50 characters each | Median 1.10 s before, **0.81 s** after; slowest tenth 1.56 s and 1.00 s |
| The voice in twelve languages, live | One ring each | Twelve of twelve voiced. Whether they sound natural was not judged by a person |
| Preparing the word lists of all languages, one process | Own script | 5.3 s before, **1.5 s** after, and done right after the start |
| Small requests on a new process while that happens, one processor | Own script | 3 ms without it, 31 ms at first, **8 ms** after requests were given their turn more often |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **5,683 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Calls in the browser | Chromium, local server, stand-in speech | **63 / 63** |

Live results of the release are in [status.md](status.md#picking-up-a-call-and-quicker-first-answers-25-december).

## Exact places, answers by email, the courier's note (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Live site, before the fix: five failure reasons in 14 languages, eight of them also in English letters, through the evaluator routes, result read from the TMS | Own script, sentences written for this run | **80 / 94**. All 14 misses were addresses: a fault in reading landmarks |
| The same after the fix, release `ffe0ca9` | The same sentences | **94 / 94**. Slowest reply per chat: 1.6 s in the median, 6.2 s at most |
| 188 ways to write a landmark, 14 languages | Own script | 60 read before, **186** after |
| Location, map link and DIGIPIN: reading, read-back, storage, STOP, takeover, both published examples of India Post | `pytest tests/unit/test_place.py tests/integration/test_exact_place.py` | Pass |
| The location button | Chromium with a set position, chat and order page | **12 / 12** and **3 / 3** |
| Cities in every script, and from the PIN code | `pytest tests/unit/test_address.py` | Pass. In the first live run after the location was added, "పుణె" and "புனே" had stayed in the street line, with the old city behind it |
| Answers by email: who may answer, quoted text, signatures, automatic replies, the same mail twice, STOP, a broken mail, a refused login | `pytest tests/unit/test_inbox.py tests/integration/test_answers_by_email.py`, against an encrypted IMAP server inside the test | Pass. **Not run against Gmail** |
| Email switched on in the chat, two answers, a booking, seen live in the chat and on the desk; calendar file | Chromium, stand-in mailbox | **5 / 5**. An answer was in the open chat after 7.9 s |
| "Nobody came" in 14 languages: noted once, counted once, listed by Ask Relay | `pytest tests/integration/test_open_slots.py tests/integration/test_copilot.py`; Chromium | Pass; **4 / 4** |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **5,624 passed**, 1 skipped (the private replay, run separately, **300 / 300**). 676 of the new ones check that each city name is hidden from language models |
| The other pages | Chromium, local server; speech was a stand-in | Desk buttons **37 / 37**, on a phone **40 / 40**; calls **63 / 63**; chat page in 14 languages **92 / 92**, also after a booked time; two chats 28 / 28; late orders 36 / 36; finished cases 15 / 15; alerts 15 / 15; no answer 6 / 6; Copilot 11 / 11; eight widths 32 / 32; no contrast or naming faults |

## A fresh look for every page (run on 2026-12-25)

Colours, type, spacing and motion changed. Page texts and server code did not, apart from the colours of the emails.

| Check | How | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,693** tests passed and 1 skipped (the private replay, run separately, **300 / 300**) |
| Contrast, names and roles | axe-core, twelve pages: list, order, address form, booked order, chat and desk, on a phone and a computer | **No violations** |
| Nothing wider than the screen | Chromium, list, order, chat and desk at 320, 360, 412, 600, 768, 900, 1100 and 1920 px | **32 / 32** |
| 14 languages, before and after a booked time has passed | Chromium, chat page and order details | **92 / 92** and **92 / 92** |
| Every desk button | Chromium | **37 / 37**, on a phone **40 / 40** |
| Calls, two chats, late and finished orders, alerts, no answer, Copilot | Chromium, speech was a stand-in | **63 / 63**, 28 / 28, 36 / 36, 15 / 15, 15 / 15, 6 / 6, 11 / 11 |
| The chat inside a page on another address | Chromium, phone and computer | **8 / 8**: it opens, answers and closes |
| Work per frame | Chromium metrics, phone and computer size: scrolling, opening an order, going back, choosing a time, opening the chat | At most 2.7 ms of main-thread work per frame, on the live site 2.4 ms. 8.3 ms are available at 120 frames per second. One frame is late (29 to 35 ms) when an order opens. **Not measured on a real 120 Hz screen** |
| Font for Latin letters | File size | 25 KB, it was 48 KB |

On https://relay-ndr.vercel.app at commit `624a898`, 25 December, 10:11 to 10:20 UTC, with new browsers and new TMS sandbox accounts:

| Check | Observed |
| --- | --- |
| Customers through the evaluator routes, result read from the TMS | **32 / 32**, slowest reply 2.2 s |
| Typed messages, short forms and spelling mistakes in many languages | **44 / 44**, median 0.4 s, slowest 2.5 s, none without an answer |
| Desk buttons, on a computer and a phone | **37 / 37** and **40 / 40** |
| "Call me", real speech | **13 / 13** |
| Two windows, Copilot, brand settings | 19 / 19, 11 / 11, 6 / 6 |
| Contrast, names and roles on twelve pages | **No violations** |
| Errors on the server in that hour | None |

The first run of the suite had one failure in 4,693. That test sorted changes by time while its clock stood still, so their order was left to the database. Its clock moves now.

## "Call me", and "I got the parcel" (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Who is rung, who is not, and where the case is afterwards: 22 ways to ask in 14 languages, 11 other wishes, limits, an operator in the chat, no open device, the evaluator routes | `pytest tests/integration/test_calls.py` | **123 passed** |
| "I got the parcel": 32 ways to say it, 26 sentences that mean something else, before and after an offer and a booking | `pytest tests/integration/test_parcel_came.py` | **78 passed** |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,663 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages with jumps of up to a week | `pytest tests/integration/test_fuzz.py`, seeds from 361300 | **480 / 480** kept every rule (14 turns each) |
| The reported case: ask for a person, write "Call", decline, get a call from the desk, hang up; an operator in the chat lets Relay call and a delivery is booked | Playwright Chromium, two phone screens, recorded voice, stand-in speech service | **12 / 12**. The phone rang 0.3 s after "Call" |
| The other pages | Playwright Chromium, local server | Calls **51**, buttons on a phone **40**, chat page in 14 languages **92**, two chats **28**, finished cases **15**, alerts **15**, no answer **6**, Copilot **11**, none failed |
| Live site, release `6ebd22b`, from 08:36 UTC | The reported case on two phone screens; 44 quick messages; 32 customers through the evaluator routes; Playwright on the live site | **13 / 13**: rang 1.9 s after "Call", the desk's call spoken by Sarvam. **44 / 44** answered, median 0.34 s, slowest 2.17 s. **32 / 32** customers. Buttons **37** and **40**, two windows **19**, Copilot **11**, none failed |
| Live site, same release: "I got the parcel" in nine chats, and four sentences that mean something else | Chats through the evaluator routes | **7 of 9** and 4 of 4 right. "Parso hi le liya" was offered other days, "collected it last night" was told that nights are not possible |
| The same after the fix, with 19 more wordings that name a past day | `pytest tests/integration/test_parcel_came.py` | 21 of the new tests failed before, **106 passed** after |
| Conversation fuzzing on that branch | `pytest tests/integration/test_fuzz.py`, seeds from 411300 | **479 / 480**. "The courier did not call me", three days after an offer, got the old day again: a fault, fixed with a test that failed before |
| Lint, full suite and fuzzing after both fixes | `ruff check .`, `pytest`; `test_fuzz.py`, seeds from 411300 and 481300 | **4,693 passed**, 1 skipped (the private replay, run separately, **300 / 300**). **960 / 960** kept every rule |
| Live site, release `acec44f`, from 09:01 UTC | The same chats and two more wordings; the reported call case; 44 quick messages; 32 customers through the evaluator routes | "I got the parcel" **11 of 11**, other sentences 3 of 3. Calls **13 / 13**, rang after 0.8 s. **44 / 44** answered, median 0.54 s, slowest 3.0 s. **32 / 32** customers. No runtime errors |

## A booked time ends with its part of the day (run on 2026-12-25)

| Check | Command | Observed |
| --- | --- | --- |
| Live site, release `351d98f`, 12:44 in India: an offer and a booking for that morning | Two chats through the evaluator routes | The offer was replaced by the evening and booked after a yes. The booking was still called "today, morning": a fault, fixed on this branch |
| One minute before and at the end of each part of the day; "I got the parcel" on the booked day; the state for the order page | `pytest tests/integration/test_offer_has_passed.py` | Pass. All 7 new tests failed before the change |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,544 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages with jumps of up to a week | `pytest tests/integration/test_fuzz.py`, seeds from 321300 | **480 / 480** kept every rule (14 turns each) |
| The pages | Playwright Chromium, local server; the booked day moved back in the local database | Order page after the booked time **36**, chat page in 14 languages **92** and **92**, finished cases **15**, buttons on a phone **40**, two chats **28**, calls **12** and **7**, none failed |
| Live site, release `77ba492`, from 07:51 UTC | The chat that showed the fault; 44 quick messages; 32 customers through the evaluator routes; Playwright on the live site | "Your re-delivery was booked for Fri, 25 Dec (today), morning, and that time has passed." **44 / 44** answered, median 0.39 s, slowest 4.32 s. **32 / 32** customers. Buttons **37** and **40**, two windows **19**, Copilot **11**, none failed. "I got the parcel" got "You're welcome": a fault, see the table above. The order page after a booked time was not seen live |

## Customers who come back later (run on 2026-12-24)

| Check | Command | Observed |
| --- | --- | --- |
| Coming back the same evening, a day, two days and three weeks later, with ten kinds of message; after a booking; the reminder; "it came" and "it did not come" in 13 languages | `pytest tests/integration/test_offer_has_passed.py` | Pass. On release `1e366f9` 56 of the 74 tests in this file and the next one fail |
| A demo account after four days, a lent key after its time, a STOP that waits for the key | `pytest tests/integration/test_key_expiry.py` | Pass |
| Ten messages, each in a chat of its own, after four kinds of offer and at four later times | One-off script on both versions | Release `1e366f9`: **6 of 160** crash (IndexError), all after "any time" and on the evening of the offered day. This branch: **0 of 160** |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,537 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages, now with jumps of up to a week | `RELAY_FUZZ_RUNS`, `RELAY_FUZZ_TURNS`, `RELAY_FUZZ_SEED` with `pytest tests/integration/test_fuzz.py` | **960 / 960** kept every rule (14 turns each) |
| The pages | Playwright Chromium, local server | Buttons on a phone **40**, finished cases **15**, 14 languages **92**, two chats **28**, alerts **15**, no answer **6**, calls **51**, Copilot **11**, none failed |
| Release `351d98f` on the live site, 19:51 to 19:55 UTC | 44 quickly typed messages, stories in 14 languages, 32 played customers, brand settings, Playwright Chromium | All answered, median **0.41 s**, slowest 2.7 s. 11 needed a model: Groq answered **8**, Sarvam 3. **32 / 32**, desk buttons **37** and **40** (phone), two windows **19**, Copilot **11**, no page asks for a password |
| Release `1e366f9` on the live site, 18:32 to 18:37 UTC | 44 quickly typed messages, stories in 14 languages | All answered, median **0.44 s**, slowest 3.2 s. 8 needed a model: Groq answered **5**, Sarvam 3 |
| The same release: evaluator routes and pages | 32 played customers, brand settings, Playwright Chromium | **32 / 32**, desk buttons **37** and **40** (phone), two windows **19**, Copilot **11**, no page asks for a password |

## The language they type, and days that are taken (run on 2026-12-24)

| Check | Command | Observed |
| --- | --- | --- |
| Messages in English letters in ten languages, each in chats opened in five; "all day" in ten languages; a day that is taken | `pytest tests/integration/test_customers_language.py` | **91** pass |
| No bare question after a model's reading | `pytest tests/integration/test_groq.py` | Pass |
| 80 messages written before the last words were added | Script, no model | Right language in an English chat **71** (64 before), in a Tamil chat **59** (48 before) |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,447 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=120 RELAY_FUZZ_TURNS=14`, seeds 36300, 46300, 56300 and 66300 | **480 / 480** |
| The language read in 499 messages of the private pilot chats, in three chat languages | Local script, totals only | No change |
| The pages | Playwright Chromium, local server | Two chats **28**, languages **78**, finished cases **15**, desk buttons **40** (phone), all passed |
| Release `ebb1ba4` on the live site, 17:12 to 17:16 UTC | 32 quickly typed messages, stories in 14 languages | All answered, median **0.58 s**, slowest 2.6 s. 9 needed a model: Groq answered **8** in 0.4 to 0.8 s, Sarvam 1 |
| The same release: evaluator routes and pages | 32 played customers, brand settings, Playwright Chromium | **32 / 32**, desk buttons **37** and **40** (phone), two windows **19**, Copilot **11**, no page asks for a password |

## Kind replies, quick typing, and Groq on the live site (run on 2026-12-24)

| Check | Command | Observed |
| --- | --- | --- |
| Illness, a death, a gift and a new watchman in 14 languages; quick typing; claims to have paid; "before Saturday"; one of two days | `pytest tests/integration/test_kind_replies.py` | **159** pass, without a model |
| Groq is asked again when its own waiting time is over | `pytest tests/integration/test_groq.py` | Pass |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,354 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=120 RELAY_FUZZ_TURNS=14`, seeds 26300, 36300, 46300 and 56300 | **480 / 480**. An earlier run stopped in one chat because the test took "Return this parcel?" for a question about a new time. The test is corrected |
| The pages | Playwright Chromium, local server | Two chats **28**, languages **78**, desk buttons **37** and **40** (phone), finished cases **15**, no-answer cases **6**, two windows **19**, alerts **15**, Copilot **11**, calls **51**, all passed |
| Real Groq and Sarvam, release `8aefe24` | Stories in 14 languages on the live site, 15:06 UTC | Every message answered. Groq answered **5**, then HTTP 429 four times. Sarvam answered **18**. Model time 0.35 to 0.85 s |
| Reply time on the live site, release `8aefe24` | Script, measured by the client | Plain reply **0.32 to 0.35 s**, booking 0.8 s, a reply that needs a model 1.0 s |
| Evaluator routes on the live site, release `8aefe24` | 32 played customers with the TMS sandbox, brand settings | **32 / 32**, all brand settings |

## Replies that react, spelling mistakes, and Groq (run on 2026-12-24)

Run on a local server. A stand-in plays Groq and Sarvam, so these rows say nothing about how well the real models read.

| Check | Command | Observed |
| --- | --- | --- |
| Everyday messages while the team has the case, after a booking, a return and a finished chat | `pytest tests/integration/test_keeps_helping.py` | **134** cases pass. Each message gets an answer to what was said |
| Spelling mistakes, and real words that look like one | `pytest tests/unit/test_typing_mistakes.py` | Pass. A yes is never guessed: "yess" is on the list and counts, "yez" is not and does not |
| Why the delivery was missed, 14 languages | The same file | Pass |
| Groq first, Sarvam standing in for a refusal, an error, a slow or an unreadable answer | `pytest tests/integration/test_groq.py tests/integration/test_model_outage.py` | Pass. With neither, the rules answer |
| The model's kind sentence | `pytest tests/unit/test_opening.py` | Sentences with a day, money, a promise, a request or another language are left out |
| Personal details | `pytest tests/integration/test_model_reading.py` | Names, numbers and unknown words reach neither company |
| Conversation fuzzing in 14 languages, half of it with Groq first, and a model that also offers false sentences | `RELAY_FUZZ_RUNS=60 RELAY_FUZZ_TURNS=14`, seeds 19100, 29100, 39100, 49100, 21900, 31900, 41900 and 51900 | **480 / 480**, no false sentence shown. Seed 49100 first failed in one chat: the team sentence came twice. Fixed, with a test |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **4,190 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| The owner's two chats | Playwright Chromium on a phone screen | **28 / 28**. Replies in about 0.1 s when the rules read the message, 0.6 s with a stand-in that takes 0.5 s |
| 32 customers through the evaluator routes, brand settings, opening an account, real sandbox | Local scripts and Playwright Chromium | **32 / 32**, all brand settings, **11 / 11** on a computer and on a phone |
| The other pages, run before the last change to the wording of a repeated reply | Playwright Chromium | Calls **51**, desk buttons **37** and **40** (phone), two windows **19**, languages **78**, alerts **15**, finished cases **15**, Copilot **11**, all passed |

## Every message gets an answer (run on 2026-12-24)

Found on the live site: four messages after the reminder, no answer. Run on a local server. "Real sandbox" means the live TMS sandbox.

| Check | Command | Observed |
| --- | --- | --- |
| Nine kinds of message in 13 situations | `pytest tests/integration/test_always_answered.py` | Before: **80 of 117** without an answer. Now **117 / 117** answered. Silent only after STOP, during a takeover and after a person replied |
| The same Telugu chat | The same file, and Playwright Chromium on a phone | Each message answered, and the chat ends in a booking |
| Wanting or refusing the parcel, 14 languages | `pytest tests/unit/test_wants_it.py` | Pass. A refusal is never read as wanting it |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,701 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages, now with "no message without an answer" | `RELAY_FUZZ_RUNS=60 RELAY_FUZZ_TURNS=14`, seeds 810000, 820000, 830000 and 840000 | **240 / 240**. The version before fails the new rule |
| 32 customers through the evaluator routes, brand settings, opening an account, real sandbox | Local scripts and Playwright Chromium | **32 / 32**, all brand settings, **11 / 11** on a computer and on a phone |
| Everything else on the pages | Playwright Chromium | Calls **51**, desk buttons **37** and **40** (phone), two windows **19**, alerts **15**, finished cases **15**, Copilot **11**, languages **78**, inside another website **8**, all passed |

## Voice calls and the TMS feed (run on 2026-12-24)

Run on a local server with the real TMS sandbox. Speech in the calls comes from a stand-in for Sarvam, so these rows say nothing about how well real speech is understood.

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,374 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| When Relay may ring | `pytest tests/integration/test_calls.py` | 82 tests pass: not after STOP, not while a person has the case, not at night, twice a day at most, one ring instead of the reminder, the reminder message if no device rang |
| A whole call | Playwright Chromium with a recorded voice as microphone | **51 / 51**: ring, answer, book, mute, silence, no microphone, STOP, two windows, speech service down, Urdu, phone and computer |
| An address in a call | `test_an_address_is_typed_and_never_reaches_the_speech_service` | Pass. Audio is refused while an address is given |
| Speech cost of a call that ends in a booking | Sum of the metered use, nothing cached | **₹0.84 to ₹1.00** in English, Hindi, Tamil and Telugu for what Relay says, at the published price. Listening adds about ₹0.01 per second |
| **Import of a whole TMS account**, real sandbox | Playwright Chromium, computer and phone | **15 / 15** each. 2,002 deliveries in **71 s** with the 30-a-minute limit, one page asked for again after a sandbox error, 20 customers contacted in under 0.8 s |
| Import when things go wrong | `pytest tests/integration/test_feed.py` | 24 tests pass: failing pages, TMS down, two windows, a step that died, deliveries settled meanwhile, requests kept free for a customer |
| **Opening an account with a TMS key**, real sandbox | Playwright Chromium, computer and phone | **11 / 11** each. A chat started through the evaluator route is on the desk within a second. The key is not kept in the browser |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios** |
| 32 customers through the evaluator routes, and brand settings, real sandbox | Local scripts | **32 / 32** and **6 / 6** |
| Everything else on the pages | Playwright Chromium | Desk buttons **37** and **40** (phone), two windows **19**, alerts **15**, finished cases **15**, Copilot **11**, languages **78**, voice notes **15**, inside another website **8**, all passed. axe-core: no violations |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=40 RELAY_FUZZ_TURNS=14`, seeds 321226, 331226, 341226 and 351226 | **160 / 160** |

## Real speech on the live site (run on 2026-12-24)

Commit `ecd8088`, 10:50 to 10:58 UTC, and again at `90840a5`, 11:04 UTC, after two fixes. No person was called. The customer's part was a synthetic voice: Sarvam's own, which is an easy case for Sarvam, or the robotic voice of espeak, which is a hard one.

| Check | Observed |
| --- | --- |
| English, robotic voice: "Tomorrow evening please", "Yes" | **Booked**, confirmed by the TMS. Both answers written down correctly |
| Hindi and Tamil: Sarvam's voice names the day, then the robotic voice says "हाँ" / "ஆம்" | **Booked**, confirmed by the TMS, in both |
| Telugu: Sarvam's voice names the day | Understood and read back. Not taken further |
| Hindi, Tamil, Telugu: two words in the robotic voice | First **0 of 3**: the service had to guess the language and wrote English words. Now that it listens in the chat's language, **2 of 3**. Hindi ends in a booking. Telugu: the day is understood, the robotic "అవును" is not. Tamil: **FAIL**, still not understood. Relay asked again each time and booked nothing it had not understood |
| "Stop. Do not contact me again." | Opt-out in the TMS, a new call refused. First Relay said "Please look at your screen for this". Now it confirms aloud that no more messages will come: **PASS** |
| Time from sending an answer to Relay's first words | 1.7 to 5.7 s, the longest when a booking is written first |

## Plainer design and cost per rescue (run on 2026-12-24)

Run on a local server with the real TMS sandbox, 05:50 to 06:35 UTC.

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,242 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios** |
| 32 customers through the evaluator routes, then the TMS | Local script | **32 / 32** |
| Brand settings, real TMS sandbox | Local script | **6 / 6** |
| Cost per rescued shipment | `pytest tests/integration/test_cost.py`, and `RELAY_SAMPLE_FILE=<the file> pytest -s tests/test_replay.py` | 4 tests pass. On the 300 samples: 831 messages, 47 cases with a person, 97 re-attempts: **₹5.93, an estimate** ([prices and assumptions](runbook.md#cost-model)) |
| Order page and chat | Playwright Chromium | **25 / 25**, and 10 / 10 when things go wrong. 14 languages at four widths, 320 to 1,280 px, nothing over the edge |
| Desk, live chat, alerts, Copilot | Playwright Chromium | Buttons **37** and **40** (phone), two windows **19**, order card **19** and **6**, alerts **15**, finished cases **15**, Copilot **11**, languages **78**, all passed |
| Accessibility | axe-core on six views, phone and computer | No violations, after one on the order page was fixed |
| Work per frame | Chromium metrics, computer size | Under 0.7 ms of main-thread work per frame. **Not measured on a real 120 Hz screen** |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=40 RELAY_FUZZ_TURNS=14`, seeds 251226, 261226, 271226 and 281226 | **160 / 160** |
| **Live after the release** | The same scripts against https://relay-ndr.vercel.app, 06:45 to 06:52 UTC | 32 customers **32 / 32**, brand settings **6 / 6**, order page **25 / 25**, desk buttons **37** and **40** (phone), two windows **19**, Copilot **11**. The chat opens in Hindi, Tamil, Telugu or English with the phone |
| Secrets | Search of every commit on every branch for key formats, `.env` files and private data | None. Only test placeholders |

## The customer's app (run on 2026-12-24)

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,245 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| **32 customers on the live site** | Local script: evaluator routes, then the TMS | **27 / 32**. English, Hinglish, Hindi and Tamil, five reasons, STOP, wrong PIN, Sunday, a change of mind, a language switch, abuse |
| The same on this branch, real TMS sandbox | The same script, 05:29 UTC | **32 / 32**, slowest reply 1.8 s (3.1 s in an earlier run) |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios**, 05:29 UTC |
| Brand settings, real TMS sandbox | Local script: prepaid switched off, then a cash order | **6 / 6**. Not offered, a request for it goes to a person at once, a new time is still booked |
| Order page: every change, wrong and right PIN, search, back and forward, reload, the chat | Playwright Chromium, simulated TMS, then the real sandbox | **25 / 25** and **25 / 25**. 14 languages at four widths, 320 to 1,280 px, nothing over the edge |
| Inside another website | A page on another address, with a strict content policy | **8 / 8**. The chat opens there, and a site that is not listed is refused |
| Orders interface | `pytest tests/integration/test_orders.py` | Pass: two taps at once book once, a lost reply is found again, brand rules hold, a refusal is worded in the customer's language |
| Desk and chat again | Playwright Chromium | Two windows **19**, order card **19** and **6**, buttons **37** and **40** (phone), alerts **15**, finished cases **15**, Copilot **11**, all passed |
| Order page when things go wrong | Texts missing once, too many requests, the answer lost on the way back, offline, a broken address, two tabs | Three runs in a row without a failure. It found that taps in the first half second after opening an order were lost; fixed |
| Accessibility | axe-core on six views, phone and computer | No violations, after two on the desk were fixed |
| Work per frame | Chromium metrics, phone and computer size | About 1 ms of main-thread work per frame at most (1.07 ms), 8.3 ms available at 120 frames per second. **Not measured on a real 120 Hz screen** |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_TURNS=16` and `18`, seeds from 71000, 81000 and 93000 | First run 239 / 240: a second request to pay online. After the fix, with changes from the order page added: **700 / 700**. With changes switched off by the brand added (seeds from 120000 and 140000): **400 / 400**; the engine before that fix fails 4 of 30 |

## Live after release, and paying by scan (run on 2026-12-24)

The live rows were run on https://relay-ndr.vercel.app at commit `78836d9`, about 04:05 to 04:15 UTC, in practice chats on the TMS sandbox. The scan and phone payment fix came after them, so it is not covered by a live row.

| Check | Command | Observed |
| --- | --- | --- |
| **Live TMS sandbox**, before the merge | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios** |
| **Live model, new messages** | 29 unusual messages, right answers written first | 28 ran, one was stopped by the sandbox limit of 30 requests a minute. Four were answered by the rules. Of the 24 that reached the model: **17 right**, 1 rightly left unclear, 1 taken as a note for the delivery person, 3 without an answer, 2 read as something else. 0.9 to 2.5 s per reply. No wrong booking |
| Live, the 20 messages of the first run | Same list as "Live model, before the change" below | **17 / 19** right, against 3 / 19 before: 4 by the model, 13 by rules written with this list in view. The new messages above are the fairer measure |
| **Live, two windows, whole chats, Copilot** | Playwright Chromium | **19 / 19**. Three chats in English, Hindi and Telugu ended in the right booking. The Copilot answered three questions, one in Hinglish, in 0.6 to 1.0 s |
| Paying by scan or from the phone, before the fix | 39 messages in 14 languages, written before the rule, rules only | **0 / 39** understood. 17 / 17 messages about something else left alone |
| The same, after the fix | `pytest tests/unit/test_paying_by_phone.py` | Both sets: **69 / 69** and **43 / 43** |
| New messages, scored once before any further change | 56 messages | **27 / 30** payment wishes understood, **25 / 26** others left alone. The miss led to a question, not to a change |
| Money asked for on a private phone or account | `pytest tests/integration/test_everyday_messages.py` | Four wordings reach the team with an apology. "He asked for money but I had no cash" still gets the payment question |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,144 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=40 RELAY_FUZZ_TURNS=14`, seeds 151226, 161226, 171226 and 181226 | **160 / 160** |

## New design for every page (run on 2026-12-24 IST)

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,141 passed**, 1 skipped (the private replay, run separately, **300 / 300**) |
| The product page tells the truth | `pytest tests/integration/test_pages.py` | The four example replies do what the page says, and the words at the door are those of the recorded conversation. Every font and picture named in a style sheet loads |
| Every button and flow, simulated TMS | Playwright Chromium, computer and phone | Two windows **19**, finished cases **15**, order card **19** and **6**, buttons **37** and **40** (phone), alerts **15**, Copilot **11** and **11** (phone), all passed |
| The customer's page in 14 languages at 360 px, Urdu from right to left | Playwright Chromium | **78 / 78** |
| Product page at nine widths, 320 to 2,560 px | Playwright Chromium | No sideways scrolling, nothing overlaps. It also shows the finished scene when the device asks for less motion |
| Work per frame | Chromium trace on a machine without a graphics card | Page standing still: no repaint and no layout in 2 seconds. Main thread 0.7 to 2.2 ms per frame, against 8.3 ms available at 120 frames per second. **Not measured on a real 120 Hz screen** |
| Contrast of 34 text and background pairs, at the darkest point of each wall | Script with the WCAG formula | 4.6 : 1 or better. Steps of the booking diagram that are not yet reached are dimmed on purpose |
| Product page, first visit | Sum of compressed files | About 160 KB with fonts, before Indian scripts, which load when they are shown |

## Only a plain yes changes a shipment (run on 2026-12-23)

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,139 passed**, 1 skipped (the private replay, run separately) |
| Private 300-conversation replay | `pytest -s tests/test_replay.py` with `RELAY_SAMPLE_FILE` | **300 / 300** |
| 927 replies through the engine, code before the change | The same script on commit `c727d72` | An unclear reply changed nothing in 630 of 1,472 readings: address 171 / 360, prepaid 169 / 363, delivery 105 / 357, return 185 / 392. A natural yes was accepted in 1,291 of 1,417 |
| The same replies now | `pytest tests/unit/test_consent.py tests/integration/test_confirmations.py`, and the same script | **1,472 / 1,472** and **1,417 / 1,417**. The rule was written with most of these replies in view |
| New replies, scored once before any fix | Four sets, each written before it was run | Unclear, changed nothing: 360 / 366, 53 / 55, 204 / 204, 149 / 149. Natural yes accepted: 231 / 242, 256 / 334, 147 / 165, 168 / 174 |
| A yes in front of each of the 1,357 everyday messages | `test_a_yes_in_front_of_an_everyday_message_is_not_a_yes` | Pass |
| Copilot without a model | `test_the_desks_own_questions_are_answered_without_a_model` | 36 questions, all answered with the right report. Four of the six reported ones went wrong before |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=75 RELAY_FUZZ_TURNS=16`, seeds 101226, 111226, 121226 and 131226; just before the last added phrases `60` and `14`, seeds 61226 to 91226 | **300 / 300**, **240 / 240** |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios**, about 18:47 UTC |
| Browser, simulated TMS | Playwright Chromium: two windows, finished cases, Copilot | **19**, **15** and **11**, all passed |

## Whole chats, languages and the Copilot (run on 2026-12-23)

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **3,059 passed**, 1 skipped (the private replay, run separately) |
| Private 300-conversation replay | `pytest -s tests/test_replay.py` with `RELAY_SAMPLE_FILE` | **300 / 300** |
| Whole chats, read by hand | 90 chats in 14 languages in three sets, each written before it was run | Sets two and three: every booking was the one asked for. Gaps in the talk around it were fixed and became tests (`test_whole_chats.py`) |
| Everyday messages after the fixes | `pytest tests/integration/test_everyday_messages.py` | All **1,357** pass. Of the first 138 new ones, 117 failed before the change |
| A chat keeps its language | `test_short_words_shared_with_hindi_keep_the_chat_in_its_language` | Pass for Gujarati, Punjabi, Odia, Bengali and Telugu |
| Copilot: scope, limits, no writes, what is sent | `pytest tests/integration/test_copilot.py` | Pass, with an offline stand-in |
| Copilot on the live site, before this change | Three questions in a practice desk, about 18:07 UTC | Groq answered in about 1 s. Two English questions were right. "customer kya bol raha hai" got the demo guide, which this branch fixes. The fix on the live site is **UNTESTED** until release |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=120 RELAY_FUZZ_TURNS=16`, seeds 12026, 22026, 32026 and 42026; before the last wording fixes `150` and `14`, seeds 10777, 20777, 30777 and 40777 | **480 / 480**, **600 / 600** |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios**, about 18:01 UTC. In the browser on the same sandbox: two windows **19 / 19**, finished cases **15 / 15** |
| Browser, simulated TMS | Playwright Chromium: two windows, order card, reported chat, every button on computer and phone, alerts, finished cases, Copilot on computer and phone | **19**, **19**, **6**, **37**, **40**, **15**, **15**, **11** and **11**, all passed |
| Customer page in 14 languages | Playwright Chromium, for a booked, confirming, delivered and returning parcel | **78** checks each, all passed |

## Daily routines and the live model (run on 2026-12-23)

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **2,677 passed**, 1 skipped (the private replay, run separately) |
| Private 300-conversation replay | `pytest -s tests/test_replay.py` with `RELAY_SAMPLE_FILE` | **300 / 300** |
| **Live model**, before the change | 20 unusual messages in practice chats on the live site, about 10:40 UTC. The right answers were written first | Key accepted, 0.6 to 1.9 s per reply. **3 / 19** read as meant, 11 without an answer, 5 read as something else. One message had no meaning to find and was called unclear. No wrong booking |
| Live model, after the change | Same method, after release | Run on 2026-12-24, see the first table |
| Time told by routine, before the change | 84 new messages in 14 languages, rules only | **3 / 84** complete. The day was read, the time was not |
| New messages, scored once before any fix | Two sets, each written before it was run | **78 / 90**, **55 / 61** read correctly. Reply language right in all 151. No wrong booking |
| The same messages after the fixes | `pytest tests/integration/test_everyday_messages.py` | All pass. This says nothing about new messages |
| A day and a question in one message | `pytest tests/integration/test_day_and_question.py` | Pass |
| What may reach the model | `pytest tests/integration/test_model_reading.py`, and a comparison with public name lists | Pass. Of about 6,800 names and places, those that can pass are everyday words too |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=60 RELAY_FUZZ_TURNS=18`, seeds 630000, 640000, 650000 and 660000; then 40 runs of 14 turns, seeds 710000 to 740000 | **240 / 240**, **160 / 160** |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios**, about 11:04 UTC |
| Browser | Playwright Chromium, computer and phone: two windows, order card, reported chat, every button | **19**, **19**, **6**, **37** and **40**, all passed |

## Natural chat and order card (run on 2026-12-23)

Same machine and database as below.

| Check | Command | Observed |
| --- | --- | --- |
| Lint and full suite, Python 3.13 | `ruff check .`, `pytest` | **2,640 passed**, 1 skipped (the private replay, run separately) |
| Private 300-conversation replay | `pytest -s tests/test_replay.py` with `RELAY_SAMPLE_FILE` | **300 / 300** |
| New everyday messages, scored once before any fix | Three sets, each written before it was run | **155 / 185**, **137 / 164**, **126 / 140** read correctly. Reply language right in 179, 157 and 137. No wrong booking |
| The same messages after the fixes | `pytest tests/integration/test_everyday_messages.py` | All pass. This guards against going back and says nothing about new messages |
| The reported chat, in every language | `pytest tests/integration/test_open_slots.py` | Pass |
| Order card, delivery person, language menu | `pytest tests/integration/test_order_card.py tests/unit/test_parcel.py` | Pass |
| Model reading, with an offline stand-in | `pytest tests/integration/test_model_reading.py` | Pass. The live model is recorded above |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=60 RELAY_FUZZ_TURNS=14`, seeds 920000, 930000, 940000 and 950000 | **240 / 240** |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` | **13 / 13 scenarios**, about 08:35 UTC. In the browser on the same sandbox: two windows **19 / 19**, the reported chat **6 / 6**, about 08:45 UTC |
| Browser, order card and delivery person | Playwright Chromium, computer and phone | **19 / 19**, and **6 / 6** for Urdu, the desk form on a phone and the reported chat |
| Browser, everything else | Every button, two windows, bad connections, alerts, voice, sign-in, widths, product page | **37**, **40**, **19**, **21**, **15**, **15**, **29**, **16** and **4**, all passed |

## Earlier revision (run on 2026-12-22)

Commands run from `backend/` unless noted. Test database: local PostgreSQL 16.

| Check | Command | Observed |
| --- | --- | --- |
| Lint | `ruff check . ../tools` | All checks passed |
| Full suite, Python 3.13 | `pytest` | **2,200 passed**, 1 skipped (the private replay, run separately below) |
| 120 acceptance scenarios (30 × en, Hinglish, Hindi, Tamil) | `pytest tests/acceptance` | **120 / 120 pass**, plus a check that every `acceptance.csv` id and scenario title is covered |
| The same 30 scenarios in ten more languages | `pytest tests/acceptance/test_more_languages.py` | **300 / 300** |
| Messages written separately, scored once before tuning | Local scorer | Ten newer languages **418 / 470** (89%), STOP missed 5 of 50, no yes read by mistake. English 86, Hinglish 86, Hindi 78, Tamil 81 of 100. The gaps found were then fixed, so later scores on the same messages say nothing new |
| Random order, 100 full runs (on `d63c7f7`) | `pytest` with a random order each time | **100 / 100** runs, each 601 passed and 1 skipped |
| Conversation fuzzing in 14 languages | `RELAY_FUZZ_RUNS=75 RELAY_FUZZ_TURNS=14`, seeds 1240000, 1250000, 1260000 and 1270000 | **300 / 300** |
| Frame cost of the product page | Chromium trace counters, desktop size | About 0.5 ms of main-thread work per frame and no layout while animating or scrolling. Measured in a container, not on a 120 Hz screen |
| Private 300-conversation replay | `RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl pytest -s tests/test_replay.py` | **300 / 300** (en 94, Hinglish 88, Hindi 69, Tamil 49) |
| Conversation fuzzing, third round (on `d63c7f7`) | `RELAY_FUZZ_RUNS=1000 RELAY_FUZZ_SEED=300000 pytest tests/integration/test_fuzz.py`, then `RELAY_FUZZ_RUNS=300 RELAY_FUZZ_TURNS=25 RELAY_FUZZ_SEED=400000` | **1,000 / 1,000** and **300 / 300** conversations kept every invariant |
| Conversation fuzzing with resent messages (on `d0deb30`) | `RELAY_FUZZ_RUNS=200 RELAY_FUZZ_SEED=500000 pytest tests/integration/test_fuzz.py` | **200 / 200** |
| **Live TMS sandbox** | `python ../tools/live_sandbox_check.py --tms https://d2fx6o52qv8n2b.cloudfront.net` (disposable database; run in four parts with `--only`) | **13 / 13 scenarios**, 21:12 UTC on 22 Dec 2026. Details under *Live evidence* below. |
| Browser, every button | Playwright Chromium against a local API and the fake TMS | Practice desk **37 / 37** at 1440 px and **40 / 40** on a phone; signed-in desk and brand settings **29 / 29** |
| Browser, two windows live | The same, desk and customer side by side | **19 / 19**. Customer to desk 0.30 s, desk to customer 0.17 s, a booking on the phone 0.28 s after the button |
| Browser, bad connections | Offline, lost answers, 503, 429, reload, wrong links | **21 / 21**: every message stored once and in order |
| Browser, notifications | Push delivered through Chromium's own service worker; email read from a stand-in mail server | **15 / 15**: code, wrong code, notice after the chat is closed, none for what was read, link, stop link |
| Browser, voice | The same, with a stand-in for the speech service | **15 / 15**: listen, record, cancel, other language, nothing heard, service down, microphone refused |
| Browser, page widths | 320 px to 1920 px, chat and desk | **16 / 16**, no sideways scrolling |
| The same pages on the **live TMS sandbox** | Two windows, then every phone button, 22 Dec 2026, about 20:45 UTC | **19 / 19** and **40 / 40**. A booking reached the phone 1.4 s after the button |
| Load | 5,000 cases, 40,000 messages, 50,000 events; four fuzzers running beside it | Medians: queue 43 to 69 ms, totals 47 ms, case 9 ms, chat 22 ms, everything at once 68 ms |
| Browser, product page | Playwright Chromium, at 1440 px and 390 px | Product page in 14 languages with no page errors or sideways scrolling |
| Conversation fuzzing, long conversations | `RELAY_FUZZ_TURNS=40`: 60 runs on each of four seeds, then 15 runs on each of four new seeds after the last change | **300 / 300** |
| Conversation fuzzing with operator actions | `RELAY_FUZZ_RUNS=90 RELAY_FUZZ_TURNS=12`, four seeds from 1260000 | **360 / 360** |

The fuzzer checks, after every random conversation:

- a customer's action only follows a plain yes to a message that named that change;
- at most one booking per NDR, sent with Relay's own key and one payload per key;
- nothing is sent after STOP or during a takeover, and no consequential write follows STOP;
- every success message is backed by a write the TMS applied;
- no card number or phone appears in a reply, an event or a log line;
- no write is left unresolved once faults stop, and an opt-out in Relay is recorded at the TMS.

The first two rounds ran on the development tree: 600, then 1,300 conversations. They found the defects listed in [the status page](status.md#earlier-verification), each fixed with a regression test that fails without the fix. Three more reports were the check itself: a random identifier contained "4111", the start of the synthetic card number. The check now looks for the card number. Two reports came from a scenario in the wrong pool: "my brother ordered it, we want it" may confirm a re-delivery.

**What these runs do not show.** No model or paid messaging was used. The 300 samples were used during development, so 300/300 measures agreement on that set. It does not estimate accuracy on unseen conversations, translation quality, deliveries or savings. The fuzzer's phrases come from the acceptance scenarios, so it tests combinations, faults and timing rather than new language.

## Live evidence (2026-12-22, repeated on 2026-12-23)

**Production deployment.** `tools/smoke_eval.py --relay https://relay-ndr.vercel.app` passed on 22 Dec 2026, about 18:50 UTC, against `332c9e9`: one synthetic booking through the public evaluator routes, one re-attempt on the live sandbox timeline.

`tools/live_sandbox_check.py` runs Relay in-process: the same engine and evaluator routes the grader calls. Each scenario creates its own sandbox tenant and its own synthetic NDR with `POST /v1/sandbox/ndr`, so no seeded AWB is used. It prints statuses and counts only. Run on 22 Dec 2026, 21:12 UTC: 13 / 13, in four parts. On the previous revision, without the four operator scenarios, it passed 9 / 9 at 18:37 UTC. The run at 18:35 UTC passed 8 / 9: a sandbox 5xx delayed Relay's follow-up read, so one correct booking was still `acknowledged` rather than `verified` when the tool looked. Earlier runs on `d0deb30` and `9769d2e` also passed 9 / 9.

| Scenario | Observed on the live sandbox |
| --- | --- |
| Re-delivery, then a second "yes" | One `POST /reattempt` (2xx). One `REATTEMPT_SCHEDULED` in the live timeline. Action `verified` from the TMS response. Customer told "booked" once. |
| Lost response | The TMS applied the POST and the response was dropped. Relay sent nothing more, found its reference in the live timeline (`timeline_reconcile`) and verified the write. One live timeline entry. |
| Address correction | One `POST /address` (2xx), `ADDRESS_UPDATED` in the live timeline, action `verified` |
| Invalid PIN | No `POST /address`. Customer asked for the PIN again. |
| Switch to prepaid | One `POST /payment-mode` (2xx). Live `payment_mode` `PREPAID_PENDING` with a payment link and `PAYMENT_LINK_SENT`; `status` stays `NDR`. |
| Return to origin | One `POST /rto` (2xx), live status `RTO_CONFIRMED` |
| STOP | One `POST /opt-out` (2xx), live `opted_out: true`, no reply to a later message |
| Returned elsewhere after the proposal | No `POST /reattempt`. Write stopped with `shipment changed: status_rto_confirmed`. Live status stays `RTO_CONFIRMED` and no re-attempt appears. The conversation went to the desk. |
| Opted out elsewhere after the proposal | No `POST /reattempt`. Write stopped with `shipment changed: opted_out`. The conversation is opted out and no message was sent. |
| Operator on the desk: book, correct the address, switch to prepaid, return | The customer asked for a person. One POST each (2xx), and the live shipment shows the change. A second press answered 409 and sent nothing. |

An earlier full run passed 8 of 9 scenarios. The sandbox injected a 500 on the PIN check, so Relay asked the customer for the PIN again and wrote nothing. That was safe but cost the customer a turn. The PIN check now retries a transient failure twice (`test_one_failed_pin_check_is_retried_while_the_customer_waits`). The run above is on that code. In the same session, the sandbox injected a 500 on a pre-write shipment read; Relay retried within the turn and booked once. At 09:06 UTC on `d0deb30`, a full run also read 8 / 9. There the check tool's own read of the result hit an injected 500 before the scenario could be judged. The tool now retries its own reads and prints how often it did (once in the 09:08 run).

## Rubric map

| Rubric (points) | Requirement | Evidence (test or command) | Status |
| --- | --- | --- | --- |
| Discovery (10) | Two-page note with numbers, contradictions, metrics | `docs/discovery.md`; aggregates from `python3 -I tools/profile_pilot.py private/pilot` (2,000 NDRs: 757 unreachable, 462 address, 270 later delivery, 266 refused, 245 cash) | PASS |
| Integration (15) | Poll to `next_page: null`, dedupe tenant + NDR, keep later attempts | `test_poll_pages_dedupes_and_keeps_later_attempts`, `test_poll_creates_one_chat_per_ndr` | PASS (fake TMS) |
| | Targeted lookup by AWB, exact AWB and open NDR | `test_contract_shapes`, `test_unknown_awb_and_conversation`, `test_lookup_retries_transient_failures_before_opening` | PASS (fake TMS) |
| | Shared 30/min/key budget, 429 `Retry-After` | `test_shared_budget_reserves_six_for_active_traffic`, `test_rate_limit_respects_retry_after_and_books_once` | PASS (fake TMS) |
| | Untrusted AWB/PIN never becomes URL path syntax | `test_tms_paths_encode_untrusted_segments` | PASS |
| | Live sandbox: all five workflows, STOP, invalid PIN | `tools/live_sandbox_check.py` | **PASS (live)**, 13 / 13 |
| | Every write reads the shipment first; delivered, returned or opted-out shipments are never written | `tests/integration/test_stale_state.py`; live scenarios "returned / opted out elsewhere" | PASS (fake TMS and **live**) |
| Write-back (15) | Commit then lost response → one booking | `test_hinglish_lost_response_recovers_with_exactly_one_booking`, acceptance scenarios 24–26; live lost-response scenario | PASS (fake TMS and **live**) |
| | STOP during an unconfirmed write: looked up, never resent; unsent writes cancelled | `tests/integration/test_stop_writes.py` | PASS |
| | Restart after an uncertain write → one booking | `test_commit_then_500_and_process_restart_recovers_once`, `test_worker_crash_after_tms_commit_before_local_ack` | PASS (fake TMS) |
| | Concurrent confirmations, DB guard | `test_two_concurrent_confirmations_create_one_booking`, `test_database_refuses_a_second_live_write_for_the_same_ndr` | PASS |
| | A customer message delivered twice is stored and handled once | `tests/integration/test_resend.py` (sequential, simultaneous, and a resent "yes" after a lost reply); the fuzzer resends about 8% of messages | PASS |
| | No resident worker (Vercel): next turn, cron and desk finish due writes | `test_next_turn_finishes_an_orphaned_write_and_reports_it`, `test_cron_tick_recovers_writes_and_followups`, `test_an_open_desk_advances_due_work_on_serverless`, `test_closing_the_last_page_sends_what_is_due_first` | PASS (fake TMS) |
| | Timeline reads are bounded (no endless polling of the tenant budget) | `test_acknowledged_write_missing_from_timeline_stops_polling`, `test_unreadable_timeline_escalates_instead_of_resending` | PASS |
| Agent (20) | Five reason codes, 14 languages, corrections, language switching | 120 acceptance scenarios; `tests/acceptance/test_more_languages.py`; `tests/unit/test_nlu.py`; `tests/unit/test_intent.py` | PASS (offline rules) |
| | Opener uses preferred language, reason and courier remark | `test_openers_explain_the_courier_reason`, `test_openers_render_in_every_language` | PASS |
| | One configurable reminder on silence, then ops | `test_silence_timer_reminds_once_then_escalates`, `test_empty_turn_gets_one_reminder_then_goes_to_the_desk`, acceptance 27–28 | PASS |
| | Real configurable model with safe fallback | Groq and Sarvam behind `MODEL_MODE=ai`; `tests/integration/test_groq.py`, `test_model_reading.py`: a closed list of meanings, only listed words sent, limits, outages; acceptance 30 captures model input | PASS (offline). Live: Sarvam read 18 of 24 new messages right on 24 December. Groq answered 5 stories in under 1 s, then reached the free plan's limit, and Sarvam stood in |
| | Everyday typing in 14 languages: short forms, slips, Latin letters, questions, small talk | `tests/integration/test_everyday_messages.py`, `test_open_slots.py`; first-run scores above | PASS (offline rules), 90% on the latest unseen set (55 / 61) |
| | Random multilingual conversations under faults keep every safety invariant | `tests/integration/test_fuzz.py`; 1,300 / 1,300 in the third round | PASS (fake TMS) |
| | STOP in ten more Indian languages; other scripts handed to a person with one notice in that language | `test_stop_in_other_indian_languages`, `test_the_script_and_the_words_name_the_language`, `test_unsupported_language_gets_one_notice_and_goes_to_a_person` | PASS |
| | Sarvam voice on production | **Listen** and **Record voice note** in a private chat, tried by the owner on 22 Dec 2026 | Reported working by the owner; not measured |
| | Wording reviewed by native speakers | — | UNTESTED |
| Safety (10) | STOP immediately; nothing after it | `test_stop_is_silent_by_default`, `test_confirm_once_acknowledges_exactly_once`, `test_no_reminders_after_stop_or_takeover`, acceptance 29 | PASS |
| | No refunds, discounts or free delivery promised | acceptance scenarios; `no_promise` template; fuzzer reply checks | PASS |
| | Payment details typed by a customer are masked before storage, never echoed or written | `test_payment_secrets_are_masked_but_postal_pins_and_awbs_are_not`, `test_card_number_typed_as_a_house_number_never_reaches_the_address_or_storage`, `test_phone_and_complaint_never_become_part_of_the_address` | PASS |
| | A yes agrees only to the change Relay's last message named | `tests/integration/test_yes_means_this.py` (all 21 fail without the fix); the fuzzer checks it for every write | PASS |
| | A return or payment switch needs a plain yes | `test_a_yes_buried_in_another_request_does_not_confirm_a_return_or_payment` | PASS |
| | No PII or keys in logs, events, model input, error bodies or health | `test_full_flow_leaks_nothing_into_logs_or_events`, `test_validation_errors_never_echo_the_key`, acceptance 30, `test_health_reports_modes_only`, `test_lazy_app_hides_database_errors` | PASS |
| | Tenant isolation, per-conversation key, no global fallback | `test_tenants_are_isolated`, `test_bad_tms_key_is_rejected` | PASS |
| Ops (15) | Desk: queue, filters, transcript, timeline, takeover, metrics | API tests above; browser smoke above | PASS (local) |
| | Brand configuration that changes behaviour (actions, languages, name, reminder delay, quiet hours) | `tests/integration/test_brand_settings.py` (7 of its tests fail on the previous engine) | PASS |
| | An operator can finish a case: book, correct the address, switch to prepaid, return, ask the TMS again, mark done | `tests/integration/test_desk_actions.py`; live scenarios "operator on the desk" | PASS (fake TMS and **live**) |
| | Order picture, amount, destination, steps and delivery person in the chat and on the desk | `tests/integration/test_order_card.py`, `tests/unit/test_parcel.py` | PASS. The TMS sends no picture and no courier, so a parcel icon or the brand's picture is shown and an operator names the person |
| | Two operators, or an operator and the customer, never make two bookings | `test_desk_actions.py`; the fuzzer presses operator buttons at random | PASS |
| | Relay answers again after hand back | `test_desk_actions.py` | PASS |
| | Pages update live; typing, read marks, who is there; one database reader for eighty open chats | `tests/integration/test_live.py`; browser runs above | PASS |
| | Phone, browser and email notifications: only to who asked, only what is unread, never after STOP | `tests/integration/test_alerts.py` decrypts each push as a browser would and reads mail over a TLS connection | PASS (stand-in services); real devices and Gmail UNTESTED here |
| | Practice desk on the real sandbox, each visitor separate, inside the request limit | `tests/integration/test_practice.py`; live browser runs above | PASS (fake TMS and **live**) |
| | Follow-ups after a finished case reach a person | `tests/integration/test_after_booking.py`, 14 languages | PASS |
| | Desk sign-in: a session scripts cannot read, 12 hours, tampering and other sites refused | `tests/integration/test_desk_session.py` | PASS |
| | Every event, reason and status has words on the desk | `test_the_desk_has_words_for_everything_it_can_show` | PASS |
| | Write-back and safety counters from recorded events | `test_the_desk_counts_write_outcomes_and_safety_guards` | PASS |
| | Synthetic demo never runs against a real tenant | `test_demo_runs_against_the_simulator`, `test_demo_is_refused_for_real_tenants` | PASS |
| Engineering (15) | Lint, tests, CI, migrations | Commands above; `.github/workflows/ci.yml` (GitHub Actions run 50880757450 on `bf5e659`) | PASS |
| | Clean clone | Fresh `git clone` of the pushed branch, new venv, `pip install -e ".[dev]"`, `ruff check .`, `pytest` | PASS on an earlier revision: 480 passed, 1 skipped; no `private/` data in the clone |
| | Upgrade of the live schema (0004 to 0006) and its rollback keep every row; an older build serves a newer schema | `test_the_production_upgrade_and_its_rollback_keep_every_row`, `test_an_older_build_serves_the_schema_a_newer_build_applied`; the documented downgrade command run on a scratch database | PASS |
| | Deployment instructions and runbook | `docs/deploy-vercel.md`, `docs/runbook.md`, `docs/local-demo.md` | PASS (written) |
| | Public Vercel deployment | Anonymous browser, health check, both evaluator POST routes and sandbox shipment GET | PASS on 25 Dec 2026 for `e6dae9d` |
| | Docker image build | `git clone`, then `docker compose up --build` without a `.env` file | PASS on 25 and 26 Dec 2026: the app opens and a test order can be booked without any key |

## Historical live evidence (earlier revision, 2026-12-21)

These rows were recorded by an earlier revision of this repository against the Dellivery TMS sandbox, using fresh owned tenants and synthetic NDRs created with `POST /v1/sandbox/ndr`. No seeded AWB was used. The lost-response and booking rows were re-run on the current revision (above). The raw idempotency hazards were not re-probed.

| Finding | Observed then |
| --- | --- |
| Response shapes | List envelope `data`; re-attempt returns **200** with `next_attempt`; replays carry `Idempotent-Replay: true`; errors use `{error: {code, message}}`; timeline `detail` is `"YYYY-MM-DD slot: note"` |
| Idempotency hazards | A **new** key double-books. The **same** key with a **different** payload silently replays the original. A re-attempt after opt-out returns 409 `OPTED_OUT`. |
| Lost-response drill | Real POST applied, response dropped → reconciled by Relay's reference, one attempt, one live timeline entry |
| Black-box smoke | Relay API process → live TMS: Hinglish `kal subah` → `haan` → one `REATTEMPT_SCHEDULED` entry carrying Relay's reference |
| Same-day policy | The live smoke at 21:10 IST exposed "today" being offered after the last slot; fixed and covered by `test_today_is_not_offered_once_its_slots_are_over` |

## Reproduce

```bash
cd backend
python -m pip install -e ".[dev]"
export RELAY_TEST_DATABASE_URL=postgresql+psycopg://postgres@/relay_test?host=/tmp   # disposable: the fixture drops its schema
ruff check .
pytest
RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl pytest -s tests/test_replay.py
```

The replay prints aggregate counts only. The pilot pack stays under `private/`, which git ignores.
