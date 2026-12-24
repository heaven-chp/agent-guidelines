"""Shared contracts for input, planning and application."""

from dataclasses import dataclass
from pathlib import Path


class Error(Exception):
    def __init__(self, code: str, reason: str, **details):
        super().__init__(code, reason)
        self.code = code
        self.reason = reason
        self.details = details


@dataclass(frozen=True)
class Plan:
    root: Path
    plan_id: str
    changes: list[dict]
    before: dict[str, bytes | None]
    after: dict[str, bytes]
    modes: dict[str, int | None]
    preview: str | None = None


@dataclass(frozen=True)
class Source:
    catalog: dict
    files: dict[str, bytes]
    kind: str
    revision: str | None
