from pydantic import BaseModel, Field


class CollegeProfileUpdate(BaseModel):
    """All fields optional so the profile can be updated section by section."""

    college_name: str | None = Field(None, min_length=2, max_length=255)
    college_type: str | None = None
    established_year: int | None = Field(None, ge=1800, le=2100)
    affiliated_university: str | None = None
    about: str | None = Field(None, max_length=2000)

    contact_person: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None

    website: str | None = None
    facebook: str | None = None
    twitter: str | None = None
    linkedin: str | None = None
    instagram: str | None = None

    accreditation: str | None = None
