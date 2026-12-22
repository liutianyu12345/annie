"""记忆关系图：项目/个人范围的节点、系统关联与手动关联。

系统关联在读取时由已保存记录计算；手动关联落在 memory_relations。
节点 ID 带类型前缀，避免不同表数字 ID 混用。
"""
from __future__ import annotations

from . import memory_service as ms
from . import profile
from .errors import ServiceError

NODE_TYPES = ("memory", "profile", "review", "message")


def _node_id(typ: str, ident: int) -> str:
    return f"{typ}:{ident}"


def _node_from_memory(item: dict, review: bool = False) -> dict:
    value = item.get("value") or {}
    status = "pending" if review else ("archived" if item.get("is_archived") else "active")
    label = _memory_label(item.get("kind"), value)
    return {"id": _node_id("review" if review else "memory", item["id"]),
            "type": "review" if review else "memory",
            "kind": item.get("kind"), "status": status, "scope": "project",
            "title": label, "version": item.get("version"),
            "meta": {"item_id": item.get("item_id", item["id"]),
                     "progress": value.get("status")}}

def _memory_label(kind: str | None, value: dict) -> str:
    if kind == "task":
        return value.get("title") or "任务"
    if kind == "focus":
        return "当前优先事项"
    if kind == "decision":
        return value.get("text") or value.get("title") or "决定"
    if kind == "report_preference":
        return "周报偏好 · " + "、".join(value.get("sections") or [])
    return value.get("text") or "记忆"


def _node_from_claim(claim: dict) -> dict:
    return {"id": _node_id("profile", claim["id"]), "type": "profile",
            "kind": claim.get("dimension"),
            "status": "archived" if claim.get("status") == "archived" else "active",
            "scope": claim.get("scope", "personal"), "title": claim.get("text"),
            "version": claim.get("version"),
            "meta": {"claim_id": claim["id"], "frequency": claim.get("frequency")}}


def _message_node(message_id: int, content: str) -> dict:
    return {"id": _node_id("message", message_id), "type": "message",
            "status": "source", "scope": None,
            "title": (content or "")[:60], "meta": {"message_id": message_id}}


