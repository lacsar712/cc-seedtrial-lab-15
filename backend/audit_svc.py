"""审计与变更历史；发证链审计写口与对账读口（seedtrial-15 同滚闸）。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Query

from auth import AuthHeader, require_user
from db import connect, write_audit

router = APIRouter(tags=["audit"])

ISSUANCE_ACTION = "正式审定发证"
CONTENTION_ACTION = "争用失败"
GAP_REASON = "审计空痕正式证已落"


class AuditSinkError(RuntimeError):
    """审计写口失败：调用方必须同事务回滚，禁止先提交后补痕。"""


def write_issuance_trace(conn, actor: str, target: str, payload: dict) -> None:
    """审计写口（发证双写）：落痕失败即抛 AuditSinkError，正式证须同事务同滚。"""
    try:
        write_audit(conn, actor, ISSUANCE_ACTION, target, payload)
    except sqlite3.Error as e:
        raise AuditSinkError(f"审计落痕失败: {e}") from e


def write_contention_trace(conn, actor: str, lock_key: str, holder: str) -> None:
    """争用痕写口：未持锁方仅记审计争用痕，正式证位禁写。"""
    write_audit(conn, actor, CONTENTION_ACTION, lock_key, {"holder": holder})


@router.get("/api/audit/logs")
def audit_logs(
    authorization: AuthHeader,
    limit: int = Query(80, ge=1, le=300),
    action: str | None = None,
):
    require_user(authorization)
    clauses = ["1=1"]
    params: list = []
    if action:
        clauses.append("action=?")
        params.append(action)
    sql = "SELECT * FROM audit_logs WHERE " + " AND ".join(clauses) + " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/api/audit/reconcile")
def reconcile(authorization: AuthHeader):
    """对账读口：揭穿「审计空痕正式证已落」假绿（正式证已落而审计无痕）。"""
    require_user(authorization)
    with connect() as conn:
        formal = conn.execute(
            "SELECT id, cert_no, season_id, variety_id FROM certificates WHERE cert_kind='formal'"
        ).fetchall()
        traced = {
            r["target"]
            for r in conn.execute(
                "SELECT target FROM audit_logs WHERE action=?", (ISSUANCE_ACTION,)
            ).fetchall()
        }
    gaps = [
        {"cert_no": c["cert_no"], "certificate_id": c["id"], "reason": GAP_REASON}
        for c in formal
        if c["cert_no"] not in traced
    ]
    return {
        "gaps": gaps,
        "formal_total": len(formal),
        "traced_total": len(formal) - len(gaps),
    }


@router.get("/api/audit/history")
def change_history(authorization: AuthHeader, table: str | None = None, limit: int = 80):
    require_user(authorization)
    with connect() as conn:
        if table:
            rows = conn.execute(
                "SELECT * FROM change_history WHERE table_name=? ORDER BY id DESC LIMIT ?",
                (table, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM change_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return {"items": [dict(r) for r in rows]}
