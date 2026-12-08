"""阶段三：本地工具与 Skill 加载器测试（根目录限定、日期过滤、导出稳定性）。"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from backend import tools
from backend.errors import ServiceError
from backend.skills import SkillLoader
from sample_project import make_sample_project, set_mtime

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def sample(tmp_path):
    return make_sample_project(tmp_path / "sample")


# ---------- read_notes ----------

def test_read_notes_relative_paths_and_excerpts(sample):
    result = tools.read_notes(sample)
    paths = {n["path"] for n in result["notes"]}
    assert "notes/progress.md" in paths and "README.md" in paths
    note = next(n for n in result["notes"] if n["path"] == "notes/progress.md")
    assert note["date"] == "2026-12-02"
    assert "1: # 进展" in note["excerpt"]
    assert note["start_line"] == 1 and note["end_line"] >= 3


def test_read_notes_root_confinement(sample, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("secret", encoding="utf-8")
    result = tools.read_notes(sample, rel_paths=["../outside.md"])
    assert result["notes"] == []
    assert any("越界" in g for g in result["gaps"])
    with pytest.raises(ServiceError):
        tools._safe_path(sample, "../../etc/passwd")


def test_read_notes_missing_and_date_filter(sample):
    result = tools.read_notes(sample, rel_paths=["notes/不存在.md"])
    assert any("不存在" in g for g in result["gaps"])
    in_range = tools.read_notes(sample, start_date="2026-12-01", end_date="2026-12-08")
    assert len(in_range["notes"]) == 2
    out_range = tools.read_notes(sample, start_date="2026-11-01", end_date="2026-11-30")
    assert out_range["notes"] == []
    assert out_range["gaps"]
    # 边界：end_date 当天不含
    boundary = tools.read_notes(sample, start_date="2026-12-02", end_date="2026-12-02")
    assert boundary["notes"] == []


def test_read_notes_no_notes(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    result = tools.read_notes(empty)
    assert result["notes"] == []
    assert any("没有 Markdown 笔记" in g for g in result["gaps"])


# ---------- read_git_log ----------

def test_read_git_log_date_filter_and_hash(sample):
    result = tools.read_git_log(sample, start_date="2026-12-01", end_date="2026-12-08")
    dates = [c["date"] for c in result["commits"]]
    assert dates == ["2026-12-03", "2026-12-01"] or dates == ["2026-12-01", "2026-12-03"]
    assert all(len(c["hash"]) == 40 for c in result["commits"])
    assert all(c["subject"] for c in result["commits"])
    # 边界：start 含、end 不含
    only_start = tools.read_git_log(sample, start_date="2026-12-01", end_date="2026-12-02")
    assert [c["date"] for c in only_start["commits"]] == ["2026-12-01"]
    none = tools.read_git_log(sample, start_date="2026-12-04", end_date="2026-12-08")
    assert none["commits"] == [] and none["gaps"]


def test_read_git_log_no_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    result = tools.read_git_log(plain)
    assert result["commits"] == []
    assert any("没有 Git 仓库" in g for g in result["gaps"])


# ---------- export_report ----------

def test_export_stable_filename_and_atomic(tmp_path):
    exports = tmp_path / "exports"
    p1 = tools.export_report(exports, 1, 42, "# 报告 v1\n")
    p2 = tools.export_report(exports, 1, 42, "# 报告 v2\n")
    assert p1 == p2 == str(exports / "1" / "42.md")
    assert Path(p1).read_text(encoding="utf-8") == "# 报告 v2\n"
    assert list((exports / "1").iterdir()) == [Path(p1)]  # 无残留临时文件


def test_export_failure_when_dir_not_writable(tmp_path):
    blocker = tmp_path / "exports"
    blocker.write_text("占位文件", encoding="utf-8")  # exports 是文件 → mkdir 失败
    with pytest.raises(ServiceError) as e:
        tools.export_report(blocker, 1, 1, "x")
    assert e.value.code == "export_failed" and e.value.payload.get("retryable")


def test_export_rejects_bad_ids(tmp_path):
    with pytest.raises(ServiceError):
        tools.export_report(tmp_path, "../evil", 1, "x")


# ---------- Skill 加载器 ----------

def test_skill_registration_and_loading():
    loader = SkillLoader(ROOT / "skills")
    skills = loader.register_all()
    assert "weekly-report" in skills
    assert "周报" in skills["weekly-report"]["description"]
    loaded = loader.load("weekly-report")
    assert "引用规则" in loaded["body"]
    template = loader.load_asset("weekly-report", "assets/template.md")
    assert "{sections}" in template and "{sources}" in template
    with pytest.raises(ServiceError):
        loader.load_asset("weekly-report", "../../backend/config.py")
    with pytest.raises(ServiceError):
        loader.load("not-exist")
