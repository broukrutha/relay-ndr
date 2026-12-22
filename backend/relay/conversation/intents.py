"""What a customer is asking for, beyond a day and a slot.

One classifier for every language: the word lists in lexicon.py and packs/
differ, the order of the checks does not. Runs locally; no message text
leaves the process.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from relay.conversation.nlu import Message, Parsed


def intent(parsed: Parsed) -> str | None:
    """Coarse intent of a parsed message. A day or slot in the same message
    outranks ambiguous refusal or frustration words: "cancel evening, make it
    morning" is a request, not a cancellation."""
    m = parsed.message
    dated = parsed.has_fields
    actionable = dated or any(any(c.isdigit() for c in word) for word in m.words)
    if m.has("abuse") or (m.has("frustration") and not actionable):
        return "close_politely"
    if m.has("no_promise"):
        return "no_promise"
    about_address = m.has("address") and not m.has("address_same")
    if (
        m.has("off_topic")
        or (m.has("weather") and not m.has("ask_first"))
        or (m.has("shopping") and not dated and not m.has("phone_number"))
        or (m.has("match") and not about_address)
    ):
        return "redirect"
    if m.has("handoff") and not m.has("call_ahead") and not m.has("dont_call"):
        return "handoff"
    if m.has("keep_order"):
        return "recognised"  # "don't cancel": the parcel is wanted
    if (m.has("recognised") or _ordered_by_family(m)) and not m.has("not_wanted"):
        return "recognised"
    if m.has("rto") or parsed.refuses:
        return "rto"
    if m.at("rto_weak") - m.used and not dated and not m.has("come_back") and not m.has("booking"):
        return "rto"
    if m.has("prepaid") and not m.has("other_links"):
        if m.has("no_online"):
            return None if dated else "redirect"
        return "prepaid"
    return "address" if about_address else None


def _ordered_by_family(m: Message) -> bool:
    """"My wife ordered it": the customer knows the order after all."""
    return any(
        any(start < s and all(m.words[i] != "," for i in range(end, s)) for s, _ in m.spans("ordered"))
        for start, end in m.spans("family")
    )


def conditional(parsed: Parsed) -> bool:
    """"yes, but ..." is not a plain yes."""
    return parsed.message.has("conditional")


# Only fixed vocabulary can leave this process. Unknown words, names, addresses
# and numbers are discarded before a model is called.
_TERMS = frozenset(
    """
send back sender parcel do don't want keep receive package order did didn't me
cash change money card digital payment link pay now instead later tomorrow again
need help desk person support operator talk speak resolve issue available home
courier delivery dobara paisa paise chahiye nahi wapas bhejo support baat karni
मदद चाहिए भुगतान पैसे बात वापस नकद सहायता பணம் உதவி வேண்டும் அனுப்பு
""".split()
)


def suggest(settings, text):
    """Optional model routing only. Never supplies fields, confirmation or reply text."""
    from relay.integrations.sarvam.client import SarvamClient, SarvamError, parse_json_object

    if settings.model_mode != "sarvam" or not settings.sarvam_api_key:
        return None
    words = [w for w in text.lower().split() if w in _TERMS][:32]
    if len(words) < 2:
        return None
    try:
        with SarvamClient(
            settings.sarvam_api_key, base_url=settings.sarvam_base_url, timeout=settings.sarvam_timeout_s
        ) as model:
            result = model.chat(
                [
                    {
                        "role": "system",
                        "content": 'Choose a clarification for a delivery support case. Return JSON {"intent":"prepaid|rto|handoff|unknown"}. Words were filtered. If unclear use unknown.',
                    },
                    {"role": "user", "content": " ".join(words)},
                ]
            )
            choice = (parse_json_object(result.text) or {}).get("intent")
            return choice if choice in ("prepaid", "rto", "handoff") else None
    except (SarvamError, ValueError, IndexError, AttributeError, TypeError, KeyError):
        return None
