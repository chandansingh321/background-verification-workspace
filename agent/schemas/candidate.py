"""Candidate profile and consent Pydantic schemas."""

from datetime import date, datetime
import uuid

from pydantic import BaseModel, EmailStr, Field


class CandidateProfileResponse(BaseModel):
    """Candidate profile including user identity and consent status."""

    id: uuid.UUID
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    phone: str | None = None
    date_of_birth: date | None = None
    current_address: str | None = None
    consent_given: bool
    consent_purpose: str | None = None
    consent_timestamp: datetime | None = None
    retention_until: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CandidateProfileUpdateRequest(BaseModel):
    """Editable candidate profile and explicit verification consent fields."""

    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    date_of_birth: date | None = None
    current_address: str | None = Field(default=None, max_length=1000)
    consent_given: bool | None = None
    consent_purpose: str | None = Field(default=None, max_length=255)
