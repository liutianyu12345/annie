"""Pydantic 契约：API 请求、记忆值、模型结构化输出。"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

TaskStatus = Literal["todo", "doing", "blocked", "done", "cancelled"]
MemoryKind = Literal["task", "focus", "decision", "report_preference"]


# ---------- API 请求 ----------

class ProjectCreate(BaseModel):
    name: str = Field(min_length=1)
    root_path: str = Field(min_length=1)


class ChatRequest(BaseModel):
    request_id: str = Field(min_length=1)
    content: str = Field(min_length=1)
    reply_to_event_id: int | None = None
    skip_memory: bool = False
    thinking_level: str | None = Field(default=None, pattern="^(off|low|high|max)$")


class MemoryPatch(BaseModel):
    request_id: str = Field(min_length=1)
    expected_version: int = Field(ge=0)
    value: dict | None = None
    archive: bool = False


class ReportRequest(BaseModel):
    request_id: str = Field(min_length=1)
    start_date: date
    end_date: date  # 上界（不含）。界面把含结束日的范围转换为下一天提交。


# ---------- 记忆值 ----------

class TaskValue(BaseModel):
    title: str = Field(min_length=1)
    status: TaskStatus = "todo"
    due_on: date | None = None
    completed_on: date | None = None


class FocusValue(BaseModel):
    task_id: int | None = None


class DecisionValue(BaseModel):
    text: str = Field(min_length=1)
    reason: str | None = None


class ReportPreferenceValue(BaseModel):
    sections: list[str] = Field(min_length=1)
    notes: str | None = None


# ---------- 模型结构化输出：聊天提取 ----------

class ExtractedUpdate(BaseModel):
    kind: MemoryKind
    item_id: int | None = None          # 命中已有候选条目
    item_key: str | None = None         # 新建条目的稳定键
    value: dict = Field(default_factory=dict)
    evidence: str = ""                  # 用户原话中的依据片段
    scope: Literal["project", "personal"] = "project"


class ClarificationOption(BaseModel):
    item_id: int
    label: str


class Clarification(BaseModel):
    question: str
    options: list[ClarificationOption] = Field(default_factory=list)
    kind: str = "focus_target"


class ChatModelOutput(BaseModel):
    reply_text: str
    updates: list[ExtractedUpdate] = Field(default_factory=list)
    clarification: Clarification | None = None


# ---------- 模型结构化输出：资料 Agent / 报告 ----------

class ToolCall(BaseModel):
    tool: Literal["read_notes", "read_git_log"]
    args: dict = Field(default_factory=dict)


class EvidenceItem(BaseModel):
    id: str
    type: Literal["note", "git", "memory", "message"]
    ref: str                      # 相对路径（可带 #L 行号）或提交号或 mem:/msg: 引用
    date: str | None = None       # 本地日期 YYYY-MM-DD
    excerpt: str = ""


class EvidencePlan(BaseModel):
    tool_calls: list[ToolCall] = Field(default_factory=list)
    done: bool = False
    evidence: list[EvidenceItem] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class ReportEntry(BaseModel):
    text: str
    source_ids: list[str] = Field(default_factory=list)


class ReportSection(BaseModel):
    title: str
    entries: list[ReportEntry] = Field(default_factory=list)
    gap_note: str | None = None


class ReportDraft(BaseModel):
    title: str | None = None
    summary: str | None = None
    sections: list[ReportSection] = Field(min_length=1)


# ---------- V2：后台 judge 输出 ----------

Confidence = Literal["high", "medium", "low"]


class JudgeUpdate(BaseModel):
    kind: MemoryKind
    item_id: int | None = None
    item_key: str | None = None
    value: dict = Field(default_factory=dict)
    evidence: str = ""
    scope: Literal["project", "personal"] = "project"
    confidence: Confidence = "high"
    sensitive: bool = False


class JudgeClaim(BaseModel):
    dimension: Literal["preference", "habit", "goal", "fact", "experience"]
    claim_key: str | None = None
    text: str
    value: dict | None = None
    aliases: list[str] = Field(default_factory=list)
    evidence: str = ""
    confidence: Confidence = "high"
    sensitive: bool = False
    scope: Literal["personal", "project"] = "personal"


class JudgeOutput(BaseModel):
    model_config = {"extra": "forbid"}
    updates: list[JudgeUpdate] = Field(default_factory=list)
    clarifications: list[Clarification] = Field(default_factory=list)
    profile_claims: list[JudgeClaim] = Field(default_factory=list)
    reply_notes: str = ""
