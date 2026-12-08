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

    def status(self) -> dict:
        active = self.store.data.get("active") if self.store else None
        return {"configured": self.configured(),
                "active": active,
                "roles": self.store.data.get("roles", {}) if self.store else {},
                "providers": self.store.list_public() if self.store else [],
                "env_fallback": self.env_config.public_status()}
