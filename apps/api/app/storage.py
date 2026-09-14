from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

import boto3


class PhotoStorage(Protocol):
    def put(self, key: str, content: bytes, content_type: str) -> None: ...
    def delete(self, key: str) -> None: ...
    def read(self, key: str) -> bytes: ...
    def local_path(self, key: str) -> Path | None: ...
    def signed_url(self, key: str, expires_in: int = 300) -> str | None: ...


class LocalPhotoStorage:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or os.getenv("LOCAL_STORAGE_PATH", "uploads")).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError("invalid storage key")
        return path

    def put(self, key: str, content: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def delete(self, key: str) -> None:
        path = self._path(key)
        path.unlink(missing_ok=True)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def local_path(self, key: str) -> Path | None:
        path = self._path(key)
        return path if path.is_file() else None

    def signed_url(self, key: str, expires_in: int = 300) -> None:
        return None


class S3PhotoStorage:
    def __init__(self) -> None:
        self.bucket = os.environ["STORAGE_BUCKET"]
        self.client = boto3.client(
            "s3",
            endpoint_url=os.getenv("STORAGE_ENDPOINT") or None,
            region_name=os.getenv("STORAGE_REGION", "ap-northeast-2"),
            aws_access_key_id=os.environ["STORAGE_ACCESS_KEY"],
            aws_secret_access_key=os.environ["STORAGE_SECRET_KEY"],
        )

    def put(self, key: str, content: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=content, ContentType=content_type)

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def read(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def local_path(self, key: str) -> None:
        return None

    def signed_url(self, key: str, expires_in: int = 300) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )


def photo_storage() -> PhotoStorage:
    backend = os.getenv("STORAGE_BACKEND", "local").lower()
    if backend == "local":
        return LocalPhotoStorage()
    if backend == "s3":
        return S3PhotoStorage()
    raise RuntimeError(f"unsupported STORAGE_BACKEND: {backend}")
