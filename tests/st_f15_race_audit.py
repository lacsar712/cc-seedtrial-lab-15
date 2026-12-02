"""seedtrial-15 争用失败测：两路抢「审计发证互斥」，败阵占正式栏须红。

并发段（另起，不进取舍册正文）：占位键「审计发证互斥」。
未持锁方仅记审计争用痕，正式证位禁写；持锁方证痕同事务落库。
"""
import db as dbmod

MUTEX = "审计发证互斥"


def _plant_second_dispatcher():
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users(username,password_hash,display_name,role) VALUES (?,?,?,?)",
            ("dispatcher_b", dbmod.sha_password("seedtrial"), "审定调度员乙", "dispatcher"),
        )
        conn.commit()


def _login(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "seedtrial"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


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


def _formal_rows():
    with dbmod.connect() as conn:
        return conn.execute("SELECT * FROM certificates WHERE cert_kind='formal'").fetchall()


def test_loser_of_mutex_writes_contention_trace_only(client, auth):
    _plant_second_dispatcher()
    auth_b = _login(client, "dispatcher_b")
    season_id, variety_id = _seal_rice_dus(client, auth)
    # 乙方先占位「审计发证互斥」
    r = client.post("/api/locks/acquire", headers=auth_b, json={"lock_key": MUTEX, "ttl_seconds": 300})
    assert r.status_code == 200
    # 甲方发证：未持锁 ⇒ 败阵，占正式栏须红（禁写），仅记审计争用痕
    r = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season_id, "variety_id": variety_id, "conclusion": "审定通过"},
    )
    assert r.status_code == 409
    assert _formal_rows() == []
    logs = client.get("/api/audit/logs", headers=auth, params={"action": "争用失败"}).json()["items"]
    assert any(MUTEX in row["target"] for row in logs)


def test_mutex_winner_lands_cert_and_trace_in_one_tx(client, auth):
    _plant_second_dispatcher()
    auth_b = _login(client, "dispatcher_b")
    season_id, variety_id = _seal_rice_dus(client, auth)
    # 甲方在空占位时发证 ⇒ 自持互斥，证痕同事务落库
    r = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season_id, "variety_id": variety_id, "conclusion": "审定通过"},
    )
    assert r.status_code == 200
    cert_no = r.json()["cert_no"]
    # 乙方随后抢 ⇒ 占位已被甲方持有，败阵 409，正式证册不增，仅记争用痕
    r2 = client.post(
        "/api/certificates/post_formal",
        headers=auth_b,
        json={"season_id": season_id, "variety_id": variety_id, "conclusion": "抢写第二证"},
    )
    assert r2.status_code == 409
    rows = _formal_rows()
    assert len(rows) == 1 and rows[0]["cert_no"] == cert_no
    issued = client.get("/api/audit/logs", headers=auth, params={"action": "正式审定发证"}).json()["items"]
    assert any(row["target"] == cert_no for row in issued)
    fight = client.get("/api/audit/logs", headers=auth, params={"action": "争用失败"}).json()["items"]
    assert any(MUTEX in row["target"] for row in fight)
