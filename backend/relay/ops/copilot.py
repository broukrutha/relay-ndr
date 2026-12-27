"""Desk-only reports. The language model picks a report from filtered words, never an action or SQL."""

import os
import re
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from relay.conversation import intents
from relay.conversation.lexicon import HINGLISH_MARKERS
from relay.conversation.nlu import parse
from relay.conversation.policy import is_over
from relay.core.clock import ist_now
from relay.db.models import Action, Conversation, Event, Message, Ndr, UsageRecord
from relay.integrations import llm
from relay.integrations.tms.status import is_terminal
from relay.ops import metrics, resolve

WORDS = frozenset(
    """
which what who why how is are has have did do does can should show tell me needs need attention urgent priority first
longest waiting team help human agent contact next now action take handle stuck overdue open queue pending escalated
operator takeover intervene oldest focus start delivery fail failed problem reason happened shipment status case selected
this explain suggest recommend change customer wants request summary address wrong cash refused unreachable retry translate
meaning mean said say asking asked message reply latest last understand language silent no not yet never responded response
replies replied answered unanswered heard back many total performance booked resolved delivered rate numbers stats metrics
rto rescue rescued returns report count dashboard savings saved save cost money rupees loss losses impact spend value much
financial expensive nobody came called fake genuine attempt attempts dispute disputed courier note use demo try walkthrough test product works guide create where backlog delays risk unresolved today
""".split()
)
RULES = {
    "cost": r"\bsav(e|ed|ing|ings)\b|cost|money|rupee|₹|paisa|paise|bach|kharch|खर्च|बचत|செலவு|சேமி",
    "disputed": (
        r"nobody|no one|no-one|fake|genuine|disput|false (attempt|note|remark)|(koi|kisi) .*(nahi|nahin) (aaya|aya|bola)|jhooth|jhuth|nakli"
        r"|कोई नहीं आया|फर्जी|फ़र्ज़ी|झूठ|யாரும் வரவில்லை|வரவேயில்லை|போலி"
    ),
    "silent": (
        r"silent|no (repl|response|answer)|unanswer|haven.t|(not|n.t|never) (yet )?(repl|respond|answer)"
        r"|(reply|jawab|jawaab|response) nah|nahi .*(reply|jawab|jawaab|response)|जवाब नहीं|பதில் இல்லை|பதிலளிக்க"
    ),
    "priority": (
        r"urgent|priorit|attention|queue|first|needs|need (me|us|help|an?)|requir\w* (an? )?(human|person|agent|someone|help)|escalat|stuck"
        r"|hand(ed)? ?over|wait|pehle|insaan|इंसान|पहले|ज़रूरत|इंतज़ार|इंतजार|முதலில்|அவசர"
    ),
    "message": (
        r"translat|message|meaning|said|wants|(customer|they|he|she) (want|say|mean|ask|repl|respond|tell)|(bol|keh|kah) rah|kya (bola|kaha|chah)"
        r"|संदेश|ग्राहक ने|कह रह|बोल रह|चाहत|செய்தி|சொன்ன|சொல்ற"
    ),
    "performance": (
        r"stats|metric|rate|dashboard|resolved|summary|performance|many|total|number of|count|bookings|deliveries|rescued|rto|report"
        r"|how (are|is) (we|things|it|the (day|desk|team)) (doing|going)|kitne|kitni|kul|कितने|कितनी|कुल|எத்தனை|மொத்த"
    ),
    "guide": r"demo|guide|how to use|walkthrough|test|डेमो|டெமோ",
    "case": r"case|shipment|why|fail|next|status|problem|(went|goes|going|is|was) wrong|what happened|reason|deliver(y|ed)|booked|kya|kyun|क्यों|अगला|क्या|ஏன்|அடுத்து|நிலை",
}
REPORTS = tuple(RULES)
SCHEMA = {
    "title": "report", "type": "object", "additionalProperties": False, "required": ["report"],
    "properties": {"report": {"type": "string", "enum": [*REPORTS]}},
}
PROMPT = (
    "Someone at a delivery desk asked a question. You get only some of its words. Return JSON with report, the one that answers it:\n"
    "- case: a shipment's issue, next step or status\n- priority: the queue that needs a person's help\n"
    "- disputed: customers who say nobody came or called, though the courier noted an attempt\n- silent: customers who have not replied\n- performance: counts, rates, stats, outcomes\n- cost: savings, money\n"
    "- message: what a customer's reply means\n- guide: how to use the demo, or anything unrelated"
)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=320, pattern=r"\S")
    conversation_id: str | None = Field(default=None, max_length=40)


def reserve(desk, operation="copilot", *, day=250, minute=12, demo=20):
    """Whether one more request to a model is within the limits: per day and minute
    for everyone, and per day for one demo account."""
    # The lock serializes quota checks across serverless replicas.
    now = desk.engine.clock.now()
    with desk.engine.sf.begin() as db:
        db.execute(select(func.pg_advisory_xact_lock(0x434F5049)))
        usage = (
            select(func.count())
            .select_from(UsageRecord)
            .where(UsageRecord.operation == operation, UsageRecord.unit == "requests", UsageRecord.created_at > now - timedelta(days=1))
        )
        if (
            db.scalar(usage) >= day
            or db.scalar(usage.where(UsageRecord.created_at > now - timedelta(minutes=1))) >= minute
        ):
            return False
        if desk.practice and db.scalar(usage.where(UsageRecord.tenant_id == desk.tenant_id)) >= demo:
            return False
        db.add(
            UsageRecord(
                tenant_id=desk.tenant_id,
                provider=(desk.engine.settings.language_models or ("none",))[0],
                operation=operation,
                units=1,
                unit="requests",
                created_at=now,
            )
        )
    return True


