"""Domain enums and configurable document category registry."""

from enum import StrEnum


class UserRole(StrEnum):
    """Authorized user roles for RBAC."""

    CANDIDATE = "candidate"
    ADMIN = "admin"


class DocumentProcessingStatus(StrEnum):
    """Lifecycle statuses for uploaded document processing."""

    DOCUMENT_UPLOADED = "DOCUMENT_UPLOADED"
    PROCESSING = "PROCESSING"
    EXTRACTION_COMPLETED = "EXTRACTION_COMPLETED"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"


class VerificationStatus(StrEnum):
    """Statuses for independent background verification checks."""

    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    VERIFIED = "VERIFIED"
    DISCREPANCY_FOUND = "DISCREPANCY_FOUND"
    UNABLE_TO_VERIFY = "UNABLE_TO_VERIFY"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"


class AdminDecisionStatus(StrEnum):
    """Final administrative review decisions (human-in-the-loop)."""

    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class VerificationCategory(StrEnum):
    """Supported high-level verification categories."""

    IDENTITY = "identity"
    EDUCATION = "education"
    EMPLOYMENT = "employment"


class DiscrepancySeverity(StrEnum):
    """Severity levels for detected discrepancies."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


DEFAULT_DOCUMENT_CATEGORIES: dict[str, list[str]] = {
    VerificationCategory.IDENTITY.value: [
        "aadhaar_card",
        "pan_card",
    ],
    VerificationCategory.EDUCATION.value: [
        "10th_certificate",
        "12th_certificate",
        "graduation_certificate",
        "post_graduation_certificate",
        "other_educational_certificate",
    ],
    VerificationCategory.EMPLOYMENT.value: [
        "experience_letter",
        "relieving_letter",
        "offer_letter",
        "employment_certificate",
        "salary_slip",
    ],
}
