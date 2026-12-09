import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import main
from app.rate_limit import register_rate_limit


def test_auth_endpoints_are_rate_limited():
    app = FastAPI()
    register_rate_limit(app)

    @app.post("/api/auth/login")
    def login():
        return {"ok": True}

    with TestClient(app) as client:
        responses = [client.post("/api/auth/login") for _ in range(9)]
    assert all(response.status_code == 200 for response in responses[:8])
    assert responses[8].status_code == 429
    assert responses[8].headers["Retry-After"]


def test_report_creation_is_rate_limited_to_protect_provider_quotas():
    app = FastAPI()
    register_rate_limit(app)

    @app.post("/api/items")
    def create_report():
        return {"ok": True}

    with TestClient(app) as client:
        responses = [client.post("/api/items") for _ in range(21)]
    assert all(response.status_code == 200 for response in responses[:20])
    assert responses[20].status_code == 429


def test_rls_context_marks_server_verified_request_claims(monkeypatch):
    class FakeSession:
        bind = type("Bind", (), {"dialect": type("Dialect", (), {"name": "postgresql"})()})()

        def __init__(self):
            self.calls = []

        def execute(self, statement, params=None):
            self.calls.append((str(statement), params))

    db = FakeSession()
    user = {"id": "owner-123", "email": "owner@example.test", "app_metadata": {}}
    monkeypatch.setattr(main, "SUPABASE_RLS_ENABLED", True)
    main.set_rls_context(db, user)

    claims = json.loads(db.calls[2][1]["claims"])
    assert claims["sub"] == user["id"]
    assert claims["email"] == user["email"]
    assert claims["casefile_internal"] is True
    assert claims["role"] == "authenticated"
