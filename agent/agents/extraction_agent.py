"""Structured OCR & LLM information extraction agent."""

import re
from typing import Any

from pydantic import BaseModel, Field

from agent.agents.base import LLMGateway


class ExtractionInput(BaseModel):
    """Input contract for structured field extraction."""

    category: str
    document_type: str
    ocr_text: str


class ExtractionOutput(BaseModel):
    """Structured extraction output returned in JSON form."""

    detected_document_type: str
    structured_payload: dict[str, Any] = Field(default_factory=dict)
    field_confidences: dict[str, float] = Field(default_factory=dict)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    extraction_model: str


_PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b", re.IGNORECASE)
_AADHAAR_RE = re.compile(r"\b(\d{4}[\s-]?\d{4}[\s-]?\d{4})\b")
_DATE_RE = re.compile(r"\b(\d{2}[/-]\d{2}[/-]\d{4}|\d{4}[/-]\d{2}[/-]\d{2})\b")
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")


def _extract_labeled_value(text: str, labels: list[str]) -> str | None:
    for line in text.splitlines():
        clean = line.strip()
        lower = clean.lower()
        for label in labels:
            pattern = re.compile(rf"^{re.escape(label)}\s*[:\-]\s*(.+)$", re.IGNORECASE)
            match = pattern.match(clean)
            if match:
                val = match.group(1).strip()
                if val:
                    return val
            if lower.startswith(label) and ":" in clean:
                val = clean.split(":", 1)[1].strip()
                if val:
                    return val
    return None


def _schema_fields_for(category: str, document_type: str) -> list[str]:
    if document_type == "pan_card":
        return ["name", "pan_number", "date_of_birth"]
    if document_type == "aadhaar_card":
        return ["name", "aadhaar_number", "address", "date_of_birth", "year_of_birth"]
    if category == "education":
        return [
            "candidate_name",
            "institution_name",
            "qualification",
            "passing_year",
            "registration_number",
        ]
    if category == "employment":
        return [
            "candidate_name",
            "company_name",
            "designation",
            "start_date",
            "end_date",
        ]
    return ["candidate_name"]


def _deterministic_extract(category: str, document_type: str, text: str) -> tuple[dict[str, Any], dict[str, float]]:
    payload: dict[str, Any] = {}
    confidences: dict[str, float] = {}

    if document_type == "pan_card":
        name = _extract_labeled_value(text, ["name", "candidate name", "holder name"])
        pan_match = _PAN_RE.search(text)
        dob = _extract_labeled_value(text, ["date of birth", "dob"])
        if not dob:
            date_match = _DATE_RE.search(text)
            dob = date_match.group(1) if date_match else None
        payload = {
            "name": name,
            "pan_number": pan_match.group(1).upper() if pan_match else None,
            "date_of_birth": dob,
        }
    elif document_type == "aadhaar_card":
        name = _extract_labeled_value(text, ["name", "candidate name"])
        aadhaar_match = _AADHAAR_RE.search(text)
        address = _extract_labeled_value(text, ["address", "current address"])
        dob = _extract_labeled_value(text, ["date of birth", "dob"])
        yob = _extract_labeled_value(text, ["year of birth", "yob"])
        if not dob:
            date_match = _DATE_RE.search(text)
            dob = date_match.group(1) if date_match else None
        if not yob and dob:
            ym = _YEAR_RE.search(dob)
            yob = ym.group(1) if ym else None
        payload = {
            "name": name,
            "aadhaar_number": re.sub(r"[\s-]", "", aadhaar_match.group(1)) if aadhaar_match else None,
            "address": address,
            "date_of_birth": dob,
            "year_of_birth": yob,
        }
    elif category == "education":
        passing_year = _extract_labeled_value(text, ["passing year", "year of passing", "year"])
        if not passing_year:
            ym = _YEAR_RE.search(text)
            passing_year = ym.group(1) if ym else None
        payload = {
            "candidate_name": _extract_labeled_value(text, ["candidate name", "student name", "name"]),
            "institution_name": _extract_labeled_value(text, ["institution", "institution name", "university", "board", "college"]),
            "qualification": _extract_labeled_value(text, ["qualification", "degree", "course", "examination"]),
            "passing_year": passing_year,
            "registration_number": _extract_labeled_value(
                text, ["registration number", "reg no", "roll number", "certificate number"]
            ),
        }
    elif category == "employment":
        payload = {
            "candidate_name": _extract_labeled_value(text, ["candidate name", "employee name", "name"]),
            "company_name": _extract_labeled_value(text, ["company", "company name", "employer", "organization"]),
            "designation": _extract_labeled_value(text, ["designation", "role", "job title", "position"]),
            "start_date": _extract_labeled_value(text, ["start date", "date of joining", "from"]),
            "end_date": _extract_labeled_value(text, ["end date", "last working day", "to", "relieving date"]),
        }

    for key, val in payload.items():
        confidences[key] = 0.88 if val is not None else 0.0
    return payload, confidences


class InformationExtractionAgent:
    """Extracts structured fields from OCR text using LLM (when configured) or deterministic rules."""

    def __init__(self, llm_gateway: LLMGateway | None = None) -> None:
        self.llm = llm_gateway or LLMGateway()

    def run(self, data: ExtractionInput) -> ExtractionOutput:
        expected_fields = _schema_fields_for(data.category, data.document_type)
        if self.llm.is_configured() and data.ocr_text.strip():
            instruction = (
                f"Extract fields for document_type '{data.document_type}' (category '{data.category}'). "
                f"Return JSON with keys: fields (object with keys {expected_fields}, null when absent), "
                "field_confidences (object mapping each key to float 0.0-1.0)."
            )
            parsed, model_name = self.llm.complete_json(
                task_instruction=instruction,
                untrusted_document_text=data.ocr_text,
            )
            if parsed and isinstance(parsed.get("fields"), dict):
                raw_fields = parsed["fields"]
                raw_confs = parsed.get("field_confidences") if isinstance(parsed.get("field_confidences"), dict) else {}
                structured = {k: raw_fields.get(k) for k in expected_fields}
                confs = {
                    k: max(0.0, min(1.0, float(raw_confs.get(k, 0.8 if structured[k] is not None else 0.0))))
                    for k in expected_fields
                }
                non_null_confs = [confs[k] for k in expected_fields if structured[k] is not None]
                overall = round(sum(non_null_confs) / len(non_null_confs), 4) if non_null_confs else 0.0
                return ExtractionOutput(
                    detected_document_type=data.document_type,
                    structured_payload=structured,
                    field_confidences=confs,
                    overall_confidence=overall,
                    extraction_model=model_name,
                )

        structured, confs = _deterministic_extract(data.category, data.document_type, data.ocr_text)
        if not expected_fields:
            expected_fields = list(structured.keys())
        non_zero = [confs[k] for k in structured if structured[k] is not None]
        overall = round(sum(non_zero) / len(non_zero), 4) if non_zero else 0.0
        return ExtractionOutput(
            detected_document_type=data.document_type,
            structured_payload=structured,
            field_confidences=confs,
            overall_confidence=overall,
            extraction_model="deterministic-local-parser",
        )
