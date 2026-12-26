"""Ordinary talk: greetings, thanks and the questions people ask about a parcel.

`topic()` names what is asked, from the word lists of the customer's language.
`answer()` picks the reply, from facts on the shipment only. Nothing here
decides anything: after an answer the engine repeats its open question.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, Any

from relay.conversation.address import address_in
from relay.conversation.ordinary import WORD, ordinary
from relay.conversation.scripts import normalise
from relay.conversation.spelling import respell
from relay.conversation.vocabulary import Tokens
from relay.core.text import canonical

if TYPE_CHECKING:
    from relay.conversation.nlu import Message, Parsed
    from relay.db.models import Ndr

# In this order: "when will the delivery boy come" is about the time, "what
# happened to my order" about the reason, not the contents.
_TOPICS = ("about", "time", "amount", "why", "where", "what")
_ABOUT_US = ("my_order", "parcel", "delivery_talk", "deliver_verbs", "calls", "booking", "prepaid", "address")
_HAND = ("give", "hand", "handover", "leave", "drop", "deliver")  # "give it to my neighbour"
_ASKING = re.compile(  # how a question opens when nobody types the "?"
    r"(is|are|can|could|will|would|do|does|did|has|have|should|may|shall)"
    r" (it|you|u|i|we|they|he|hai|she|this|that|the|there|my|your|any|anyone|someone)\b"  # "he" may be a mistyped "hai"
)
_RELATIVES = frozenset(
    "father dad mother mom mum brother sister wife husband son daughter uncle aunt aunty parent parents friend cousin roommate colleague inlaw in-law".split()
)
_CAME = frozenset("came called rang knocked arrived visited reached was were".split())
_SHORT = 6  # words: "how much?", "ekkada undi" need no mention of the parcel
WHY = {
    "CUSTOMER_NOT_REACHABLE": "why_unreachable",
    "FUTURE_DELIVERY_REQUESTED": "why_later",
    "ADDRESS_ISSUE": "why_address",
    "COD_NOT_READY": "why_payment",
    "CUSTOMER_REFUSED": "why_refused",
}
# Topics that need no second thought when they come up again.
SMALL_TALK = ("greeting", "thanks", "goodbye")
# What people tell about themselves, and the kind sentence that answers it.
FEELINGS = {"loss": "kind_loss", "unwell": "kind_unwell", "special": "kind_special"}
# Not questions, so nothing to answer twice: "my phone was on silent", "third time this happens".
_TOLD = ("loss", "unwell", "missed_it", "unhappy", "special")
REMARKS = (*_TOLD, "wait")  # "one minute, let me see"
# What Relay can say while a person has the case: the shipment's own facts, and manners.
KNOWN = (*SMALL_TALK, *REMARKS, "note", "about", "where", "why", "what", "amount", "paid", "courier")
# Asked beside a day, these still want an answer. "When" and "where" then get the day itself.
WITH_A_DAY = ("courier", "amount", "paid", "what", "note")


def topic(parsed: Parsed) -> str | None:
    """greeting, thanks, goodbye, again (to be repeated), confused, courier, days, a remark, one of _TOPICS, "note" for the delivery person,
    "other" for a question Relay has no answer to, or None when nothing is asked."""
    m = parsed.message
    spoken = [i for i, word in enumerate(m.words) if word != ","]
    # The "who" of "intlo evaru leru", nobody at home, asks nothing.
    asked = "?" in m.text or "؟" in m.text or bool(m.at("questions") - m.at("missed_it") - m.at("nobody_came") - _back_then(m)) or asks(m)
    if m.at("nobody_came") - m.at("missed_it"):
        return "why"  # "I was at home, nobody came", but not "nobody was at home"
    if is_note(m) and not (asked and m.has("ask_why")):
        return "note"  # but not "why didn't he ring the bell"
    if m.has("which_days"):
        return "days"
    if m.has("says_paid") and not asked:
        return "paid"
    told = feeling(m)
    remark = next((name for name in _TOLD if name == told or (name not in FEELINGS and m.has(name))), None) or ("missed_it" if m.has("leaves_home") and not m.has("ask_where") else None)
    if remark and not (asked and remark != "unhappy"):
        return remark
    on_the_line = _on_the_line(m, spoken)
    if on_the_line:
        return on_the_line
    if m.has("at_fault"):
        return "why"  # "what is wrong with my address"
    if spoken and all(m.is_(i, "who", "greeting", "vocatives") for i in spoken) and m.has("who"):
        return "about"  # "kaun?"
    if m.has("ask_courier") or _names_courier(m, spoken):
        return "courier"
    if m.has("ask_about"):
        return "about"
    if m.has("confused") or (asked and len(spoken) <= 2 and all(m.is_(i, "questions") for i in spoken)):
        return "confused"  # "what do you mean?", "what?"
    if len(spoken) <= _SHORT or any(m.has(name) for name in _ABOUT_US):
        found = next((name for name in _TOPICS if m.has("ask_" + name)), None)
        if found:
            return found
    if m.has("not_received"):
        return "where"
    if m.has("thanks"):
        return "thanks"
    if m.at("greeting") - _only(m):
        rest = [i for i in spoken if not m.is_(i, "greeting", "vocatives", "filler")]
        if len(rest) <= (0 if asked else 2):
            return "greeting"
    return "other" if asked or m.has("pay_at_door") else None


def _on_the_line(m: Message, spoken: list[int]) -> str | None:
    """What people say into a phone: "can you repeat that", "yes, tell me", "one minute", "bye".
    "Tell me" and "bye" count only when nothing else is said: "tell me the price" is a question."""

    def only(*names: str) -> bool:
        return all(m.is_(i, *names, "greeting", "vocatives", "filler", "yes", "thanks") for i in spoken)

    if m.has("say_again") or (m.has("go_on") and only("go_on")):
        return "again"
    if m.has("hold_on"):
        start, end = m.spans("hold_on")[0]
        opens = end - start > 1 and all(m.is_(i, "greeting", "vocatives", "filler", "yes") for i in spoken if i < start)
        if opens or only("hold_on", "go_on"):
            return "wait"
    later = any(end - start > 1 for start, end in m.spans("goodbye"))  # "I will talk to you later"
    return "goodbye" if later or (m.has("goodbye") and only("goodbye")) else None


def _only(m: Message) -> set[int]:
    """The "hi" of "cash hi dunga", I will only pay cash, greets nobody."""
    before = ("greeting", "vocatives", "filler", "yes")
    return {i for i, word in enumerate(m.words) if word == "hi" and i and m.words[i - 1] != "," and not m.is_(i - 1, *before)}


def _back_then(m: Message) -> set[int]:
    """The "when" of "I was in the bathroom when he came" asks nothing."""
    return {i for i, word in enumerate(m.words) if word == "when" and not _CAME.isdisjoint(m.words[i + 1 : i + 5])}


def feeling(m: Message) -> str | None:
    """loss, unwell or special: "my father is in hospital", "it's a gift for a wedding".
    Not a landmark ("near the hospital"), a place of work, or "sick of waiting"."""
    works = any(word in ("work", "works", "working", "duty", "staff", "nurse", "doctor") for word in m.words)
    for name in FEELINGS:
        for start, end in m.spans(name):
            beside = any(m.is_(i, "place_near") for i in range(max(0, start - 2), start)) or any(
                m.is_(i, "place_beside", "place_words") for i in range(end, min(end + 2, len(m)))
            )
            if not beside and not (name == "unwell" and (works or m.word(end) == "of")) and not (name == "special" and asks(m)):
                return name
    return None


def tells(parsed: Parsed) -> bool:
    """A remark in everyday words that asks for nothing and that no list knows: "my
    cousin's train was late". It deserves thanks, not "I didn't catch that"."""
    m = parsed.message
    words = WORD.findall(canonical(m.text).casefold())
    if len(words) < 3 or asks(m) or m.has("requests") or m.has("deliver_verbs") or any(c.isdigit() or c in "?؟" for c in m.text):
        return False
    if m.has("place_near") or m.has("place_beside"):  # "near post office": where to, not what happened
        return False
    return sum(ordinary(respell(word)) for word in words) * 4 >= len(words) * 3


