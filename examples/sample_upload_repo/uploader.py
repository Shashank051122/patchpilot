from __future__ import annotations

import os
import re


def build_storage_key(filename: str, user_id: str) -> str:
    """Create a safe storage key for an uploaded file."""
    cleaned = filename.strip()
    if not cleaned:
        raise ValueError("Filename cannot be empty")
    # BUG: Rejects filenames containing spaces instead of sanitizing them!
    if " " in cleaned:
        raise ValueError(f"Invalid filename with spaces: {cleaned}")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(cleaned))
    return f"uploads/{user_id}/{safe_name}"
