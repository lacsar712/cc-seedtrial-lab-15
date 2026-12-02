"""seedtrial-15 失败测甲：审计落痕失败 ⇒ 正式证同事务回滚，正式证册零落笔。

主链路「审计失败正式证同事务回滚」。甲路径：审计落痕与正式证插入同事务提交，
审计落空则两边同败、正式证册零落笔；禁止先证后痕，禁止裸 500 了事。
"""
import app as appmod
import db as dbmod
from fastapi.testclient import TestClient


def _seal_rice_dus(client, auth):
    seasons = client.get("/api/trials/seasons", headers=auth).json()["items"]
    season = [s for s in seasons if s["code"] == "SQ-2025A"][0]
    vars_ = client.get("/api/trials/varieties", headers=auth).json()["items"]
    rice = [v for v in vars_ if v["code"] == "VN-RY-01"][0]
    up = client.post(
        "/api/dus/reviews",
        headers=auth,
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "specificity": 0.9,
            "uniformity": 0.88,
            "stability": 0.82,
        },
    )
    assert up.status_code == 200
    seal = client.post(f"/api/dus/{up.json()['id']}/seal", headers=auth)
    assert seal.status_code == 200
    return season["id"], rice["id"]


def _formal_count():
    with dbmod.connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM certificates WHERE cert_kind='formal'"
        ).fetchone()["c"]


def test_audit_failure_rolls_back_formal_cert(client, auth):
    season_id, variety_id = _seal_rice_dus(client, auth)
    before = _formal_count()
    # 故障注入：审计写口不可用（审计表失踪）。发证边界必须同滚，禁止正式证册留行。
    with dbmod.connect() as conn:
        conn.execute("DROP TABLE audit_logs")
        conn.commit()
    probe = TestClient(appmod.app, raise_server_exceptions=False)
    r = probe.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season_id, "variety_id": variety_id, "conclusion": "审定通过"},
    )
    assert r.status_code == 500
    assert "审计" in r.text  # 须为门控回滚错误（含「审计」字样），禁止裸 500
    assert _formal_count() == before  # 审计落空 ⇒ 正式证册零落笔
