from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

from ..config import RunConfig
from ..models import DiscoveryResult, Session, SourceRef


class Adapter(ABC):
    name: str

    @abstractmethod
    def detect(self, cfg: RunConfig) -> DiscoveryResult:
        ...

    @abstractmethod
    def list_sources(self, cfg: RunConfig, discovery: DiscoveryResult) -> List[SourceRef]:
        ...

    @abstractmethod
    def fingerprint(self, ref: SourceRef) -> tuple[int, Optional[float], str]:
        """Return (size, mtime_or_None, sha256)."""
        ...

    @abstractmethod
    def parse(self, ref: SourceRef) -> Session:
        ...


_REGISTRY: List[type] = []


def register(cls: type) -> type:
    _REGISTRY.append(cls)
    return cls


def get_adapters() -> List[Adapter]:
    from . import codex as _c  # noqa: F401
    from . import opencode as _o  # noqa: F401
    from . import stubs as _s  # noqa: F401
    return [cls() for cls in _REGISTRY]
