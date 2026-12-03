from __future__ import annotations


class CtrlMapError(Exception):
    """Base exception with user-friendly message."""
    pass


class ConfigError(CtrlMapError):
    pass


class ApiError(CtrlMapError):
    pass


class AuthenticationError(ApiError):
    pass


class RequestRejectedError(ApiError):
    """The server returned an HTTP response that definitively rejected the request."""
    pass


class ItemNotFoundError(ApiError):
    pass
