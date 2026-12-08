"""应用统一错误类型。code 会透传到前端用于状态提示。"""
from __future__ import annotations


class ServiceError(Exception):
    """业务错误。

    code 约定：
      validation_error / invalid_directory / project_exists / not_found /
      request_conflict / scope_error / invalid_focus_target / invalid_state /
      config_missing / auth_error / model_unavailable / rate_limited / timeout /
      invalid_output / invalid_reference / export_failed / interrupted
    """

    def __init__(self, code: str, message: str, status_code: int = 400, **payload):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.payload = payload

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, **self.payload}
