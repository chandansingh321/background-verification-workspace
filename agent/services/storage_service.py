"""Encrypted object storage abstraction (local disk for dev, S3-compatible for cloud)."""

from abc import ABC, abstractmethod
import os
from pathlib import Path

from agent.core.config import get_settings
from agent.core.exceptions import AppError, NotFoundError
from agent.core.security import decrypt_bytes, encrypt_bytes


class ObjectStorageBackend(ABC):
    """Abstract interface for encrypted private document storage."""

    backend_name: str

    @abstractmethod
    def put_object(self, key: str, data: bytes, *, content_type: str) -> str:
        """Encrypt and persist bytes under key, returning the storage URI/path."""

    @abstractmethod
    def get_object(self, key: str) -> bytes:
        """Retrieve and decrypt bytes for key."""

    @abstractmethod
    def delete_object(self, key: str) -> None:
        """Delete stored object if present."""


class LocalEncryptedStorage(ObjectStorageBackend):
    """Stores Fernet-encrypted blobs under the configured local storage directory."""

    backend_name = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, key: str) -> Path:
        clean_key = key.lstrip("/").replace("\\", "/")
        target = (self.base_dir / clean_key).resolve()
        if not target.is_relative_to(self.base_dir):
            raise AppError("Invalid object storage key", status_code=400, error_code="invalid_key")
        return target

    def put_object(self, key: str, data: bytes, *, content_type: str) -> str:
        target = self._safe_resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        encrypted = encrypt_bytes(data)
        target.write_bytes(encrypted)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        return str(target)

    def get_object(self, key: str) -> bytes:
        target = self._safe_resolve(key)
        if not target.is_file():
            raise NotFoundError("Stored document payload not found")
        return decrypt_bytes(target.read_bytes())

    def delete_object(self, key: str) -> None:
        target = self._safe_resolve(key)
        if target.is_file():
            target.unlink()


class S3EncryptedStorage(ObjectStorageBackend):
    """S3-compatible private cloud object storage with client-side Fernet encryption."""

    backend_name = "s3"

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.s3_bucket:
            raise AppError(
                "S3 storage backend selected but S3_BUCKET is not configured",
                status_code=500,
                error_code="storage_misconfigured",
            )
        try:
            import boto3  # type: ignore import-not-found
        except ImportError as exc:
            raise AppError(
                "boto3 is required when STORAGE_BACKEND=s3",
                status_code=500,
                error_code="storage_misconfigured",
            ) from exc

        client_kwargs: dict[str, object] = {}
        if settings.s3_region:
            client_kwargs["region_name"] = settings.s3_region
        if settings.s3_endpoint_url:
            client_kwargs["endpoint_url"] = settings.s3_endpoint_url
        if settings.s3_access_key_id and settings.s3_secret_access_key:
            client_kwargs["aws_access_key_id"] = settings.s3_access_key_id
            client_kwargs["aws_secret_access_key"] = settings.s3_secret_access_key

        self.bucket = settings.s3_bucket
        self.prefix = settings.s3_prefix.strip("/")
        self.client = boto3.client("s3", **client_kwargs)

    def _full_key(self, key: str) -> str:
        clean = key.lstrip("/")
        return f"{self.prefix}/{clean}" if self.prefix else clean

    def put_object(self, key: str, data: bytes, *, content_type: str) -> str:
        full_key = self._full_key(key)
        encrypted = encrypt_bytes(data)
        self.client.put_object(
            Bucket=self.bucket,
            Key=full_key,
            Body=encrypted,
            ContentType="application/octet-stream",
            Metadata={"original_content_type": content_type},
            ServerSideEncryption="AES256",
        )
        return f"s3://{self.bucket}/{full_key}"

    def get_object(self, key: str) -> bytes:
        full_key = self._full_key(key)
        response = self.client.get_object(Bucket=self.bucket, Key=full_key)
        return decrypt_bytes(response["Body"].read())

    def delete_object(self, key: str) -> None:
        full_key = self._full_key(key)
        self.client.delete_object(Bucket=self.bucket, Key=full_key)


def get_storage_backend() -> ObjectStorageBackend:
    """Return the configured private object storage backend."""
    settings = get_settings()
    if settings.storage_backend.lower() == "s3":
        return S3EncryptedStorage()
    return LocalEncryptedStorage(settings.storage_path)
