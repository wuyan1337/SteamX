"""配置：环境变量优先，其次工作目录的 .env。Steam Key 也可以在网页里填，存在数据目录。"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

MIN, HOUR, DAY = 60, 3600, 86400


@dataclass(frozen=True)
class Settings:
    api_key: str = ""
    key_from_env: bool = False
    leetify_key: str = ""
    leetify_key_from_env: bool = False
    data_dir: Path = Path("data")
    presence_interval: float = 60
    target_library: float = 2 * MIN
    target_library_full: float = 30 * MIN  # 目标平时只读最近玩过的游戏，隔这么久才读一次完整游戏库
    target_library_often: float = 6 * MIN  # 要勤读完整游戏库时的间隔。再密不行：同一个账号 4 小时读到四十多次就被 Steam 拒绝
    friend_library: float = 15 * MIN
    idle_library: float = 2 * HOUR
    private_library: float = 6 * HOUR
    idle_after: float = 7 * DAY
    target_friends: float = 5 * MIN
    friend_friends: float = DAY
    target_bans: float = 6 * HOUR
    friend_bans: float = DAY
    target_achievements: float = 10 * MIN
    target_badges: float = 6 * HOUR
    target_groups: float = DAY
    target_comments: float = 2 * HOUR
    target_details: float = 2 * HOUR
    target_aliases: float = DAY
    target_screenshots: float = 6 * HOUR
    target_artworks: float = 6 * HOUR
    target_guides: float = DAY
    target_reviews: float = 6 * HOUR
    target_cs2: float = 15 * MIN
    target_wishlist: float = HOUR
    target_look: float = 2 * HOUR
    library_budget: int = 2200  # 每 4 小时最多读多少次游戏库。Steam 给的上限不固定，被拒绝后会自动调低
    library_floor: int = 300  # 自动调低的下限
    soft_limit: int = 80_000  # 超过后好友降频
    hard_limit: int = 95_000  # 超过后停止深度采集，只保留状态

    @property
    def db_path(self) -> Path:
        return self.data_dir / "steamx.sqlite3"

    @property
    def key_path(self) -> Path:
        return self.data_dir / "steam_api_key"

    @property
    def leetify_key_path(self) -> Path:
        return self.data_dir / "leetify_api_key"


def write_secret(path: Path, text: str) -> None:
    """先写临时文件再替换，权限始终是 600。"""
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w") as f:
        f.write(text + "\n")
    tmp.replace(path)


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
    cfg = Settings(api_key=env.get("STEAM_API_KEY", ""), data_dir=Path(env.get("STEAMX_DATA_DIR") or "data"))
    if key := env.get("LEETIFY_API_KEY", "").strip():
        cfg = replace(cfg, leetify_key=key, leetify_key_from_env=True)
    elif cfg.leetify_key_path.is_file():
        cfg = replace(cfg, leetify_key=cfg.leetify_key_path.read_text().strip())
    if cfg.api_key:
        return replace(cfg, key_from_env=True)
    return replace(cfg, api_key=cfg.key_path.read_text().strip()) if cfg.key_path.is_file() else cfg
