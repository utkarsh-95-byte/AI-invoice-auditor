"""File and string hashing utilities."""

import hashlib
from typing import Union


def calculate_sha256(data: Union[bytes, str]) -> str:
    """Calculate SHA-256 hash of byte data or string."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def calculate_file_checksum(file_path: str) -> str:
    """Calculate SHA-256 hash of a file on disk."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()
