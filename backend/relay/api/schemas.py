"""Request bodies. `extra="ignore"` keeps the evaluator contract tolerant of
additional fields; secrets are excluded from repr so they never reach logs."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StartConversation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    awb: str = Field(min_length=1, max_length=80)
    tms_api_key: str = Field(min_length=1, max_length=512, repr=False)


class CustomerMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(max_length=4000)


class ChatInput(CustomerMessage):
    dictated: bool = False


class TakeoverRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    agent: str = Field(default="desk", max_length=80)
