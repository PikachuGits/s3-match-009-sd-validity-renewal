"""服务层错误：携带 HTTP 语义状态码与机器可读 code。"""

from __future__ import annotations


class ServiceError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message