"""模型注册表：全应用统一当前模型（服务商 active / 环境变量），兼容保存旧角色与会话选择。

新版执行只读取全局当前模型；旧角色覆盖与会话级模型仅保留展示，不再参与调用。
"""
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

    def _client(self, cfg: ModelConfig, provider_id=None, protocol=None) -> ModelClient:
        key = (cfg.base_url, cfg.model, cfg.api_key, provider_id, protocol)
        if key not in self._cache:
            self._cache[key] = ModelClient(cfg, metering=self.metering,
                                           provider_id=provider_id, protocol=protocol)
        return self._cache[key]

    def _protocol(self, provider_id: str | None) -> str | None:
        if not self.store or not provider_id:
            return None
        try:
            return self.store.get(provider_id).get("template")
        except Exception:
            return None

    def current(self) -> dict | None:
        """当前全局模型 {provider_id, model_id, base_url, api_key, model}。"""
        if not self.store:
            return None
        cred = self.store.resolve(None)
        if cred:
            return cred
        return None

    def client_for(self, role: str | None = None) -> ModelClient:
        """所有用途都使用全局当前模型；role 参数仅为调用点兼容保留。"""
        if self._override is not None:
            return self._override
        cred = self.current()
        if cred:
            cfg = ModelConfig(cred["base_url"], cred["api_key"], cred["model"])
            return self._client(cfg, cred["provider_id"],
                                self._protocol(cred["provider_id"]))
        return self._client(self.env_config)

    def client_for_provider(self, provider_id: str, model_id: str) -> ModelClient:
        if self._override is not None:
            return self._override
        cred = self.store.credentials(provider_id, model_id)
        cfg = ModelConfig(cred["base_url"], cred["api_key"], cred["model"])
        return self._client(cfg, provider_id, self._protocol(provider_id))

    def configured(self) -> bool:
        if self._override is not None:
            return True
        if self.current():
            return True
        if self.store:
            for p in self.store.list_public():
                if p.get("enabled", True) and p.get("has_key"):
                    return True
        return self.env_config.ready

    def effective(self) -> dict:
        cred = self.current()
        if cred:
            cap = self.store.thinking_capability(cred["provider_id"], cred["model"]) \
                if self.store else {"supported_levels": [], "default": None}
            return {"provider_id": cred["provider_id"], "model_id": cred["model"],
                    "model": cred["model"], "source": "active", "valid": True,
                    "thinking": cap}
        env = self.env_config
        return {"provider_id": None, "model_id": env.model, "model": env.model,
                "source": "env", "valid": env.ready,
                "thinking": {"supported_levels": [], "default": None}}

    def effective_for_thread(self, thread: dict) -> dict:
        """兼容旧字段：执行始终使用全局当前模型。"""
        eff = self.effective()
        override = None
        if thread.get("reply_provider_id") and thread.get("reply_model_id"):
            override = {"provider_id": thread["reply_provider_id"],
                        "model_id": thread["reply_model_id"]}
        out = dict(eff)
        out["legacy_thread_override"] = override
        return out

    def client_for_thread(self, thread: dict) -> ModelClient:
        return self.client_for(None)

    def status(self) -> dict:
        active = self.store.data.get("active") if self.store else None
        eff = self.effective()
        roles = {}
        if self.store:
            from .providers import ROLES
            for role in ROLES:
                sel = (self.store.data.get("roles") or {}).get(role)
                roles[role] = {"provider_id": (sel or {}).get("provider_id"),
                               "model_id": (sel or {}).get("model_id"),
                               "inherited": True, "valid": True,
                               "source": "active", "legacy": bool(sel)}
        return {"configured": self.configured(),
                "active": active,
                "effective": eff,
                "roles": roles,
                "providers": self.store.list_public() if self.store else [],
                "env_fallback": self.env_config.public_status()}
