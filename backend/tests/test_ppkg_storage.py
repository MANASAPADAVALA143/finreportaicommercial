"""PPKG storage selection, with a fake Supabase bucket (no network, no database)."""

import pytest
from fastapi import HTTPException

from app.ppkg import storage


class Missing(Exception):
    status = 404


class Bucket:
    def __init__(self):
        self.files = {}

    def upload(self, key, content, options):
        assert options["upsert"] == "false"
        self.files[key] = content

    def download(self, key):
        if key == "boom":
            raise RuntimeError("storage is down")
        if key not in self.files:
            raise Missing("Object not found")
        return self.files[key]


@pytest.fixture
def bucket(monkeypatch):
    fake = Bucket()
    names = []
    client = type("Client", (), {})()
    client.storage = type("S", (), {"from_": lambda self, n: names.append(n) or fake})()
    monkeypatch.setattr(storage, "get_supabase", lambda: client)
    monkeypatch.setenv("PPKG_STORAGE_BACKEND", "supabase")
    yield fake
    assert set(names) <= {"ppkg-nav"}


def test_supabase_round_trip_and_errors(bucket):
    storage.nav_document_storage.save("ws/a.xlsx", b"data")
    assert storage.nav_document_storage.read("ws/a.xlsx") == b"data"
    with pytest.raises(FileNotFoundError):
        storage.nav_document_storage.read("ws/missing.xlsx")
    with pytest.raises(RuntimeError):
        storage.nav_document_storage.read("boom")


@pytest.mark.parametrize("name,value", [("RENDER", "true"), ("ENVIRONMENT", "production")])
def test_hosted_server_refuses_local_disk(monkeypatch, tmp_path, name, value):
    monkeypatch.delenv("PPKG_STORAGE_BACKEND", raising=False)
    monkeypatch.setenv("PPKG_STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv(name, value)
    with pytest.raises(HTTPException) as error:
        storage.nav_document_storage.save("ws/a.xlsx", b"data")
    assert error.value.status_code == 503
    assert not list(tmp_path.iterdir())
