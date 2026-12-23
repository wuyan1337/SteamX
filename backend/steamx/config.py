"""配置：环境变量优先，其次读取工作目录的 .env。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

MIN, HOUR, DAY = 60, 3600, 86400


@dataclass(frozen=True)
class Settings:
    api_key: str = ""
    data_dir: Path = Path("data")
    presence_interval: float = 60
    target_library: float = 10 * MIN
    friend_library: float = 30 * MIN
    idle_library: float = 2 * HOUR
    idle_after: float = 7 * DAY
    target_friends: float = 30 * MIN
    friend_friends: float = DAY
    target_bans: float = 6 * HOUR
    friend_bans: float = DAY
    target_achievements: float = 15 * MIN
    target_badges: float = 6 * HOUR
    target_groups: float = DAY
    target_comments: float = 2 * HOUR
    target_details: float = 2 * HOUR
    target_screenshots: float = 6 * HOUR
    target_reviews: float = 6 * HOUR
    soft_limit: int = 80_000  # 超过后好友降频
    hard_limit: int = 95_000  # 超过后停止深度采集，只保留状态

    @property
    def db_path(self) -> Path:
        return self.data_dir / "steamx.sqlite3"


def _dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    if path.stat().st_mode & 0o077:
        raise SystemExit(f"{path} 权限过宽，请先执行：chmod 600 {path}")
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("'\"")
    return out


def load() -> Settings:
    env = {**_dotenv(Path(".env")), **os.environ}
    return Settings(api_key=env.get("STEAM_API_KEY", ""), data_dir=Path(env.get("STEAMX_DATA_DIR", "data")))
