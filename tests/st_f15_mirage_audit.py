"""seedtrial-15 失败测乙：操作审计页空痕、证书页映发证成功（假绿）⇒ 对账读口必须揭穿。

夹具「审计空痕正式证已落」复现事故态。审计服务须提供对账读口，
把「正式证已落而审计无痕」的假绿行摆上台面；正常发证则不得留对账缺口。
"""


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


def test_mirage_formal_cert_without_audit_trace_is_exposed(client, auth, st_f15_audit_gap):
    planted = st_f15_audit_gap["cert_no"]
    # 事故现场一：证书页映发证成功（假绿）
    certs = client.get("/api/certificates", headers=auth).json()["items"]
    hit = [c for c in certs if c["cert_no"] == planted]
    assert hit and hit[0]["cert_kind"] == "formal"
    # 事故现场二：操作审计页空痕
    logs = client.get(
        "/api/audit/logs", headers=auth, params={"action": "正式审定发证"}
    ).json()["items"]
    assert all(row["target"] != planted for row in logs)
    # 要求：审计服务对账读口揭穿假绿，点名「审计空痕正式证已落」
    rec = client.get("/api/audit/reconcile", headers=auth)
    assert rec.status_code == 200
    gaps = rec.json()["gaps"]
    assert any(g["cert_no"] == planted and g["reason"] == "审计空痕正式证已落" for g in gaps)


def test_legit_issuance_leaves_no_reconcile_gap(client, auth):
    season_id, variety_id = _seal_rice_dus(client, auth)
    formal = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season_id, "variety_id": variety_id, "conclusion": "审定通过"},
    )
    assert formal.status_code == 200
    cert_no = formal.json()["cert_no"]
    # 证痕同事务同落库 ⇒ 对账读口不得为该股证号报缺口
    rec = client.get("/api/audit/reconcile", headers=auth)
    assert rec.status_code == 200
    assert all(g["cert_no"] != cert_no for g in rec.json()["gaps"])