def route(desk, q):
    """(report, model) picked by the language model from the listed words of the question, or None."""
    settings = desk.engine.settings
    spoken = [w.strip(".,?!") for w in q.split()]
    if not HINGLISH_MARKERS.isdisjoint(spoken):
        return None  # the list below is English: of "customer kya bol raha hai" it would send "customer"
    words = [w for w in spoken if w in WORDS][:24]
    if (
        not settings.language_models
        or not words
        or os.getenv("RELAY_COPILOT_MODEL") == "off"
        or (desk.practice and not desk.tenant_id)
        or not reserve(desk)
    ):
        return None
    messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": " ".join(words)}]
    for provider in settings.language_models:
        try:
            answer = llm.ask(settings, provider, messages, SCHEMA, seconds=3, max_tokens=40, transport=desk.engine.model_transport)
        except llm.Failed:
            continue
        report = answer.data.get("report")
        return (report, llm.model_name(settings, provider)) if report in REPORTS else None
    return None


def advice(db, c, n, now_ist):
    if c.opted_out:
        return "stop"
    if is_terminal(n.tms_status):
        return "final"
    action = db.scalar(
        select(Action)
        .where(Action.conversation_id == c.id)
        .order_by(Action.created_at.desc(), Action.id.desc())
    )
    if action and action.status in resolve.OPEN:
        return "verify"
    if c.human_takeover or c.state == "escalated":
        return "agent"
    if action and action.kind == "reattempt" and action.status == "verified" and is_over(action.payload, now_ist):
        return "slot"  # the booked time has passed
    if c.waiting_for_slot:
        return "slot"
    if action and action.status == "verified":
        return "verified"
    if c.state in resolve.FINISHED:
        return "closed"
    if c.state == "awaiting_confirmation":
        return "confirm"
    return {"ADDRESS_ISSUE": "address", "COD_NOT_READY": "cash", "CUSTOMER_REFUSED": "refused"}.get(
        n.reason_code, "slot"
    )


def meaning(db, c, clock):
    last = db.scalar(
        select(Message)
        .where(Message.conversation_id == c.id, Message.actor == "customer")
        .order_by(Message.id.desc())
    )
    if not last:
        return "none"
    p = parse(last.text, ist_now(clock), c.language)
    intent = intents.intent(p)
    if p.stop or c.opted_out:
        return "stop"
    if intent in {"handoff", "address", "prepaid", "rto"}:
        return intent
    if p.has_fields:
        return "timing"
    if p.no:
        return "negative"
    return "positive" if p.yes else "unclear"


def answer(desk, body):
    q = body.question.lower().strip()
    cid = body.conversation_id
    if cid:
        with desk.engine.sf() as db:
            desk.find(db, cid)
    if re.match(
        r"^(please )?(reschedule|book|send|delete|cancel|refund|discount|change|mark|return(?! rate)|pay|update|approve)\b",
        q,
    ):
        return {"topic": "readonly", "links": [], "model": None}
    # Never guess a day-specific financial figure from lifetime totals.
    if re.search(r"\b(today|yesterday|week|month)\b|आज|இன்று", q):
        return {"topic": "period", "links": [], "model": None}
    picked, model = route(desk, q) or (None, None)
    topic = picked or next((k for k, v in RULES.items() if re.search(v, q)), "guide")
    data = {"topic": topic, "model": model, "links": []}
    with desk.engine.sf() as db:
        lists = {
            "priority": resolve.needs_person(),
            "disputed": Conversation.id.in_(select(Event.conversation_id).where(Event.kind == metrics.DISPUTED)),
            "silent": Conversation.last_customer_at.is_(None)
            & Conversation.last_bot_at.is_not(None)
            & ~Conversation.opted_out
            & (~Conversation.state.in_(resolve.FINISHED) | Conversation.waiting_for_slot),
        }
        if topic in lists:
            rows = db.execute(
                select(Conversation, Ndr, func.count().over())
                .join(Ndr, Conversation.ndr_pk == Ndr.id)
                .where(desk.scope, lists[topic])
                .order_by(Conversation.updated_at, Conversation.id)
                .limit(5)
            ).all()
            data["count"] = rows[0][2] if rows else 0
            data["links"] = [{"cid": c.id, "tail": n.awb[-4:], "reason": n.reason_code} for c, n, _ in rows]
        elif topic in ("performance", "cost"):
            totals = metrics.totals(db, desk.scope)
            data["metrics"] = {
                k: totals[k] for k in ("total", "resolved", "delivered", "verified_reattempts", "returns")
            }
            data["metrics"]["cost"] = None if desk.practice else totals["cost_per_rescue_inr"]
            data["metrics"]["estimate"] = totals["cost_estimate"]["per_rescue_inr"]
        elif topic in ("case", "message"):
            if not cid:
                data["topic"] = "select"
            else:
                c = desk.find(db, cid)
                n = db.get(Ndr, c.ndr_pk)
                data.update(tail=n.awb[-4:], reason=n.reason_code, step=advice(db, c, n, ist_now(desk.engine.clock)))
                if topic == "message":
                    data["meaning"] = meaning(db, c, desk.engine.clock)
    return data
