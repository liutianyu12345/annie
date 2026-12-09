"""模型客户端：OpenAI 兼容 Chat Completions，统一认证、超时、有界重试与错误映射。

日志只记录任务 ID、阶段、耗时与错误类型；密钥、认证头、完整提示词不进日志。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)

from .config import ModelConfig
from .errors import ServiceError

logger = logging.getLogger("continuum.llm")

RETRYABLE_CODES = {"rate_limited", "timeout", "model_unavailable", "invalid_output"}


def _map_openai_error(exc: Exception) -> ServiceError:
    if isinstance(exc, (AuthenticationError, PermissionDeniedError)):
        return ServiceError("auth_error", "模型服务拒绝了认证或访问请求，请检查 API Key、模型访问权限和服务地址。", 502)
    if isinstance(exc, NotFoundError):
        return ServiceError("model_unavailable", "模型标识不存在或服务不可用，请检查模型配置。", 502, retryable=False)
    if isinstance(exc, BadRequestError):
        return ServiceError("model_unavailable", "模型服务拒绝了请求，请检查模型配置与接口地址。", 502, retryable=False)
    if isinstance(exc, RateLimitError):
        return ServiceError("rate_limited", "模型服务限流，暂时无法完成请求，请稍后重试。", 503, retryable=True)
    if isinstance(exc, APITimeoutError):
        return ServiceError("timeout", "模型服务响应超时，请稍后重试。", 504, retryable=True)
    if isinstance(exc, APIConnectionError):
        return ServiceError("model_unavailable", "无法连接模型服务，请检查网络与服务地址后重试。", 503, retryable=True)
    if isinstance(exc, InternalServerError):
        return ServiceError("model_unavailable", "模型服务暂时故障，请稍后重试。", 503, retryable=True)
    if isinstance(exc, APIStatusError):
        if exc.status_code >= 500:
            return ServiceError("model_unavailable", "模型服务暂时故障，请稍后重试。", 503, retryable=True)
        return ServiceError("model_unavailable", f"模型服务返回错误（{exc.status_code}）。", 502, retryable=False)
    return ServiceError("model_unavailable", "模型调用失败，请稍后重试。", 503, retryable=True)


def parse_json_content(content: str) -> dict:
    text = (content or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                raise ServiceError("invalid_output", "这次没有得到可提交的更新或报告（输出不是合法 JSON）。", 502, retryable=True)
        else:
            raise ServiceError("invalid_output", "这次没有得到可提交的更新或报告（输出不是合法 JSON）。", 502, retryable=True)
    if not isinstance(data, dict):
        raise ServiceError("invalid_output", "这次没有得到可提交的更新或报告（输出不是 JSON 对象）。", 502, retryable=True)
    return data


class ModelClient:
    def __init__(self, config: ModelConfig, max_retries: int = 2,
                 timeout: float = 60.0, client=None, metering=None, provider_id=None,
                 protocol: str | None = None):
        self.config = config
        self.max_retries = max_retries
        self.timeout = timeout
        self.metering = metering
        self.provider_id = provider_id
        self.protocol = protocol
        self._client = client
        if self._client is None and config.ready:
            self._client = AsyncOpenAI(
                base_url=config.base_url, api_key=config.api_key,
                timeout=timeout, max_retries=0,
            )

    def _record(self, meta: dict | None, usage, seconds: float, error_code=None):
        if self.metering is None or meta is None:
            return
        self.metering.record(role=meta.get("role", "reply"),
                             provider_id=self.provider_id or meta.get("provider_id"),
                             model=self.config.model, usage=usage, seconds=seconds,
                             turn_id=meta.get("turn_id"), thread_id=meta.get("thread_id"),
                             run_id=meta.get("run_id"), error_code=error_code,
                             thinking_level=meta.get("thinking_level"))

    @staticmethod
    def _usage(resp):
        u = getattr(resp, "usage", None)
        if u is None:
            return None
        prompt = getattr(u, "prompt_tokens", 0) or 0
        output = getattr(u, "completion_tokens", 0) or 0
        total = getattr(u, "total_tokens", 0) or 0
        hit = getattr(u, "prompt_cache_hit_tokens", None)
        miss = getattr(u, "prompt_cache_miss_tokens", None)
        det = getattr(u, "prompt_tokens_details", None)
        cached = getattr(det, "cached_tokens", None) if det is not None else None
        reasoning = None
        cdet = getattr(u, "completion_tokens_details", None)
        if cdet is not None:
            reasoning = getattr(cdet, "reasoning_tokens", None)
        if hit is None and miss is None and cached is None:
            status, hit_tokens, miss_tokens = "unknown", None, None
        else:
            hit_tokens = hit if hit is not None else (cached if cached is not None else 0)
            miss_tokens = miss if miss is not None else max(0, prompt - (hit_tokens or 0))
            if hit is not None and miss is not None and prompt and hit + miss != prompt:
                status = "mismatch"
            elif hit_tokens == 0 and prompt:
                status = "zero"
            else:
                status = "reported"
            hit_tokens = min(hit_tokens, prompt) if prompt else hit_tokens
        return {"input_tokens": prompt, "output_tokens": output,
                "total_tokens": total,
                "cached_tokens": hit_tokens if status in ("reported", "zero") else None,
                "prompt_cache_hit_tokens": hit_tokens,
                "prompt_cache_miss_tokens": miss_tokens,
                "reasoning_tokens": reasoning,
                "cache_status": status}

    @staticmethod
    def _thinking_kwargs(protocol: str | None, level: str | None) -> dict:
        if not protocol or protocol != "deepseek" or not level:
            return {}
        if level == "off":
            return {"extra_body": {"thinking": {"type": "disabled"}}}
        if level in ("low", "high", "max"):
            return {"extra_body": {"thinking": {"type": "enabled"},
                                   "reasoning_effort": level}}
        return {}

    async def _call(self, messages: list[dict], *, max_tokens: int = 2000,
                    json_mode: bool = False, stream: bool = False,
                    thinking_level: str | None = None):
        kwargs = dict(model=self.config.model, messages=messages,
                      temperature=0, max_tokens=max_tokens)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if stream:
            kwargs["stream"] = True
            kwargs["stream_options"] = {"include_usage": True}
        kwargs.update(self._thinking_kwargs(self.protocol, thinking_level))
        return await self._client.chat.completions.create(**kwargs)

    async def complete_json(self, system: str, user: str, *,
                            task_id: str | None = None, max_tokens: int = 2000,
                            meta: dict | None = None, messages: list[dict] | None = None,
                            thinking_level: str | None = None) -> dict:
        if not self.config.ready or self._client is None:
            raise ServiceError("config_missing", "模型配置还未就绪，请补齐 API 地址、API Key 和模型标识后重启后端。", 503)
        messages = messages or [{"role": "system", "content": system},
                                {"role": "user", "content": user}]
        if meta is not None and thinking_level:
            meta = {**meta, "thinking_level": thinking_level}
        last: ServiceError | None = None
        for attempt in range(self.max_retries + 1):
            start = time.monotonic()
            try:
                resp = await self._call(messages, max_tokens=max_tokens, json_mode=True,
                                        thinking_level=thinking_level)
                data = parse_json_content(resp.choices[0].message.content or "")
                self._record(meta, self._usage(resp), time.monotonic() - start)
                logger.info("model ok task=%s attempt=%d ms=%d",
                            task_id, attempt, int((time.monotonic() - start) * 1000))
                return data
            except ServiceError as e:
                last = e
            except Exception as exc:  # openai SDK 异常
                last = _map_openai_error(exc)
            self._record(meta, None, time.monotonic() - start, error_code=last.code)
            logger.warning("model fail task=%s attempt=%d code=%s ms=%d",
                           task_id, attempt, last.code, int((time.monotonic() - start) * 1000))
            if last.payload.get("retryable", last.code in RETRYABLE_CODES) \
                    and attempt < self.max_retries:
                await asyncio.sleep(0.5 * (2 ** attempt))
                continue
            raise last
        raise last  # pragma: no cover

    async def complete_text(self, system: str, user: str, *,
                            task_id: str | None = None, max_tokens: int = 2000,
                            meta: dict | None = None, messages: list[dict] | None = None,
                            thinking_level: str | None = None) -> str:
        """自由文本回复（V2 回复路径，不强制 JSON）。"""
        if not self.config.ready or self._client is None:
            raise ServiceError("config_missing", "模型配置还未就绪，请在设置中配置服务商。", 503)
        messages = messages or [{"role": "system", "content": system},
                                {"role": "user", "content": user}]
        if meta is not None and thinking_level:
            meta = {**meta, "thinking_level": thinking_level}
        last: ServiceError | None = None
        for attempt in range(self.max_retries + 1):
            start = time.monotonic()
            try:
                resp = await self._call(messages, max_tokens=max_tokens, json_mode=False,
                                        thinking_level=thinking_level)
                text = resp.choices[0].message.content or ""
                self._record(meta, self._usage(resp), time.monotonic() - start)
                return text
            except Exception as exc:
                last = _map_openai_error(exc)
            self._record(meta, None, time.monotonic() - start, error_code=last.code)
            if last.payload.get("retryable", last.code in RETRYABLE_CODES) \
                    and attempt < self.max_retries:
                await asyncio.sleep(0.5 * (2 ** attempt))
                continue
            raise last
        raise last  # pragma: no cover

    async def complete_text_stream(self, system: str, user: str, *,
                                   task_id: str | None = None, max_tokens: int = 2000,
                                   meta: dict | None = None, on_delta=None,
                                   messages: list[dict] | None = None,
                                   thinking_level: str | None = None) -> str:
        """流式回复：逐段回调 on_delta；服务商拒绝流式时退回整段生成。"""
        if not self.config.ready or self._client is None:
            raise ServiceError("config_missing", "模型配置还未就绪，请在设置中配置服务商。", 503)
        messages = messages or [{"role": "system", "content": system},
                                {"role": "user", "content": user}]
        if meta is not None and thinking_level:
            meta = {**meta, "thinking_level": thinking_level}
        start = time.monotonic()
        parts: list[str] = []
        usage = None
        try:
            stream = await self._call(messages, max_tokens=max_tokens, json_mode=False,
                                      stream=True, thinking_level=thinking_level)
            async for chunk in stream:
                if getattr(chunk, "usage", None):
                    usage = self._usage(chunk)
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0].delta, "content", None)
                if delta:
                    parts.append(delta)
                    if on_delta is not None:
                        res = on_delta(delta)
                        if hasattr(res, "__await__"):
                            await res
            text = "".join(parts)
            self._record(meta, usage, time.monotonic() - start)
            return text
        except ServiceError:
            raise
        except Exception as exc:
            err = _map_openai_error(exc)
            status = getattr(exc, "status_code", None)
            if not parts and status in (400, 404, 405, 422):
                # 服务商明确拒绝流式 → 同轮退回整段生成
                logger.info("stream rejected, fallback to full text: %s", err.code)
                return await self.complete_text(system, user, task_id=task_id,
                                               max_tokens=max_tokens, meta=meta,
                                               messages=messages,
                                               thinking_level=thinking_level)
            self._record(meta, usage, time.monotonic() - start, error_code=err.code)
            if parts:
                raise ServiceError("stream_interrupted",
                                   "回复中断，已保留已生成的片段，可重试原请求。",
                                   502, retryable=True)
            raise err

    async def check(self) -> dict:
        """连接检查：一条简短的真实生成请求。返回脱敏状态。"""
        status = self.config.public_status()
        if not self.config.ready or self._client is None:
            return {**status, "ok": False,
                    "error": {"code": "config_missing", "message": "模型配置还未就绪"}}
        start = time.monotonic()
        try:
            resp = await self._call(
                [{"role": "user", "content": "连接检查：请只回复 OK"}], max_tokens=8)
            text = (resp.choices[0].message.content or "").strip()[:40]
            return {**status, "ok": True,
                    "latency_ms": int((time.monotonic() - start) * 1000), "reply": text}
        except ServiceError as e:
            return {**status, "ok": False, "error": {"code": e.code, "message": e.message}}
        except Exception as exc:
            e = _map_openai_error(exc)
            msg = e.message
            if self.config.api_key and self.config.api_key in msg:
                msg = msg.replace(self.config.api_key, "***")
            return {**status, "ok": False, "error": {"code": e.code, "message": msg}}
