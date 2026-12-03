"""Authorized identity, PAN, and Aadhaar verification providers."""

from typing import Any

from agent.core.config import get_settings
from agent.core.enums import VerificationCategory
from agent.core.security import decrypt_bytes
from agent.integrations.base import HTTPVerificationProvider, ProviderVerificationRequest


class IdentityVerificationProvider(HTTPVerificationProvider):
    """General authorized identity verification provider."""

    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(
            category=VerificationCategory.IDENTITY.value,
            check_type="identity_verification",
            provider_name=settings.identity_verification_provider,
            api_url=settings.identity_verification_api_url,
            api_key=settings.identity_verification_api_key,
            timeout_seconds=settings.verification_timeout_seconds,
            max_retries=settings.verification_max_retries,
        )


class PANVerificationProvider(HTTPVerificationProvider):
    """Authorized PAN verification provider adapter."""

    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(
            category=VerificationCategory.IDENTITY.value,
            check_type="pan_verification",
            provider_name=settings.pan_verification_provider,
            api_url=settings.pan_verification_api_url,
            api_key=settings.pan_verification_api_key,
            timeout_seconds=settings.verification_timeout_seconds,
            max_retries=settings.verification_max_retries,
        )

    def build_provider_payload(self, req: ProviderVerificationRequest) -> dict[str, Any]:
        payload = super().build_provider_payload(req)
        encrypted_pan = req.extracted_fields.get("_pan_encrypted")
        if isinstance(encrypted_pan, str) and encrypted_pan:
            payload["pan_number"] = decrypt_bytes(encrypted_pan.encode("utf-8")).decode("utf-8")
        return payload


class AadhaarVerificationProvider(HTTPVerificationProvider):
    """Authorized Aadhaar verification provider adapter (API-based, consent-gated)."""

    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(
            category=VerificationCategory.IDENTITY.value,
            check_type="aadhaar_verification",
            provider_name=settings.aadhaar_verification_provider,
            api_url=settings.aadhaar_verification_api_url,
            api_key=settings.aadhaar_verification_api_key,
            timeout_seconds=settings.verification_timeout_seconds,
            max_retries=settings.verification_max_retries,
        )

    def build_provider_payload(self, req: ProviderVerificationRequest) -> dict[str, Any]:
        payload = super().build_provider_payload(req)
        encrypted_aadhaar = req.extracted_fields.get("_aadhaar_encrypted")
        if isinstance(encrypted_aadhaar, str) and encrypted_aadhaar:
            payload["aadhaar_number"] = decrypt_bytes(
                encrypted_aadhaar.encode("utf-8")
            ).decode("utf-8")
        return payload
