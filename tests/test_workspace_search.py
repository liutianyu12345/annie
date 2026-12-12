from backend import memory_service as ms
from backend.workspace_search import search_workspace


def test_search_literal_match_scope_and_location(conn, project, project2):
    first = ms.create_thread(conn, project["id"])
    other = ms.create_thread(conn, project2["id"])
    ms.add_message(conn, first["id"], "user", "第一条")
    ms.add_message(conn, first["id"], "user", "旧记录 ab_10%")
    hit = ms.add_message(conn, first["id"], "assistant", "结果" * 60 + "AB_10%\n完成")
    ms.add_message(conn, other["id"], "user", "abX100")
    ms.set_thread_title(conn, other["id"], "ab_10%")
    statements = []
    conn.set_trace_callback(statements.append)
    result = search_workspace(conn, "  ab_10%  ")
    conn.set_trace_callback(None)
    assert len(statements) == 2
    title, body = result["threads"]
    assert title["message_id"] is None
    assert body["message_id"] == hit["id"]
    assert body["preview"] == "第一条"
    assert body["snippet"].startswith("…") and "AB_10% 完成" in body["snippet"]
    assert search_workspace(conn, "ab_10%", project_id=project["id"])["threads"] == [body]
    assert len(search_workspace(conn, "项目", limit=1)["projects"]) == 1
    assert search_workspace(conn, "  ") == {"query": "", "projects": [], "threads": []}


def test_search_skips_deleted_records(conn, project, project2):
    for p in [project, project2]:
        thread = ms.create_thread(conn, p["id"])
        ms.add_message(conn, thread["id"], "user", "项目进度")
    ms.delete_thread(conn, thread["id"])
    ms.delete_project(conn, project["id"])
    result = search_workspace(conn, "项目")
    assert not result["threads"]
    assert [row["id"] for row in result["projects"]] == [project2["id"]]
