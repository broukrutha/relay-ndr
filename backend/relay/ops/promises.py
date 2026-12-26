"""Financial terms that a desk agent cannot offer through Relay."""

import re
import unicodedata

from relay.core.text import canonical

_OFFER = re.compile(
    r"\b(?:refund\w*|discount\w*|cash\s?back|rebate|reimburse\w*|complimentary|compensation|half off|"
    r"money back|muft|paisa wapas|paise wapas|free (?:delivery|shipping|of cost)|"
    r"(?:delivery|shipping) (?:is |will be )?free|no (?:delivery|shipping) (?:fee|charges?))\b|"
    r"\d+\s*%\s*off|रिफं[डद]|पैसे वापस|मुफ़?्त|छूट|फ्री डिलीवरी|இலவச|தள்ளுபடி|பணம் திரும்ப|"
    r"ఉచిత|వాపసు|ರಿಯಾಯಿತಿ|ಉಚಿತ|বিনামূল্যে|ফেরত টাকা|મફત|ਮੁਫ਼ਤ|مفت|സൗജന്യ|ମାଗଣା"
)
_DENIAL = re.compile(
    r"(?:(?:sorry|unfortunately),? )?(?:we|i) (?:cannot|can't|can not|do not|don't) "
    r"(?:provide|promise|offer|issue|guarantee|give|process) (?:an? )?(?:refund|discount|free delivery|free shipping)[.!]?"
)


def contains_offer(text: str) -> bool:
    plain = canonical(unicodedata.normalize("NFKC", text)).casefold()
    plain = " ".join("".join(c for c in plain if unicodedata.category(c) != "Cf").split())
    return bool(_OFFER.search(plain) and not _DENIAL.fullmatch(plain))
