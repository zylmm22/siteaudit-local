# -*- coding: utf-8 -*-
"""统一的业务异常类型，由 app.py 转换为结构化 HTTP 错误响应。"""
from __future__ import annotations


class ServiceError(Exception):
    """可预期业务错误，message 直接展示给用户。"""

    def __init__(self, message: str, status_code: int = 400, code: str = "service_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(ServiceError):
    def __init__(self, message: str, code: str = "not_found"):
        super().__init__(message, 404, code)


class ConflictError(ServiceError):
    def __init__(self, message: str, code: str = "conflict"):
        super().__init__(message, 409, code)


class ParseError(ServiceError):
    def __init__(self, message: str, code: str = "parse_error"):
        super().__init__(message, 422, code)


class ValidationError(ServiceError):
    def __init__(self, message: str, code: str = "validation_error"):
        super().__init__(message, 422, code)


class ExportError(ServiceError):
    def __init__(self, message: str, status_code: int = 500, code: str = "export_error"):
        super().__init__(message, status_code, code)
