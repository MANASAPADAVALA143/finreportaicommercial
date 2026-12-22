"""File storage for NAV uploads and generated workbooks (ported from PPKG).

Local disk only. That is enough for development, but not for Render, whose disk is not
kept across deploys — a Supabase Storage implementation is required before production.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path


class LocalFileStorage:
    @property
    def root(self) -> Path:
        return Path(os.getenv("PPKG_STORAGE_DIR", "./storage/ppkg"))

    def save(self, key: str, content: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def read(self, key: str) -> bytes:
        return (self.root / key).read_bytes()


def make_storage_key(workspace_id: str, category: str, original_filename: str) -> str:
    """Namespaced by workspace; nothing from the user's filename but its extension."""
    suffix = Path(original_filename).suffix.lower()
    if suffix not in (".xlsx", ".xlsm"):
        suffix = ".bin"
    return f"{workspace_id}/{category.lower()}/{uuid.uuid4()}{suffix}"


nav_document_storage = LocalFileStorage()
