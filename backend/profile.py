"""个人画像层：claim＋证据＋作用域＋不可变版本＋按会话强化＋FTS5 相关检索。

手动编辑与自动学习共用本服务；更正取代旧版本；检索强度 f/(f+4)。
"""
from __future__ import annotations

import json
import re

from . import memory_service as ms
from .errors import ServiceError

DIMENSIONS = ("preference", "habit", "goal", "fact", "experience")


def tokens(text: str) -> list[str]:
    """拉丁词＋CJK 双gram，供 FTS5 unicode61 索引与查询共用。"""
    out = []
    for m in re.finditer(r"[A-Za-z0-9_]+", text or ""):
        out.append(m.group(0).lower())
    cjk = re.findall(r"[\u4e00-\u9fff]+", text or "")
    for run in cjk:
        if len(run) == 1:
            out.append(run)
        for i in range(len(run) - 1):
            out.append(run[i:i + 2])
    return list(dict.fromkeys(out))


def _has_fts(conn) -> bool:
    return conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='profile_search'"
    ).fetchone() is not None


def _index(conn, claim_id: int, text: str, aliases: list[str], key: str):
    if not _has_fts(conn):
        return
    conn.execute("DELETE FROM profile_search WHERE claim_id=?", (str(claim_id),))
    terms = " ".join(tokens(" ".join([text, key] + list(aliases))))
    if terms:
        conn.execute("INSERT INTO profile_search(claim_id, terms) VALUES(?,?)",
                     (str(claim_id), terms))


def _current_version(conn, claim_id: int):
    return conn.execute(
        "SELECT * FROM profile_versions WHERE claim_id=? AND valid_to IS NULL",
        (claim_id,)).fetchone()


def apply_claim(conn, claim: dict, *, source_kind: str, source_ref, thread_id: int,
                message_id: int | None, project_id: int | None) -> dict:
    """写入/更正/强化一条画像 claim。返回 {action, claim_id, version}。"""
    now = ms.now_ms()
    dim = claim.get("dimension")
    if dim not in DIMENSIONS:
        raise ServiceError("validation_error", f"未知画像维度：{dim}")
    text = (claim.get("text") or "").strip()
    if not text:
        raise ServiceError("validation_error", "画像 claim 文本必填")
    scope = claim.get("scope", "personal")
    if scope == "project":
        if project_id is None:
            raise ServiceError("scope_error", "项目作用域画像需要项目上下文")
        scope_ref = str(project_id)
    else:
        scope = "personal"
        scope_ref = ""
    key = claim.get("claim_key") or ms.make_key(text)
    aliases = claim.get("aliases") or []
    quote = claim.get("evidence") or text
    with ms.transaction(conn):
        if source_kind == "judge" and message_id:
            # 旧版 judge 会用画像正文代替原话。同轮重试复用这两种证据。
            prior = conn.execute(
                """SELECT p.id FROM profile_claims p JOIN profile_evidence e ON e.claim_id=p.id
                   WHERE p.scope=? AND p.scope_ref=? AND p.dimension=? AND p.claim_key=?
                     AND e.message_id=? AND e.quote IN (?, ?) ORDER BY e.id LIMIT 1""",
                (scope, scope_ref, dim, key, message_id, quote, text),
            ).fetchone()
            if prior:
                version = conn.execute("SELECT MAX(version) v FROM profile_versions WHERE claim_id=?",
                                       (prior["id"],)).fetchone()["v"]
                return {"action": "reused", "claim_id": prior["id"], "version": version}
        row = conn.execute(
            """SELECT * FROM profile_claims WHERE scope=? AND scope_ref=? AND dimension=?
               AND claim_key=? AND status='active'""",
            (scope, scope_ref, dim, key)).fetchone()
        if row is None:
            cur = conn.execute(
                """INSERT INTO profile_claims(scope, scope_ref, dimension, claim_key, text,
                       value_json, aliases_json, status, effective_frequency, created_at)
                   VALUES(?,?,?,?,?,?,?,'active',0,?)""",
                (scope, scope_ref, dim, key, text, ms.jdumps(claim.get("value")),
                 ms.jdumps(aliases), now))
            claim_id = cur.lastrowid
            version = 1
            action = "created"
        else:
            claim_id = row["id"]
            cv = _current_version(conn, claim_id)
            old = ms.jloads(cv["value_json"]) if cv else {}
            same = old.get("text") == text and old.get("value") == claim.get("value")
            if same:
                action = "reinforced"
                version = cv["version"]
            else:
                version = (cv["version"] if cv else 0) + 1
                if cv:
                    conn.execute(
                        "UPDATE profile_versions SET valid_to=? WHERE claim_id=? AND version=?",
                        (now, claim_id, cv["version"]))
                conn.execute(
                    """UPDATE profile_claims SET text=?, value_json=?, aliases_json=? WHERE id=?""",
                    (text, ms.jdumps(claim.get("value")), ms.jdumps(aliases), claim_id))
                action = "superseded"
        if action != "reinforced":
            conn.execute(
                """INSERT INTO profile_versions(claim_id, version, source_kind, source_ref,
                       value_json, valid_from, valid_to) VALUES(?,?,?,?,?,?,NULL)""",
                (claim_id, version, source_kind, source_ref,
                 ms.jdumps({"text": text, "value": claim.get("value"), "aliases": aliases}), now))
        if message_id:
            conn.execute(
                "INSERT INTO profile_evidence(claim_id, message_id, quote, qualified) VALUES(?,?,?,1)",
                (claim_id, message_id, quote))
        if thread_id:
            conn.execute(
                "INSERT OR IGNORE INTO profile_reinforcements(claim_id, thread_id) VALUES(?,?)",
                (claim_id, thread_id))
        freq = conn.execute(
            "SELECT COUNT(*) c FROM profile_reinforcements WHERE claim_id=?",
            (claim_id,)).fetchone()["c"]
        conn.execute("UPDATE profile_claims SET effective_frequency=? WHERE id=?",
                     (freq, claim_id))
        _index(conn, claim_id, text, aliases, key)
    return {"action": action, "claim_id": claim_id, "version": version}


