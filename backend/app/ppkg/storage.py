"""File storage for NAV uploads, generated workbooks and the reference workbook.

PPKG_STORAGE_BACKEND=supabase keeps files in a private Supabase Storage bucket, which only
the backend reads (service role). The default is local disk, for development: Render's disk
is not kept across deploys, so a hosted server refuses to write to it.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from fastapi import HTTPException

from app.core.supabase import get_supabase

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def uses_supabase() -> bool:
    return os.getenv("PPKG_STORAGE_BACKEND", "local").strip().lower() == "supabase"


def _hosted() -> bool:
    return bool(os.getenv("RENDER")) or os.getenv("ENVIRONMENT", "").strip().lower() == "production"


class NavStorage:
    @property
    def root(self) -> Path:
        return Path(os.getenv("PPKG_STORAGE_DIR", "./storage/ppkg"))

    @property
    def bucket(self):
        return get_supabase().storage.from_(os.getenv("PPKG_STORAGE_BUCKET", "ppkg-nav"))

    def save(self, key: str, content: bytes) -> None:
        if uses_supabase():
            self.bucket.upload(key, content, {"content-type": XLSX, "upsert": "false"})
            return
        if _hosted():
            raise HTTPException(503, "PPKG file storage is not configured (set PPKG_STORAGE_BACKEND=supabase).")
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def read(self, key: str) -> bytes:
        """Raises FileNotFoundError for a missing file; other storage failures propagate."""
        if not uses_supabase():
            return (self.root / key).read_bytes()
        try:
            return self.bucket.download(key)
        except Exception as exc:
            if str(getattr(exc, "status", "")) == "404" or "not found" in str(exc).lower():
                raise FileNotFoundError(key) from exc
            raise


def make_storage_key(workspace_id: str, category: str, original_filename: str) -> str:
    """Namespaced by workspace; nothing from the user's filename but its extension."""
    suffix = Path(original_filename).suffix.lower()
    if suffix not in (".xlsx", ".xlsm"):
        suffix = ".bin"
    return f"{workspace_id}/{category.lower()}/{uuid.uuid4()}{suffix}"


nav_document_storage = NavStorage()
