"""Kya koi bahar wala galat PIN daal kar owner ko lock kar sakta hai? Temp DB, network nahi."""
import os, tempfile
os.environ |= {"DB_PATH": tempfile.mkdtemp() + "/a.db", "LIVE_TRADING": "false", "AUTH_PIN": "242425"}
from fastapi.testclient import TestClient
from app.api.routes import auth
from app.main import create_app
auth._client = lambda request: request.headers["x-forwarded-for"]  # Docker mein uvicorn '*' par bharosa karta hai: header hi client hai
with TestClient(create_app()) as c:
    for n in range(30):
        c.post("/api/auth/login", json={"pin": "000000"}, headers={"x-forwarded-for": f"9.9.9.{n}"})
    r = c.post("/api/auth/login", json={"pin": "242425"}, headers={"x-forwarded-for": "1.1.1.1"})
    print("owner, sahi PIN, naya IP ->", r.status_code, r.json())
