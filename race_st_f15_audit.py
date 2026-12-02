"""seedtrial-15 并发双请求脚本：两路抢「审计发证互斥」，P6 压迫目标 >110。

自起独立 uvicorn 实例（临时库），甲乙两名调度员 120 路并发抢正式发证。
判胜口径：恰 1 路 200（证痕同事务落库），其余 119 路 409（仅记审计争用痕）；
正式证册恰 1 行，「正式审定发证」痕恰 1 条，「争用失败」痕 119 条。

用法：python3 race_st_f15_audit.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

PORT = 12799
BASE = f"http://127.0.0.1:{PORT}"
PRESSURE = 120  # P6 压迫目标 >110
MUTEX = "审计发证互斥"


def _wait_health(deadline: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < deadline:
        try:
            if httpx.get(f"{BASE}/api/health", timeout=2).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.3)
    raise SystemExit("服务未就绪，压测中止")


def _login(username: str) -> str:
    r = httpx.post(f"{BASE}/api/auth/login", json={"username": username, "password": "seedtrial"}, timeout=10)
    r.raise_for_status()
    return r.json()["token"]


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="st_f15_race_"))
    db_path = tmp / "race.db"
    env = os.environ.copy()
    env["SEEDTRIAL_DB"] = str(db_path)

    import db as dbmod

    dbmod.DB_PATH = db_path
    dbmod.init_db(force=True)
    with dbmod.connect() as conn:  # 预置第二路调度员（两路抢锁）
        conn.execute(
            "INSERT INTO users(username,password_hash,display_name,role) VALUES (?,?,?,?)",
            ("dispatcher_b", dbmod.sha_password("seedtrial"), "审定调度员乙", "dispatcher"),
        )
        conn.commit()

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(BACKEND),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_health()
        tok_a, tok_b = _login("dispatcher"), _login("dispatcher_b")
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        seasons = httpx.get(f"{BASE}/api/trials/seasons", headers=ha, timeout=10).json()["items"]
        season = [s for s in seasons if s["code"] == "SQ-2025A"][0]
        varieties = httpx.get(f"{BASE}/api/trials/varieties", headers=ha, timeout=10).json()["items"]
        rice = [v for v in varieties if v["code"] == "VN-RY-01"][0]
        up = httpx.post(
            f"{BASE}/api/dus/reviews",
            headers=ha,
            json={
                "season_id": season["id"],
                "variety_id": rice["id"],
                "specificity": 0.9,
                "uniformity": 0.88,
                "stability": 0.82,
            },
            timeout=10,
        )
        up.raise_for_status()
        httpx.post(f"{BASE}/api/dus/{up.json()['id']}/seal", headers=ha, timeout=10).raise_for_status()

        body = {"season_id": season["id"], "variety_id": rice["id"], "conclusion": "审定通过"}

        def attempt(i: int) -> int:
            headers = ha if i % 2 == 0 else hb  # 两路抢「审计发证互斥」
            r = httpx.post(f"{BASE}/api/certificates/post_formal", headers=headers, json=body, timeout=30)
            return r.status_code

        with ThreadPoolExecutor(max_workers=24) as ex:
            codes = list(ex.map(attempt, range(PRESSURE)))

        certs = httpx.get(f"{BASE}/api/certificates", headers=ha, timeout=10).json()["items"]
        formal = [c for c in certs if c["cert_kind"] == "formal"]
        logs = httpx.get(f"{BASE}/api/audit/logs", headers=ha, params={"limit": 300}, timeout=10).json()["items"]
        issued = [row for row in logs if row["action"] == "正式审定发证"]
        fights = [row for row in logs if row["action"] == "争用失败" and MUTEX in row["target"]]
        rec = httpx.get(f"{BASE}/api/audit/reconcile", headers=ha, timeout=10).json()

        wins, losses = codes.count(200), codes.count(409)
        print(f"压迫 {PRESSURE} 路（两路抢「{MUTEX}」）: 200={wins} 409={losses} 其它={PRESSURE - wins - losses}")
        print(f"正式证册={len(formal)} 发证痕={len(issued)} 争用痕={len(fights)} 对账缺口={len(rec['gaps'])}")
        ok = (
            wins == 1
            and losses == PRESSURE - 1
            and len(formal) == 1
            and len(issued) == 1
            and len(fights) == PRESSURE - 1
            and rec["gaps"] == []
        )
        print("RACE-PASS" if ok else "RACE-FAIL")
        return 0 if ok else 1
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
