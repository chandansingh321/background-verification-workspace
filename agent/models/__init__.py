"""ORM model exports for Alembic metadata discovery."""

from agent.models.candidate import Candidate, CandidateDocument, ExtractedData
from agent.models.report import AuditLog, BackgroundReport
from agent.models.user import User
from agent.models.verification import (
    Discrepancy,
    VerificationCheck,
    VerificationEvidence,
    VerificationRequest,
    VerificationResult,
)

__all__ = [
    "AuditLog",
    "BackgroundReport",
    "Candidate",
    "CandidateDocument",
    "Discrepancy",
    "ExtractedData",
    "User",
    "VerificationCheck",
    "VerificationEvidence",
    "VerificationRequest",
    "VerificationResult",
]
