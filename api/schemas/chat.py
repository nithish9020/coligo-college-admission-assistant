from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        description="The student query/message to ask the counselor",
        examples=["What is the cutoff rank for Sri Krishna College CS branch?"],
    )
    session_id: Optional[str] = Field(
        default=None,
        description=(
            "Opaque conversation id. Pass the same value across requests to keep "
            "context, so follow-ups like 'what about ECE?' are understood. Omit "
            "for a one-off, stateless question."
        ),
        examples=["student-42"],
    )
    debug: bool = Field(
        default=False,
        description=(
            "Evaluation only: when true the response includes a `debug` object "
            "(pipeline path, model, tool calls, chunk ids, verifier result, "
            "per-stage timings)."
        ),
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Query message cannot be empty")
        return cleaned


class ChatResponse(BaseModel):
    response: str = Field(
        ...,
        description="The NLP processed response answering the query",
        examples=["The cutoff rank for Sri Krishna College CS branch is..."],
    )
    sources: List[str] = Field(
        default_factory=list,
        description="List of document reference sources used to answer the query",
        examples=[["/home/prasanna/Documents/SriKrishna_Admissions.pdf"]],
    )
    session_id: Optional[str] = Field(
        default=None,
        description=(
            "Echoes the session_id from the request. Pass it back on the next "
            "call to continue the conversation. Null when the request was "
            "stateless."
        ),
        examples=["student-42"],
    )
    suggested_followups: List[str] = Field(
        default_factory=list,
        description="Suggested follow-up questions relevant to the student query",
        examples=[["What is the fee structure for this branch?"]],
    )
    cards: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Tables, charts and calendars to draw below the answer.",
    )
    message_id: Optional[int] = Field(
        default=None,
        description="Id of this answer, for POST /chat/feedback. Null if stateless.",
    )
    calculated_cutoff: Optional[float] = Field(
        default=None,
        description="System-calculated TNEA cutoff out of 200 if student gave marks",
        examples=[182.5],
    )
    debug: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Pipeline trace; present only when the request set debug=true.",
    )
