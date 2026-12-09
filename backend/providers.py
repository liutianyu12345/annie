"""Provider 存储：多 provider＋模型列表＋DPAPI 加密密钥＋目录＋角色选择。

密钥仅后端持有；API 只返回掩码。落盘 providers.json 中密钥为 DPAPI 密文（当前用户 scope）。
"""
from __future__ import annotations

import ctypes
import json
import re
import base64
from pathlib import Path

from .errors import ServiceError

TEMPLATES = {
    "deepseek": {"name": "DeepSeek", "base_url": "https://api.deepseek.com/v1",
                 "models": ["deepseek-flash", "deepseek-chat", "deepseek-reasoner"]},
    "openai": {"name": "OpenAI", "base_url": "https://api.openai.com/v1",
               "models": ["gpt-4o", "gpt-4o-mini"]},
    "anthropic": {"name": "Anthropic（OpenAI 兼容端点）",
                  "base_url": "https://api.anthropic.com/v1/",
                  "models": ["claude-3-5-sonnet-latest"]},
    "kimi": {"name": "Kimi", "base_url": "https://api.moonshot.cn/v1",
             "models": ["moonshot-v1-8k", "moonshot-v1-32k"]},
    "qwen": {"name": "Qwen", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
             "models": ["qwen-plus", "qwen-max"]},
    "mimo": {"name": "MiMo", "base_url": "https://api.xiaomimimo.com/v1",
             "models": ["mimo-v2.6-flash", "mimo-v2.6-pro"]},
}
KNOWN_CONTEXT = {"deepseek-flash": 131072,
    "deepseek-chat": 131072, "deepseek-reasoner": 131072,
    "gpt-4o": 128000, "gpt-4o-mini": 128000,
    "moonshot-v1-8k": 8192, "moonshot-v1-32k": 32768,
    "qwen-plus": 131072, "qwen-max": 32768,
    "mimo-v2.6-flash": 262144, "mimo-v2.6-pro": 262144,
    "claude-3-5-sonnet-latest": 200000,
}
DEEPSEEK_THINKING = {"supported_levels": ["off", "low", "high", "max"],
                     "default": "high"}
MODEL_THINKING = {"deepseek-flash": DEEPSEEK_THINKING,
                  "deepseek-chat": DEEPSEEK_THINKING,
                  "deepseek-reasoner": DEEPSEEK_THINKING}
ROLES = ("reply", "judge", "report_evidence", "report_draft")


# ---------- DPAPI ----------

class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _crypt32():
    return ctypes.windll.crypt32


def dpapi_protect(data: bytes) -> bytes:
    blob_in = _BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char)))
    blob_out = _BLOB()
    ok = _crypt32().CryptProtectData(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise ServiceError("crypto_error", "DPAPI 加密失败", 500)
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def dpapi_unprotect(data: bytes) -> bytes:
    blob_in = _BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data), ctypes.POINTER(ctypes.c_char)))
    blob_out = _BLOB()
    ok = _crypt32().CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise ServiceError("crypto_error", "DPAPI 解密失败（密钥可能属于其他 Windows 用户）", 500)
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return key[:3] + "****" + key[-4:]


# ---------- 校验（仿 slothy providerForm） ----------

def validate_provider(p: dict, has_saved_key: bool) -> None:
    pid = (p.get("id") or "").strip()
    if not re.match(r"^[a-z][a-z0-9-]{0,47}$", pid):
        raise ServiceError("validation_error", "provider id 需为小写字母开头的 slug（≤48）")
    name = (p.get("name") or "").strip()
    if not name or len(name) > 80:
        raise ServiceError("validation_error", "provider 名称必填且 ≤80 字")
    url = (p.get("base_url") or "").strip()
    from urllib.parse import urlparse
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ServiceError("validation_error", "base_url 需为 http/https 且不含凭据/查询/片段")
    if not (p.get("api_key") or "").strip() and not has_saved_key:
        raise ServiceError("validation_error", "API Key 必填")
    models = p.get("models") or []
    if not models or len(models) > 200:
        raise ServiceError("validation_error", "模型列表需 1..200 项")
    seen = set()
    for m in models:
        mid = m.get("id") or ""
        if not re.match(r"^[^\s\x00-\x1f]{1,128}$", mid):
            raise ServiceError("validation_error", f"模型 id 不合法：{mid}")
        if mid in seen:
            raise ServiceError("validation_error", f"模型重复：{mid}")
        seen.add(mid)
        cw = m.get("context_window")
        if cw is not None and (not isinstance(cw, int) or cw < 1024 or cw > 10_000_000):
            raise ServiceError("validation_error", f"上下文窗口不合法：{mid}")