def only_a_time(parsed: Parsed, beside: tuple[str, ...] = (), unknown: int = 0) -> bool:
    """"Monday, 11 January", "kal shaam 6 baje": a day or a time in words, and nothing else
    but the words of the lists in `beside` and as many others as `unknown` says. "9" and "11/1"
    may be house numbers, "12 Morning Star Apartments" is an address."""
    m = parsed.message
    said = {i for i, word in enumerate(m.words) if word != ","}
    time = {i for mention in m.mentions for i in range(mention.start, mention.end)} | m.used
    time |= {i for name in ("soon", "any_day") if name in beside for i in m.at(name)}
    in_words = any(word.isalpha() or not word.isascii() for word in (m.words[i] for i in time & said) if not word.isdigit())
    lists = ("hour_words", "hour_at", "day_marks", "filler", "vocatives", "deliver_verbs", "aux", "home", "beside_booking", *beside)
    return in_words and len(said - time - {i for name in lists for i in m.at(name)}) <= unknown


def says_nobody_came(m: Message) -> bool:
    """"I was at home, nobody came", with no place in it: no part of an address."""
    places = {i for name in ("place_near", "place_beside", "place_words", "place_house") for i in m.at(name)}
    own = m.at("nobody_came") | m.at("home") | m.at("place_home") | {i for i, word in enumerate(m.words) if word == "main"}  # Hindi "I"
    return m.has("nobody_came") and places <= own


