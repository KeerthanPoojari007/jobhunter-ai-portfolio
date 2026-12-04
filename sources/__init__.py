"""Permitted source adapters; live integrations are intentionally unconfigured."""
from .base import JobSourceAdapter, SourceUnavailable

__all__ = ["JobSourceAdapter", "SourceUnavailable"]
