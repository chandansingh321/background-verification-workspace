"""Authorized academic credential / university verification provider."""

from agent.core.config import get_settings
from agent.core.enums import VerificationCategory
from agent.integrations.base import HTTPVerificationProvider


class EducationVerificationProvider(HTTPVerificationProvider):
    """Authorized academic credential verification adapter."""

    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(
            category=VerificationCategory.EDUCATION.value,
            check_type="education_verification",
            provider_name=settings.education_verification_provider,
            api_url=settings.education_verification_api_url,
            api_key=settings.education_verification_api_key,
            timeout_seconds=settings.verification_timeout_seconds,
            max_retries=settings.verification_max_retries,
        )
