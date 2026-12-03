"""CLI utilities for secure admin bootstrapping and data retention cleanup."""

import argparse

from agent.core.enums import UserRole
from agent.core.security import hash_password
from agent.database.base import utc_now
from agent.database.session import SessionLocal
from agent.models.candidate import CandidateDocument
from agent.models.user import User
from agent.services.audit_service import record_audit_log
from agent.services.storage_service import get_storage_backend


def create_admin(email: str, password: str, full_name: str) -> None:
    """Create or promote an authorized administrator user."""
    db = SessionLocal()
    try:
        normalized = email.strip().lower()
        existing = db.query(User).filter(User.email == normalized).first()
        if existing is not None:
            existing.role = UserRole.ADMIN.value
            existing.is_active = True
            existing.password_hash = hash_password(password)
            user = existing
        else:
            user = User(
                email=normalized,
                password_hash=hash_password(password),
                full_name=full_name.strip(),
                role=UserRole.ADMIN.value,
                is_active=True,
            )
            db.add(user)
            db.flush()
        record_audit_log(
            db,
            action="admin.provisioned",
            resource_type="user",
            resource_id=str(user.id),
            actor_user_id=user.id,
            details={"role": UserRole.ADMIN.value},
            commit=True,
        )
        print(f"Admin account ready: {user.email} ({user.id})")
    finally:
        db.close()


def purge_expired_documents() -> int:
    """Delete encrypted document blobs whose retention window has expired."""
    db = SessionLocal()
    storage = get_storage_backend()
    now = utc_now()
    purged = 0
    try:
        expired = (
            db.query(CandidateDocument)
            .filter(
                CandidateDocument.deleted_at.is_(None),
                CandidateDocument.retention_until.is_not(None),
                CandidateDocument.retention_until < now,
            )
            .all()
        )
        for doc in expired:
            storage.delete_object(doc.object_key or doc.stored_filename)
            doc.deleted_at = now
            record_audit_log(
                db,
                action="document.retention_purged",
                resource_type="candidate_document",
                resource_id=str(doc.id),
                candidate_id=doc.candidate_id,
            )
            purged += 1
        db.commit()
        print(f"Purged {purged} expired document(s)")
        return purged
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="BGV Platform Administration CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    admin_cmd = sub.add_parser("create-admin", help="Create or update an admin user")
    admin_cmd.add_argument("--email", required=True)
    admin_cmd.add_argument("--password", required=True)
    admin_cmd.add_argument("--full-name", required=True)

    sub.add_parser("purge-expired", help="Delete documents past retention_until")

    args = parser.parse_args()
    if args.command == "create-admin":
        create_admin(args.email, args.password, args.full_name)
    elif args.command == "purge-expired":
        purge_expired_documents()


if __name__ == "__main__":
    main()