def only_refuses(parsed: Parsed) -> bool:
    """"No, not that" says no and nothing else. "Naanu maneli illa" (I'm not at home) tells something."""
    m = parsed.message
    refusals = {start for name in ("no", "no_alone") for start, _ in m.spans(name)}
    return len(m) <= 3 and (0 in refusals or len(refusals) > 1)


def asks(m: Message) -> bool:
    """A question, with or without its "?": "is it fragile", "card machine hai kya"."""
    if m.text.rstrip().endswith(("?", "؟")) or m.has("pay_at_door"):
        return True
    said = [i for i in range(len(m)) if m.words[i] != "," and not m.is_(i, "greeting", "vocatives")]
    if said and _ASKING.match(" ".join(m.words[said[0]:])):
        return True
    said = [i for i in said if not m.is_(i, "filler")]
    return len(said) > 1 and any(m.is_(i, "questions") for i in (said[0], said[-1]))


def asks_in_order(m: Message, part: Iterable[int]) -> bool:
    """"yes, is someone there": a part of the message in the order of a question. "Yes, do that" is none."""
    said = [m.words[i] for i in part if not m.is_(i, "yes", "yes_alone", "vocatives", "and_words")]
    return bool(_ASKING.match(" ".join(said))) and said[:2] not in (["do", "it"], ["do", "that"], ["do", "this"], ["do", "the"], ["have", "it"])


_BESIDE_CAME = (
    "got_it", "beside_came", "past_times", "parcel", "own", "receivers", "thanks", "yes", "filler", "vocatives", "greeting", "yesterday",
)


def came(parsed: Parsed) -> bool:
    """"I got the parcel", "kal hi mil gaya", "my neighbour received it": they have it. Every
    word has to belong to that. "Message mil gaya", "it came damaged" and "ok, got it" say
    something else. ("Kal" and "parso" look both ways. Beside "mil gaya" they are past.)"""
    m = parsed.message
    if not m.has("got_it") or parsed.no or asks(m) or any(m.has(name) for name in ("questions", "not_before", "not_past", "not_received", "complaint")):
        return False
    understood = all(list(m.words[start:end]) == ["got", "it"] for start, end in m.spans("got_it"))
    if understood and not any(m.has(name) for name in ("already", "yesterday", "past_times", "parcel")):
        return False
    when = {i for mention in m.mentions for i in range(mention.start, mention.end)}
    return all(word == "," or i in when or m.is_(i, *_BESIDE_CAME) for i, word in enumerate(m.words))


