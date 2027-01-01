from pydantic import BaseModel, Field


class WhatsAppOtpSendRequest(BaseModel):
    phone: str = Field(
        ..., min_length=10, max_length=20, description="WhatsApp mobile number"
    )


class WhatsAppOtpSendResponse(BaseModel):
    status: str
    message: str
    phone: str
    expires_in: int


class WhatsAppOtpVerifyRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=20)
    code: str = Field(..., min_length=4, max_length=8)


class WhatsAppOtpVerifyResponse(BaseModel):
    status: str
    verified: bool
    session_key: str
    phone: str
    cutoff: float | None = None
    community: str | None = None
    district: str | None = None
