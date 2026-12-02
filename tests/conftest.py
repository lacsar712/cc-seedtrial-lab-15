import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

os.environ["SEEDTRIAL_DB"] = str(ROOT / "data" / "test_seedtrial.db")
os.environ["SEEDTRIAL_STATIC"] = str(ROOT / "frontend")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    monkeypatch.setenv("SEEDTRIAL_DB", str(db))
    import db as dbmod
    import app as appmod

    dbmod.DB_PATH = db
    dbmod.init_db(force=True)
    with TestClient(appmod.app) as c:
        yield c


@pytest.fixture()
def token(client):
    r = client.post("/api/auth/login", json={"username": "dispatcher", "password": "seedtrial"})
    assert r.status_code == 200
    return r.json()["token"]


@pytest.fixture()
def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def st_f15_audit_gap(client):
    """夹具「审计空痕正式证已落」：正式证册落 formal 一行，审计册无对应痕（事故复现态）。"""
    import json

    import db as dbmod

    spec = json.loads((ROOT / "fixtures" / "st_f15_audit_gap.json").read_text(encoding="utf-8"))
    plant = spec["plant"]
    with dbmod.connect() as conn:
        season = conn.execute(
            "SELECT id FROM trial_seasons WHERE code=?", (plant["season_code"],)
        ).fetchone()
        variety = conn.execute(
            "SELECT id FROM varieties WHERE code=?", (plant["variety_code"],)
        ).fetchone()
        conn.execute(
            """INSERT INTO certificates(season_id,variety_id,dus_id,cert_no,cert_kind,conclusion,created_at,created_by)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                season["id"],
                variety["id"],
                None,
                plant["cert_no"],
                plant["cert_kind"],
                plant["conclusion"],
                dbmod.now_iso(),
                plant["created_by"],
            ),
        )
        conn.commit()
    return {**plant, "season_id": season["id"], "variety_id": variety["id"]}
