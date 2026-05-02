"""
Пакет middleware для бота.
"""
from .rate_limit import RateLimitMiddleware

__all__ = ["RateLimitMiddleware"]
