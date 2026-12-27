
from pydantic import BaseModel, Field
from typing import Literal


class ConversationCreate(BaseModel):
    ndr_id: str
    language: str = "en"


class MessageCreate(BaseModel):
    sender: Literal["customer", "agent", "system"]
    message_text: str = Field(min_length=1, max_length=2000)

class EvalConversationStart(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    tms_api_key: str | None = None
