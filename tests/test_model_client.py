"""阶段二：模型客户端错误映射、有界重试、连接检查（模拟响应）。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)

from backend.config import ModelConfig
from backend.errors import ServiceError
from backend.llm import ModelClient, parse_json_content

CFG = ModelConfig(base_url="http://model.test/v1", api_key="sk-test-secret", model="m1")


def _req():
    return httpx.Request("POST", "http://model.test/v1/chat/completions")


def _status_err(cls, status):
    return cls("upstream error", response=httpx.Response(status, request=_req()), body=None)


class StubClient:
    def __init__(self, behaviors):
        self.behaviors = list(behaviors)
        self.calls = 0
        outer = self

        class Completions:
            async def create(self, **kw):
                outer.calls += 1
                b = outer.behaviors.pop(0)
                if isinstance(b, Exception):
                    raise b
                return SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(content=b))])

        self.chat = SimpleNamespace(completions=Completions())


def run(coro):
    return asyncio.run(coro)


def test_config_missing_no_call():
    client = ModelClient(ModelConfig(None, None, None), client=StubClient([]))
    with pytest.raises(ServiceError) as e:
        run(client.complete_json("s", "u"))
    assert e.value.code == "config_missing"
    result = run(client.check())
    assert result["ok"] is False and result["error"]["code"] == "config_missing"
    assert "sk" not in str(result)


def test_auth_error_not_retried():
    stub = StubClient([_status_err(AuthenticationError, 401)])
    client = ModelClient(CFG, client=stub)
    with pytest.raises(ServiceError) as e:
        run(client.complete_json("s", "u"))
    assert e.value.code == "auth_error"
    assert stub.calls == 1


def test_permission_denied_maps_auth():
    stub = StubClient([_status_err(PermissionDeniedError, 403)])
    with pytest.raises(ServiceError) as e:
        run(ModelClient(CFG, client=stub).complete_json("s", "u"))
    assert e.value.code == "auth_error"


def test_not_found_maps_model_unavailable():
    stub = StubClient([_status_err(NotFoundError, 404)])
    with pytest.raises(ServiceError) as e:
        run(ModelClient(CFG, client=stub).complete_json("s", "u"))
    assert e.value.code == "model_unavailable"
    assert stub.calls == 1


def test_rate_limit_bounded_retry_then_success():
    stub = StubClient([_status_err(RateLimitError, 429), '{"ok": true}'])
    client = ModelClient(CFG, max_retries=2, client=stub)
    data = run(client.complete_json("s", "u"))
    assert data == {"ok": True}
    assert stub.calls == 2


def test_rate_limit_exhausts_budget():
    stub = StubClient([_status_err(RateLimitError, 429)] * 3)
    client = ModelClient(CFG, max_retries=2, client=stub)
    with pytest.raises(ServiceError) as e:
        run(client.complete_json("s", "u"))
    assert e.value.code == "rate_limited" and e.value.payload.get("retryable")
    assert stub.calls == 3


def test_timeout_and_connection_retryable():
    stub = StubClient([APITimeoutError(request=_req()), APIConnectionError(request=_req()),
                       '{"ok": 1}'])
    data = run(ModelClient(CFG, max_retries=2, client=stub).complete_json("s", "u"))
    assert data == {"ok": 1} and stub.calls == 3


def test_server_error_retryable():
    stub = StubClient([_status_err(InternalServerError, 500), '{"ok": 1}'])
    data = run(ModelClient(CFG, max_retries=1, client=stub).complete_json("s", "u"))
    assert data == {"ok": 1}


def test_invalid_output_retried_then_ok():
    stub = StubClient(["不是JSON", '```json\n{"a": 1}\n```'])
    data = run(ModelClient(CFG, max_retries=1, client=stub).complete_json("s", "u"))
    assert data == {"a": 1}


def test_invalid_output_exhausts():
    stub = StubClient(["垃圾"] * 3)
    with pytest.raises(ServiceError) as e:
        run(ModelClient(CFG, max_retries=2, client=stub).complete_json("s", "u"))
    assert e.value.code == "invalid_output"


def test_parse_json_content_variants():
    assert parse_json_content('{"a":1}') == {"a": 1}
    assert parse_json_content('前缀 {"a":1} 后缀') == {"a": 1}
    with pytest.raises(ServiceError):
        parse_json_content("[1,2]")
    with pytest.raises(ServiceError):
        parse_json_content("")


def test_check_success_and_failure_sanitized():
    stub = StubClient(["OK"])
    result = run(ModelClient(CFG, client=stub).check())
    assert result["ok"] is True and result["model"] == "m1"
    assert "sk-test-secret" not in str(result)
    stub2 = StubClient([_status_err(AuthenticationError, 401)])
    result2 = run(ModelClient(CFG, client=stub2).check())
    assert result2["ok"] is False and result2["error"]["code"] == "auth_error"
    assert "sk-test-secret" not in str(result2)


def _usage_obj(**kw):
    return SimpleNamespace(usage=SimpleNamespace(**kw))


def test_usage_normalization_deepseek_cache_fields():
    u = ModelClient._usage(_usage_obj(
        prompt_tokens=100, completion_tokens=20, total_tokens=120,
        prompt_cache_hit_tokens=95, prompt_cache_miss_tokens=5,
        completion_tokens_details=SimpleNamespace(reasoning_tokens=12)))
    assert u["cache_status"] == "reported"
    assert u["prompt_cache_hit_tokens"] == 95
    assert u["prompt_cache_miss_tokens"] == 5
    assert u["reasoning_tokens"] == 12
    zero = ModelClient._usage(_usage_obj(
        prompt_tokens=100, completion_tokens=1, total_tokens=101,
        prompt_cache_hit_tokens=0, prompt_cache_miss_tokens=100))
    assert zero["cache_status"] == "zero" and zero["prompt_cache_hit_tokens"] == 0
    unknown = ModelClient._usage(_usage_obj(
        prompt_tokens=100, completion_tokens=1, total_tokens=101))
    assert unknown["cache_status"] == "unknown" and unknown["prompt_cache_hit_tokens"] is None
    mismatch = ModelClient._usage(_usage_obj(
        prompt_tokens=100, completion_tokens=1, total_tokens=101,
        prompt_cache_hit_tokens=10, prompt_cache_miss_tokens=10))
    assert mismatch["cache_status"] == "mismatch"
    cached = ModelClient._usage(_usage_obj(
        prompt_tokens=100, completion_tokens=1, total_tokens=101,
        prompt_tokens_details=SimpleNamespace(cached_tokens=40)))
    assert cached["cache_status"] == "reported" and cached["prompt_cache_hit_tokens"] == 40
    assert cached["prompt_cache_miss_tokens"] == 60


def test_thinking_parameter_mapping():
    off = ModelClient._thinking_kwargs("deepseek", "off")
    assert off == {"extra_body": {"thinking": {"type": "disabled"}}}
    high = ModelClient._thinking_kwargs("deepseek", "high")
    assert high["extra_body"]["thinking"]["type"] == "enabled"
    assert high["extra_body"]["reasoning_effort"] == "high"
    assert ModelClient._thinking_kwargs("deepseek", None) == {}
    assert ModelClient._thinking_kwargs("openai", "high") == {}
    assert ModelClient._thinking_kwargs("deepseek", "max")["extra_body"]["reasoning_effort"] == "max"
