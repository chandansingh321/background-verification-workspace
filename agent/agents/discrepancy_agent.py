"""Discrepancy detection agent comparing submitted profile, OCR extraction, and verified data."""

from datetime import date, datetime
import re
from typing import Any

from pydantic import BaseModel, Field

from agent.core.enums import DiscrepancySeverity
from agent.core.logging import mask_identifier


class DiscrepancyCandidate(BaseModel):
    """Structured discrepancy record produced by the comparison engine."""

    field_name: str
    submitted_value: str | None = None
    extracted_value: str | None = None
    verified_value: str | None = None
    evidence_source: str
    severity: DiscrepancySeverity = DiscrepancySeverity.MEDIUM
    explanation: str


class DiscrepancyInput(BaseModel):
    """Inputs for cross-source verification comparison."""

    document_type: str
    category: str
    candidate_profile: dict[str, Any] = Field(default_factory=dict)
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    verified_fields: dict[str, Any] = Field(default_factory=dict)
    provider_name: str = "unconfigured"
    is_authoritative: bool = False


def _normalize_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip().lower()
    return cleaned or None


def _normalize_date_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return _normalize_text(raw)


def _safe_display(field_name: str, value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "pan" in field_name or "aadhaar" in field_name:
        return mask_identifier(text, visible_suffix=4)
    return text


class DiscrepancyDetectionAgent:
    """Compares submitted profile, extracted document data, and authorized provider responses."""

    def run(self, data: DiscrepancyInput) -> list[DiscrepancyCandidate]:
        discrepancies: list[DiscrepancyCandidate] = []
        profile = data.candidate_profile
        extracted = data.extracted_fields
        verified = data.verified_fields

        # 1. Name comparison across profile, extraction, and authoritative provider
        sub_name = profile.get("full_name")
        ext_name = extracted.get("name") or extracted.get("candidate_name")
        ver_name = verified.get("name") or verified.get("candidate_name")

        if sub_name and ext_name and _normalize_text(sub_name) != _normalize_text(ext_name):
            discrepancies.append(
                DiscrepancyCandidate(
                    field_name="name",
                    submitted_value=_safe_display("name", sub_name),
                    extracted_value=_safe_display("name", ext_name),
                    verified_value=_safe_display("name", ver_name),
                    evidence_source=f"ocr_extraction:{data.document_type}",
                    severity=DiscrepancySeverity.HIGH,
                    explanation="Candidate profile full name differs from OCR-extracted document name.",
                )
            )
        if data.is_authoritative and ver_name and ext_name and _normalize_text(ver_name) != _normalize_text(ext_name):
            discrepancies.append(
                DiscrepancyCandidate(
                    field_name="name",
                    submitted_value=_safe_display("name", sub_name),
                    extracted_value=_safe_display("name", ext_name),
                    verified_value=_safe_display("name", ver_name),
                    evidence_source=f"provider:{data.provider_name}",
                    severity=DiscrepancySeverity.CRITICAL,
                    explanation="Authoritative verification provider returned a different name than extracted from document.",
                )
            )

        # 2. Date of birth comparison
        sub_dob = profile.get("date_of_birth")
        ext_dob = extracted.get("date_of_birth")
        ver_dob = verified.get("date_of_birth")
        if sub_dob and ext_dob and _normalize_date_str(sub_dob) != _normalize_date_str(ext_dob):
            discrepancies.append(
                DiscrepancyCandidate(
                    field_name="date_of_birth",
                    submitted_value=_safe_display("date_of_birth", sub_dob),
                    extracted_value=_safe_display("date_of_birth", ext_dob),
                    verified_value=_safe_display("date_of_birth", ver_dob),
                    evidence_source=f"ocr_extraction:{data.document_type}",
                    severity=DiscrepancySeverity.HIGH,
                    explanation="Candidate profile date of birth differs from extracted document value.",
                )
            )
        if data.is_authoritative and ver_dob and ext_dob and _normalize_date_str(ver_dob) != _normalize_date_str(ext_dob):
            discrepancies.append(
                DiscrepancyCandidate(
                    field_name="date_of_birth",
                    submitted_value=_safe_display("date_of_birth", sub_dob),
                    extracted_value=_safe_display("date_of_birth", ext_dob),
                    verified_value=_safe_display("date_of_birth", ver_dob),
                    evidence_source=f"provider:{data.provider_name}",
                    severity=DiscrepancySeverity.CRITICAL,
                    explanation="Authoritative provider date of birth does not match document value.",
                )
            )

        # 3. Address comparison
        sub_addr = profile.get("current_address")
        ext_addr = extracted.get("address")
        ver_addr = verified.get("address")
        if sub_addr and ext_addr and _normalize_text(sub_addr) != _normalize_text(ext_addr):
            discrepancies.append(
                DiscrepancyCandidate(
                    field_name="address",
                    submitted_value=_safe_display("address", sub_addr),
                    extracted_value=_safe_display("address", ext_addr),
                    verified_value=_safe_display("address", ver_addr),
                    evidence_source=f"ocr_extraction:{data.document_type}",
                    severity=DiscrepancySeverity.MEDIUM,
                    explanation="Submitted current address differs from extracted document address.",
                )
            )

        # 4. Education and Employment authoritative provider field comparisons
        if data.is_authoritative:
            domain_fields = [
                ("qualification", DiscrepancySeverity.HIGH),
                ("institution_name", DiscrepancySeverity.HIGH),
                ("passing_year", DiscrepancySeverity.HIGH),
                ("registration_number", DiscrepancySeverity.CRITICAL),
                ("company_name", DiscrepancySeverity.HIGH),
                ("designation", DiscrepancySeverity.MEDIUM),
                ("start_date", DiscrepancySeverity.HIGH),
                ("end_date", DiscrepancySeverity.HIGH),
            ]
            for field_name, severity in domain_fields:
                ext_val = extracted.get(field_name)
                ver_val = verified.get(field_name)
                if ext_val and ver_val:
                    norm_fn = _normalize_date_str if "date" in field_name else _normalize_text
                    if norm_fn(ext_val) != norm_fn(ver_val):
                        discrepancies.append(
                            DiscrepancyCandidate(
                                field_name=field_name,
                                submitted_value=None,
                                extracted_value=_safe_display(field_name, ext_val),
                                verified_value=_safe_display(field_name, ver_val),
                                evidence_source=f"provider:{data.provider_name}",
                                severity=severity,
                                explanation=f"Verified {field_name.replace('_', ' ')} from {data.provider_name} does not match extracted document value.",
                            )
                        )

        return discrepancies
