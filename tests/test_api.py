"""API tests. Run with: python -m pytest -q  (needs requirements.txt installed)."""
import pytest
from fastapi.testclient import TestClient

from app import db, main

H = {"X-Client-Id": "client-aaaa-1111"}
OTHER = {"X-Client-Id": "client-bbbb-2222"}
NOTE = "Patient Lakshmi, 24 years, pregnant 34 weeks. BP 150/100, headache and blurry vision. Hb 9.5"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(main, "RATE_LIMIT", 1000)
    monkeypatch.setattr(main.llm, "enabled", lambda: False)
    main._hits.clear()
    with TestClient(main.app) as c:
        yield c


def test_status_and_ui_served(client):
    s = client.get("/api/status").json()
    assert s["ok"] and s["ai_enabled"] is False
    page = client.get("/")
    assert page.status_code == 200 and "ZeroDay" in page.text
    assert client.get("/app.js").status_code == 200 and client.get("/style.css").status_code == 200


def test_parse_flags_and_saves(client):
    r = client.post("/api/parse", json={"transcript": NOTE, "language": "en-IN"}, headers=H).json()
    assert r["id"] and r["record"]["risk_level"] == "urgent"
    assert any("LLM key not set" in w for w in r["warnings"])
    assert client.get("/api/records", headers=H).json()[0]["id"] == r["id"]


def test_records_are_private_per_browser(client):
    rid = client.post("/api/parse", json={"transcript": NOTE}, headers=H).json()["id"]
    assert client.get("/api/records", headers=OTHER).json() == []
    assert client.get(f"/api/records/{rid}", headers=OTHER).status_code == 404
    assert client.get(f"/api/records/{rid}/abdm", headers=OTHER).status_code == 404
    assert client.delete(f"/api/records/{rid}", headers=OTHER).status_code == 404
    assert client.get("/api/records").status_code == 400  # no id header
    assert client.get("/api/records", headers={"X-Client-Id": "bad id!"}).status_code == 400


def test_abdm_and_delete(client):
    rid = client.post("/api/parse", json={"transcript": NOTE}, headers=H).json()["id"]
    b = client.get(f"/api/records/{rid}/abdm", headers=H).json()
    assert b["resourceType"] == "Bundle" and any(e["resource"]["resourceType"] == "Flag" for e in b["entry"])
    assert client.delete(f"/api/records/{rid}", headers=H).json() == {"deleted": rid}
    assert client.get(f"/api/records/{rid}", headers=H).status_code == 404


def test_parse_without_id_is_not_saved(client):
    r = client.post("/api/parse", json={"transcript": NOTE}).json()
    assert r["id"] is None and any("Not saved" in w for w in r["warnings"])
    assert r["record"]["risk_level"] == "urgent"  # still gives the safety result


def test_input_validation(client):
    assert client.post("/api/parse", json={"transcript": "ab"}, headers=H).status_code == 422
    assert client.post("/api/parse", json={"transcript": "x" * 4001}, headers=H).status_code == 422
    assert client.post("/api/parse", json={}, headers=H).status_code == 422


def test_script_in_note_is_stored_as_data_not_executed(client):
    r = client.post("/api/parse", json={"transcript": "<script>alert(1)</script> fever"}, headers=H)
    assert r.status_code == 200 and "<script>" not in r.json()["record"]["summary_en"]


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT", 2)
    main._hits.clear()
    codes = [client.post("/api/parse", json={"transcript": NOTE}, headers=H).status_code for _ in range(4)]
    assert codes == [200, 200, 429, 429]


def test_security_headers(client):
    r = client.get("/api/status")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"


def test_llm_failure_falls_back_to_rules(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(main.llm, "enabled", lambda: True)
    monkeypatch.setattr(main.llm, "extract", boom)
    r = client.post("/api/parse", json={"transcript": NOTE}, headers=H).json()
    assert r["source"] == "rules" and r["record"]["risk_level"] == "urgent"
    assert any("AI extraction failed" in w for w in r["warnings"])
