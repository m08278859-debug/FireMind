"""Short-lived upload staging primitive; no public upload endpoint is enabled."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable, Iterator
import os


DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@contextmanager
def temporary_upload(
    chunks: Iterable[bytes],
    *,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    suffix: str = ".upload",
) -> Iterator[Path]:
    """Write bounded chunks to a private temp directory and always remove it.

    This is only a staging primitive. It does not make file parsing safe and
    must not be exposed as an upload endpoint until each supported format has
    a sandboxed processor, content-type validation, malware controls and tests.
    """
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    if not suffix.startswith(".") or len(suffix) > 16 or "/" in suffix or "\\" in suffix:
        raise ValueError("invalid temporary suffix")

    with TemporaryDirectory(prefix="firemind-upload-") as directory:
        path = Path(directory) / ("payload" + suffix)
        total = 0
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            fd = os.open(path, flags, 0o600)
            with os.fdopen(fd, "wb") as target:
                for chunk in chunks:
                    if not isinstance(chunk, bytes):
                        raise TypeError("upload chunks must be bytes")
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("upload exceeds configured size limit")
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            yield path
        finally:
            # TemporaryDirectory recursively removes the staging directory
            # even if parsing, inference or the caller raises an exception.
            pass
