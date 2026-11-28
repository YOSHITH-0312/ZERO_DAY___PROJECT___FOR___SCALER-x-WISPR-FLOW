"""Smoke test for a RUNNING server (docker compose up). Usage: python scripts/smoke_test.py [http://localhost:8000]"""
import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
HDR = {"X-Client-Id": "smoke-test-1234", "Content-Type": "application/json"}
failed = []


def call(method, path, body=None, headers=HDR):
    req = urllib.request.Request(BASE + path, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        return e.code, None


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        failed.append(name)


code, st = call("GET", "/api/status")
check("status endpoint", code == 200 and st and st.get("ok"))
code, page = call("GET", "/", headers={})
check("web page served", code == 200 and "ZeroDay" in page)
code, res = call("POST", "/api/parse", {"transcript": "Patient Lakshmi, 24 years, pregnant 34 weeks. BP 150/100, headache, blurry vision. Hb 9.5", "language": "en-IN"})
check("parse gives urgent red flag", code == 200 and res["record"]["risk_level"] == "urgent")
rid = res and res.get("id")
check("record saved", bool(rid))
code, _ = call("GET", f"/api/records/{rid}/abdm")
check("ABDM export works", code == 200)
code, _ = call("GET", f"/api/records/{rid}", headers={"X-Client-Id": "someone-else-9999"})
check("other browser cannot read it (404)", code == 404)
code, _ = call("POST", "/api/parse", {"transcript": "ab"})
check("too-short note rejected (422)", code == 422)
code, res2 = call("POST", "/api/parse", {"transcript": "Visited house, patient is fine", "save": False})
check("nothing-understood is 'unclear', not green", code == 200 and res2["record"]["risk_level"] == "unclear")
code, _ = call("DELETE", f"/api/records/{rid}")
check("delete works", code == 200)
print("\nAll checks passed." if not failed else f"\n{len(failed)} check(s) failed: {failed}")
sys.exit(1 if failed else 0)
