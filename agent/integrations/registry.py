"""Provider registry resolving configured verification adapters per category/document type."""

from agent.core.enums import VerificationCategory
from agent.integrations.base import VerificationProvider
from agent.integrations.education.provider import EducationVerificationProvider
from agent.integrations.employment.provider import EmploymentVerificationProvider
from agent.integrations.identity.provider import (
    AadhaarVerificationProvider,
    IdentityVerificationProvider,
    PANVerificationProvider,
)


def get_provider_for_document(category: str, document_type: str) -> VerificationProvider:
    """Resolve the appropriate verification provider interface for a document."""
    if category == VerificationCategory.IDENTITY.value:
        if document_type == "pan_card":
            pan_provider = PANVerificationProvider()
            return pan_provider if pan_provider.is_configured() else (
                IdentityVerificationProvider()
                if IdentityVerificationProvider().is_configured()
                else pan_provider
            )
        if document_type == "aadhaar_card":
            aadhaar_provider = AadhaarVerificationProvider()
            return aadhaar_provider if aadhaar_provider.is_configured() else (
                IdentityVerificationProvider()
                if IdentityVerificationProvider().is_configured()
                else aadhaar_provider
            )
        return IdentityVerificationProvider()
    if category == VerificationCategory.EDUCATION.value:
        return EducationVerificationProvider()
    if category == VerificationCategory.EMPLOYMENT.value:
        return EmploymentVerificationProvider()
    return IdentityVerificationProvider()