def strength(freq: int) -> float:
    return freq / (freq + 4)


def search(conn, query: str, project_id: int | None, limit: int = 6) -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM profile_claims WHERE status='active' AND
           (scope='personal' OR (scope='project' AND scope_ref=?))""",
        (str(project_id) if project_id is not None else "",)).fetchall()
    qt = tokens(query)
    scored = []
    for r in rows:
        hay = tokens(" ".join([r["text"], r["claim_key"]] + ms.jloads(r["aliases_json"])))
        overlap = len(set(qt) & set(hay))
        if overlap == 0:
            continue
        scored.append((overlap * strength(r["effective_frequency"]), r))
    scored.sort(key=lambda x: -x[0])
    out = []
    for score, r in scored[:limit]:
        cv = _current_version(conn, r["id"])
        ev = conn.execute(
            "SELECT * FROM profile_evidence WHERE claim_id=? ORDER BY id DESC LIMIT 1",
            (r["id"],)).fetchone()
        out.append({"id": r["id"], "dimension": r["dimension"], "scope": r["scope"],
                    "scope_ref": r["scope_ref"], "claim_key": r["claim_key"],
                    "text": r["text"], "value": ms.jloads(r["value_json"]),
                    "frequency": r["effective_frequency"], "strength": round(strength(r["effective_frequency"]), 3),
                    "version": cv["version"] if cv else 1,
                    "source_message_id": ev["message_id"] if ev else None,
                    "match_score": round(score, 3)})
    return out


def context(conn, thread_id: int, project_id: int | None, query: str) -> dict:
    injected = search(conn, query, project_id)
    ids = {c["id"] for c in injected}
    not_recalled = []
    for r in conn.execute(
            """SELECT * FROM profile_claims WHERE status='active' AND
               (scope='personal' OR (scope='project' AND scope_ref=?))""",
            (str(project_id) if project_id is not None else "",)):
        if r["id"] in ids:
            continue
        hay = tokens(" ".join([r["text"], r["claim_key"]] + ms.jloads(r["aliases_json"])))
        reason = "与本轮消息无检索命中" if not (set(tokens(query)) & set(hay)) else "排序未入_topK"
        not_recalled.append({"id": r["id"], "text": r["text"], "reason": reason})
    return {"injected": injected, "not_recalled": not_recalled}


def list_claims(conn, project_id: int | None, include_archived=False) -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM profile_claims WHERE (scope='personal' OR (scope='project' AND scope_ref=?))
           ORDER BY id DESC""",
        (str(project_id) if project_id is not None else "",)).fetchall()
    out = []
    for r in rows:
        if r["status"] == "archived" and not include_archived:
            continue
        cv = _current_version(conn, r["id"])
        out.append({"id": r["id"], "scope": r["scope"], "scope_ref": r["scope_ref"],
                    "dimension": r["dimension"], "claim_key": r["claim_key"], "text": r["text"],
                    "value": ms.jloads(r["value_json"]), "aliases": ms.jloads(r["aliases_json"]),
                    "status": r["status"], "frequency": r["effective_frequency"],
                    "version": cv["version"] if cv else 0, "created_at": r["created_at"]})
    return out


