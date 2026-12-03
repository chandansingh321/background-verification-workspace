"""Authorized employment history verification provider."""

from agent.core.config import get_settings
from agent.core.enums import VerificationCategory
from agent.integrations.base import HTTPVerificationProvider


class EmploymentVerificationProvider(HTTPVerificationProvider):
    """Authorized employer / employment verification adapter."""

    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(
            category=VerificationCategory.EMPLOYMENT.value,
            check_type="employment_verification",
            provider_name=settings.employment_verification_provider,
            api_url=settings.employment_verification_api_url,
            api_key=settings.employment_verification_api_key,
            timeout_seconds=settings.verification_timeout_seconds,
            max_retries=settings.verification_max_retries,
        )
