"""Voice calls: when Relay may ring, and what happens in a call.

A call is the conversation, spoken. What the customer says goes through the
same engine as a typed message, so the same rules decide: one exact yes before
a change, STOP at any time, nothing said until the TMS confirms it.

A ring takes the place of the one reminder, it never comes on top of it:

- answered: Relay asks its open question aloud;
- not answered: the case goes to the desk after the usual wait;
- never shown, because the app was not open: the reminder message is sent instead.

Relay also rings when the customer writes "call me", and when an operator lets
it call. A case that waits for the team stays there until somebody picks up, and
goes back to it after a call that settled nothing.

An operator's own call (by "person") is the last way: after a call of Relay's that
settled nothing, for a customer who wants a person, or where Relay may not call.
Then the two devices are connected directly, Relay is silent, and no speech
service hears the call.

Nobody is rung after STOP, at night or in the brand's quiet hours, more than
twice in a day without having asked, or while a person has the chat, unless
that person lets Relay call.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from relay.conversation import intents, languages, questions, spoken
from relay.conversation.consent import agrees
from relay.conversation.nlu import parse
from relay.core import audit
from relay.core.clock import IST, ist_now
from relay.db.models import BrandSetting, Call, Conversation, Event, Message, Ndr
from relay.integrations.tms.status import is_terminal

if TYPE_CHECKING:
    from relay.conversation.engine import Engine

RING = timedelta(seconds=45)
LOST = timedelta(seconds=75)  # an open page gives a sign of life every 25 s
LONGEST = timedelta(minutes=6)
MAX_TURNS = 16
RINGS_A_DAY = 2
ASKED_A_DAY = 5  # rings a customer can ask for in 24 hours
CALLING_HOURS = (9, 21)  # IST
VOICED_FOR_A_DEMO = 10  # calls in 24 hours for one demo account
OPEN = ("ringing", "live")
ASKING = ("opened", "collecting", "awaiting_confirmation")
PERSON = "person"  # an operator calls, Relay does not speak
WANTS_PERSON = ("requested_agent", "complaint")  # Relay need not call these customers first
OUTREACH = ("relay", "desk")  # calls that nobody asked for. The others are by the "customer", or "asked" for in the chat.


def waits_for_team(conv: Conversation) -> bool:
    """The customer waits for a person. Someone who only did not reply does not:
    the desk sees the case, and Relay goes on as soon as they write."""
    return conv.human_takeover or (conv.state == "escalated" and conv.escalation_reason != "no_reply")


WHY_NOT = {
    "stop": "The customer wrote STOP, so Relay will not call.",
    "finished": "Nothing is open on this delivery, so there is no reason to call.",
    "person": "Only a person can settle this case, so Relay does not call.",
    "language": "The brand's settings leave this language to your team.",
    "busy": "A call is already going on.",
    "enough": "Relay has already called this customer twice today.",
    "often": "This customer was already called five times today.",
    "hours": "Customers are called between 9 am and 9 pm only.",
    "relay_first": "Relay calls first. Call the customer manually when that settles nothing.",
}


class NoCall(Exception):
    """The call cannot be made or has ended."""

    def __init__(self, code: str):
        super().__init__(WHY_NOT.get(code, "This call has ended."))
        self.code = code


@dataclass
class Said:
    """What Relay says now, and what the page does after it: listen, let the
    customer type, wait for the TMS, or end the call."""

    lines: list[str] = field(default_factory=list)
    then: str = "listen"  # listen | type | wait | end


def view(call: Call) -> dict[str, Any]:
    lasted = (call.ended_at - call.answered_at).total_seconds() if call.answered_at and call.ended_at else None
    return {
        "id": call.id,
        "by": call.by,
        "agent": call.agent,
        "status": call.status,
        "reason": call.reason,
        "voiced": call.voiced,
        "at": (call.ended_at or call.rang_at).isoformat(),  # where it stands between the messages
        "seconds": round(lasted) if lasted is not None else None,
    }


class Calls:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.clock = engine.clock

    # -- reading ----------------------------------------------------------------
    @staticmethod
    def open(session: Session, conversation_id: str) -> Call | None:
        return session.scalars(select(Call).where(Call.conversation_id == conversation_id, Call.status.in_(OPEN))).first()

    @staticmethod
    def of(session: Session, conversation_id: str) -> list[Call]:
        return list(session.scalars(select(Call).where(Call.conversation_id == conversation_id).order_by(Call.rang_at, Call.id)))

    def why_not(self, session: Session, conv: Conversation, ndr: Ndr, by: str) -> str | None:
        """What stands against a call now, or None. `by`: customer, asked, relay, desk or person."""
        if conv.opted_out or conv.channel == "eval":
            return "stop"
        if is_terminal(ndr.tms_status) or conv.state == "closed":
            return "finished"
        now = self.clock.now()
        too_late = conv.channel != "demo" and not CALLING_HOURS[0] <= now.astimezone(IST).hour < CALLING_HOURS[1]
        if by == PERSON:
            called = select(func.count()).where(Call.conversation_id == conv.id, Call.by == PERSON, Call.rang_at > now - timedelta(days=1))
            if self.open(session, conv.id):
                return "busy"
            if session.scalar(called) >= ASKED_A_DAY:
                return "often"
            return "hours" if too_late else "relay_first" if self._relay_first(session, conv, ndr) else None
        with_team = conv.state == "escalated"
        if (conv.human_takeover and by != "desk") or (with_team and (by == "relay" or not self.engine.can_go_on(session, conv))):
            return "person"
        if by == "customer":
            return None
        settled = conv.state == "resolved" and conv.workflow != "rto"  # an operator may still want to ask something
        if by in OUTREACH and conv.state not in ASKING and not (by == "desk" and (with_team or settled)):
            return "finished"
        policy = self.engine.brand_policy(session, conv.tenant_id, ndr.brand)
        if policy and policy.languages and conv.language not in policy.languages:
            return "language"
        if self.open(session, conv.id):
            return "busy"
        rings = select(func.count()).where(
            Call.conversation_id == conv.id, Call.by.in_(("asked",) if by == "asked" else OUTREACH), Call.rang_at > now - timedelta(days=1)
        )
        if session.scalar(rings) >= (ASKED_A_DAY if by == "asked" else RINGS_A_DAY):
            return "enough"
        return "hours" if by != "asked" and too_late else None

    def _relay_first(self, session: Session, conv: Conversation, ndr: Ndr) -> bool:
        """Whether Relay's call comes before an operator's: always, until today's settled nothing."""
        if (conv.state == "escalated" and conv.escalation_reason in WANTS_PERSON) or self.why_not(session, conv, ndr, "desk"):
            return False
        tried = select(Call.id).where(
            Call.conversation_id == conv.id, Call.by != PERSON, Call.status.in_(("ended", "missed", "declined")),
            Call.rang_at > self.clock.now() - timedelta(days=1),
        )
        return conv.state == "resolved" or session.scalar(tried.limit(1)) is None

    # -- ringing ------------------------------------------------------------------
    def instead_of_reminder(self, session: Session, conv: Conversation, policy: BrandSetting | None) -> bool:
        """A customer who does not reply is called first. The brand can choose a message, and
        a message goes out when no device of the customer could ring."""
        if (policy is not None and not policy.voice_enabled) or not self.engine.alerts.can_ring(session, conv):
            return False
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        if self.why_not(session, conv, ndr, "relay"):
            return False
        self._ring(session, conv, "relay")
        return True

    def as_asked(self, session: Session, conv: Conversation, ndr: Ndr) -> bool:
        """"Call me": whether Relay rings now. When it cannot, the desk sees what they asked for."""
        if conv.channel == "eval":
            return False
        audit.record(session, self.clock, kind="customer.asked_for_call", actor="customer", **self._ctx(conv))
        if self.why_not(session, conv, ndr, "asked"):
            return False
        self._ring(session, conv, "asked")
        return True

    def still_asked(self, session: Session, conversation_id: str) -> bool:
        """The customer asked for a call and nobody has called since."""
        last = select(Event.kind).where(
            Event.conversation_id == conversation_id, Event.kind.in_(("customer.asked_for_call", "call.ringing", "call.answered"))
        )
        return session.scalar(last.order_by(Event.id.desc()).limit(1)) == "customer.asked_for_call"

    def ring(self, conversation_id: str, agent: str) -> None:
        """An operator lets Relay call. The case stays where it is until the customer answers."""
        with self.engine.sf.begin() as session:
            conv, ndr = self._case(session, conversation_id)
            why = self.why_not(session, conv, ndr, "desk")
            if why:
                raise NoCall(why)
            self._ring(session, conv, "desk", agent=agent)

    # -- a person calls -------------------------------------------------------------
    def ring_for(self, conversation_id: str, agent: str, offer: str) -> None:
        """The operator calls. They have the chat from now on, and `offer` is how to reach their device."""
        with self.engine.sf.begin() as session:
            conv, ndr = self._case(session, conversation_id)
            why = self.why_not(session, conv, ndr, PERSON)
            if why:
                raise NoCall(why)
            if not conv.human_takeover:
                self.engine._give_to(session, conv, agent)
            self._ring(session, conv, PERSON, agent=agent, line=self._sealed(offer=offer))

    def reach(self, conversation_id: str, call_id: str) -> str:
        """How the customer's device reaches the operator who rings."""
        with self.engine.sf() as session:
            call = session.get(Call, call_id)
            if call is None or call.conversation_id != conversation_id or call.status != "ringing" or not call.line:
                raise NoCall("over")
            return self.engine.vault.decrypt_json(call.line)["offer"]

    def picked_up(self, conversation_id: str, call_id: str, answer: str) -> None:
        """The customer answered the operator. `answer` is how to reach the customer's device."""
        with self.engine.sf.begin() as session:
            conv, _ = self._case(session, conversation_id)
            call = self._mine(session, conv, call_id)
            if call.status != "ringing" or call.by != PERSON or conv.opted_out:
                raise NoCall("over")
            now = self.clock.now()
            call.status, call.answered_at, call.alive_at, call.line = "live", now, now, self._sealed(answer=answer)
            conv.updated_at = now
            audit.record(session, self.clock, kind="call.answered", actor="customer", by=PERSON, agent=call.agent, **self._ctx(conv))

    def answer_from(self, session: Session, conversation_id: str) -> str | None:
        """How to reach the customer who picked up, for the operator who called."""
        call = self.open(session, conversation_id)
        return self.engine.vault.decrypt_json(call.line).get("answer") if call and call.line else None

    def put_down(self, conversation_id: str, *, lost: bool = False) -> None:
        """The operator ends their own call or gives up while it rings, or the two devices lost each other."""
        with self.engine.sf.begin() as session:
            conv, _ = self._case(session, conversation_id)
            call = self.open(session, conv.id)
            if call and call.by == PERSON:
                self._close(session, conv, call, "ended" if call.status == "live" else "cancelled", "lost" if lost else "put_down")

    def _sealed(self, **line: str) -> str:
        return self.engine.vault.encrypt_json(line)

    def _to_relay(self, session: Session, conv: Conversation) -> None:
        """The customer is on the line: Relay has the case until the call ends."""
        if conv.human_takeover:
            conv.human_takeover = False
            if conv.state != "escalated":
                self.engine._resume(session, conv)
            audit.record(session, self.clock, kind="conversation.released", **self._ctx(conv))
        if conv.state == "escalated":
            self.engine._take_back(session, conv)
            if conv.state == "escalated":  # a person has to check a change first
                raise NoCall("person")

    def _ring(self, session: Session, conv: Conversation, by: str, *, agent: str | None = None, line: str | None = None) -> None:
        now = self.clock.now()
        conv.followup_due_at = None  # the call has its own clock
        conv.updated_at = now
        call = self._new(conv, by, status="ringing", agent=agent if by == PERSON else None, line=line)
        session.add(call)
        session.flush()
        said = {"by": by, **({"agent": agent} if agent else {})}
        audit.record(session, self.clock, kind="call.ringing", actor="agent" if agent else "bot", **said, **self._ctx(conv))
        self.engine.alerts.calling(session, conv)

    def _new(self, conv: Conversation, by: str, **values: Any) -> Call:
        return Call(
            id="call_" + secrets.token_urlsafe(18), tenant_id=conv.tenant_id, conversation_id=conv.id, by=by,
            rang_at=self.clock.now(), voiced=False, said_id=0, turns=0, silent=0, closing=False, **values,
        )

    def received(self, conversation_id: str, call_id: str) -> None:
        """The customer's page shows the ring."""
        with self.engine.sf.begin() as session:
            call = session.get(Call, call_id, with_for_update=True)
            if call and call.conversation_id == conversation_id and call.status == "ringing" and not call.received_at:
                call.received_at = self.clock.now()

    def decline(self, conversation_id: str, call_id: str) -> None:
        with self.engine.sf.begin() as session:
            conv, _ = self._case(session, conversation_id)
            call = self._mine(session, conv, call_id)
            if call.status == "ringing":
                self._close(session, conv, call, "declined")
                self._unanswered(session, conv)

    def _unanswered(self, session: Session, conv: Conversation) -> None:
        """The ring was the one reminder. Whoever had one already goes to the desk."""
        if conv.state not in ASKING or not self.engine._can_message(conv):
            return
        if conv.reminder_count:
            self.engine._escalate(session, conv, "no_reply")
            return
        conv.reminder_count = 1
        conv.followup_due_at = self.clock.now() + timedelta(minutes=self.engine.settings.escalate_after_minutes)

    # -- in the call ----------------------------------------------------------------
    def start(self, conversation_id: str, *, speech: bool) -> tuple[str, Said]:
        """The customer calls."""
        with self.engine.sf.begin() as session:
            conv, ndr = self._case(session, conversation_id)
            why = self.why_not(session, conv, ndr, "customer")
            if why:
                raise NoCall(why)
            self._to_relay(session, conv)
            call = self.open(session, conv.id)
            if call and call.status == "live":  # left open by a page that is gone
                self._close(session, conv, call, "ended", "lost")
                session.flush()
                call = None
            if call is None:
                call = self._new(conv, "customer", status="ringing")
                session.add(call)
                session.flush()
            return call.id, self._begin(session, conv, ndr, call, speech)

    def answer(self, conversation_id: str, call_id: str, *, speech: bool) -> Said:
        with self.engine.sf.begin() as session:
            conv, ndr = self._case(session, conversation_id)
            call = self._mine(session, conv, call_id)
            if call.status != "ringing" or call.by == PERSON or conv.opted_out:
                raise NoCall("over")
            self._to_relay(session, conv)
            return self._begin(session, conv, ndr, call, speech)

    def _begin(self, session: Session, conv: Conversation, ndr: Ndr, call: Call, speech: bool) -> Said:
        now = self.clock.now()
        call.status, call.answered_at, call.alive_at = "live", now, now
        call.voiced = speech and self.speech_left(session, conv)
        call.said_id = session.scalar(select(func.max(Message.id)).where(Message.conversation_id == conv.id)) or 0
        if call.by in OUTREACH:
            conv.reminder_count = 1
        session.flush()  # from here on, messages also get their spoken form
        audit.record(session, self.clock, kind="call.answered", actor="customer", by=call.by, **self._ctx(conv))
        policy = self.engine.brand_policy(session, conv.tenant_id, ndr.brand)
        brand = (policy.display_name if policy else None) or ndr.brand or "Dellivery"
        lines = [spoken.line("opens", conv.language, brand=brand)]
        if conv.state in ASKING:
            if call.by in OUTREACH:
                lines.append(spoken.line("missed", conv.language))
            self.engine._drop_passed(session, conv)
            key, values, _ = self.engine._open_question(session, conv)
            self.engine._say(session, conv, key, **values)
            self.engine._schedule_followup(session, conv, ndr, now)
        elif conv.state == "resolved" and conv.workflow in (None, "reattempt") and conv.proposal_date:
            booked = self.engine._booking_line({"date": conv.proposal_date, "slot": conv.proposal_slot})
            if self.engine.ask_new_day(session, conv, ndr):  # its time is over
                self.engine._say(session, conv, "when", lead=[booked])
                self.engine._schedule_followup(session, conv, ndr, now)
            else:
                lines.append(spoken.reply([booked], conv.language, ist_now(self.clock)))
        elif conv.state == "resolved":
            for key, values in self.engine._ask_time_next(conv):  # the address or the payment is changed, the day is open
                self.engine._say(session, conv, key, **values)
        said = self._next(session, conv, call)
        return Said(lines + said.lines, said.then)

    def turn(
        self, conversation_id: str, call_id: str, text: str, *, ref: str | None = None, typed: bool = False, spoke: bool = False
    ) -> Said:
        """What the customer said, or "" when nothing was heard. `spoke`: there was a voice, but no words."""
        with self.engine.sf.begin() as session:
            conv, _ = self._case(session, conversation_id)
            call = self._mine(session, conv, call_id)
            if call.status != "live" or call.by == PERSON:
                raise NoCall("over")
            call.alive_at = self.clock.now()
            if not text.strip():
                return self._silence(session, conv, call, spoke)
            call.turns += 1
            call.silent = 0
            if (call.closing and self._nothing_more(conv, text)) or self._says_goodbye(conv, text):
                self._close(session, conv, call, "ended", "finished")
                return Said([spoken.line("later" if conv.state in ASKING else "bye", conv.language)], "end")
        self.engine.handle_customer_message(
            conversation_id, text, channel="chat" if typed else "voice", ref=ref, wait_s=self.engine.settings.chat_write_deadline_s
        )
        return self.more(conversation_id, call_id)

    def more(self, conversation_id: str, call_id: str) -> Said:
        """Whatever has been written since the last time, and what comes next."""
        with self.engine.sf.begin() as session:
            conv, _ = self._case(session, conversation_id)
            call = self._mine(session, conv, call_id)
            if call.answered_at is None or call.by == PERSON:
                raise NoCall("over")
            return self._next(session, conv, call)

    def _next(self, session: Session, conv: Conversation, call: Call) -> Said:
        lines = self._unsaid(session, conv, call)
        if call.status != "live":  # STOP, or a person took over
            return Said([*lines, spoken.line("bye", conv.language)], "end")
        call.alive_at = self.clock.now()
        if conv.opted_out or conv.human_takeover or conv.state in ("escalated", "closed"):
            self._close(session, conv, call, "ended", "handed_over" if conv.state == "escalated" else "finished")
            return Said([*lines, spoken.line("bye", conv.language)], "end")
        if call.turns >= MAX_TURNS or call.answered_at < self.clock.now() - LONGEST:
            self._close(session, conv, call, "ended", "time")
            return Said([*lines, spoken.line("later", conv.language)], "end")
        if conv.state == "booking":
            return Said(lines, "wait")
        if conv.state == "resolved" and not (conv.draft or {}).get("time_next"):
            if not call.closing:
                call.closing = True
                lines.append(spoken.line("else", conv.language))
        elif self.private(conv):
            return Said(lines, "type")
        return Said(lines, "listen")

    def _unsaid(self, session: Session, conv: Conversation, call: Call) -> list[str]:
        rows = session.scalars(
            select(Message).where(Message.conversation_id == conv.id, Message.id > call.said_id, Message.actor == "bot").order_by(Message.id)
        ).all()
        if rows:
            call.said_id = rows[-1].id
        return [m.spoken or spoken.line("screen", conv.language) for m in rows]

    def _silence(self, session: Session, conv: Conversation, call: Call, spoke: bool = False) -> Said:
        """Nothing was heard: ask once more, or twice when somebody is talking, then say goodbye."""
        lines = self._unsaid(session, conv, call)
        if conv.state not in ASKING and not (conv.draft or {}).get("time_next"):
            self._close(session, conv, call, "ended", "finished")
            return Said([*lines, spoken.line("later" if conv.state == "booking" else "bye", conv.language)], "end")
        call.silent += 1
        if call.silent > (2 if spoke else 1):
            self._close(session, conv, call, "ended", "silence")
            return Said([spoken.line("later", conv.language)], "end")
        asked = session.scalars(
            select(Message.spoken).where(Message.conversation_id == conv.id, Message.actor == "bot", Message.spoken.is_not(None))
            .order_by(Message.id.desc()).limit(1)
        ).first()
        return Said([spoken.line("silent", conv.language), *([asked] if asked else [])], "type" if self.private(conv) else "listen")

    def _nothing_more(self, conv: Conversation, text: str) -> bool:
        """"No", "no, thanks" or "okay" to "Is there anything else?"."""
        said = parse(text, ist_now(self.clock), conv.language)
        if said.stop or said.has_fields or said.changes or said.refuses or said.other_time or said.message is None:
            return False
        words = said.message.words
        return len(words) <= 6 and (said.no or said.yes or said.message.has("thanks")) and "?" not in text

    def _says_goodbye(self, conv: Conversation, text: str) -> bool:
        """"Bye", "I'm driving, call me later". The question stays open in the chat."""
        said = parse(text, ist_now(self.clock), conv.language)
        if said.message is None or not said.message.has("goodbye"):
            return False
        wish = said.stop or said.has_fields or said.changes or said.refuses or said.other_time or intents.intent(said)
        return not wish and questions.topic(said) in (None, "goodbye", "thanks", "missed_it", "wait", "greeting", "other")

    def makes_sense(self, text: str, language: str) -> bool:
        """Whether Relay's rules find a meaning in what was heard."""
        said = parse(text, ist_now(self.clock), language)
        if said.message is None:
            return False
        time = said.has_fields or said.other_time or said.day_any or said.slot_any or said.date_negated
        yes = agrees(said, "reattempt")  # a short yes among words nobody knows is no sense yet
        wish = yes or said.no or said.stop or said.refuses or said.changes or said.message.has("thanks")
        return bool(time or wish or intents.intent(said) or questions.topic(said) not in (None, "other"))

    def believes(self, text: str, language: str, *, instead: bool) -> bool:
        """Whether to go by words that only came when the service listened for any
        language. `instead`: it also wrote down something in the chat's language."""
        same = languages.identify(text, language)[0] in (None, language)
        if not text or ((same or not instead) and agrees(parse(text, ist_now(self.clock), language), "reattempt")):
            return False  # a noise must never become a yes: Relay asks again
        return self.makes_sense(text, language) or not (same or (instead and len(text.split()) < 3))

    @staticmethod
    def private(conv: Conversation) -> bool:
        """An address is being given or read back. No microphone, no speech service."""
        return conv.workflow == "address" and conv.state in ASKING

    def without_speech_service(self, conversation_id: str, call_id: str) -> None:
        """The service does not answer: the rest of the call uses the browser's own speech."""
        with self.engine.sf.begin() as session:
            call = session.get(Call, call_id, with_for_update=True)
            if call and call.conversation_id == conversation_id and call.voiced:
                call.voiced = False
                audit.record(
                    session, self.clock, tenant_id=call.tenant_id, conversation_id=conversation_id, kind="call.speech_down"
                )

    def alive(self, conversation_id: str, call_id: str) -> None:
        with self.engine.sf.begin() as session:
            call = session.get(Call, call_id, with_for_update=True)
            if call and call.conversation_id == conversation_id and call.status == "live":
                call.alive_at = self.clock.now()

    def hang_up(self, conversation_id: str, call_id: str, *, lost: bool = False) -> None:
        with self.engine.sf.begin() as session:
            conv, _ = self._case(session, conversation_id)
            call = self._mine(session, conv, call_id)
            if call.status == "live":
                self._close(session, conv, call, "ended", "lost" if lost and call.by == PERSON else "hung_up")
            elif call.status == "ringing" and call.by == PERSON:  # answered, but their microphone is off
                self._close(session, conv, call, "missed", "lost")

    # -- ending -----------------------------------------------------------------------
    def stop(self, session: Session, conv: Conversation, reason: str) -> None:
        """Something else ended the call: STOP, a person, or a typed answer."""
        call = self.open(session, conv.id)
        if call is None:
            return
        if reason == "wrote" and call.by in OUTREACH:
            conv.reminder_count = 1  # the ring did its work
        self._close(session, conv, call, "cancelled" if call.status == "ringing" else "ended", reason)

    def _close(self, session: Session, conv: Conversation, call: Call, status: str, reason: str | None = None) -> None:
        now = self.clock.now()
        call.status, call.reason, call.ended_at, call.line = status, reason, now, None
        conv.updated_at = now
        detail: dict[str, Any] = {"by": call.by, "reason": reason}
        if call.agent:
            detail["agent"] = call.agent
        if call.answered_at:
            detail |= {"seconds": round((now - call.answered_at).total_seconds()), "turns": call.turns}
        audit.record(session, self.clock, kind=f"call.{status}", actor="customer" if status == "declined" else "system", **detail, **self._ctx(conv))
        if call.by != PERSON and status == "ended" and reason not in ("stop", "takeover") and conv.state in (*ASKING, "resolved"):
            self.engine.back_to_team(session, conv)

    def expire(self, limit: int = 20) -> int:
        """Rings nobody answered, and calls whose page is gone."""
        now = self.clock.now()
        with self.engine.sf() as session:
            due = session.execute(
                select(Call.id, Call.conversation_id)
                .where(or_(
                    (Call.status == "ringing") & (Call.rang_at <= now - RING),
                    (Call.status == "live") & (Call.alive_at <= now - LOST),
                ))
                .order_by(Call.rang_at).limit(limit)
            ).all()
        for call_id, conversation_id in due:
            with self.engine.sf.begin() as session:
                conv, _ = self._case(session, conversation_id)
                call = session.get(Call, call_id, populate_existing=True)
                if call is None or call.status not in OPEN:
                    continue
                if call.status == "live":
                    if call.alive_at <= now - LOST:
                        self._close(session, conv, call, "ended", "lost")
                    continue
                shown = call.received_at is not None or self.engine.alerts.told_of(session, conv, call.rang_at)
                self._close(session, conv, call, "missed", None if shown else "not_shown")
                if shown:
                    self._unanswered(session, conv)
                elif call.by == "asked":
                    self.engine.call_not_made(session, conv)
                elif call.by != PERSON:  # no device rang: that was no reminder
                    self.engine._handle_silence(session, conv, now)
        return len(due)

    # -- helpers ---------------------------------------------------------------------
    def speech_left(self, session: Session, conv: Conversation) -> bool:
        """The speech service is paid for: a limit for all calls, and one for each demo account."""
        voiced = select(func.count()).where(Call.voiced, Call.rang_at > self.clock.now() - timedelta(days=1))
        if session.scalar(voiced) >= self.engine.settings.call_daily_limit:
            return False
        return conv.channel != "demo" or session.scalar(voiced.where(Call.tenant_id == conv.tenant_id)) < VOICED_FOR_A_DEMO

    @staticmethod
    def _case(session: Session, conversation_id: str) -> tuple[Conversation, Ndr]:
        """The conversation is always locked first, as in every other turn."""
        conv = session.get(Conversation, conversation_id, with_for_update=True)
        if conv is None:
            raise NoCall("over")
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        return conv, ndr

    @staticmethod
    def _mine(session: Session, conv: Conversation, call_id: str) -> Call:
        call = session.get(Call, call_id, populate_existing=True)
        if call is None or call.conversation_id != conv.id:
            raise NoCall("over")
        return call

    def _ctx(self, conv: Conversation) -> dict[str, Any]:
        return self.engine._ctx(conv)
