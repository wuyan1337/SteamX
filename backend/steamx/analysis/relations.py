"""好友之间的连线。"""
from __future__ import annotations

import sqlite3


def mutual_edges(con: sqlite3.Connection, target: str) -> list[tuple[str, str]]:
    """目标的好友之间，谁和谁也是好友。"""
    inside = {r[0] for r in con.execute("SELECT friend FROM friend_edges WHERE steamid = ? AND removed_at IS NULL", (target,))}
    edges = {tuple(sorted((r[0], r[1]))) for r in con.execute(
        """SELECT e.steamid, e.friend FROM friend_edges e JOIN friend_edges t ON t.steamid = ? AND t.friend = e.steamid
           WHERE e.removed_at IS NULL AND t.removed_at IS NULL""", (target,)) if r[1] in inside}
    return sorted(edges)
