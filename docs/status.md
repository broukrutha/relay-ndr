# Relay status

Updated 27 December 2026. [Customer app](https://relay-ndr.vercel.app/) · [Operations desk](https://relay-ndr.vercel.app/desk) · [Health](https://relay-ndr.vercel.app/healthz)

## Where to start

- [Try one delivery in two minutes](../README.md#try-it-in-two-minutes) or [run a local demo](local-demo.md).
- [Check the recorded results](evidence.md#submission-checks) and [read the first scores on new wording](evidence.md#371-chats-in-wording-relay-was-not-built-for-run-on-2026-12-26).
- [Trace a booking](../ARCHITECTURE.md#follow-one-shipment) or [respond to a wrong slot](runbook.md#incident-a-wrong-booking).

The dated entries below describe the build tested on that day. Use the [current setup](../README.md#setup) for a new installation.

## Live check after the release, 27 December

Four customers who said nothing got their reminder within 19 seconds of its time, and the desk got their cases within 31 seconds, with nobody on the site. The same check found two faults that only show where a host starts and pauses machines. Both are fixed and have a test:

- **A fresh machine refused its first request.** Under five seconds after its start it answered 503 without trying. One of 60 requests at once met that.
- **A booking waited on a paused machine.** The page showed it 16 seconds late, once in 1,814 changes since 22 December. The TMS had it at once, and nothing was sent twice. A request now ends only when the work beside it is finished.

With both fixes live, 240 requests in bursts of 80 were all answered, and changes were stored within 0.23 seconds of being sent.

[The checks](evidence.md#machines-that-vercel-starts-and-pauses-run-on-2026-12-27) · **8,831** tests passed and 2 skipped (the private replay, run separately, **300 / 300**).

## Follow-ups while nobody has a page open, 27 December

A silent customer gets one reminder after 30 minutes and the desk an hour later. With no page open that waited for a scheduled job, which came hours late. Now a delayed queue message wakes Relay for the next deadline, and retries of old bookings follow the customer's latest word (next section). Checking this before the release found four faults. Each is fixed and has a test:

- **The queue had no permission.** Vercel sends the token for its queue as a header of each request, and nothing handed it on. Every wake-up would have failed quietly.
- **The same time said again is a second yes.** While the TMS had not answered yet, "yes, today afternoon" cancelled that very booking and asked again. A time sent while an address was still being written stopped the address.
- **"Check the TMS again" only looks** once a customer has taken a booking back. The desk's button could still have sent the old time.
- **The demo's own TMS shows the whole address again**, as the sandbox does, so a lost reply to an address change is settled there too. The street is stored encrypted.

## Another address in any case, 27 December

"Somvaar shaam ko, papa ke ghar bhej do." Relay booked Monday evening for the address on the order and overlooked the other house.

- **Another place is understood in every case**, not only after an address problem: in the first message, beside a time or a payment, inside a yes, in all 14 languages. Relay asks for the parts it lacks, reads the address back, and then goes on with the time the customer had named.
- **"No, right here at home" takes it back.** The address on the order stays and the time goes on.
- **Where somebody is, is not where the parcel goes.** "We are at my sister's place, send it on 16 January" books the day, and "send it there" asks for the address. The first version got two such messages wrong. The full check found them before the release.

Checked: **8,829** tests passed and 2 skipped (the private replay, run separately, **300 / 300**). The verification record has the commands for [the follow-ups](evidence.md#follow-ups-while-nobody-has-a-page-open-run-on-2026-12-27) and [the addresses](evidence.md#another-address-in-any-case-run-on-2026-12-27). **Not checked:** the new wording by a native speaker.

## Submission review, 26 December

A revised time now cancels an unsent booking. An uncertain dispatch goes to the desk if the customer withdraws consent. Relay checks that a time slot is still available at dispatch and requires complete address evidence before treating an address change as confirmed. Negated return and prepaid requests have additional checks in the four evaluation languages.

Unattended follow-ups can use a delayed queue message on Vercel. The database remains the source of deadlines and the [deployment guide](deploy-vercel.md#how-background-work-runs-without-a-worker) explains how to check delivery and disable it. [Submission checks](evidence.md#submission-checks) separate the development sample, failure injection and new scripts.

## Recovery branch checks, 26 December

The [recovery evidence](evidence.md#recovery-checks-26-december-2026) covers lost responses, stale attempts, opt-out during a pre-write check, delayed timeline reads and a second channel booking the same shipment. All 13 live scenarios passed against the hosted TMS with synthetic shipments. The local replay matched all 300 development labels in both runs. In the second run the simulator discarded 224 successful write responses.

This branch uses schema `0015` and keeps the two evaluator success responses unchanged. A pending dispatch returns HTTP 503 with `Retry-After` if the wait expires (45 seconds since the evening of 26 December). The desk reports first contact from the failed delivery, including overdue cases that have no chat. Calendar checks use IST. Deployment settings and the earlier production results below are separate from these branch checks.

## A yes in the customer's own words, 27 December

"Yes, I'm around all evening." "Haan, paise ready hai." Relay understood the yes and still asked for it a second time, because one word was new to it.

- **What people add to a yes is accepted by topic:** who is at home, that the cash is ready, that they need it, that they wait or come down, their own flat or floor, care, being on time. Every word must belong to the topic, so "I need time", "bhai ke ghar pe" or "cash nahi hai" is still a question. Of 50 new sentences the version before asked 45 again, this one 3. Those 3 are read now too.
- **Another house is not this address.** "Haan, papa ke ghar bhej do" and "yes, will he be on time" were booked before. Of 136 traps (another house, a doubt, a question, missing cash) the version before booked 8, this one none.
- **The flat number reaches the delivery team.** "Yes, flat no 14, 2nd floor" books, and the desk shows it as a note.
- **House numbers.** "H.No 14" no longer turns an English chat into Hinglish, "flat no 14" is not a "no", "14/2 not 14" keeps the right number, and a street that is sent after the house number is kept.

Checked: **8,657** tests passed and 2 skipped (the private replay, run separately, **300 / 300**). The [verification record](evidence.md#a-yes-in-the-customers-own-words-run-on-2026-12-27) has the commands. **Not checked:** the new wording by a native speaker.

## Two wishes in one message, 26 December

"I'll pay online, bring it tomorrow evening." Relay changed the payment and then asked for a day, although it had been told one. Of 40 new chats like this 2 got both things.

- **Both are done, one after the other.** Relay settles the payment or the address first, then offers the time it was told. Each change is read back and needs its own yes. In any order, in all 14 languages, in the chat, in a call and by email. After a no to the first thing the second one is still offered.
- **A yes answers what the customer had seen.** Two quick yeses used to be safe because nothing followed the first one. Now the page tells Relay which message was on the screen, and an email answer names the email. A yes that is older than the question is asked again.
- **"The address is right, nobody came"** leads to a new delivery to the same address. Relay used to ask for the whole address again. The desk shows what the customer says about the courier's note.
- **Addresses as people type them.** The place is found inside a sentence: "we shifted last week, now at 301 Orchid Towers". When a message names the old address and the new one, the new one counts. "H.No", "pin code is" or a state stay out of the street line, a PIN code with a missing digit is asked for again, and a sentence is no longer stored as a landmark. Of 66 such sentences 21 were read exactly before, 60 are now.
- **"No cash right now, come on Monday evening"** is a wish for Monday, not for an online payment.
- **A TMS that fails or keeps silent.** An address, a payment link, a return and an opt-out are read back from the shipment when their reply is lost, as bookings already were. 40 chats with 30% of the requests failing and half of the replies lost end right, where 24 changes were missing before.
- **The free plans last.** Open pages ask for much less, and stop after two hours without use, so the database can sleep. Used since 21 December: about 6 of the 100 computing hours of a month.

Checked: **8,450** tests passed and 2 skipped (the private replay, run separately, **300 / 300**). In Chromium on a phone and a computer with a local server: two wishes in English and Telugu, two quick yeses, and the proof of the booking. The night was tested by accident: at 00:48 IST "tomorrow" can mean two days, and there the second wish was lost at first. The [verification record](evidence.md#two-wishes-in-one-message-run-on-2026-12-26) has the commands. **Not checked:** the new wording by a native speaker, and two wishes in a call with real speech.

## A missed booking is booked again, 26 December

A customer wrote in Telugu: "that time has passed, so which other day should I choose?" Relay repeated the old booking and passed the chat to the team. That was built on purpose, and it was wrong: another day is the one thing Relay can settle alone.

- **Relay asks for a new day.** It says that the booked time has passed, apologises, shows the open days and times, and books after a yes. In the chat, in a call, on the order page and on the desk, in all 14 languages. The day buttons are there before the customer writes.
- **Cases that already waited for the team because of this** are taken back when the customer writes, taps a day or answers a call. A complaint, or a chat a person has answered, stays with the person.
- **Still one booking at a time.** The old one gets the status `lapsed` and stays in the record, where **How it was booked** says that nobody came. Relay reads the shipment again before it books: a parcel that was delivered meanwhile, or booked by another channel, is not booked again.
- **The team is still asked** when the brand allows no new attempts, when the customer stays silent, or when the TMS never confirmed the old booking.
- "Koi aur din do" was taken for a note to the courier, and the Tamil "எந்த நாளை" (which day) for "tomorrow". Both are read rightly now.

Checked: **6,844** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In Chromium with a local server: the chat above in Telugu on a phone, the same for a case that waited for the team, and on a computer, 7 / 7 each, one standing booking in the TMS. The order page after the booked time in 14 languages 36 / 36. Desk buttons 37 / 37 and 40 / 40 on a phone.

Live since 09:57 UTC (`b6efd5e`): an order of our own demo account that was really booked for 25 December evening. The customer's Telugu sentence was answered after 1.2 seconds with the open days, and Monday evening was booked 3.7 seconds after the yes (5 / 5). The evaluator route gives the same answer. **Not checked live:** the same in a voice call, and the order page after a booked time.

## After an outside audit, 26 December

An audit of the version of 25 December, made with a second AI assistant, named seven critical and six further points. All were reproduced first. All are fixed, except what needs help from the TMS or a server that never sleeps. The [verification record](evidence.md#an-outside-audit-point-by-point-run-on-2026-12-26) lists each with its test.

- **Bookings.** Relay reads the booking the TMS holds before it sends its own. The same day and slot counts as done, another one goes to the desk. Two systems that book in the same second still make two bookings. Relay sees it and tells the desk, but only the TMS could prevent it.
- **Understanding.** A yes with "call me first", opt-outs in ordinary words, corrected PIN codes, numbers written in words, promises in the model's sentence.
- **Evaluator.** When the TMS asks to wait, Relay waits and answers with the result, for up to 61 seconds. The function may run 120 seconds.
- **Desk.** Contacted counts against all failed deliveries. Overdue work, the results of booked deliveries, earlier attempts of the same parcel, and a name and reason for an exception to a brand's rule.
- **New wording.** 260 chats written without a look at the word lists: 173 of 208 and 46 of 52 right at first, all of them now. A third set followed in the evening: 63 of 71.

- **A lost reply can be watched.** A test shipment can lose the TMS's reply to its first change. **How it was booked** then says that no clear reply came back, how often Relay sent it, and how many bookings the TMS holds. Only the demo's own test TMS can do this.

Checked: **6,762** tests passed and 1 skipped (the private replay, run separately, **300 / 300**).

Live since 08:12 UTC (`3e43d97`): a new visitor's test shipment lost the TMS's reply, was booked within two seconds, and the TMS held one booking (5 / 5). Live since 08:00 UTC (`d33dfcc`): figures, overdue work and import seen on the desk without a page error, a booking, an address and a return by new visitors in Relay's own test TMS (3 / 3), the scheduled job with its new alert step, health with nothing overdue. **Not checked live:** bookings through the evaluator routes, because the sandbox still refused every write at 08:05 UTC.

## Every demo order can be changed, and has a picture, 26 December

A customer said yes to a corrected address and the order stayed on "Confirming". The order had been made in the sandbox before the outage, so its change still went there. The sandbox refused it eight times in two minutes, and the case went to **Needs action**.

- **The change goes through.** A demo order moves to Relay's own test TMS after the third refusal, inside the same reply. A case that got stuck before is solved on the desk with **Needs action** → **Check the TMS again**. The evaluator's key and accounts opened with a key never move.
- **Clear words while waiting.** "I'm checking the request with the delivery team" is now "We're confirming this change with our courier system and will update you here as soon as it's confirmed", in all 14 languages.
- **A PIN check that fails is tried five times.** Measured on the live site: 3 of 16 reads of the sandbox failed at first. With three tries about one address in 250 was answered with "send it again later", and the first live check of this version met that. Five tries, none begun after two seconds.
- **Pictures.** T-shirt, face wash, earbuds, trimmer, pillow and lipstick have a sample photo too, so every product of the demo has one.

Checked: **6,786** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In Chromium on a computer and a phone, with the local sandbox switched off between the first message and the yes: the address was confirmed 2.6 and 2.9 seconds after the yes, and the booking after it went through at once (7 / 7 each). Live since 08:45 UTC (`b971303`): an imported order of our own demo account, refused by the sandbox, had its new address confirmed 3.2 seconds after the yes and its delivery booked a second later (4 / 4). An order that had been stuck for two hours was confirmed one second after **Check the TMS again**.

## The demo opens while the TMS sandbox is out, 26 December

Since at least 07:03 UTC the organisers' sandbox answers HTTP 500 to every write: new accounts, new shipments and bookings. Reads work. A new visitor to the demo got "The TMS sandbox did not answer."

- A shipment the sandbox refuses is now made in Relay's own test TMS, kept in the database, and the desk says so on the case. Its number starts with `RLT`. As soon as the sandbox makes shipments again, new ones go there.
- **Not covered by this:** the evaluator routes use the evaluator's own key and always go to the real TMS. While that refuses a booking, Relay tells the customer it is being confirmed and keeps checking. It never says "booked".
- Our own live checks opened most of the roughly 1,200 sandbox accounts of the last day and a half. Whether that has to do with the outage cannot be told from here. The check scripts now reuse accounts.

## An address holds only the address, 26 December

A scan of whole chats with random answers in 12 languages found it: while Relay collected an address, "I was at home, nobody came" was taken as the street or the landmark in 10 of 14 languages, and "Mon, 11 Jan" replaced a house number that had been given. Relay always asked for a yes before it wrote anything, so no wrong address was written without one.

- A day or a time in words, and nothing else, now leaves the address as it is. "9", "11/1" and "12 Morning Star Apartments" are still house numbers.
- "Nobody came" is now heard in this step too: Relay answers it, asks for the missing part again, and the desk sees that the customer contradicts the courier's note.
- A day named while the address is open now gets "Thanks for letting me know." before the question. Before, Relay repeated the bare question without end. The fourth time in a row a person takes over.
- "11 tariku", "11am thethi", "11ne tareekhu" and other ways to type "on the 11th" in English letters are now read as a date. The first look found 20 such spellings that were missed. "11 am" is still an hour.

Checked: **6,063** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). The same scan with new random answers: about 6,200 messages by Relay, none with two languages mixed, no remark or day in an address.

**Live since 25 December, 20:33 UTC** (`4031035`; 26 December in India): the address step in English, Hindi, Telugu, Bengali and Urdu, a typed date in Telugu, Tamil and Kannada, the evaluator 32 / 32. No error in the live log.

## The AI call always comes first, 25 December

The owner found **Call yourself** as the only call button on a booked delivery, and no quick way to the customer's side.

- **Start AI call** is the call button in every open case, also after a booking and while an operator has the chat. Relay then says what is booked and asks whether anything is left to do. By itself Relay still never calls about a booking.
- **Call manually** appears only when a call of Relay's within the last day settled nothing, when the customer wants a person or complains, or when Relay may not call. The server holds to this, not only the page: before that it answers "Relay calls first."
- **Every call in the demo brings the customer's side to the front**, also when that chat is open in another tab of the browser. While it rings, **Switch to the customer** is the first button of the case. The customer's window says whose side it is and has **Back to the desk**. A chat that is open on a phone rings on the phone.
- **Two faults found on the way.** After a change to online payment, Relay said hello in a call and then waited: it now asks for the day. The English line below a first message in another language kept the courier's reason in that language: it is now English throughout. About a parcel that goes back to the seller, Relay does not call.
- **The desk at laptop width:** the buttons of a case stay in one row, the empty message box has no scroll arrows, and **Ask Relay** stands in the header, where it covers nothing.

Checked: **5,960** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser against a local server with stand-in speech: the new call flow 24 / 24 in windows with Windows-style scroll bars, which window is really in front 6 / 6 as a window and 6 / 6 as a tab, an operator's call 29 / 29 and 19 / 19 with real sound between two browsers, calls by Relay in the older checks without a failure, desk buttons 37 / 37 and 40 / 40 on a phone, the guide 18 / 18, page widths 32 / 32, no contrast or naming faults.

**Live since 25 December, 20:04 UTC** (`b953f30`): the call flow 24 / 24, the window in front 6 / 6, the ten steps of the guide 18 / 18, the English line of a first message in Telugu, Tamil and Bengali, and the evaluator 32 / 32. No error in the live log.

**Not shown by these checks:** Safari and Firefox on a computer. Nobody spoke in the live calls.

## Email is on, and Ola refuses its key, 25 December

The owner added a mailbox and an Ola key to the live site. Checked there at 19:20 UTC:

- **Email works.** Relay signed in to Gmail, and Gmail accepted a code mail for an address that cannot exist (`.invalid`), so nobody received it. **Not shown yet:** a code that arrives in a real mailbox, and an answer read back from it.
- **Ola answers 401 to the key**, for four public places in Bengaluru, Delhi, Hyderabad and Chennai. OpenStreetMap filled in all four, in about 3 s each. No address from the real Ola Maps has been seen. The owner then took the key out: since 19:31 UTC `/healthz` says `"map":"osm"`.

## Ola Maps as a second map, 25 December

**Off until `RELAY_OLA_MAPS_KEY` is set.** Without it nothing changes: OpenStreetMap answers as before.

- **With the key, the address forms on the order page and the desk ask Ola first.** One request brings the street, the area, a landmark, the city and the PIN code. All of it is the address of one place, the nearest with a street and a PIN.
- **OpenStreetMap answers whenever Ola cannot:** a refused key, an error, no street with a PIN code, or 3,000 requests in a day.
- **The chat never asks Ola.** Reading Ola's terms changed the first version: they forbid use in connection with an AI system. In a form the address goes to the TMS and to no model. Whether that is enough is a question for Ola, before real customers use it ([what to know](deploy-vercel.md#use-my-current-location)).

Checked: **5,929** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser, with stand-ins for both maps, 7 / 7 on a laptop and 7 / 7 on a phone. With a wrong key on purpose, the real Ola answered 401 and the real OpenStreetMap filled in the address, in 4.2 s.

**Live since 25 December, 19:03 UTC** (`d36e525`), without a key: `/healthz` says `"map":"osm"`, the location button works on the order page and in the chat, 4 / 4, and the evaluator check is 32 / 32.

**Not shown by these checks:** an address from the real Ola Maps. The tests answer in the shape of [Ola's API description](https://maps.olakrutrim.com/apidocs). Whether its PIN codes are right more often than OpenStreetMap's is not known.

## The contact button waits for its list, 25 December

Found while following the guide on the live site: right after **View**, the button that contacts everyone on the page stood there for a moment before the list had come, without words. Pressed in that moment, it answered "invalid request" and nobody was contacted. It now appears together with the list and goes with it.

Checked: **5,898** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser with a list that comes a second late: 6 / 6 on a laptop and 6 / 6 on a phone. The import again: 7 / 7.

**Live since 25 December, 18:46 UTC** (`bae6bef`). All ten steps of the guide were then followed on the live site with a new browser: **18 / 18**, with 2,000 deliveries imported and 20 customers contacted in the TMS sandbox. Nobody spoke in the call that rang.

## Nobody needs a key to look at Relay, 25 December

A visitor found **Open your TMS account** on the desk and took it for a sign-in. The desk never needed that key: it only shows the chats that somebody started through the evaluation API with a key of their own.

- **The desk does not mention a key any more.** The box is at `/desk?account`, for people who test the evaluation API, and says that the demo desk needs none.
- **[How to try it](https://relay-ndr.vercel.app/guide)** leads through every part in ten steps, with what to press and what should happen. The app and the desk link to it. A test fails when it names a button that is not on the pages.
- **On your own computer `docker compose up --build` is all.** Before, two values had to be made up and one of them typed into a sign-in. The app and the desk now open as on the live site. The key in the Compose file is for made-up shipments on one computer, and every port is bound to that computer.
- **`/ops` leads to the open desk** where no staff desk is set up, and a chat address without its key offers **My orders**. The stack no longer takes port 5432, which a PostgreSQL on the same computer may already use.
- **A read-back must be English, and now says so to the model.** After the last release 3 of 20 English replies came without the line that says what they mean, because the model had not answered in English.

Checked: **5,897** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). The stack was built with Docker from a clean copy without a `.env` file, and the ten steps were followed there in a browser: 18 / 18. Before that, the first visit: 9 / 9. Against the local server again: desk buttons 37 / 37 and 40 / 40, English replies 25 / 25, proof 15 / 15, Copilot 11 / 11.

**Live since 25 December, 18:35 UTC** (`911023a`): first visit 9 / 9, evaluator 32 / 32, and English replies 20 / 20, each with the line that says what it means.

## The import goes on by itself, 25 December

Found in the evening check of the live site: the import stopped at 1,050 of 2,002. The sandbox had failed on one page more often than Relay asks again, and the desk then paused until somebody pressed **Continue**. It showed this for a few seconds only.

- **The desk now goes on where it stopped**, after 3, 6, 9, 12 and 15 seconds, and says "The TMS did not answer. Next try in 3 s". After six failures in a row it pauses and says why.
- **Where another try cannot help, it stops at once**: a key that the TMS refuses, or the daily limit for imports.

Checked against a local server: **5,878** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser, with stand-in answers for the import, 7 / 7 on a laptop and 7 / 7 on a phone. The next import on the live site, before this change, ended after 68 seconds with four pages asked for again.

**Live since 25 December, 18:03 UTC** (`6266d05`): all 2,002 in 70 seconds, 3 pages asked for again. No page failed for good in that run, so the new behaviour itself has been seen only against the local server.

## How it was booked, 25 December

"You booked the wrong time" used to mean reading three places and comparing them by eye. In the shipment record one press on **How it was booked** now puts the steps below each other: what the customer wrote, what Relay read back, their yes, what was sent with its reference, and what the TMS has at this moment.

- **It says where two steps differ**: Relay sent something else than was agreed, the TMS recorded something else, somebody changed it in the TMS afterwards, or nothing differs and the reason lies after the booking.
- **It does not judge its own reading.** Whether Relay misunderstood the customer is for a person to see, from the first two lines. The same rules would only repeat their own mistake.
- **Bookings from the order page or by an operator** show who chose them.
- **A booking that was used is not "changed".** When the courier has come and failed again, the TMS holds no next attempt. The first version of this page took that for a change by somebody else. Corrected, with a test.
- **Copy for the courier partner** holds the facts and times, and nothing the customer wrote.

Checked against a local server: **5,873** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser 15 / 15 on a laptop and 15 / 15 on a phone, and again the English replies 25 / 25 and 25 / 25, a person's call 29 / 29, desk buttons 37 / 37 and 40 / 40, English lines 14 / 14, Copilot 11 / 11, finished cases 15 / 15, nothing wider than the screen, no contrast or naming faults.

**Live since 25 December, 17:48 UTC** (`a2a8780`): **14 / 14** with a booking in the TMS sandbox.

**Not shown by these checks:** a booking that a real courier partner changed. The change was made in the simulated TMS.

## Write English, the customer reads their own language, 25 December

An operator who does not speak Telugu could read a Telugu chat since this afternoon, but not answer it.

- **The operator writes English and presses Translate.** They see the sentence in the customer's language and, below it, what it says in English. The second line comes from the other language model when it is available. It sees only the translation, so a mistake of the first model is more likely to show. Nothing is sent before they press **Send in Telugu**.
- **Names, numbers and unknown words never reach the model.** They are replaced by numbered places and put back afterwards. If one is missing, doubled or new, there is no translation. The operator can then send the English as it is.
- **Corrected after the first live run:** the instructions named hidden places also when a sentence had none. The real model then wrote such marks into its answer, Relay refused it, and the other model had to do the work again. One read-back came in Telugu instead of English. And the limit counted answers instead of translations, so twelve in a minute were too many. All three are fixed, with a test for each. A later run brought a read-back in Bengali, but in Latin letters. The check now asks for English words, not only for Latin letters.
- **What the customer cannot be promised is pointed out** while the operator types: a refund, a discount, free delivery.
- **The desk keeps both**: the words the customer read, and the operator's English below them.
- **A person's phone call is not translated.** Relay does not listen to it. Turning it into text would send a private conversation to a model.

Checked against a local server together with the next section: **5,836** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser with a stand-in for the model: 25 / 25 on a laptop and 25 / 25 on a phone. With the preview open the conversation keeps 196 pixels at 1279 × 676 and 251 on the phone.

**Live since 25 December, 17:48 UTC** (`a2a8780`), with the real models: **20 / 20** in Telugu, Hindi, Tamil and Kannada, 1.4 s in the middle and 1.5 s at most. Before the corrections it was 2.5 s at most. The second model shows weak places: a Tamil sentence about a landmark came back as "What is the identifier near your house?". Nobody who speaks these languages has judged the sentences. A name at the start of a sentence sounded clumsy, so the model is now told whether a name or a number is hidden, never which.

## Use my current location fills in the address, 25 December

The courier could not find the house, and typing a full address on a phone is slow. In the chat, on the order page and on the desk, one press now fills in street, area, landmark, city and PIN code from where the customer stands.

- **The customer adds the house or flat number**, because no map knows it. It is the first field, and nothing is sent without it.
- **The PIN code is checked with the TMS before anything is written**, as with a typed address. If Dellivery does not deliver there, the form says so at once.
- **The customer checks the PIN code as well.** In a test with seven public places, the map had the right street and city every time, but two of the seven PIN codes were wrong. The form says "please check the PIN code", and Relay still reads the whole address back and waits for a yes.
- **The exact point goes along as a DIGIPIN**, India Post's code for a square of about four metres, so the courier can open it on a map.
- **What leaves Relay is only that square**, never the name, phone number or shipment. The map is OpenStreetMap's public service. It allows [one request per second for the whole application](https://operations.osmfoundation.org/policies/nominatim/) and no bulk use, so Relay keeps to 1.1 seconds between requests and remembers answers. For a rollout, `RELAY_MAPS_URL` points to the company's own server. When the map does not answer, the customer types the address and the exact point is still sent.
- **The desk sees at once that a customer has opened the chat.** Found on the live site: on a customer's first visit in any language but English, the desk showed them as away for up to 27 seconds. It now takes under 2 seconds on the same slow network.

Checked against a local server: **5,836** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser: filling in, correcting and confirming in the chat, on the order page and on the desk 22 / 22, 12 / 12 and 3 / 3, a customer seen at once 5 / 5, a person's call 29 / 29 and 19 / 19, calls by Relay 63 / 63 with stand-in speech, desk buttons 37 / 37 and 40 / 40 on a phone, the chat page in 14 languages 92 / 92, two chats 28 / 28, late orders 36 / 36, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, nothing wider than the screen, no contrast or naming faults.

**Live since 25 December, 17:34 UTC** (`54f0869`): four public places in Bengaluru, Hyderabad, Chennai and Delhi **4 / 4** in 2.1 to 2.6 s, a repeated place in 0.5 s, London refused. For three of them Dellivery's PIN list says that it does not deliver, and the form says so. The desk shows a customer who opens the chat after 1.9 s in Telugu, 1.6 s in Hindi and 1.2 s in English. The evaluator routes **32 / 32** and all languages **94 / 94** on the same release.

**Not shown by these checks:** a phone in a real street. The positions were given to the browser. Indoors a phone can be tens of metres off, which is why the customer sees and confirms the address.

## Relay calls first, then a person, 25 December

- **Relay's call takes the place of the one reminder** whenever a device of the customer can ring: the chat is on screen, or notifications are on. If not, the message goes out at once. A brand can choose the message in every case. A customer is never called and reminded as well: a ring that was sent to their phone as a notification counts, even if nobody opened it.
- **What Relay's call did not settle goes to a person with a brief.** Above the buttons stands when Relay called and how it ended, the customer's last words, and what is still open: a day, an address, or only the yes. It is built from the record, not by a model.
- **Call yourself** (now **Call manually**). The operator's browser and the customer's connect directly and both hear each other. The customer's phone shows "Priya, Delivery team" and says that a person is calling and that nothing is recorded. The operator reads the chat and makes the change while talking.
- **The same rules protect the customer.** No ring after STOP, before 9 am or after 9 pm, while another call runs, or more than five times a day. STOP during the call ends it at once.
- **When it cannot work, both sides are told**: microphone refused, app closed, nobody answers, or two networks that cannot reach each other.
- **More everyday words reach the translation.** On the live site "The courier వాడు spoke కోపంగా a lot" kept two ordinary Telugu words, because only words on Relay's lists may go to a model. About 2,200 words about people, feelings and occasions were added, checked against 5,000 public Indian names.

Checked against a local server: **5,771** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser: a call between two browsers with real sound 29 / 29, the brief and both sides on one computer 19 / 19, both sides at 1279 × 676 14 / 14, the English lines 14 / 14, calls by Relay 63 / 63 with stand-in speech, desk buttons 37 / 37 and 40 / 40 on a phone, the chat page in 14 languages 92 / 92, two chats 28 / 28, late orders 36 / 36, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, no contrast or naming faults.

**Live since 25 December, 15:13 UTC** (`2f6db1a`): a call between two browsers on the live site **29 / 29**, connected 1.1 s after the customer answered, with a booking made during the call.

**Not shown by these checks:** a call by an operator between two different networks. Both browsers ran on one machine. Strict company networks need a TURN server (`RELAY_ICE_SERVERS`); without one both sides are told after 15 seconds that it did not work.

## A chat every operator can read, 25 December

On a laptop set to 150% the case "The customer asked for a person" had seven buttons in two rows, and the chat below them kept 209 pixels. An operator who does not read Telugu could not tell what the chat said.

- **One row of actions.** The three likely ways to solve the case stand in the row, the others under **More**. The conversation now has 291 pixels at 1279 × 676, a third more than before.
- **English below every message in another language**, for the operator only. Relay's own messages come with it. What the customer wrote is translated by a language model that never sees a name, a number or an unknown word. A message that may hold an address is not translated, and the desk says why.
- **A ready reply follows the customer.** A reply that was chosen but not sent changes its language when the customer does.

Checked against a local server: **5,723** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser: the English lines and the one row of actions 14 / 14, both sides at 1279 × 676 14 / 14, calls 63 / 63 with stand-in speech, desk buttons 37 / 37 and 40 / 40 on a phone, the chat page in 14 languages 92 / 92, two chats 28 / 28, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, Copilot 11 / 11, nothing wider than the screen, no contrast or naming faults.

**Live since 25 December, 14:42 UTC** (`5ccbfa0`). With the real language model **9 / 9**: the English line stood below the message after 1.3 s in Telugu, 1.4 s in Tamil, 0.9 s in Hindi and 1.6 s in Bengali. Two ordinary Telugu words stayed untranslated in one of them, which the release above corrects. Nobody who speaks these languages has judged the translations.

At 8 pm the case of the lapsed evening offer was looked at again on the live site: both chats answered without the old offer and offered Saturday and Monday, and the order page said "Time passed".

## Every language heard in a call, and a desk that fits a laptop, 25 December

Three faults on the live site, found by using it on a laptop set to 150%. On a screen of 1279 × 676 points the conversation on the desk was **16 pixels** high, and the case buttons lay under the panel below them. A change of address was refused only after **Save address**, and "h" passed as a house and street. In a call, Telugu in an English chat came back from the speech service as nothing at all, and Relay took it for silence.

- **Relay listens twice.** When the speech service hears nothing in the chat's language, it is asked again for any language. Somebody who is talking is asked twice before the call ends, not once. A bare "yes" that only the second listen heard is not taken, so a noise cannot book anything.
- **The language stays, unless the customer changes it.** One odd word no longer moves a call from Hindi to Marathi. The customer can choose the language during the call, and Relay says its question again in it.
- **The address is checked while it is typed.** The desk asks the TMS as soon as the PIN code has six digits. A house, landmark or city that nobody could find is refused at that field, also on the customer's order page. When the TMS takes no more requests for a moment, Relay waits up to five seconds and then says how long to wait.
- **A call opens the customer's side.** In the demo one person plays both sides, so **Call customer** opens the customer's window, which rings. It is the same window every time. Outside the demo only the customer's own device rings.
- **The desk fits a laptop.** The conversation keeps 212 pixels at 1279 × 676, and 170 with the address form open. At 1100 × 560, the smallest window measured, it is 100.

The first browser run stopped in three call scripts. The local test database had used up its 60 voiced calls a day, the limit that protects the speech budget; with the limit raised for the test server all of them pass. The live site had used 35 of its 60 at 14:01 UTC. Past the limit a call goes on with the browser's own voice, and with captions only where the browser has none for the language.

Checked against a local server: **5,706** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser: both sides at 1279 × 676 14 / 14, calls 63 / 63 with stand-in speech, desk buttons 37 / 37 and 40 / 40 on a phone, the chat page in 14 languages 92 / 92, two chats 28 / 28, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, Copilot 11 / 11, nothing wider than the screen, no contrast or naming faults.

**Live since 25 December, 14:04 UTC** (`e6dae9d`): both sides at 1279 × 676 14 / 14, with the TMS's own refusal of PIN 509203; the call rang 1.9 s after the press; 94 / 94 customers in 14 languages; 32 / 32 graded customers, slowest reply 3.4 s, one of the first after the release; 44 / 44 quick messages; location 5 / 5; desk buttons 37 / 37 and 40 / 40 on a phone; two windows 19 / 19; Copilot 11 / 11; brand settings. No runtime errors from 12:08 to 14:08 UTC. Telugu speech in an English chat was understood, and Relay went on in Telugu. In a Tamil chat the service wrote the same Telugu sentence down in Tamil: day and time were right, and Relay stayed with Tamil.

**Not shown by these checks:** a call with a human voice. The Telugu came from Relay's own speech service. The empty first answer was seen in a real call before the release, but it did not occur again in the live check, so the second listen itself is proven only by tests with a stand-in.

## Picking up a call, and quicker first answers, 25 December

A real call on the live site broke when the customer began with "Hello?". The error log showed it three times between 11:11 and 11:12 UTC: the written greeting was spoken with a sentence that needs the brand's name, and nobody had passed it on. "Hello" failed this way in calls in all 14 languages, and no test had begun a call like that. **Live and fixed since 12:00 UTC** (`9adc08f`).

- **What people say when they pick up is understood** in 14 languages: "yes, tell me", "say that again", "one minute", "I'm driving, call me later". "Say it again" repeats the open question and agrees to nothing. "Call me later" ends the call kindly and leaves the question in the chat.
- **A bad line is not held against the customer.** In a call these words can be said as often as needed. In a chat, the third "tell me" without an answer brings in a person.
- **A faster voice** in nine languages, English and Hindi among them: Sarvam `bulbul:v4-flash`. One sentence takes 0.8 s to make instead of 1.1 s in the median. It costs a third less. Malayalam and Odia keep the older voice, which also steps in when the faster one is refused.
- **No wait on the first message.** On a new server process the first message in each language waited until its word lists were ready, about a second on the live site. Shared words are now prepared once, and every language is ready before anyone writes.
- **"Check in TMS" on the desk asks up to three times.** Before, one failed answer of the TMS reached the operator as an error.

Checked against a local server: **5,683** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Calls in the browser 63 / 63, with speech from a stand-in.

**Live since 25 December, 12:55 UTC** (`1eedfd1`):

| On the live site | Before | Now |
| --- | --- | --- |
| Five failure reasons in 14 languages, 94 customers, result read from the TMS | 94 / 94 | **94 / 94** |
| Slowest reply in each of those chats | 1.6 s in the median, 3.6 s at most | **0.8 s** in the median, 3.9 s at most |
| 44 quick typed messages | 0.43 s in the median, 2.5 s at most | **0.33 s** in the median, 1.1 s at most |
| "Hello?" typed as the first words of a call, time until it is understood | 1.4 s | **0.4 to 0.6 s** |
| Spoken answer until Relay's first words | 3.2 to 4.4 s | 2.6 to 3.5 s |

Also live: 32 of 32 graded customers, slowest reply 1.6 s; what people say when they pick up, in a chat, 14 of 14 languages; the voice in twelve languages; spoken bookings in English and Hindi, confirmed by the TMS; location 5 / 5; desk buttons 37 / 37 and 40 / 40 on a phone; two windows 19 / 19; Copilot 11 / 11; brand settings; no runtime errors since 12:00 UTC. The desk on a phone, two windows, the Copilot, the brand settings, the twelve voices and the Hindi booking were checked on the releases of the 40 minutes before.

**Not shown by these checks:** a call with a human voice. The customer's part came from a speech program. Its Telugu "yes" was heard as other words, Relay asked again, and nothing was booked. The new words were not reviewed by native speakers.

## Exact places, answers by email, and the courier's note, 25 December

Other companies' answers to a failed delivery were compared with Relay ([market.md](market.md)). Playing all five failure reasons in 14 languages on the live site showed what to fix first: **80 of 94** customers ended right. All 14 misses were addresses whose landmark Relay did not read.

- **Landmarks and cities in every script.** "సిటీ హాస్పిటల్ ఎదురుగా, పుణె 411014" now gives a landmark and a city. Before, 60 of 188 ways to write a landmark were read, now 186. The names of 53 large cities are known in the scripts of all languages, and a PIN code that belongs to another large city alone corrects a city nobody named. The customer still confirms the whole address.
- **The exact place.** With an address problem the customer can share their location in the chat or on the order page, or send a map link or a DIGIPIN. It goes to the TMS with the landmark. Relay calculates the code itself and asks no map service. A position that is off by more than 150 metres is refused. Short map links (`maps.app.goo.gl`) cannot be read, and Relay says so.
- **Answers by email.** Whoever switched on email updates can answer from their own mailbox: "Monday evening please", then "Yes". The chat and the desk show it at once with a small envelope. The same rules hold as in the chat. It needs a mailbox ([steps](deploy-vercel.md#notifications)), which the live site has since the evening of 25 December.
- **The booked time in the calendar**, from the order page and the chat. The file is made on the device.
- **"Nobody came."** When a customer contradicts the courier's note, the shipment record says so, the desk counts it, and **Ask Relay** lists these shipments. Relay has no location of the courier, so it does not say who is right.

Checked on this branch, against a local server: **5,624** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). 676 of the new tests are the city names, each checked to be hidden from language models. In the browser: location 12 / 12 and 3 / 3, answers by email 5 / 5, "nobody came" 4 / 4, desk buttons 37 / 37 and 40 / 40 on a phone, calls 63 / 63, the chat page in 14 languages 92 / 92, two chats 28 / 28, late orders 36 / 36, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, Copilot 11 / 11, nothing wider than the screen, no contrast or naming faults.

**Live since 25 December, 11:43 UTC** (`f8e854c`). 94 of 94 customers in 14 languages, 32 of 32 graded customers, location 5 / 5 through the routes, 12 / 12 in the chat and 3 / 3 on the order page, calls 13 / 13, two windows 19 / 19, desk buttons 40 / 40 on a phone and 36 / 37 on a computer. The one miss was "Check in TMS" after a failed answer of the TMS, fixed in the release above.

**Not shown by these checks:** email through real Gmail. The tests use their own mail server with encryption and a real mailbox protocol, and the browser runs a stand-in for it. The new wording in 13 languages was not reviewed by native speakers.

## A fresh look, 25 December

The pages worked but looked dull: cold grey, everything in boxes of the same size, small headings, a black bar on top. Every page has a new look now. What the pages do, and every word on them, stayed the same.

- **Warm and light.** Ivory instead of grey, one deep green for what can be pressed, and one fine gold line under the header. Parts of a page are set apart by space and fine lines. Only what a customer can change stands on a raised card.
- **Headings you see at once.** "My orders" and "We could not deliver on Fri, 25 Dec" are up to twice as large. The first order that waits for an answer has a large photo and its own button.
- **The time picker stays on the first screen of an order**, although the headings are larger. For that, the delivery person moved next to the delivery steps.
- **One clean typeface**, Manrope, with Anek for the Indian scripts and Noto Nastaliq for Urdu. The Latin file is half as large as before (25 KB instead of 48 KB).
- **Calmer motion.** A page comes in part by part, photos fade in, buttons give a little when pressed. What moves is position, size and opacity, and the colour of a button. It all stops for people who ask their device for less motion.
- The chat, the call, the desk, the Copilot and the emails share the look.

Checked on this branch, against a local server: **4,693** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). In the browser: no contrast or naming faults on twelve pages, nothing wider than the screen at eight widths from 320 to 1920 px, the chat page in 14 languages 92 / 92, desk buttons 37 / 37 and 40 / 40 on a phone, calls 63 / 63, two chats 28 / 28, late orders 36 / 36, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, Copilot 11 / 11. A frame needs at most 2.7 ms of work, and 120 frames per second allow 8.3 ms. That was measured in a container, **not on a 120 Hz phone**.

Checked again on the live site after the release: customers 32 / 32, typed messages 44 / 44, desk buttons 37 / 37 and 40 / 40, calls with real speech 13 / 13, two windows 19 / 19, Copilot 11 / 11, brand settings 6 / 6, no contrast or naming faults, no server errors. The pictures in the README come from the live site.

## "Call me", and "I got the parcel", 25 December

Two faults on the live site. A customer had asked for a person and then wrote "Call". Relay only passed the word on, and the desk had no call button for that case. The other: "I got the parcel" got "You're welcome" while the team had the case, and a new delivery day was asked for in a new chat.

- **"Call" rings the customer at once**, in the app, in 14 languages: "call", "call me please", "naaku call cheyandi". Not for "call before you come", "call me tomorrow", "I am on a call", or a wish for a person. Five rings a day at most. If no device shows the ring, the case goes to the team.
- **The desk can call every customer Relay can talk with**, also one who asked for a person or complained. **Call customer** is the first button. It is missing after STOP, in a finished case, and while a change is in doubt.
- **A case keeps its place with the team.** It stays there until the customer picks up, and returns after a call that settled nothing. Before, the desk's ring gave the case back to Relay at once.
- **While an operator has the chat, Relay does not ring by itself.** The desk shows "The customer is asking for a call", and the operator decides.
- **"I got the parcel" is thanked and checked by a person.** No new delivery is offered for a parcel the customer already has. Every word must belong to that: "message mil gaya", "OK, got it" and "it came damaged" mean something else.

Relay speaks in these calls, not the operator. An operator who wants to talk in person still needs a phone. The evaluator routes never ring: "call me" gets the team there, as before.

Checked on this branch, against a local server: **4,663** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Random conversations **480 / 480**, random call histories 185 / 185. In the browser: the case above on two phones 12 / 12, calls 51 / 51, desk buttons on a phone 40 / 40, the chat page in 14 languages 92 / 92, two chats 28 / 28, finished cases 15 / 15, alerts 15 / 15, no answer 6 / 6, Copilot 11 / 11. Speech was a stand-in in these runs. The new replies were not reviewed by native speakers.

**Live since 25 December, 08:36 UTC** (`6ebd22b`). The reported case was repeated with two phone screens on the live site, 13 / 13: "Call" rang after 1.9 s, a call from the desk was answered and spoken by Sarvam, and an operator in the chat saw the wish. 44 of 44 quick messages were answered, half of them within 0.34 s, the slowest in 2.2 s. 32 of 32 graded customers, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11, no runtime errors.

"I got the parcel" was right in 7 of 9 chats. The other two named a past day: "parso hi le liya" was read as the day after tomorrow, and "collected it last night" as a wish for the night. Fixed on the branch after it, with 19 more wordings of that kind: a past day beside "I got it" no longer counts as a wish, and "last night" never does.

One of the first 480 random conversations on that branch then broke a rule. Three days after an offer the customer wrote that the courier did not call, and Relay asked again to book the day that had passed. It had taken the "not" for an answer to the offer. Fixed: before Relay repeats an offer, it checks that the day can still be booked. Afterwards **4,693** tests passed and 1 skipped (the private replay, run separately, **300 / 300**), and random conversations **960 / 960**, the first 480 among them.

**Live since 25 December, 09:01 UTC** (`acec44f`). "I got the parcel" is right in 11 of 11 chats, the two failed wordings among them. The reported call case 13 / 13, "Call" rang after 0.8 s. 44 of 44 quick messages were answered, half of them within 0.54 s, the slowest in 3.0 s. 32 of 32 graded customers, no runtime errors.

**Not shown by these checks:** a remark after an offer has passed, on the live site.

## A booked time ends with its part of the day, 25 December

Two chats with a time on the morning of 25 December were opened again on the live site at 12:44. The offer behaved well: Relay said that only the evening is still open and booked it after a yes. The booking did not: "Where is my order?" still got "is booked for today, morning".

- **A booked time is over when its part of the day ends**, not at midnight: morning at 12, afternoon at 16, evening at 20. The TMS only names the parts of the day, so these hours are an assumption. They were already used to read "at 5 pm", and now stand in one place (`relay/conversation/policy.py`). After that a customer who asks gets a person.
- **The order page no longer says "Arriving" for a time that is over.** It says "Was due Fri, 25 Dec, morning", and how to reach the team, in 14 languages. For the company's own app this is a new state, `late` ([your-app.md](your-app.md)).
- **"I got the parcel" on the booked day is thanked.** It got "your re-delivery is booked".

Checked on this branch, against a local server: **4,544** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Random conversations **480 / 480**, now with the stricter rule. In the browser: the order page after the booked time 36 / 36, the chat page in 14 languages 92 / 92 before and 92 / 92 after that time, finished cases 15 / 15, desk buttons on a phone 40 / 40, two chats 28 / 28, calls 12 / 12 and 7 / 7.

**Live since 25 December, 07:51 UTC** (`77ba492`). The chat that showed the fault now says that its time has passed. 44 of 44 quick messages were answered, half of them within 0.39 s, the slowest in 4.3 s. 32 of 32 graded customers, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11, no runtime errors. The new text on the order page appears only after a booked time has passed, and was not seen live.

## Customers who come back later, 24 December

The live check of the release below ran just after midnight in India, and the random conversations then found a crash. Both led to the same question: what happens when a customer writes again after the offered or booked time has passed?

- **A day that has passed is not offered again.** Relay checked the day only when the customer said yes. To any other message it repeated the old offer, even days later. Now it drops the day, keeps the time they chose, and asks for a new day. The same holds for the reminder and for a call.
- **A crash is gone.** A customer said "tomorrow any time", got an offer, and wrote again on the evening of that day. "No", a remark or an unreadable message then got no answer. Release `1e366f9` has this fault.
- **When the booked day is over, Relay says so.** "Where is my order?" got "is booked for Saturday" on Sunday. Now Relay says that the time has passed and a person looks at it. "I got the parcel" is thanked. In 14 languages.
- **Just after midnight, "not today, tomorrow" is clear.** "Tomorrow" alone is still asked about: at ten past twelve it can mean either day.
- **Demo accounts keep working.** Their TMS key ran out 72 hours after the last new order, and a later yes went to the team. Relay makes these keys itself in the sandbox, so they no longer run out. A key that an evaluator lends is still used for 72 hours only.
- **A STOP that could not be written because a lent key had run out is sent when the key is given again.** Relay itself obeys the STOP at once, as before.

The random conversations now also jump ahead by up to a week. They check that no day is offered that cannot be booked, and that no past booking is spoken of as still to come.

Checked on this branch, against a local server: **4,537** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Random conversations **960 / 960**; earlier versions of this change failed in 2 of 480 and then in 2 of 960. Three of the four were faults and are fixed, the fourth was the card number warning, which may be said twice. In the browser: desk buttons on a phone 40 / 40, finished cases 15 / 15, the chat page in 14 languages 92 / 92, two chats 28 / 28, alerts 15 / 15, no answer 6 / 6, calls 51 / 51, Copilot 11 / 11.

Two browser checks failed at first because of the hour, not because of Relay. The call check said "tomorrow evening" just after midnight. The page check did not know that the row of answers slides on a phone; it now tests that each answer can be reached.

**Released and checked live** (commit `351d98f`, 24 December, 19:51 to 19:55 UTC, after midnight in India). 44 quickly typed messages: all answered, half of them within 0.41 s, the slowest in 2.7 s. "Today I am out whole day, tomorrow evening ok" now gets tomorrow evening at that hour. Stories in 14 languages: 36 messages, none without an answer. 11 messages needed a model: Groq answered 8, Sarvam 3, in 0.4 to 0.6 s on average. 32 of 32 played customers, brand settings, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11. No page asks for a password. No errors in the server log.

**Shown live the next day** (25 December, 07:14 UTC, 12:44 in India): an offer for that morning was not repeated. An unreadable message got "only evening is still open", and the evening was booked after a yes. The crash itself needs a message in the evening of the offered day and was not tried live.

## The language they type, and days that are taken, 24 December

After the release below, 32 quickly typed messages and stories in 14 languages were sent to the live site, and every answer was read. Five were weak, and looking for their cause showed two wider faults.

- **Relay follows the language a customer types in English letters,** whatever language the chat opened in. "kindaki raalenu" in a Tamil chat is answered in Telugu, "jaldi chahiye yaar" in Hinglish. Each language now has more telling words, and one word that no other language has is enough. A word that many share ("yaar", "ok") moves no chat.
- **"Tomorrow I am out whole day" no longer offers tomorrow.** "All day" was read as "any time suits me". What fills the day (work, travel, a move) is now kept apart from being there to take the parcel ("home all day", "office is open all day").
- **No bare question after what someone told.** When the model reads a wish for the delivery and offers no kind sentence, Relay thanks them first.

On 80 new messages in ten languages, written before the last words were added, the right language was found for **71** in an English chat (64 before) and **59** in a Tamil chat (48 before). The others kept the language of the chat, except four that went to a third language (8 and 6 before).

Checked on this branch, against a local server: **4,447** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Random conversations **480 / 480**. In 499 messages of the pilot chats the language read did not change. In the browser: the two chats 28 / 28, languages 78 / 78, finished cases 15 / 15, desk buttons 40 / 40 on a phone.

**Released and checked live** (commit `1e366f9`, 24 December, 18:32 to 18:37 UTC, just after midnight in India). 44 quickly typed messages: all answered, half of them within 0.45 s, the slowest in 3.2 s. The five weak answers are right now. Stories in 14 languages: each answered fittingly. 8 messages needed a model: Groq answered 5, Sarvam 3, in 0.5 to 0.8 s. 32 of 32 played customers, brand settings, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11. No page asks for a password. No errors in the server log. The brand check first failed at "tomorrow evening", because at that hour Relay asks which day is meant. With the date named it passed.

## Kind replies, quick typing, and Groq measured, 24 December

With the release below live, stories in 14 languages were sent to the real models, and 180 quickly typed messages were read with the rules alone. Groq was fast, but it answered only the first few, and some plain remarks got a cold reply or "Sorry, I didn't catch that".

- **Relay answers what people tell, by rule and at once, in 14 languages.** Illness, a death in the family, a gift for a wedding, a new watchman who does not know them. The kind sentence comes first, the day they name is still taken up, and it is said once.
- **Quick typing is read:** "dint c ur call", "bhul gya tha", "nenu gym lo unna", "cal me b4 comin", "prso dopahr me". A plain remark on no list is thanked. A request is not, because thanks would sound like a promise.
- **"I already paid online" is a claim, not a wish to pay.** Relay says that the team sees the message and what the order shows. Said again, a person looks at the payment. Before, it offered to switch to prepaid.
- **"Before Saturday" means Friday, "I work till 9" means the evening, and "tomorrow or Saturday" means the first of them that can be booked.** The customer confirms it as always.
- **Groq is asked again as soon as its limit allows.** Relay waits as long as Groq says, not a fixed minute, and keeps Groq for messages the rules cannot answer.
- **The line under the chat's title is shown in full** in Tamil and Malayalam on a phone.

Checked on this branch, against a local server: **4,354** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Random conversations **480 / 480**. In the browser: the two chats 28 / 28, languages 78 / 78, desk buttons 37 / 37 and 40 / 40 on a phone, finished cases 15 / 15, no-answer cases 6 / 6, two windows 19 / 19, alerts 15 / 15, Copilot 11 / 11, calls 51 / 51.

**Released and checked live** (commit `ebb1ba4`, 24 December, 17:12 to 17:16 UTC). 32 quickly typed messages: all answered, half of them within 0.6 s, the slowest in 2.6 s. Stories in 14 languages: each got a fitting kind sentence. 9 messages of the whole test needed a model: Groq answered 8 in 0.4 to 0.8 s and Sarvam stood in once. 32 of 32 played customers, brand settings, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11. No page asks for a password. No errors in the server log. Five of the answers were weak; the section above is about them.

## Replies that react, spelling mistakes, and Groq, 24 December

After the release below, the owner tried two chats on a phone. After a booking, "I want to cancel the order", "Fast" and "When delivey" got the same sentence about the team each time. The Groq key in the settings was used by the desk only, not by the customer's chat.

- **Relay goes on helping while the team has the case and after a booking.** "Cancel my order" after a booking names the booked time and asks before anything is returned. "When delivery" gives the booked time. "Fast" is taken as a wish for the first open slot. While the team has the case, Relay does not give the same reply twice in a row.
- **Spelling mistakes are read by rule,** without a model and without waiting: "delivey", "ofice", "how mch", "cancle", "stp msging me". A real word that only looks like one ("broker", "melting") stays as it is. Relay never guesses a yes: only yes and its listed spellings ("yess", "yep", "haan") agree to a change, "yez" does not.
- **Everyday excuses are understood in 14 languages:** nobody at home, busy now, later, nobody called me, third time. A wrong number goes to a person. An angry customer gets an apology and can write again at any time.
- **Groq is asked first when the rules cannot read a message,** and Sarvam stands in when Groq is slow, down or over its limit. Both see where the chat stands, with names, numbers and unknown words hidden.
- **The model may open a reply with one kind sentence** ("I'm sorry to hear that"). Relay shows it only in the language of the chat, and only if it names no day, money, delivery, promise or request. Every fact stays Relay's own text.

Checked on this branch, against a local server: **4,190** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). Random conversations 480 / 480, now with a model that also offers false sentences, and none was shown. An earlier run found one chat where the team sentence came twice. That is fixed and has its own test. The two chats on a phone screen: 28 / 28, replies in about 0.1 s when the rules read the message. Against the real TMS sandbox: 32 / 32 played customers, opening an account 11 / 11 on a computer and on a phone, all brand settings. Pages: calls 51 / 51, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, languages 78 / 78, alerts 15 / 15, finished cases 15 / 15, Copilot 11 / 11.

**Released and checked live** (commit `8aefe24`, 24 December, from 15:06 UTC). Stories in 14 languages: every message was answered, with no false day, promise or amount. Groq answered 5 and then refused 4 for its limit per minute (HTTP 429). Sarvam stood in for 18. A model took 0.35 to 0.85 s. On the customer's side a plain reply took 0.32 to 0.35 s, a booking 0.8 s, and a reply that needed a model 1.0 s. 32 of 32 played customers, brand settings, and a customer who came back after the reminder: all right. No errors in the server log.

## Every message gets an answer, 24 December

On the live site a customer came back to a chat in Telugu after the reminder and wrote four messages. None got an answer. The reminder had passed the case to the delivery team, and Relay kept silent for as long as the team had it. Playing nine kinds of message in 13 situations showed how wide the gap was: **80 of 117** got no answer.

- **Relay stays silent in three cases only:** after STOP, while a person has taken the case over, and after a person has replied in it. In every other case the customer gets an answer.
- **A customer who comes back after the reminder is served at once.** Relay goes on where the chat stopped. If it had asked "Shall I book this?", a late yes still books it. The desk's timeline shows that Relay went on.
- **When a person is needed, the customer is told so.** Relay says that the team has the message and still answers what it knows, such as the booked time. If it can still book a delivery, it offers that too.
- **A finished or closed chat answers too,** and so does a language Relay cannot read.
- **"I want my delivery" is understood by rule in all 14 languages,** in their own script and in Latin letters ("naaku delivery kavali"). "I don't want the delivery" is still a refusal. In a chat in English, the Bengali, Odia and Assamese forms in Latin letters still go to the language model.
- **On a phone the quick answers stay on one line that slides,** so the conversation has more room.

Checked on this branch, against a local server: **3,701** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). All 117 pairs are answered. Random conversations now have the rule "no message without an answer". They pass 240 / 240, and the same rule fails on the version before. On the real TMS sandbox: 32 of 32 played customers, brand settings, and opening an account 11 / 11 on a computer and on a phone. In the browser: calls 51 / 51, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, languages 78 / 78, alerts 15 / 15, inside another website 8 / 8.

**Released and checked live** (commit `469b62e`, 24 December, 13:04 to 13:11 UTC): a customer who came back after the reminder got an answer to every message and a booking in the TMS. 32 of 32 played customers, opening an account 11 / 11 on a computer and on a phone, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11. The first answer that needed the model took 4.0 s, later ones 0.3 to 0.9 s. No page asks for a password. No errors in the server log.

## Voice calls in the app, and the whole TMS feed on the desk, 24 December

A strict reading of the brief left three gaps on the live link: no call to customers who do not answer, no sign of the TMS feed being read, and an evaluator who opened a chat through the API could not see it on the desk.

- **Relay can call.** It rings the customer's open app, in place of the one reminder when a brand chooses that, or when the desk presses **Call customer**. The customer talks or types. A call is the same conversation: the same read-back, the same plain yes, STOP at any time. Nobody is rung after STOP, while a person has the case, before 9 am or after 9 pm, or more than twice a day. If the app is closed, the reminder message is sent instead.
- **An address is never spoken.** Speech goes to an outside service, so the customer types an address and reads it on the screen. Recordings are not kept.
- **Import on the desk** reads the failed deliveries of the TMS account, 50 a page and inside 30 requests a minute, with the wait shown. Pages that fail are asked for again. The deliveries appear under **Not contacted**, and a chat starts for one of them or for the next 20.
- **`/desk?account`** shows the desk for a sandbox key: the chats the evaluator started, live, with timeline and figures. The key is checked with the TMS and not kept in the browser.
- **"Rescued" says how many are on the way** while the TMS has no final outcome yet.
- **A busy hour no longer closes the demo.** The limit on new demo accounts was 400 a day. It is now 250 an hour, so the demo opens again within the hour.

**Not connected:** a phone line. Without Sarvam, the browser's own voice speaks.

Checked on this branch, against a local server: **3,374** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). **Live TMS sandbox 13 / 13**, 32 of 32 played customers, brand settings 6 / 6, random conversations 160 / 160. Import 15 / 15 on a computer and on a phone: 2,002 deliveries in 71 seconds. Calls 51 / 51, desk buttons 37 / 37 and 40 / 40 on a phone, languages 78 / 78, no accessibility findings.

**Released and checked live** (commit `ecd8088`, 24 December, 10:49 to 10:58 UTC): 32 of 32 played customers, brand settings 6 / 6, import 15 / 15 (2,003 deliveries), opening an account 11 / 11 on a computer and on a phone, order page 25 / 25, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11. No page asks for a password. No errors in the server log.

**The first real calls with Sarvam speech, on the live site.** The customer's part was a synthetic voice, not a person. English, Hindi and Tamil calls each ended in a booking that the TMS confirmed. Relay's first words came 1.7 to 5.7 s after an answer was sent. They also showed two faults, both fixed with a test that failed first:

- **Short answers in a robotic voice were taken for English.** The service was left to guess the language, and "कल शाम को" became "Kalsham.". Relay then asked again and booked nothing. It now listens for the language of the chat, and for any other language only when the words make no sense.
- **A spoken STOP ended the call without saying so.** Relay said "Please look at your screen for this" instead of confirming that no more messages will come. The opt-out itself was in the TMS each time.

**Both fixes are live** (commit `90840a5`, 11:04 to 11:06 UTC) and the same calls were repeated. The Hindi call that had failed now ends in a booking. In Telugu the day is understood, but the robotic "అవును" is still misheard, and Relay asks again. The robotic Tamil is still not understood, though Sarvam's own Tamil voice was. STOP is confirmed aloud. The main checks passed again: 32 of 32 played customers, brand settings 6 / 6, order page 25 / 25, desk buttons 37 / 37, two windows 19 / 19, Copilot 11 / 11.

Not yet tried: a call with a real customer's voice.

## A plainer design, and what a rescue costs, 24 December

The painted front door on the order page looked made up, and the type was heavy. Both are gone.

- **The app looks like a shopping app.** One typeface and real product photos. The colours and the typeface changed on 25 December, see the first section. The demo orders use catalogue photos from the Amazon Berkeley Objects collection (CC BY 4.0), marked as sample photos and [credited](../backend/relay/web/goods/CREDITS.txt). A brand's own pictures replace them.
- **The chat, the desk and the Copilot share it.** A colour has one meaning everywhere: green for actions and finished work, amber for a case that needs a person, red for a missed delivery.
- **Every word on the pages was read again.** "We could not deliver on Thu, 24 Dec" instead of a slogan, "Scheduled" instead of "Booked", and buttons that name what they do.
- **A phone set to Hindi now gets the whole chat in Hindi**, from the first message. It was in Hinglish before.
- **Cost per rescued shipment** is on the desk and in the Copilot, as an estimate from stored use: **₹5.93** on the 300 sample conversations, against a limit of ₹10 ([cost model](runbook.md#cost-model)). The minutes a person spends decide it. At six minutes a case it would be ₹10.08.
- **The README and the architecture page** follow the submission checklist: setup, test logins, feature status, AI usage, diagram, data model and trade-offs.

Checked on this branch, against a local server with the real TMS sandbox: **3,242** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). **Live TMS sandbox 13 / 13**, 32 of 32 played customers, brand settings 6 / 6, random conversations 160 / 160. Order page 25 / 25, desk buttons 37 / 37 and 40 / 40 on a phone, languages 78 / 78, no accessibility findings.

**Released and checked live, 06:45 to 06:52 UTC:** 32 of 32 played customers (27 before), brand settings 6 / 6, order page 25 / 25, desk buttons 37 / 37 and 40 / 40 on a phone, two windows 19 / 19, Copilot 11 / 11.

## Relay inside the customer's app, and going on after a correction, 24 December

Customers do not look for a delivery tool. They open **My orders**. So the first page is now the company's own app, and the missed delivery is one order in it.

- **The order page** shows what happened, the days and slots still open, a form for the address, the switch to prepaid and the return. The chat opens over the same page. A change made in one place shows in the others, and the desk says who chose it.
- **The company's app connects** with two requests from its server and one script for the chat ([your-app.md](your-app.md)). Without a key and a list of allowed pages, both stay closed.
- **The earlier product page is gone.** On a server without the public demo, `/` leads to the staff desk.

Playing 32 customers through the public evaluator routes on the live site, as the organisers will, showed a real gap: **27 of 32** ended as they should. The other five corrected their address and then named a day, and Relay passed them to a person. What changed:

- **After a corrected address or a switch to prepaid, the customer goes on.** Relay asks which day suits them. A second correction, a complaint or a parcel on its way back still goes to a person.
- **An address typed in Latin letters no longer turns a Hindi or Tamil chat into English.**
- The random conversations then found that asking to pay online twice ended in an error. The database had refused the second write, but the customer got no answer. A related test found that a case handed back by the desk halfway could be described as booked when it was not. Both are fixed, with tests that fail without the fix.
- **What a brand has switched off is no longer offered.** With prepaid off, Relay still asked "Switch to prepaid? Reply YES" and passed the customer to a person only after the yes. Nothing wrong reached the TMS, but the customer was offered something the brand does not do. Now a cash order opens with the days that can be chosen, and a request for a change that is off goes to a person at once.

With these changes the same 32 customers pass, on a local server against the real TMS sandbox and, since the release of 24 December, on the live site.

Checked: **3,245** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). **Live TMS sandbox 13 / 13.** Random conversations, now also with changes from the order page: 700 / 700 after the fixes, and 400 / 400 with changes switched off by the brand. Native speakers have not reviewed the new texts.

## Released and measured live, and paying by scan, 24 December

The new design and the confirmation rule are on the live site. There the Sarvam model was given 29 new, unusual messages, with the right answers written first. Of the 24 that reached it, 17 were read right and one was rightly left unclear. Three got no answer and two were read as something else. No booking went wrong. On the list of the first run, 17 of 19 are now answered right, against 3 before, though Relay's rules were written with that list in view.

The live run showed a gap: a customer who asks to pay by scanning a code or from the phone, without saying "online", was not understood. Relay now offers the switch to prepaid for this, by rule, in all 14 languages ("scan karke de du kya", "phone lo dabbulu veyocha"). On 56 new messages, scored once, it read 27 of 30 such wishes and left 25 of 26 other messages alone. Two more faults are fixed: "paise bhej du" no longer moves a Hinglish chat to Marathi, and the Telugu "has your vehicle left?" gets the state of the parcel. A customer who reports that the delivery person asked for money on a private phone or account now reaches the team at once, with an apology. These fixes are newer than the live measurements.

## New design for every page, 24 December

The product page (since replaced by the customer app), the desk, the customer chat and the Copilot share one design.

- **The product page opens on a doorstep.** The visitor picks the slot a customer asks for. The light on the house changes to that hour, the door opens and the parcel lands on the step. The words in the scene come from the recorded sample conversation, and a test compares them.
- **The customer chat uses the same light.** The wall behind the order is pale after a missed delivery. It turns to morning, afternoon or evening when the customer has said yes to a slot.
- **Type:** Gloock for headings and figures, Instrument Sans for everything people work with, Anek for the Indian scripts. All are served by Relay itself.
- **Colour has one meaning on every page:** green for actions and finished work, yellow for a case that needs a person, pink for a failed delivery or STOP.
- **Motion only moves and fades layers.** With the product page standing still, the browser repaints nothing. People who ask their device for less motion get the final state at once.
- **The examples on the product page are tested.** Under "Nothing changes without a yes" it shows four replies and what each one does. A test reads them with the real rule.

## Only a plain yes changes a shipment, 23 December

Relay asks before every change: a new delivery slot, an address, a switch to prepaid, a return. Until now a "yes" with something else beside it could still count. "Yes, I know" or "ok, tell me more" to "Return this parcel?" returned it. The old rule looked for signs of doubt, and no list of those is ever complete.

The rule is now the other way round (`relay/conversation/consent.py`). A change is made only when every word of the reply belongs to a yes: the yes itself, politeness, or the change Relay has just named. One word that does not, in any of the 14 languages, and nothing is written. Relay names the change again and asks. After three such replies a person takes over. Someone who asks for time gets it.

The same 927 replies in 14 languages, each scored for every change it can be an answer to:

| | Before | Now |
| --- | --- | --- |
| An unclear reply changes nothing | 630 of 1,472 | 1,472 of 1,472 |
| A natural yes is accepted at once | 1,291 of 1,417 | 1,417 of 1,417 |

- **These replies shaped the rule, so 100 % says nothing about new ones.** Four sets were written before they were run and scored once before any fix. 766 of 774 unclear readings changed nothing; the eight misses are fixed, and the last two sets had none. 802 of 915 natural yeses were accepted at once: 95 %, 77 %, 89 % and 97 % in the order the sets were written. The others were asked for a plain "yes" again.
- **Permanent tests:** the 927 replies are in `tests/data/confirmations.txt` and run through the reading rules for all four changes, and through the engine and the write-back. Another test puts a yes in front of each of the 1,357 everyday messages, and one puts an unknown word beside the yes in every language.
- **Relay Copilot** answers the desk's own questions without a model: "Which cases require a human?", "Who hasn't replied?", "What went wrong?", "How much did we save?", "What did the customer say?", "Total bookings?" and 30 more wordings.

Checked: **3,139** tests passed and 1 skipped (the private replay, run separately, **300 / 300**). **Live TMS sandbox 13 / 13.** Random conversations with faults and crashes: 300 / 300. Native speakers have not reviewed the replies in the Indian languages.

## Whole chats, every page in the customer's language, and the Copilot, 23 December

Single messages were read well, but whole chats still went wrong. So 90 complete chats were written in three sets of 30, in all 14 languages, and each reply was read as an outside judge would read it. Each set was written before it was run. In the second and third set every booking was the one the customer asked for. The faults were in the talk around it, and they are fixed:

- **A complaint or damage goes to the team with an apology** ("delivery boy was rude", "box was damaged", "I want a replacement"). Damage no longer gets the return question again and again.
- **A reason or a grievance gets a human answer first.** "My phone was on silent" hears "No problem". "This is the third time" hears "I'm sorry about that". Then Relay asks its question.
- **"Any day" and "whenever you can" get an offer**: the first open day and slot. Nothing is booked before a yes. Days the customer ruled out are left out.
- **Notes for the delivery person are taken** ("leave it with security", "call before you come"), also after a booking, and the desk shows them.
- **The chat stays in its language.** A short "haan ji" no longer turns a Punjabi, Gujarati or Odia chat into Hinglish. A full sentence in another language still does.
- **Relay takes a chat back only from itself.** When it gave up on unclear messages and the customer then names a day, it goes on. It never does so after a person stepped in or while the desk is watching.
- **No question repeats for ever.** Unread replies in the payment, return and address steps reach the team after three.
- **"Wrong address" and "there is no landmark" are talk**, and no longer end up in the saved address.
- **After a finished case**, thanks and "ok" are answered, and a problem ("link has not come") goes to the team. An outcome is repeated only when its write is settled.
- **The whole customer page, notifications and emails** are in the customer's language, not only the messages.
- **The language model cannot slow the chat down.** Nothing is locked while it answers, it has five seconds in all, and it rests for 90 seconds after three failures. `/healthz` shows its results of the last 24 hours.
- **Relay Copilot** now reads everyday Hinglish questions itself ("customer kya bol raha hai"). Before, only the English words of such a question would have been sent to Groq.

Checked on this branch, together with the Copilot from `main`:

- **Suite:** 3,059 passed, 1 skipped (the private replay, run separately). `ruff check .` clean. **Private replay:** 300 / 300.
- **Everyday messages:** all 1,357 pass. 262 of them are new and describe these situations. Before the change 117 of the first 138 were answered wrongly. They are now permanent tests, so they say nothing about messages nobody has written yet.
- **Fuzzing:** 480 / 480 random conversations of 16 turns with faults and crashes, and 600 / 600 of 14 turns before the last wording fixes.
- **Browser:** 485 checks, no failures: both sides of the chat, the order card, every button on computer and phone, alerts, the Copilot, and the customer page in 14 languages and four delivery states.
- **Live TMS sandbox:** 13 / 13 scenarios on 23 Dec 2026, about 18:01 UTC. The two-window chat (19 / 19) and the finished cases (15 / 15) also passed on it in the browser.

Not shown by these checks: how well the real Sarvam model reads with the new instructions, which was measured on the live site after release (see the top of this page); and whether native speakers find the wording natural. The replies, the page text and the test messages in the Indian languages were not reviewed by native speakers.

## Reading daily life, and the first live model results, 23 December

The Sarvam model was switched on for the live site and given unusual messages in practice chats. It answered each one in 0.6 to 1.9 seconds, but it read only **3 of 19** as meant, and gave no answer to 11. Two meanings were plainly wrong. Nothing was booked wrongly, because a day the model reads is only offered. Two causes were found. Relay hid too many harmless words before sending ("khana", "vachaka"), and the instructions did not say that "after work" means the evening. Relay's own rules had the same gap: in 84 new messages of this kind they read 3 completely. They understood the day but not the time.

What changed:

- **A time told by routine is read without the model** in all 14 languages: "after work", "before I leave for office", "khana khane ke baad", "office nundi vachaka", "வேலை முடிஞ்சு", "काम के बाद". A meeting or an exam says nothing about the time, so Relay asks.
- **A change of mind is read as a return** ("mera mann badal gaya", "nachaledu", "pidikala"), which still needs the customer's yes. "I don't want it today" refuses the day, not the parcel. "I changed my mind, deliver it tomorrow" stays a delivery.
- **A question beside a day gets its answer too.** "Tomorrow evening, how much is it?" gives the amount and then offers the evening. "Who will bring it tomorrow?" names the delivery person.
- **"After dark" and "after sunset"** are the evening in every language, and dawn is the morning.
- **A longer message with a "no" in it can reach the model** ("yeh sab fraud to nahi hai"). A "no" to an offer stays a no and is never sent.
- **The model gets clearer instructions** with a description of each meaning and nine examples. About 5,800 more everyday words may reach it. Names stay hidden.

Checked on this branch:

- **Suite:** 2,677 passed, 1 skipped (the private replay, run separately). `ruff check .` clean. **Private replay:** 300 / 300.
- **New messages, each set written before it was run once:** 78 of 90 read correctly, then 55 of 61 (90%). Five expectations in the first set were themselves wrong and were corrected afterwards; the scores are from before that. The reply was in the right language in all 151. All are now permanent tests.
- **Names:** compared with public lists of about 4,600 Indian names and 2,200 places. Those that can still pass are everyday words as well, such as "badal" (change), "doctor", "city" or the names of days.
- **Fuzzing:** 240 / 240 random conversations of up to 18 messages, with faults and crashes.
- **Browser:** 121 checks of the chat and the desk on computer and phone.
- **Live TMS sandbox:** 13 / 13 scenarios on 23 Dec 2026, about 11:04 UTC.

Not shown by these checks: how well the model reads with the new instructions. That was measured on the live site after release (see the top of this page).

## Natural chat and the order card, 23 December

A customer typed "Aftrnn" and "Madhyanam" in a practice chat. Relay did not understand the first, answered the second in English, and offered an afternoon that had already closed, again and again. The chat also showed no picture and no delivery person. What changed:

- **Only open slots are offered.** When one slot is left, "yes" accepts it. The same dead end cannot repeat.
- **Everyday typing is read**: short forms, slips and spellings by ear in English and in 13 Indian languages, in their own script or in Latin letters. Relay answers in the language the customer used.
- **Questions and small talk get an answer** (when, where, why, how much, what is in it, who brings it, who are you), and then Relay returns to the open question. A question asked twice goes to a person.
- **The order card** shows a picture, the amount, the destination, each step of the delivery and the delivery person.
- **An optional language model** (Sarvam) helps with messages the rules cannot read. It is off until `MODEL_MODE=sarvam` is set.

Checked on this branch:

- **Suite:** 2,640 passed, 1 skipped (the private replay, run separately). `ruff check .` clean.
- **Private replay:** 300 / 300, as before.
- **New messages, each set written before it was run once:** 155 of 185 read correctly (84%), then 137 of 164 (84%), then 126 of 140 (90%). The gaps were fixed after each run and all messages are now permanent tests (`tests/data/everyday_messages.txt`), so a later score on them says nothing about new messages.
- **Browser:** 221 checks on computer and phone, no page errors. The new card and the reported chat are among them.
- **Live TMS sandbox:** 13 / 13 scenarios on 23 Dec 2026, about 08:35 UTC. The two-window chat (19 / 19) and the reported chat (6 / 6) also passed on it in the browser, about 08:45 UTC.
- **Fuzzing:** 240 / 240 random conversations with faults and crashes.
- **What the model may see:** about 690 Indian names and areas were tried in a sentence. Only "Anna" went through, which is also the everyday word for "elder brother".

Not shown by these checks: how well the real Sarvam model reads (tests use an offline stand-in), and whether native speakers find the wording natural.

## Pilot review, 23 December

The desk now separates 30-minute outreach, reattempt delivery and final return rates. Replayed open feed entries preserve terminal results. Address confirmations and operator replies stay off the external playback service. Brand settings support a concise opening in the four pilot languages. Local replay matched 300 of 300 supplied outcomes (94 English, 88 Hinglish, 69 Hindi and 49 Tamil). These are development examples.

## Earlier verification

On 22 December 2026, against PostgreSQL 16:

- **Suite:** 2,200 passed, 1 skipped (the private replay, run separately). `ruff check .` clean.
- **Acceptance:** 120 / 120 scenarios (30 each in English, Hinglish, Hindi and Tamil), and the same 30 in each of the ten newer languages, 300 / 300.
- **Private replay:** 300 / 300 (en 94, Hinglish 88, Hindi 69, Tamil 49). Aggregate counts only.
- **Order independence:** 100 full runs in random order on `d63c7f7`, each 601 passed and 1 skipped.
- **Desk and customer chat in Chromium:** 192 checks, no page errors, against a local API with a simulated TMS:
  - every button on the practice desk (computer and phone) and on the signed-in desk, with its result;
  - two windows at once: messages, typing, read marks and bookings reach the other side in 0.1 to 0.3 seconds;
  - going offline, lost answers, server errors, reloads and wrong links: every message is stored once and in order;
  - notifications: a browser push, the email code, the email itself, its links and the stop link. The push service and the mail server were stand-ins;
  - voice notes, with a stand-in for the speech service;
  - page widths from 320 px to 1920 px.
- **The same pages on the real TMS sandbox:** the two-window chat (19 / 19) and every phone button (40 / 40) also passed against the live sandbox on 22 Dec 2026, about 20:45 UTC. That run booked, corrected an address, switched to prepaid and returned a parcel from the desk page.
- **Speed with 5,000 cases:** each desk and chat request answered in a median of 77 ms or less on a busy container with four other test runs. A live request with nothing new sends no body.
- **Product page:** checked in Chromium at 1440 px and 390 px with no page errors. Animations use only transform and opacity. The page's own work took about 0.5 ms per frame with no layout, against a budget of 8.3 ms at 120 Hz. This was measured in a container, not on a 120 Hz screen.
- **Live TMS sandbox:** 13 / 13 scenarios on 22 Dec 2026, 21:12 UTC, with `tools/live_sandbox_check.py`. Every scenario used a fresh sandbox tenant and its own synthetic NDR:
  - one booking, with no second send on a repeated "yes";
  - a lost response found in the live timeline and not resent;
  - address correction, and an invalid PIN refused before any write;
  - switch to prepaid and return to origin;
  - STOP recorded at the TMS, then silence;
  - a shipment returned, or opted out, elsewhere between the proposal and the "yes": no write sent;
  - an operator booking a delivery, correcting an address, switching to prepaid and returning a parcel from the desk: one write each, and a second press refused.
- **Conversation fuzzing:** `tests/integration/test_fuzz.py` drives random multilingual customers through the shared engine against the fake TMS with injected faults, crashes, takeovers, clock jumps and shipments changed elsewhere, and checks safety invariants after every run. The first four rounds ran 3,400 conversations. The first two rounds found defects 2 to 6 below, all fixed with regression tests. The third round, on `d63c7f7`, was clean: 1,000 conversations of 12 turns and 300 of 25 turns. The fourth, on `d0deb30`, added resent messages and was clean: 200 conversations. The fifth, with all 14 languages, was clean: 300 conversations of 14 turns. The sixth also presses the operator's buttons at random and checks that each write follows a yes to a message naming that change. It was clean: 360 conversations of 12 turns. The latest, on this branch, was clean: 300 conversations of 40 turns.
- **Production:** <https://relay-ndr.vercel.app> ran `332c9e9` with schema revision 0006. On 22 Dec 2026, about 18:50 UTC, `tools/smoke_eval.py` booked one synthetic shipment through the public evaluator routes. The live TMS sandbox timeline showed exactly one re-attempt with Relay's reference. A Bengali practice delivery was also booked in Chromium with no page errors. The changes on this branch reach production when it is merged.
- **Voice on production:** with Sarvam switched on, the owner tried **Listen** and **Record voice note** in a private chat and reported that both work. The tests use an offline fake, and no accuracy was measured.

Defects found and fixed on this branch, each with a test that fails without the fix:

1. Writes were sent without reading the shipment first. The live sandbox accepts a re-attempt after `RTO_CONFIRMED` and reopens the shipment. Every write now reads the shipment and stops if it has been delivered, returned or opted out (`test_stale_state.py`).
2. A card number typed at the house-number step became the address line, was echoed back and would have reached the TMS. Card numbers, CVV, OTP, UPI/ATM PIN and expiry digits are now masked before a message is stored or parsed.
3. A phone number and complaint sentences, then payment and timing talk sent during address collection, were kept as the street. Such parts are now dropped unless they carry street or house words.
4. A yes inside another request ("yes yes yes book all slots") confirmed a return or a payment switch. These now need a plain yes. Later fuzzing found the same fault in "Oh yes, where can I get good biryani", which booked the open slot in every language. A yes beside an unrelated question now asks again.
5. STOP sent after a worker crash got a late "booked" reply. After STOP, a write whose result is unknown was eligible for a resend. STOP is now handled first; unknown writes are looked up but never resent, and unsent ones are cancelled.
6. A returned shipment dropped out of the rescue denominator (1 delivered of 2 read as 100%).
7. A customer message sent again after its reply was lost was processed twice. The private chat now sends a ref with each message and reuses it for a resend, so the server stores and handles it once (`test_resend.py`). The evaluator routes are unchanged.
8. After a rollback, an older build met a schema revision it did not know and answered every request with a 503. It now leaves a newer schema alone and serves. [Rolling back](deploy-vercel.md#rolling-back) covers builds from before this change.
9. A yes could agree to an older proposal. With a Friday booking waiting for a yes just after midnight, "tomorrow" made Relay ask "today or tomorrow?", and "yes" then booked Friday. A yes after the warning about card numbers did the same, also for a return or a payment switch. A yes now counts only when Relay's last message named that exact change (`test_yes_means_this.py`).
10. After **Hand back to Relay** the case stayed with the team, and the customer's next message got no answer. Handing back now restarts the conversation (`test_desk_actions.py`).
11. "Can a person help me?", "mujhe agent chahiye" and similar requests got a clarifying question instead of a person (`test_asking_for_a_person_is_heard`).
12. After a booking, "can I talk to someone about this?" and "I want another day" only repeated the booking. Such messages now reach a person, in all 14 languages (`test_after_booking.py`).
13. With nobody waiting, the signed-in desk opened without its numbers and without the test shipment button, and a desk whose session had ended stayed on the sign-in page after signing in again. Both were found by pressing every button.
14. A customer who asked for a person and closed the page at once alerted nobody until the next visitor. Relay now sends due alerts when a page closes (`test_the_team_hears_of_a_customer_who_wrote_and_closed_the_page`).
15. An open request kept a closed page "online" for up to 25 seconds, which held back its notifications (`test_a_closed_page_is_gone_although_its_request_is_still_held`).
16. The installed package left out two page parts, so a container image would have failed on every page (`test_every_file_the_pages_need_is_in_the_installed_package`).
17. "Writing…" stayed for six seconds after the message had been sent, went away in the middle of a long one, and was missing for a second message sent soon after the first (`test_writing_ends_with_the_message_it_announced`, `test_a_long_message_keeps_showing_as_being_written`).

Also on this branch:

- **Live pages.** The chat and the desk update as things happen: messages, typing, read marks, who is there, and the TMS result.
- **Notifications** by phone or browser push and by email, for customers and operators ([setup](deploy-vercel.md#notifications)).
- **The practice desk uses the real TMS sandbox.** Each visitor gets their own test shipments, and the customer's chat opens on a phone with a code.
- Relay holds the whole conversation in ten more languages: Assamese, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Telugu and Urdu. Each is one JSON pack under `relay/conversation/packs/`. A message in any other script gets one fixed notice in that language and goes to a person.
- New product page (`/`), practice desk (`/desk`), private desk (`/ops`) and customer chat, all with native fonts for every language.
- Brand settings on the desk change behaviour: actions, languages, the name customers see, the reminder delay and night-time quiet hours.
- The desk shows write-back and safety counters from recorded events.
- **Operators can finish a case on the desk.** They can book a delivery, correct the address, switch to prepaid, return the parcel, ask the TMS again or mark the case done. Each change uses the same outbox, shipment check and idempotency key as a customer's yes, and needs the operator to state that the customer agreed.
- The queue opens on the cases that need a person, longest wait first, and says why each one is there. Search accepts any part of an AWB or a brand name. Ready replies come in the customer's language.
- Customers can tap the open days, the open time slots, and yes or no. A tap sends ordinary text through the same rules as typing.
- One transient TMS error on the PIN check no longer costs the customer a turn.

See [the verification record](evidence.md) for commands, the rubric map and earlier results.

## Remaining checks

| Item | Why | What closes it |
| --- | --- | --- |
| Notifications on real devices | This environment reaches no push service and no Gmail server | On production: switch on **Updates** on a phone, enter an email address, close the chat and reply from the desk |
| Native-language wording | No native-speaker review in any language except English | Review `relay/conversation/templates.py`, `lexicon.py`, `stop_words.py`, `packs/*.json` and `words/*.json` |
| Live models with the new instructions | Sarvam read 18 of 24 new messages right on 24 December, with the instructions of that day. Groq answered 5 stories in 14 languages and then reached the free plan's limit per minute, so its reading is measured on few messages | Repeat after each change to the instructions: write unusual messages in a practice chat and compare the desk's record |
| Product photos | The TMS sends a name and a SKU, no picture. Relay shows a plain parcel icon | Each brand enters its picture address in **Brand settings** |
| Delivery person | The TMS sends no courier name or number | An operator enters them on the desk, or the courier system gets a feed |

## Decision: STOP acknowledgement

The brief says to go silent after STOP. The sample conversations expect one short confirmation. `RELAY_STOP_ACK` controls this:

- `silent` (default) sends nothing after STOP.
- `confirm_once` sends exactly one confirmation in the customer's language, and never during a human takeover.

Either way Relay stops messaging at once, cancels unsent writes and waits for the TMS opt-out write (up to `EVAL_WRITE_DEADLINE_S`, or `EVAL_RATE_WAIT_S` when the TMS names a waiting time) before it answers. Nothing is sent after that.

**Updated 26 December.** The challenge deployment uses `silent` to follow the client brief. This replaces the earlier `confirm_once` setting. The alternate setting remains available and tested.

## Remaining risks

1. **Scheduled work can lag.** On Vercel a delayed queue message wakes Relay for the next reminder, hand-over or retry, also while nobody has a page open. It carries only a time, so a late or lost message changes nothing but the moment. On the live site it was up to 31 seconds late. If the queue fails, the work waits for the next customer message, an open page, the daily pass or GitHub's scheduled pass, which has been hours apart. `/healthz` shows the last delivery (`delayed_work.last_delivery_s`) and what is overdue. For a pilot with guaranteed times run `python -m relay.worker` on a server.
2. **Rules tuned on the samples.** 300/300 is agreement on the development set. Whole chats in new wording, scored once before any tuning: 173 of 208 (83%), 46 of 52 (88%) and 63 of 71 (89%). Of 40 chats with two wishes in one message only 2 were right before Relay learned to do both. On single messages written separately, the parser read 418 of 470 correctly in the ten newer languages (89%), and between 78 and 86 of 100 in English, Hinglish, Hindi and Tamil. Short everyday messages did better on the latest sets, 126 of 140 and 55 of 61 (90% each). Unseen phrasing usually ends in a clarifying question or a hand-off to the desk.
3. **Shared operator token.** The desk spans all tenants with one bearer token. That token also books, returns and changes brand settings, and the record says "operator", not which one. An exception to a brand's rule asks for a name, which is typed and not proven. The desk page swaps the token for a 12-hour session that scripts cannot read. Production still needs named operator identities and expiring customer links.
4. **Evaluator endpoints are public while enabled.** Each conversation uses its own TMS key and a bad key is refused, but conversations accumulate in the database. Disable `ENABLE_EVAL_ENDPOINTS` after the evaluation and apply a retention policy.
5. **City on a moved address.** A labelled city, or one of 53 large cities in any of the scripts ("..., పుణె 411014"), replaces the original and appears in the confirmation. When nobody names a city, a PIN code that belongs to another large city alone corrects it. A smaller town without a label may keep the old city. Review ambiguous moves before confirming.
6. **Languages typed in Latin letters.** Common words, their short forms and spellings by ear are covered. Rare words end in a clarifying question with a button for the team, or go to the model if it is on. A name that is also an everyday word can reach the model as that word.
7. **Contact-level STOP.** STOP cancels Relay's unsent writes in every conversation of the same contact, but records the TMS opt-out only on the current AWB.
8. **Quiet hours cover timer reminders only.** The evaluator's empty message (silence) still gets its reminder at once, so the evaluator contract does not change.
9. **Serverless cold starts.** The first request after an idle period connects to Neon and checks the migration head. It can take a few seconds. Migrations run once under an advisory lock.
10. **A booked delivery cannot be moved from Relay.** The TMS has no way to cancel or change a re-attempt, and a second one sends the courier twice. When a customer asks for another time after booking, the case goes to the desk with the reason, and the operator changes it in the TMS.
11. **Translations on the desk come from a model.** The English line under a customer's message, and the operator's English sent in the customer's language, were not reviewed by native speakers. Without a model key the desk shows the customer's own words only.
12. **Notifications depend on others.** Phone notifications go through the browser maker's push service and email through the configured account. Relay retries four times and records a failure on the case. Gmail limits a normal account to about 500 emails a day. A growing brand needs a mail provider and its own sender domain.

## Next actions

1. After the evaluation, set `ENABLE_EVAL_ENDPOINTS=false` and redeploy.
2. Try voice notes in more languages and record which ones Sarvam transcribes well.
3. Have native speakers review the wording, starting with the languages your customers use most.

## Resume work

```bash
cd backend
python -m pip install -e ".[dev]"
export RELAY_TEST_DATABASE_URL=postgresql+psycopg://postgres@/relay_test?host=/tmp   # disposable: the fixture drops its schema
ruff check .
pytest
```

To rehearse the Vercel runtime locally, start the fake TMS (`python -m relay.simulators.faketms.server --port 8100`) and, from the repository root, run `uvicorn app:app --port 8010` with `VERCEL=1`, `DATABASE_URL`, `RELAY_SECRET_KEY`, `OPS_TOKEN`, `ENABLE_EVAL_ENDPOINTS=true` and `TMS_BASE_URL=http://127.0.0.1:8100`. Then run `python tools/smoke_eval.py --relay http://127.0.0.1:8010 --tms http://127.0.0.1:8100`.

## Operational settings

- Leave `RELAY_POLL_KEY` blank in demo and evaluation deployments. Setting it on a worker enables periodic collection for that tenant. Run one feed poller per tenant. Each page is persisted and deduplicated. There is no external messaging gateway: opening a conversation creates its first message in the web chat.
- The API and worker share a PostgreSQL rolling budget of 30 requests per minute per key. Feed reads stop at 24, reserving six calls for interactive work. One reminder goes out after `RELAY_REMINDER_AFTER_MINUTES` (default 30) of silence. The conversation goes to the desk after a further `RELAY_ESCALATE_AFTER_MINUTES` (default 60).
- The default model mode is `offline-rules`. To let a model help with messages the rules cannot read, set `MODEL_MODE=ai` and a server-side `GROQ_API_KEY`, `SARVAM_API_KEY` or both ([setup](deploy-vercel.md#language-model)). Only words on published lists are passed. The model cannot confirm or write anything. It may offer one kind sentence, which Relay checks before it is shown.
- **Brand settings** (desk → Brand settings, or `GET/PUT/DELETE /api/ops/brands/{brand}` with the operations token) apply to every tenant, one row per brand. A tenant's own row still wins. They set:
  - the actions Relay may take (`reattempt`, `address`, `prepaid`, `rto`) and the languages it may act in. Anything switched off goes to the desk, and STOP always works;
  - the name customers see in the opening message (letters, digits and simple punctuation only);
  - the reminder delay;
  - quiet hours in IST. Reminders due inside them wait until they end. Equal start and end hours turn them off.
- Raw chat text is retained in PostgreSQL. Address drafts and address write payloads are encrypted, as are tenant TMS keys.
- **Check in TMS** reads the shipment. The verified percentage uses unique delivered shipments divided by unique shipments with a checked terminal status. A booking alone stays pending. Set `RELAY_TOTAL_COST_INR` only if the cost matches the checked cohort. The desk divides it by confirmed deliveries after NDR. Until it is set, the desk shows an estimate from stored use ([cost model](runbook.md#cost-model)). Neither is a measure of incremental savings.
- Apply `alembic upgrade head` before starting the API and worker with Docker. On Vercel the function migrates itself on cold start. Revision 0004 adds the request window and the customer matching tag. Revision 0005 allows one platform-wide settings row per brand. Revision 0006 lets a resent customer message be recognised. Revision 0007 adds read marks, notification settings and notices. Revision 0008 adds the items of an order, the encrypted delivery person and the brand's picture address. Revisions 0009 to 0013 add calls, the import, languages on the desk and the test TMS. Revision 0014 adds the time of the last background pass and of the last look at a booked delivery. Keep `RELAY_SECRET_KEY` stable: changing it makes stored keys and addresses unreadable.
