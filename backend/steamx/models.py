"""跨模块共用的数据结构。"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PresenceRow:
    id: int
    steamid: str
    state: int
    game_id: str | None
    game_name: str | None
    client: str | None
    started_at: float
    ended_at: float
    is_open: bool

    @property
    def duration(self) -> float:
        return max(0.0, self.ended_at - self.started_at)
