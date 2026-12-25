from collections.abc import Iterator
from pathlib import Path

import httpx2 as httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.services.storage import FileMissingError, LocalStorage, S3Storage, Storage


@pytest.fixture(scope="module")
def s3_url() -> Iterator[str]:
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(port=0)
    server.start()
    host, port = server.get_host_and_port()
    yield f"http://{host}:{port}"
    server.stop()


async def exercise(storage: Storage) -> None:
    await storage.put("a/b", b"first", "text/plain")
    await storage.put("a/b", b"second", "text/plain")
    assert await storage.get("a/b") == b"second"
    await storage.delete("a/b")
    await storage.delete("a/b")
    with pytest.raises(FileMissingError):
        await storage.get("a/b")


async def test_local(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    await exercise(storage)
    await storage.put("private/file", b"secret", "text/plain")
    assert storage.path("private/file").stat().st_mode & 0o777 == 0o600
    assert await storage.signed_url("a/b", "x", "text/plain") is None
    for key in ("../outside", "/etc/passwd"):
        with pytest.raises(ValueError, match="leaves"):
            await storage.put(key, b"", "text/plain")


async def test_s3_with_a_signed_download_link(s3_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "s3_bucket", "files")
    monkeypatch.setattr(settings, "s3_endpoint_url", s3_url)
    monkeypatch.setattr(settings, "s3_region", "us-east-1")
    monkeypatch.setattr(settings, "s3_access_key_id", SecretStr("test"))
    monkeypatch.setattr(settings, "s3_secret_access_key", SecretStr("test"))
    storage = S3Storage()
    storage.client.create_bucket(Bucket="files")
    await exercise(storage)

    await storage.put("doc", b"%PDF", "application/pdf")
    url = await storage.signed_url("doc", "Отчёт “1”.pdf", "application/pdf")
    assert url is not None
    assert "X-Amz-Expires=60" in url
    async with httpx.AsyncClient() as client:
        response = await client.get(url)
    assert response.content == b"%PDF"
    assert response.headers["content-disposition"].startswith("attachment; filename*=UTF-8''%D0%9E")
