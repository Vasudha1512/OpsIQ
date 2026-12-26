"""SHA-256 hashing helpers for duplicate document detection."""

import hashlib
from pathlib import Path


def compute_sha256_bytes(data: bytes) -> str:
    """Return lowercase hex SHA-256 digest for raw bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path, chunk_size: int = 65536) -> str:
    """Compute SHA-256 digest of a file without loading it fully into memory."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()