def build_graph(conn, *, scope: str = "project", project_id: int | None = None,
                q: str = "", kind: str | None = None, status: str = "active",
                focus: str | None = None, expand: bool = False,
                limit: int = 120) -> dict:
    if scope not in ("project", "personal"):
        raise ServiceError("validation_error", "scope 需为 project 或 personal")
    if scope == "project":
        if project_id is None:
            raise ServiceError("validation_error", "项目范围需要 project_id")
        ms.get_project(conn, project_id)
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    include_archived = status in ("archived", "all")
    include_pending = status in ("pending", "all")

    if scope == "project":
        data = ms.list_memories(conn, project_id, include_archived=include_archived)
        items = data["items"]
        for item in items:
            if status == "archived" and not item.get("is_archived"):
                continue
            if status == "active" and item.get("is_archived"):
                continue
            node = _node_from_memory(item)
            nodes[node["id"]] = node
        # 项目范围内画像
        for claim in profile.list_claims(conn, project_id,
                                         include_archived=include_archived):
            if claim.get("scope") != "project":
                continue
            node = _node_from_claim(claim)
            nodes[node["id"]] = node
        # 当前优先事项 → 任务
        focus_item = next((i for i in items if i.get("kind") == "focus"
                           and not i.get("is_archived")), None)
        if focus_item:
            task_id = (focus_item.get("value") or {}).get("task_id")
            if task_id:
                task = next((i for i in items if i["id"] == task_id), None)
                if task and _node_id("memory", task_id) in nodes:
                    edges.append({"id": "sys-focus", "source": "memory:" + str(focus_item["id"]),
                                  "target": "memory:" + str(task_id), "type": "focus",
                                  "label": "优先处理", "system": True})
        if include_pending:
            from . import review
            for rv in review.list_review(conn, "pending", scope="project", project_id=project_id):
                pl = rv.get("payload") or {}
                node = {"id": _node_id("review", rv["id"]), "type": "review",
                        "kind": pl.get("kind") or pl.get("dimension"),
                        "status": "pending", "scope": "project",
                        "title": pl.get("text") or _memory_label(pl.get("kind"), pl.get("value") or {}),
                        "meta": {"review_id": rv["id"], "reason": rv.get("pending_reason"),
                                 "evidence": rv.get("evidence")}}
                nodes[node["id"]] = node
        manual_scope = ("project", project_id)
    else:
        for claim in profile.list_claims(conn, None, include_archived=include_archived):
            if claim.get("scope") != "personal":
                continue
            node = _node_from_claim(claim)
            nodes[node["id"]] = node
        manual_scope = ("personal", None)

    # 来源节点（展开或聚焦时按需）
    if expand or focus:
        for node in list(nodes.values()):
            if not expand and node["id"] != focus:
                continue
            if node["type"] == "memory":
                row = conn.execute(
                    """SELECT m.id AS message_id, m.content FROM memory_versions v
                       LEFT JOIN memory_events e ON e.id=v.event_id
                       LEFT JOIN messages m ON m.id=e.source_message_id
                       WHERE v.item_id=? AND v.valid_to IS NULL""",
                    (node["meta"]["item_id"],)).fetchone()
                if row and row["message_id"]:
                    mnode = _message_node(row["message_id"], row["content"])
                    nodes[mnode["id"]] = mnode
                    edges.append({"id": f"src-{node['id']}", "source": node["id"],
                                  "target": mnode["id"], "type": "source",
                                  "label": "来源", "system": True})
            elif node["type"] == "profile":
                ev = conn.execute(
                    """SELECT message_id FROM profile_evidence WHERE claim_id=?
                       AND message_id IS NOT NULL ORDER BY id DESC LIMIT 1""",
                    (node["meta"]["claim_id"],)).fetchone()
                if ev:
                    msg = conn.execute("SELECT id, content FROM messages WHERE id=?",
                                       (ev["message_id"],)).fetchone()
                    if msg:
                        mnode = _message_node(msg["id"], msg["content"])
                        nodes[mnode["id"]] = mnode
                        edges.append({"id": f"src-{node['id']}", "source": node["id"],
                                      "target": mnode["id"], "type": "source",
                                      "label": "来源", "system": True})

    # 手动关联
    for rel in conn.execute(
            """SELECT * FROM memory_relations WHERE removed_at IS NULL
               AND scope=? AND IFNULL(project_id,-1)=IFNULL(?,-1)""",
            (manual_scope[0], manual_scope[1])).fetchall():
        left = _node_id(rel["left_type"], rel["left_id"])
        right = _node_id(rel["right_type"], rel["right_id"])
        if left in nodes and right in nodes:
            edges.append({"id": f"rel-{rel['id']}", "source": left, "target": right,
                          "type": "manual", "label": rel["note"] or "手动关联",
                          "system": False, "note": rel["note"],
                          "relation_id": rel["id"]})

    # 过滤与搜索
    ql = (q or "").strip().lower()
    if kind:
        nodes = {k: v for k, v in nodes.items()
                 if v.get("type") == "message" or v.get("kind") == kind}
    if ql:
        hits = {k for k, v in nodes.items() if ql in (v.get("title") or "").lower()}
        keep = set(hits)
        for e in edges:
            if e["source"] in hits or e["target"] in hits:
                keep.add(e["source"]); keep.add(e["target"])
        nodes = {k: v for k, v in nodes.items() if k in keep}
    edges = [e for e in edges if e["source"] in nodes and e["target"] in nodes]
    if focus and focus in nodes:
        neighbors = {focus}
        for e in edges:
            if e["source"] == focus:
                neighbors.add(e["target"])
            if e["target"] == focus:
                neighbors.add(e["source"])
        edges = [e for e in edges if e["source"] in neighbors and e["target"] in neighbors]
    node_list = list(nodes.values())
    if focus in nodes:
        adjacent = {e["target"] if e["source"] == focus else e["source"] for e in edges}
        node_list.sort(key=lambda node: 0 if node["id"] == focus else 1 if node["id"] in adjacent else 2)
    if len(node_list) > limit:
        node_list = node_list[:limit]
        keep = {n["id"] for n in node_list}
        edges = [e for e in edges if e["source"] in keep and e["target"] in keep]
    return {"scope": scope, "project_id": project_id, "nodes": node_list,
            "edges": edges, "focus": focus if focus in nodes else None,
            "truncated": len(nodes) > limit}