_NTH = (
    r"(?:\d{1,2} (?:st|nd|rd|th|वीं|वे|वां|வது)|\d{1,2}|ground|top|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|pehl[aei]|doosr[aei]|dusr[aei]|teesr[aei]|"
    r"tisr[aei]|chauth[aei]|paanchv\w+|पहल[ीेा]|दूसर[ीेा]|तीसर[ीेा]|चौथ[ीेा]|पांचव\w+|ग्राउंड|फर्स्ट|सेकंड|थर्ड|முதல்|ரெண்டாவது|இரண்டாவது|மூணாவது|மூன்றாவது|நாலாவது|நான்காவது|அஞ்சாவது|"
    r"கிரவுண்ட்|ஃபர்ஸ்ட்|செகண்ட்|தேர்ட்)"
)
_FLOOR = r"(?:floor|manzil|manjil|mala|male|मंजिल|माले|माला|फ्लोर|மாடி\S*|ஃப்ளோர்\S*|ப்ளோர்\S*|பிளோர்\S*|தளம்\S*)"
_DOOR = (
    r"(?:(?:flat|house|door|room|apartment|apt|makan|makaan|ghar(?: ka)?|फ्लैट|मकान|घर(?: का)?|रूम|कमरा|பிளாட்|ஃபிளாட்|ஃப்ளாட்|வீட்டு|வீடு|கதவு|டோர்|ரூம்)"
    r"(?: (?:number|नंबर|नं ?,?|நம்பர்|எண்))?(?: is| hai| है)? (?:[a-z]{1,2} )?\d{1,5}(?: [a-z](?!\S))?(?:[/-]\w+)*|"
    r"\d{1,5} number (?:flat|house|room|ghar|makan)|(?:gate|tower|block|wing) (?:number )?(?:\d{1,3}|[a-z])(?!\S)|(?:\d{1,2}|[a-z]) (?:wing|tower|block)|(?<=, )[a-z] \d{2,4}(?= ,|$))"
)
# "I am in flat 14", "haan, doosri manzil pe": the lead-in and the small word behind it belong to it.
_OWN_DOOR = re.compile(
    rf"(?<!\S)(?:(?:(?:i|we) (?:live|stay) (?:in|on|at)|(?:i'm|i am|we're|we are|it's|its|it is) (?:in|on|at)?|on|in|my|main|mera|मैं|मेरा|நான்) ?)?(?:the )?"
    rf"(?:{_DOOR}|{_NTH} {_FLOOR})(?: (?:pe|par|me|mein|hai|hun|hoon|hu|rehta|rehti|rehte|पर|पे|में|है|हूं|रहता|रहती|रहते|ல|லா))*(?!\S)"
)


def own_door(m: Message) -> set[int]:
    """The words that say behind which door they live: "flat 14", "2nd floor", "main doosri manzil
    pe hu". Beside a yes this helps the delivery person. A new flat needs a word that is not here."""
    return m.tokens.covered(_OWN_DOOR)


_HOUSE = re.compile(r"(?:ghar|makan|makaan|yahan|yaha|flat|home|house|place|घर|मकान|यहां|फ्लैट)$")
_TO_A_HOUSE = ("to", "at", "in", "from")
# "বাবার বাড়িতে", "भावाच्या घरी", "ಅಣ್ಣನ ಮನೆಗೆ": the ending says whose house it is. Telugu "నాన్న ఇంటికి" has none.
_WHOSE = re.compile(r"\S+(?:র|ৰ|च्या|ના|ന്റെ|യുടെ|ನ|ಅವರ|ଙ୍କ|ର)$")
_THEIR_HOUSE = re.compile(r"(?:ಮನೆ(?:ಗೆ|ಗೇ|ಗೇನೆ)|വീട്ടി\S*|বাড়ি\S*|বাড়ী\S*|বাসা\S*|ঘৰ\S*|ঘর\S*|घरी|ઘરે?|ଘର\S*)$")


