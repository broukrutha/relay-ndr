"""The replies in tests/data/confirmations.txt."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

KINDS = ("reattempt", "address", "prepaid", "rto")


class Reply(NamedTuple):
    language: str
    agrees: bool
    kinds: tuple[str, ...]
    text: str


def replies() -> list[Reply]:
    out = []
    for line in (Path(__file__).parents[1] / "data" / "confirmations.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            language, answer, text = (part.strip() for part in line.split("|", 2))
            answer, _, only = answer.partition(":")
            assert answer in ("yes", "ask"), line
            out.append(Reply(language, answer == "yes", tuple(only.split(",")) if only else KINDS, text))
    return out