def versions(conn, claim_id: int) -> list[dict]:
    return [{"version": v["version"], "source_kind": v["source_kind"],
             "source_ref": v["source_ref"], "value": ms.jloads(v["value_json"]),
             "valid_from": v["valid_from"], "valid_to": v["valid_to"],
             "is_current": v["valid_to"] is None}
            for v in conn.execute(
                "SELECT * FROM profile_versions WHERE claim_id=? ORDER BY version DESC",
                (claim_id,))]


def patch(conn, claim_id: int, expected_version: int, *, text=None, value=None,
          aliases=None, archive=False) -> dict:
    row = conn.execute("SELECT * FROM profile_claims WHERE id=?", (claim_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "画像 claim 不存在", 404)
    cv = _current_version(conn, claim_id)
    cur_ver = cv["version"] if cv else 0
    if expected_version != cur_ver:
        return {"status": "conflict", "current_version": cur_ver,
                "current_value": ms.jloads(cv["value_json"]) if cv else None}
    now = ms.now_ms()
    with ms.transaction(conn):
        if archive:
            conn.execute("UPDATE profile_claims SET status='archived' WHERE id=?", (claim_id,))
            if cv:
                conn.execute("UPDATE profile_versions SET valid_to=? WHERE claim_id=? AND version=?",
                             (now, claim_id, cur_ver))
            if _has_fts(conn):
                conn.execute("DELETE FROM profile_search WHERE claim_id=?", (str(claim_id),))
            return {"status": "applied", "action": "archived"}
        old = ms.jloads(cv["value_json"]) if cv else {}
        new = {"text": text if text is not None else old.get("text"),
               "value": value if value is not None else old.get("value"),
               "aliases": aliases if aliases is not None else old.get("aliases", [])}
        if new == old:
            return {"status": "noop"}
        if cv:
            conn.execute("UPDATE profile_versions SET valid_to=? WHERE claim_id=? AND version=?",
                         (now, claim_id, cur_ver))
        conn.execute("UPDATE profile_claims SET text=?, value_json=?, aliases_json=? WHERE id=?",
                     (new["text"], ms.jdumps(new["value"]), ms.jdumps(new["aliases"]), claim_id))
        conn.execute(
            """INSERT INTO profile_versions(claim_id, version, source_kind, source_ref,
                   value_json, valid_from, valid_to) VALUES(?,?,?,?,?,?,NULL)""",
            (claim_id, cur_ver + 1, "panel", None, ms.jdumps(new), now))
        _index(conn, claim_id, new["text"], new["aliases"], row["claim_key"])
    return {"status": "applied", "version": cur_ver + 1}