# Where the customer is or was, in front of the place ("we are at ...", "I went to ...") and behind it ("... ke ghar hoon").
_IS_AT = re.compile(
    r"\b(?:(?:i'm|im|am|we're|are|he's|she's|is|was|were|been|stay|stays|stayed|staying|live|lives|living|reside|residing|located|stuck)"
    r"(?: (?:right|now|currently|presently|still|all|both|already|here|just|out|back|living|staying|stuck|sitting))* (?:at|in)"
    r"|(?:went|gone|going|came|reached|visiting|visited)(?: (?:back|out|over|down|up))*(?: (?:to|at))?)(?: [^ ,]+){0,4} $"
)
_IS_THERE = re.compile(
    r"(?<!\S)(?:h[ou]+n|hu|hain|tha|thi|gay[aie]|gai|aay[aie]|aaye|reh(?:ta|ti|te)|ruk[aie]|rahung[ai]|rahenge|iru(?:k|n)\S*|poyi\S*|ponen|unna\S*|vell\S*|"
    r"हूँ|हूं|हैं|था|थी|थे|गया|गई|गयी|गए|गये|आया|आई|आयी|आए|आये|रहत[ाीे]|रुक[ाीे]|आहे\S*|आहोत|होत[ोेीा]|गेल\S*|आल[ोेीा]\S*|राहत\S*|"
    r"இருக்\S*|இருந்\S*|இருப்\S*|போய\S*|போயி\S*|போன\S*|போற\S*|வந்திரு\S*|ఉన్న\S*|ఉంటా\S*|వెళ్\S*|వచ్చా\S*|ಇದ್ದ\S*|ಇದೀ\S*|ಇದ್ದೇ\S*|ಹೋಗ\S*|ಹೋದ\S*|ಬಂದ\S*|"
    r"ആണ്|ആയിരുന്ന\S*|പോയ\S*|പോകു\S*|വന്ന\S*|താമസ\S*|আছ\S*|আছিল\S*|ছিল\S*|থাক\S*|গেছ\S*|গিয়\S*|গিয়\S*|এসেছ\S*|গৈ\S*|আহিছ\S*|"
    r"છું|છીએ|હત[ોીા]|ગયો|ગઈ|ગયા|રહ\S*|ਹਾਂ|ਸੀ|ਸਨ|ਗਿਆ|ਗਈ|ਗਏ|ਆਇਆ|ਆਈ|ਆਏ|ਰਹਿੰਦ\S*|ଅଛ\S*|ଥିଲ\S*|ଯାଇ\S*|ଗଲ\S*|ରହ\S*|ଆସିଛ\S*|"
    r"ہوں|ہیں|تھا|تھی|تھے|گیا|گئی|گئے|آیا|آئی|آئے|رہت[اےی])(?!\S)"
)
_THERE = re.compile(
    r"(?:there|here|w?ah[ai]+n?|vahan|vahin|yaha+n?|yahin?|udhar|idhar|ange\S*|inge\S*|akkad\S*|ikkad\S*|वहाँ|वहां|वहीं|उधर|यहाँ|यहां|यहीं|इधर|"
    r"तिथे\S*|तिकडे\S*|इथे\S*|इकडे\S*|அங்க\S*|இங்க\S*|అక్కడ\S*|ఇక్కడ\S*|ಅಲ್ಲಿ\S*|ಇಲ್ಲಿ\S*|അവിടെ\S*|അങ്ങോട്ട\S*|ഇവിടെ\S*|ഇങ്ങോട്ട\S*|"
    r"সেখানে\S*|ওখানে\S*|এখানে\S*|তালৈ|তাতে\S*|ইয়ালৈ|ইয়াতে\S*|ત્યાં\S*|અહીં\S*|ਉੱਥੇ|ਉਥੇ|ਇੱਥੇ|ਇਥੇ|ସେଠା\S*|ଏଠା\S*|وہاں|وہیں|یہاں|یہیں)$"
)


def _houses(m: Message) -> Iterator[int]:
    """Where somebody else's house is named: "papa ke ghar", "my brother's house", "அப்பா வீட்டுக்கு"."""
    for i in (i for i, word in enumerate(m.words) if m.is_(i, "family") or word.removesuffix("'s").removesuffix("s") in _RELATIVES):
        word, after = m.word(i), m.word(i + 1)
        if after in ("ke", "ka", "के", "का", "ਦੇ", "کے", "ના") and (_HOUSE.match(m.word(i + 2)) or m.word(i + 2) in ("ਘਰ", "گھر", "ઘરે", "ઘર")):
            yield i
        elif after in ("ఇంటికి", "ఇంటికే") or (_WHOSE.match(word) and _THEIR_HOUSE.match(after)):
            yield i
        elif _HOUSE.match(after) and (word.endswith("s") or any(m.word(j) in _TO_A_HOUSE for j in (i - 2, i - 1))):
            yield i
        elif after.startswith("வீட்டுக்கு") or (after.startswith("வீட்") and any(m.words[j].endswith("ேன்") for j in m.clause(i))):
            yield i


