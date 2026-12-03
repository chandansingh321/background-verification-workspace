"""Base verification provider interfaces, HTTP retry client, and strict evidence contracts."""

from abc import ABC, abstractmethod
from datetime import datetime
import time
from typing import Any
import uuid

import httpx
from pydantic import BaseModel, Field

from agent.core.enums import VerificationStatus
from agent.core.logging import configure_logging, sanitize_mapping
from agent.database.base import utc_now

logger = configure_logging()


class ProviderVerificationRequest(BaseModel):
    """Validated input passed to an external verification provider."""

    verification_request_id: uuid.UUID
    candidate_id: uuid.UUID
    document_id: uuid.UUID | None = None
    category: str
    check_type: str
    consent_given: bool
    candidate_profile: dict[str, Any] = Field(default_factory=dict)
    extracted_fields: dict[str, Any] = Field(default_factory=dict)


class ProviderVerificationResponse(BaseModel):
    """Structured output returned by a verification provider."""

    status: VerificationStatus
    provider_name: str
    is_authoritative: bool = False
    reference_id: str | None = None
    verified_fields: dict[str, Any] = Field(default_factory=dict)
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
    confidence_score: float | None = None
    attempt_count: int = 1
    error_message: str | None = None
    checked_at: datetime = Field(default_factory=utc_now)


class VerificationProvider(ABC):
    """Abstract interface for authorized background verification providers."""

    category: str
    check_type: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True only when an authorized provider endpoint and credentials are set."""

    @abstractmethod
    def verify(self, req: ProviderVerificationRequest) -> ProviderVerificationResponse:
        """Execute verification against an authorized provider or return PENDING_VERIFICATION."""


class HTTPVerificationProvider(VerificationProvider):
    """Reusable HTTP provider adapter with timeout, retry, validation, and safe fallbacks."""

    def __init__(
        self,
        *,
        category: str,
        check_type: str,
        provider_name: str,
        api_url: str,
        api_key: str,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ) -> None:
        self.category = category
        self.check_type = check_type
        self._provider_name = provider_name.strip()
        self._api_url = api_url.strip()
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries

    def is_configured(self) -> bool:
        return bool(self._provider_name and self._api_url and self._api_key)

    def build_provider_payload(self, req: ProviderVerificationRequest) -> dict[str, Any]:
        """Construct provider API payload (subclasses may decrypt specific identifiers)."""
        return {
            "verification_request_id": str(req.verification_request_id),
            "check_type": self.check_type,
            "candidate_profile": req.candidate_profile,
            "extracted_fields": {
                k: v for k, v in req.extracted_fields.items() if not str(k).startswith("_")
            },
        }

    def verify(self, req: ProviderVerificationRequest) -> ProviderVerificationResponse:
        if not req.consent_given:
            return ProviderVerificationResponse(
                status=VerificationStatus.UNABLE_TO_VERIFY,
                provider_name=self._provider_name or "unconfigured",
                is_authoritative=False,
                attempt_count=0,
                error_message="Candidate consent is required prior to external verification.",
            )

        if not self.is_configured():
            return ProviderVerificationResponse(
                status=VerificationStatus.PENDING_VERIFICATION,
                provider_name="unconfigured",
                is_authoritative=False,
                attempt_count=0,
                evidence_summary={
                    "reason": "No authorized verification provider configured.",
                    "check_type": self.check_type,
                },
            )

        payload = self.build_provider_payload(req)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        last_error: str | None = None
        attempts = 0
        for attempt in range(self._max_retries + 1):
            attempts = attempt + 1
            try:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    resp = client.post(self._api_url, headers=headers, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                return self._parse_provider_response(data, attempts)
            except httpx.TimeoutException:
                last_error = "Provider request timed out"
            except httpx.HTTPStatusError as exc:
                last_error = f"Provider HTTP error ({exc.response.status_code})"
            except Exception as exc:
                last_error = f"Provider integration error ({type(exc).__name__})"

            logger.warning(
                "Verification provider %s check %s attempt %d failed: %s",
                self._provider_name,
                self.check_type,
                attempts,
                last_error,
            )
            if attempt < self._max_retries:
                time.sleep(0.25 * attempts)

        return ProviderVerificationResponse(
            status=VerificationStatus.UNABLE_TO_VERIFY,
            provider_name=self._provider_name,
            is_authoritative=False,
            attempt_count=attempts,
            error_message=last_error or "Verification provider unavailable",
            evidence_summary={"error": last_error},
        )

    def _parse_provider_response(
        self, data: Any, attempts: int
    ) -> ProviderVerificationResponse:
        if not isinstance(data, dict):
            return ProviderVerificationResponse(
                status=VerificationStatus.UNABLE_TO_VERIFY,
                provider_name=self._provider_name,
                is_authoritative=False,
                attempt_count=attempts,
                error_message="Invalid non-JSON-object response from verification provider",
            )

        raw_status = str(data.get("status", "")).upper()
        try:
            parsed_status = VerificationStatus(raw_status)
        except ValueError:
            parsed_status = (
                VerificationStatus.VERIFIED
                if data.get("verified") is True
                else VerificationStatus.UNABLE_TO_VERIFY
            )

        verified_fields = data.get("verified_fields")
        if not isinstance(verified_fields, dict):
            verified_fields = {}

        evidence = data.get("evidence")
        if not isinstance(evidence, dict):
            evidence = {"raw_status": parsed_status.value}

        return ProviderVerificationResponse(
            status=parsed_status,
            provider_name=self._provider_name,
            is_authoritative=parsed_status
            in {VerificationStatus.VERIFIED, VerificationStatus.DISCREPANCY_FOUND},
            reference_id=str(data["reference_id"]) if data.get("reference_id") else None,
            verified_fields=sanitize_mapping(verified_fields),
            evidence_summary=sanitize_mapping(evidence),
            confidence_score=float(data["confidence_score"])
            if data.get("confidence_score") is not None
            else None,
            attempt_count=attempts,
        )
