"""Where uploaded files live: a local folder, or any S3-compatible service.

Keys are made of our own ids, never of names that users typed.
"""

import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote
from uuid import UUID, uuid4

from app.core.config import get_settings


class FileMissingError(Exception):
    pass


class Storage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def signed_url(self, key: str, filename: str, content_type: str) -> str | None:
        """A short-lived address the browser can download from, or None if we have to serve the file ourselves."""


def document_key(document_id: UUID) -> str:
    """Another one each time. A changed text is a new file, and the old one is deleted later, perhaps much later."""
    return f"knowledge/{document_id}-{uuid4().hex}"


def attachment_header(filename: str) -> str:
    """Always a download, never shown inline: an uploaded file must not run as a page of our site."""
    return f"attachment; filename*=UTF-8''{quote(filename, safe='')}"


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key leaves the storage folder")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        def write() -> None:
            path = self.path(key)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Write next to the target, then rename: nobody ever sees half a file.
            temporary = path.with_name(f".{path.name}.{uuid4().hex}")
            try:
                temporary.touch(mode=0o600)  # Only our own processes may read what customers upload.
                temporary.write_bytes(data)
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)

        await asyncio.to_thread(write)

    async def get(self, key: str) -> bytes:
        try:
            return await asyncio.to_thread(self.path(key).read_bytes)
        except FileNotFoundError as exc:
            raise FileMissingError(key) from exc

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.path(key).unlink, missing_ok=True)

    async def signed_url(self, key: str, filename: str, content_type: str) -> str | None:
        return None


class S3Storage:
    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        settings = get_settings()
        # Without keys boto3 looks for an instance role, which is the better choice on AWS.
        key_id, secret = settings.s3_access_key_id, settings.s3_secret_access_key
        self.bucket = settings.s3_bucket
        self.client: Any = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=key_id.get_secret_value() if key_id else None,
            aws_secret_access_key=secret.get_secret_value() if secret else None,
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=60,
                # Newer boto3 adds checksums that some S3-compatible services reject.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
        )

    async def get(self, key: str) -> bytes:
        def read() -> bytes:
            try:
                body: bytes = self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            except self.client.exceptions.NoSuchKey as exc:
                raise FileMissingError(key) from exc
            return body

        return await asyncio.to_thread(read)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    async def signed_url(self, key: str, filename: str, content_type: str) -> str | None:
        url: str = await asyncio.to_thread(
            self.client.generate_presigned_url,
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentDisposition": attachment_header(filename),
                "ResponseContentType": content_type,
            },
            ExpiresIn=60,
        )
        return url


@lru_cache
def get_storage() -> Storage:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return S3Storage()
    return LocalStorage(settings.storage_local_path)