def another_house(m: Message) -> bool:
    """"haan, papa ke ghar bhej do", "deliver it to my brother's house", "அப்பா வீட்டுக்கு அனுப்புங்க": not the
    address of this parcel. "Papa ghar pe honge" is at home, and the neighbour is next door."""
    return any(True for _ in _houses(m))


def sent_elsewhere(m: Message) -> bool:
    """The parcel goes to somebody else's house, or to a street of another address that comes without its PIN code.
    A place where they only are or were does not count: "we are at my sister's place, send it on the 16th"."""
    ahead = [end for _, end in m.spans("call_ahead")]  # "ask him to call before coming" sends nothing
    verbs = sorted(i for i in m.at("deliver_verbs") if not any(end <= i <= end + 2 for end in ahead))
    if not verbs:
        return False
    street = Tokens(normalise(address_in(m.text, sent=True))).words[:2]
    places = [*_houses(m), *([next((i for i in range(len(m)) if m.words[i : i + 2] == street), 0)] if street else [])]
    if places and any(_THERE.match(m.word(j)) for i in verbs for j in range(i - 4, i + 5)):
        return True  # "I'm at my sister's place, send it there"
    for place in places:
        before = max((i for i in verbs if i < place), default=-1)
        after = min((i for i in verbs if i > place), default=len(m))
        if not (_IS_AT.search(" ".join([*m.words[before + 1 : place], ""])) or _IS_THERE.search(" ".join(m.words[place:after]))):
            return True
    return False


def is_note(m: Message) -> bool:
    """Something the person at the door should know: "call before you come",
    "leave it with security", "my brother will take it", "the watchman is new, he doesn't know me"."""
    if m.has("note") or (m.has("call_ahead") and not m.has("not_past")):
        return True
    told = {start for name in FEELINGS for start, _ in m.spans(name)}
    for start, end in m.spans("receivers"):
        if any(first == start and last > end for first, last in m.spans("change")):
            continue  # "koi aur din", another day, not "koi aur", someone else
        if not told.isdisjoint(range(end, end + 3)):
            continue  # "my mother is in hospital", "a gift for my sister": told about them, not left with them
        clause = m.clause(start)
        if any(m.is_(i, "receives", "guard_unsure") for i in clause if i >= end) or any(m.words[i] in _HAND for i in clause if i < start):
            return True
    return False


def agrees_first(m: Message) -> bool:
    """"yes, and leave it with security", but not "giving it to security is fine"."""
    first = next((i for i in range(len(m)) if not m.is_(i, "filler", "vocatives")), None)
    return first is not None and m.is_(first, "yes", "do_it")


def _names_courier(m: Message, spoken: list[int]) -> bool:
    """"delivery boy name", "delivery wala kaun hai", but not "the rider was rude"."""
    asked = m.at("contact_words") | m.at("questions")
    return any(
        len(spoken) <= 3 or any(start - 3 <= i < start or end <= i < end + 3 for i in asked)
        for start, end in m.spans("courier_person")
    )


def answer(name: str, ndr: Ndr, courier: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
    """(template, values) that answers the question."""
    if name == "greeting":
        return "hello", {}
    if name == "thanks":
        return "welcome", {}
    if name == "note":
        return "noted", {}
    if name in FEELINGS:
        return FEELINGS[name], {}
    if name == "goodbye":
        return "no_problem", {}
    if name in REMARKS:
        return ("no_problem" if name in ("missed_it", "wait") else "sorry"), {}
    if name == "about":
        return "about", {}
    if name == "time":
        return "what_time", {}
    if name == "where":
        return "where", {}
    if name == "why" and ndr.reason_code in WHY:
        return WHY[ndr.reason_code], {}
    if name == "what" and ndr.item:
        return "what", {"item": ndr.item}
    if name in ("amount", "paid"):
        if (ndr.payment_mode or "").upper() == "PREPAID":
            return "pay_prepaid", {}
        if ndr.cod_amount:
            return "pay_cod", {"amount": rupees(ndr.cod_amount)}
    if name == "courier":
        return ("courier_known", courier) if courier else ("courier_unknown", {})
    return "cant_answer", {}


def rupees(amount: float) -> str:
    """₹1,23,456 the Indian way, without needless decimals."""
    whole, _, part = f"{amount:.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + ("" if part == "00" else "." + part)
