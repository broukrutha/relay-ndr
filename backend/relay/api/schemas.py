"""Request bodies. `extra="ignore"` keeps the evaluator contract tolerant of
additional fields; secrets are excluded from repr so they never reach logs."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from relay.core.place import EAST, NORTH, SOUTH, WEST


class StartConversation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    awb: str = Field(min_length=1, max_length=80)
    tms_api_key: str = Field(min_length=1, max_length=512, repr=False)


class CustomerMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(max_length=4000)


class ReplyInput(CustomerMessage):
    # Random per message, reused when the same message is sent again.
    ref: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")


class ChatInput(ReplyInput):
    dictated: bool = False
    seen: int | None = Field(default=None, ge=0, le=2**62)  # the newest message on the screen when it was written


class CallTurn(ReplyInput):
    text: str = Field(default="", max_length=4000)  # empty: nothing was heard
    typed: bool = False  # on the keyboard or a button, during the call


def _audio_only(sdp: str) -> str:
    """How a device can be reached, as its browser wrote it (SDP). Only sound is passed on."""
    media = [line for line in sdp.splitlines() if line.startswith("m=")]
    if not sdp.startswith("v=0") or len(media) != 1 or not media[0].startswith("m=audio "):
        raise ValueError("not an audio line")
    return sdp


Line = Annotated[str, Field(max_length=20_000), AfterValidator(_audio_only)]


class PhoneCall(BaseModel):
    agent: str = Field(default="desk", max_length=80)
    offer: Line


class PutDown(BaseModel):
    lost: bool = False  # the two devices could not reach each other


class PickedUp(BaseModel):
    answer: Line


class DeskReply(ReplyInput):
    take_over: bool = False
    agent: str = Field(default="desk", max_length=80)
    english: str | None = Field(default=None, max_length=4000)  # what the operator wrote, when `text` is its translation


class LanguageInput(BaseModel):
    language: str = Field(max_length=12)


class PresenceInput(BaseModel):
    typing: bool = False
    left: bool = False


class PushInput(BaseModel):
    endpoint: str = Field(max_length=1000, repr=False)
    p256dh: str = Field(default="", max_length=120, repr=False)
    auth: str = Field(default="", max_length=60, repr=False)


class EmailInput(BaseModel):
    address: str = Field(min_length=3, max_length=200, repr=False)


class CodeInput(BaseModel):
    code: str = Field(min_length=1, max_length=20, repr=False)


class TakeoverRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    agent: str = Field(default="desk", max_length=80)


class DoneRequest(TakeoverRequest):
    # The operator looked up a change the TMS never confirmed.
    checked: bool = False


class CourierInput(TakeoverRequest):
    """The delivery person the customer will see. No name takes them off again."""

    name: str = Field(default="", max_length=60, repr=False)
    phone: str = Field(default="", max_length=20, repr=False)


class DeskAddress(BaseModel):
    model_config = ConfigDict(extra="ignore")
    line1: str = Field(default="", max_length=200, repr=False)
    landmark: str = Field(default="", max_length=120, repr=False)
    city: str = Field(default="", max_length=80, repr=False)
    pincode: str = Field(default="", max_length=12, repr=False)
    place: str = Field(default="", max_length=60, repr=False)  # the device's own position, or a DIGIPIN


class Where(BaseModel):
    """A position in India. Sent in the body, so that it is in no access log."""

    lat: float = Field(ge=SOUTH, le=NORTH, repr=False)
    lon: float = Field(ge=WEST, le=EAST, repr=False)
    language: str | None = Field(default=None, max_length=12)  # of the app


class PinQuestion(BaseModel):
    """Sent in the body, so that no part of an address is in an access log."""

    pincode: str = Field(max_length=12, repr=False)


class OrderChange(BaseModel):
    """A change the customer confirmed on the order page of the company's app."""

    change: Literal["reattempt", "address", "prepaid", "rto"]
    date: str | None = Field(default=None, max_length=10)
    slot: str | None = Field(default=None, max_length=10)
    address: DeskAddress | None = None
    language: str | None = Field(default=None, max_length=12)  # of the app, for a refusal


class SolveRequest(TakeoverRequest):
    """A change the operator makes for the customer, who has agreed to it."""

    action: Literal["reattempt", "address", "prepaid", "rto"]
    customer_agreed: Literal[True]
    date: str | None = Field(default=None, max_length=10)
    slot: str | None = Field(default=None, max_length=10)
    address: DeskAddress | None = None
    # Why a change goes ahead that the brand has switched off. One of a list, so no personal data gets in.
    exception: Literal["brand_agreed", "nothing_else", "parcel_problem"] | None = None
