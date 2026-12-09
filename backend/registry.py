"""模型注册表：按角色/ provider 解析凭据并缓存客户端；无 provider 时回退环境变量。"""
from __future__ import annotations

from .config import ModelConfig
from .llm import ModelClient


class Registry:
    def __init__(self, store, env_config: ModelConfig, metering=None):
        self.store = store
        self.env_config = env_config
        self.metering = metering
        self._cache: dict[tuple, ModelClient] = {}
        self._override = None  # 测试注入的可替换客户端

    def _client(self, cfg: ModelConfig, provider_id=None) -> ModelClient:
        key = (cfg.base_url, cfg.model, cfg.api_key)
        if key not in self._cache:
            self._cache[key] = ModelClient(cfg, metering=self.metering, provider_id=provider_id)
        return self._cache[key]

    def client_for(self, role: str | None = None) -> ModelClient:
        if self._override is not None:
            return self._override
        cred = self.store.resolve(role) if self.store else None
        if cred:
            cfg = ModelConfig(cred["base_url"], cred["api_key"], cred["model"])
            return self._client(cfg, cred["provider_id"])
        return self._client(self.env_config)

    def client_for_provider(self, provider_id: str, model_id: str) -> ModelClient:
        if self._override is not None:
            return self._override
        cred = self.store.credentials(provider_id, model_id)
        cfg = ModelConfig(cred["base_url"], cred["api_key"], cred["model"])
        return self._client(cfg, provider_id)

    def configured(self) -> bool:
        if self._override is not None:
            return True
        if self.store:
            for p in self.store.list_public():
                if p.get("enabled", True) and p.get("has_key"):
                    return True
        return self.env_config.ready

    def effective_for_thread(self, thread: dict) -> dict:
        """会话生效回复模型：显式选择 → 回复角色 → 环境变量。"""
        pid, mid = thread.get("reply_provider_id"), thread.get("reply_model_id")
        if pid and mid:
            try:
                self.store.get(pid)
                model_ids = [m["id"] for m in self.store.get(pid)["models"]]
                from .providers import TEMPLATES
                tpl = self.store.get(pid).get("template") or ""
                known = TEMPLATES.get(tpl, {}).get("models", [])
                if mid in model_ids or mid in known:
                    cred = self.store.credentials(pid, mid)
                    if cred["api_key"]:
                        return {"provider_id": pid, "model_id": mid, "source": "thread",
                                "valid": True}
            except ServiceError:
                pass
            return {"provider_id": pid, "model_id": mid, "source": "thread", "valid": False}
        role = self.store.resolve("reply") if self.store else None
        if role:
            return {"provider_id": role["provider_id"], "model_id": role["model"],
                    "source": "role", "valid": True}
        env = self.env_config
        return {"provider_id": None, "model_id": env.model, "source": "env",
                "valid": env.ready}

    def client_for_thread(self, thread: dict) -> ModelClient:
        eff = self.effective_for_thread(thread)
        if eff["source"] == "thread":
            if not eff["valid"]:
                raise ServiceError("model_invalid",
                                   "当前会话选择的模型已失效，请重新选择或恢复默认", 409,
                                   model=eff)
            return self.client_for_provider(eff["provider_id"], eff["model_id"])
        return self.client_for("reply")

    def status(self) -> dict:
        active = self.store.data.get("active") if self.store else None
        roles = {}
        if self.store:
            from .providers import ROLES, TEMPLATES
            for role in ROLES:
                sel = (self.store.data.get("roles") or {}).get(role)
                if not sel:
                    pid = active.get("provider_id") if active else "env"
                    mid = active.get("model_id") if active else self.env_config.model
                    roles[role] = {"provider_id": pid, "model_id": mid,
                                   "inherited": True, "valid": bool(mid),
                                   "source": "active" if active else "env"}
                    if not mid:
                        roles[role]["reason"] = "未配置模型"
                    continue
                pid, mid = sel.get("provider_id"), sel.get("model_id")
                item = {"provider_id": pid, "model_id": mid, "inherited": False,
                        "valid": False}
                try:
                    p = self.store.get(pid)
                    if not p.get("enabled", True):
                        item["reason"] = "服务商已禁用"
                    elif not p.get("key_enc"):
                        item["reason"] = "服务商未配置密钥"
                    else:
                        known = TEMPLATES.get(p.get("template") or "", {}).get("models", [])
                        if mid in [m["id"] for m in p["models"]] or mid in known:
                            item.update({"valid": True, "source": "role"})
                        else:
                            item["reason"] = "模型不在目录中"
                except ServiceError:
                    item["reason"] = "服务商不存在"
                roles[role] = item
        return {"configured": self.configured(),
                "active": active,
                "roles": roles,
                "providers": self.store.list_public() if self.store else [],
                "env_fallback": self.env_config.public_status()}