class ProviderStore:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "providers.json"
        self.data = {"providers": [], "active": None, "roles": {}, "prices": {}}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self):
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_public(self) -> list[dict]:
        out = []
        for p in self.data["providers"]:
            out.append({**{k: v for k, v in p.items() if k != "key_enc"},
                        "key_masked": mask_key(self._key(p)), "has_key": bool(p.get("key_enc"))})
        return out

    def _key(self, p: dict) -> str:
        if not p.get("key_enc"):
            return ""
        return dpapi_unprotect(base64.b64decode(p["key_enc"])).decode("utf-8")

    def get(self, pid: str) -> dict:
        for p in self.data["providers"]:
            if p["id"] == pid:
                return p
        raise ServiceError("not_found", f"provider 不存在：{pid}", 404)

    def credentials(self, pid: str, model_id: str) -> dict:
        p = self.get(pid)
        if not p.get("enabled", True):
            raise ServiceError("config_missing", f"provider 已禁用：{pid}", 503)
        return {"base_url": p["base_url"], "api_key": self._key(p), "model": model_id,
                "provider_id": pid}

    def upsert(self, payload: dict) -> dict:
        pid = (payload.get("id") or "").strip()
        existing = next((p for p in self.data["providers"] if p["id"] == pid), None)
        validate_provider(payload, has_saved_key=bool(existing and existing.get("key_enc")))
        rec = {
            "id": pid, "name": payload["name"].strip(),
            "template": payload.get("template") or None,
            "protocol": "openai", "base_url": payload["base_url"].strip(),
            "enabled": bool(payload.get("enabled", True)),
            "models": [{"id": m["id"], "name": m.get("name"),
                        "context_window": m.get("context_window")} for m in payload["models"]],
        }
        if (payload.get("api_key") or "").strip():
            rec["key_enc"] = base64.b64encode(dpapi_protect(payload["api_key"].strip().encode())).decode()
        elif existing:
            rec["key_enc"] = existing.get("key_enc")
        if existing:
            self.data["providers"] = [rec if p["id"] == pid else p for p in self.data["providers"]]
        else:
            self.data["providers"].append(rec)
        if not self.data.get("active"):
            self.data["active"] = {"provider_id": pid, "model_id": rec["models"][0]["id"]}
        self._save()
        return rec

    def delete(self, pid: str):
        self.get(pid)
        self.data["providers"] = [p for p in self.data["providers"] if p["id"] != pid]
        if self.data.get("active", {}) and self.data["active"].get("provider_id") == pid:
            self.data["active"] = None
        self.data["roles"] = {k: v for k, v in self.data.get("roles", {}).items()
                              if v.get("provider_id") != pid}
        self._save()

    def catalog(self) -> list[dict]:
        out = []
        for p in self.data["providers"]:
            if not p.get("enabled", True):
                continue
            known = TEMPLATES.get(p.get("template") or "", {}).get("models", [])
            ids = list(dict.fromkeys([m["id"] for m in p["models"]] + known))
            for mid in ids:
                meta = next((m for m in p["models"] if m["id"] == mid), {})
                out.append({"id": mid, "provider_id": p["id"], "provider_name": p["name"],
                            "name": meta.get("name") or mid,
                            "context_window": meta.get("context_window") or KNOWN_CONTEXT.get(mid),
                            "thinking": self.thinking_capability(p["id"], mid)})
        return out

    def thinking_capability(self, provider_id: str, model_id: str) -> dict:
        try:
            p = self.get(provider_id)
        except ServiceError:
            return {"supported_levels": [], "default": None}
        if p.get("template") != "deepseek":
            return {"supported_levels": [], "default": None}
        return MODEL_THINKING.get(model_id) or {"supported_levels": [], "default": None}

    def resolve(self, role: str | None = None) -> dict | None:
        sel = (self.data.get("roles") or {}).get(role) if role else None
        sel = sel or self.data.get("active")
        if not sel:
            return None
        try:
            return self.credentials(sel["provider_id"], sel["model_id"])
        except ServiceError:
            return None

    def set_active(self, provider_id: str, model_id: str):
        p = self.get(provider_id)
        if model_id not in [m["id"] for m in p["models"]] and \
                model_id not in TEMPLATES.get(p.get("template") or "", {}).get("models", []):
            raise ServiceError("validation_error", "模型不在该 provider 目录中")
        self.data["active"] = {"provider_id": provider_id, "model_id": model_id}
        self._save()

    def set_role(self, role: str, sel: dict | None):
        if role not in ROLES:
            raise ServiceError("validation_error", f"未知角色：{role}")
        roles = self.data.setdefault("roles", {})
        if sel is None:
            roles.pop(role, None)
        else:
            self.get(sel["provider_id"])
            roles[role] = {"provider_id": sel["provider_id"], "model_id": sel["model_id"]}
        self._save()

    def import_env(self, env: dict) -> dict | None:
        base = env.get("PERSONAL_AGENT_BASE_URL")
        key = env.get("PERSONAL_AGENT_API_KEY")
        model = env.get("PERSONAL_AGENT_MODEL")
        if not (base and key and model):
            return None
        if any(p.get("base_url") == base for p in self.data["providers"]):
            return None
        return self.upsert({"id": "env-import", "name": "环境变量导入", "template": None,
                            "base_url": base, "api_key": key, "enabled": True,
                            "models": [{"id": model}]})

    def prices(self) -> dict:
        return self.data.get("prices", {})

    def set_prices(self, prices: dict):
        for mid, pr in prices.items():
            for k in ("input_per_m", "output_per_m"):
                v = pr.get(k)
                if v is not None and (not isinstance(v, (int, float)) or v < 0):
                    raise ServiceError("validation_error", f"单价不合法：{mid}.{k}")
        self.data["prices"] = prices
        self._save()