def _resolve_endpoint(conn, scope: str, project_id: int | None,
                      endpoint: dict) -> tuple[str, int]:
    typ, ident = endpoint.get("type"), endpoint.get("id")
    if typ not in ("memory", "profile"):
        raise ServiceError("validation_error", "关联端点仅支持记忆或画像")
    try:
        ident = int(ident)
    except (TypeError, ValueError):
        raise ServiceError("validation_error", "关联端点 ID 不合法")
    if typ == "memory":
        item = ms.list_memories(conn, project_id, include_archived=False)
        target = next((i for i in item["items"] if i["id"] == ident), None)
        if not target or target.get("is_archived"):
            raise ServiceError("not_found", "关联的记忆不存在或已归档", 404)
        return typ, ident
    claims = profile.list_claims(conn, project_id if scope == "project" else None,
                                 include_archived=False)
    claim = next((c for c in claims if c["id"] == ident), None)
    if not claim:
        raise ServiceError("not_found", "关联的画像不存在或已归档", 404)
    expected = "project" if scope == "project" else "personal"
    if claim.get("scope") != expected:
        raise ServiceError("scope_error", "画像作用范围与当前图不一致", 400)
    return typ, ident


def create_relation(conn, *, scope: str, project_id: int | None,
                    left: dict, right: dict, note: str = "",
                    request_id: str | None = None) -> dict:
    if scope not in ("project", "personal"):
        raise ServiceError("validation_error", "scope 需为 project 或 personal")
    if scope == "project":
        if project_id is None:
            raise ServiceError("validation_error", "项目范围需要 project_id")
        ms.get_project(conn, project_id)
    lt, li = _resolve_endpoint(conn, scope, project_id, left)
    rt, ri = _resolve_endpoint(conn, scope, project_id, right)
    if (lt, li) == (rt, ri):
        raise ServiceError("validation_error", "不能将记忆关联到自身")
    if (lt, li) > (rt, ri):
        (lt, li), (rt, ri) = (rt, ri), (lt, li)
    if request_id:
        row = conn.execute("SELECT * FROM memory_relations WHERE request_id=?",
                           (request_id,)).fetchone()
        if row:
            return _relation_public(row)
    with ms.transaction(conn):
        cur = conn.execute(
            """INSERT INTO memory_relations(scope, project_id, left_type, left_id,
                   right_type, right_id, note, request_id, created_at)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT DO NOTHING""",
            (scope, project_id, lt, li, rt, ri, (note or "").strip()[:200],
             request_id, ms.now_ms()))
    row = conn.execute(
        """SELECT * FROM memory_relations WHERE scope=? AND IFNULL(project_id,-1)=IFNULL(?,-1)
           AND left_type=? AND left_id=? AND right_type=? AND right_id=?
           AND removed_at IS NULL""",
        (scope, project_id, lt, li, rt, ri)).fetchone()
    return _relation_public(row)


def _relation_public(row) -> dict:
    return {"id": row["id"], "scope": row["scope"], "project_id": row["project_id"],
            "left": {"type": row["left_type"], "id": row["left_id"]},
            "right": {"type": row["right_type"], "id": row["right_id"]},
            "note": row["note"], "created_at": row["created_at"]}


def remove_relation(conn, relation_id: int) -> None:
    row = conn.execute("SELECT * FROM memory_relations WHERE id=?",
                       (relation_id,)).fetchone()
    if not row:
        raise ServiceError("not_found", "关联不存在", 404)
    if row["removed_at"]:
        return
    with ms.transaction(conn):
        conn.execute("UPDATE memory_relations SET removed_at=? WHERE id=?",
                     (ms.now_ms(), relation_id))
