"""Validation agent for extracted fields, formats, masking, and manual review flags."""

import re
from typing import Any

from pydantic import BaseModel, Field

from agent.core.logging import mask_identifier
from agent.core.security import encrypt_bytes

_PAN_STRICT_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_AADHAAR_STRICT_RE = re.compile(r"^\d{12}$")


class ValidationInput(BaseModel):
    """Input contract for extracted payload validation."""

    category: str
    document_type: str
    structured_payload: dict[str, Any]
    field_confidences: dict[str, float]
    overall_confidence: float
    confidence_threshold: float = 0.75


class ValidationOutput(BaseModel):
    """Validated and masked extraction payload with manual review flags."""

    is_valid: bool
    sanitized_payload: dict[str, Any] = Field(default_factory=dict)
    missing_required_fields: list[str] = Field(default_factory=list)
    format_errors: dict[str, str] = Field(default_factory=dict)
    uncertain_fields: list[str] = Field(default_factory=list)
    needs_manual_review: bool


_REQUIRED_BY_DOC_TYPE: dict[str, list[str]] = {
    "pan_card": ["name", "pan_number"],
    "aadhaar_card": ["name", "aadhaar_number"],
    "10th_certificate": ["candidate_name", "institution_name", "passing_year"],
    "12th_certificate": ["candidate_name", "institution_name", "passing_year"],
    "graduation_certificate": ["candidate_name", "institution_name", "qualification", "passing_year"],
    "post_graduation_certificate": ["candidate_name", "institution_name", "qualification", "passing_year"],
    "other_educational_certificate": ["candidate_name", "institution_name"],
    "experience_letter": ["candidate_name", "company_name", "designation"],
    "relieving_letter": ["candidate_name", "company_name"],
    "offer_letter": ["candidate_name", "company_name", "designation"],
    "employment_certificate": ["candidate_name", "company_name"],
    "salary_slip": ["candidate_name", "company_name"],
}


class DataValidationAgent:
    """Validates extracted document fields, masks Aadhaar/PAN, and flags uncertain data."""

    def run(self, data: ValidationInput) -> ValidationOutput:
        payload = dict(data.structured_payload)
        required = _REQUIRED_BY_DOC_TYPE.get(data.document_type, [])

        missing = [
            field for field in required if not payload.get(field)
        ]
        format_errors: dict[str, str] = {}
        uncertain: set[str] = set(missing)

        for field, conf in data.field_confidences.items():
            if payload.get(field) is not None and conf < data.confidence_threshold:
                uncertain.add(field)

        # Validate and mask PAN without storing raw value in public JSON
        raw_pan = payload.get("pan_number")
        if raw_pan is not None:
            pan_clean = str(raw_pan).strip().upper()
            if not _PAN_STRICT_RE.match(pan_clean):
                format_errors["pan_number"] = "Invalid PAN format (expected AAAAA9999A)"
                uncertain.add("pan_number")
                payload["pan_number"] = mask_identifier(pan_clean, visible_suffix=4)
            else:
                payload["pan_number"] = mask_identifier(pan_clean, visible_suffix=4)
                payload["_pan_encrypted"] = encrypt_bytes(pan_clean.encode("utf-8")).decode("utf-8")

        # Validate and mask Aadhaar without storing raw 12-digit number in public JSON
        raw_aadhaar = payload.get("aadhaar_number")
        if raw_aadhaar is not None:
            aadhaar_clean = re.sub(r"[\s-]", "", str(raw_aadhaar))
            if not _AADHAAR_STRICT_RE.match(aadhaar_clean):
                format_errors["aadhaar_number"] = "Invalid Aadhaar format (expected 12 digits)"
                uncertain.add("aadhaar_number")
                payload["aadhaar_number"] = mask_identifier(aadhaar_clean, visible_suffix=4)
            else:
                payload["aadhaar_number"] = f"XXXX-XXXX-{aadhaar_clean[-4:]}"
                payload["_aadhaar_encrypted"] = encrypt_bytes(
                    aadhaar_clean.encode("utf-8")
                ).decode("utf-8")

        raw_year = payload.get("passing_year")
        if raw_year is not None:
            year_str = str(raw_year).strip()
            if not (year_str.isdigit() and 1950 <= int(year_str) <= 2100):
                format_errors["passing_year"] = "Invalid passing year"
                uncertain.add("passing_year")

        needs_review = bool(
            missing
            or format_errors
            or uncertain
            or data.overall_confidence < data.confidence_threshold
        )

        return ValidationOutput(
            is_valid=not (missing or format_errors),
            sanitized_payload=payload,
            missing_required_fields=missing,
            format_errors=format_errors,
            uncertain_fields=sorted(uncertain),
            needs_manual_review=needs_review,
        )
