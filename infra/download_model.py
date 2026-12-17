#!/usr/bin/env python3
"""Download the Fire 1 GGUF into a Docker volume, with retries and validation."""

from __future__ import annotations

import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MODEL_URL = os.environ.get("MODEL_URL", "").strip()
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()
TARGET = Path("/models/fire-1.gguf")
TEMP = TARGET.with_suffix(".gguf.part")
MIN_BYTES = 100 * 1024 * 1024
MAX_ATTEMPTS = 5


def main() -> int:
    if not MODEL_URL.startswith("https://huggingface.co/"):
        print("MODEL_URL must be an HTTPS URL hosted on huggingface.co", file=sys.stderr)
        return 2

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    if TARGET.exists() and TARGET.stat().st_size >= MIN_BYTES:
        print(f"Model already present ({TARGET.stat().st_size:,} bytes).")
        return 0

    headers = {"User-Agent": "FireMind-model-bootstrap/0.1"}
    if HF_TOKEN:
        headers["Authorization"] = f"Bearer {HF_TOKEN}"

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            print(f"Downloading Fire 1 model (attempt {attempt}/{MAX_ATTEMPTS})...")
            request = urllib.request.Request(MODEL_URL, headers=headers)
            with urllib.request.urlopen(request, timeout=90) as response, TEMP.open("wb") as output:
                shutil.copyfileobj(response, output, length=1024 * 1024)

            size = TEMP.stat().st_size
            if size < MIN_BYTES:
                preview = TEMP.read_bytes()[:500].decode("utf-8", errors="replace")
                raise RuntimeError(
                    f"Downloaded file is only {size:,} bytes; expected a GGUF model. "
                    f"Response preview: {preview!r}"
                )

            os.replace(TEMP, TARGET)
            print(f"Model saved to {TARGET} ({size:,} bytes).")
            return 0

        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
            TEMP.unlink(missing_ok=True)
            print(f"Download failed: {exc}", file=sys.stderr)
            if attempt < MAX_ATTEMPTS:
                delay = min(10 * attempt, 60)
                print(f"Retrying in {delay} seconds...")
                time.sleep(delay)

    print(
        "Could not download the model. Confirm that the Hugging Face repository is public "
        "or provide HF_TOKEN in the server's private .env file.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
