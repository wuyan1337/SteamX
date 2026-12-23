"""好友圈子：按“彼此也是好友”的连线自动分组（Louvain），用户改过之后就以用户的为准。"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from typing import Any


def louvain(nodes: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    """返回社区列表，大的在前。结果只取决于输入，不随机。"""
    order = sorted(nodes)
    weights: dict[Any, dict[Any, float]] = {n: defaultdict(float) for n in order}
    for a, b in {tuple(sorted(e)) for e in edges if e[0] != e[1]}:
        weights[a][b] += 1
        weights[b][a] += 1
    members = {n: [n] for n in order}
    total = sum(sum(w.values()) for w in weights.values())
    if not total:
        return [[n] for n in order]
    while True:
        community = {n: n for n in weights}
        degree = {n: sum(w.values()) for n, w in weights.items()}  # 自环在聚合时已按两端计
        size = dict(degree)
        moved_any = False
        for _ in range(50):
            moved = False
            for n, near in weights.items():
                links: Counter[Any] = Counter()
                for other, w in near.items():
                    if other != n:
                        links[community[other]] += w
                home = community[n]
                size[home] -= degree[n]
                best, gain = home, links[home] - size[home] * degree[n] / total
                for c, w in links.items():
                    g = w - size[c] * degree[n] / total
                    if g > gain + 1e-9:
                        best, gain = c, g
                size[best] += degree[n]
                if best != home:
                    community[n], moved, moved_any = best, True, True
            if not moved:
                break
        if not moved_any:
            break
        merged: dict[Any, list[str]] = defaultdict(list)
        smaller: dict[Any, dict[Any, float]] = {}
        for n, c in community.items():
            merged[c] += members[n]
            row = smaller.setdefault(c, defaultdict(float))
            for other, w in weights[n].items():
                row[community[other]] += w
        weights, members = smaller, merged
    return sorted((sorted(m) for m in members.values()), key=lambda m: (-len(m), m[0]))


def known_edges(con: sqlite3.Connection, target: str) -> tuple[list[str], list[tuple[str, str]]]:
    friends = [r[0] for r in con.execute("SELECT friend FROM friend_edges WHERE steamid = ? AND removed_at IS NULL", (target,))]
    inside = set(friends)
    edges = {tuple(sorted((r[0], r[1]))) for r in con.execute(
        """SELECT e.steamid, e.friend FROM friend_edges e JOIN friend_edges t ON t.steamid = ? AND t.friend = e.steamid
           WHERE e.removed_at IS NULL AND t.removed_at IS NULL""", (target,)) if r[1] in inside}
    return friends, sorted(edges)


def _automatic(names: dict[str, str], friends: list[str], edges: list[tuple[str, str]]) -> list[dict[str, Any]]:
    degree = Counter(n for e in edges for n in e)
    out = []
    groups = [g for g in louvain([f for f in friends if degree[f]], edges) if len(g) >= 3]  # 两个人不算圈子
    for i, group in enumerate(groups, 1):
        hub = max(group, key=lambda n: (degree[n], n))
        out.append({"id": i, "name": None, "hub": names.get(hub) or hub, "members": group})
    return out


def circles(con: sqlite3.Connection, target: str) -> dict[str, Any]:
    friends, edges = known_edges(con, target)
    names = dict(con.execute("SELECT steamid, name FROM profiles").fetchall())
    saved = con.execute("SELECT id, name, hub FROM circles WHERE target = ? ORDER BY id", (target,)).fetchall()
    if not saved:
        groups = _automatic(names, friends, edges)
    else:
        home = dict(con.execute("SELECT friend, circle FROM circle_members WHERE target = ?", (target,)).fetchall())
        near = defaultdict(Counter)
        for a, b in edges:
            for x, y in ((a, b), (b, a)):
                if home.get(y):
                    near[x][home[y]] += 1
        for f in friends:  # 之后新加的好友，放进他认识的人最多的圈子
            if f not in home and near[f]:
                home[f] = near[f].most_common(1)[0][0]
        groups = [{"id": r["id"], "name": r["name"], "hub": r["hub"], "members": sorted(f for f in friends if home.get(f) == r["id"])}
                  for r in saved]
    grouped = {m for g in groups for m in g["members"]}
    return {"edited": bool(saved), "circles": groups, "rest": sorted(set(friends) - grouped), "edges": edges}


def freeze(con: sqlite3.Connection, target: str) -> dict[int, int]:
    """第一次手动修改前，把自动结果存下来。返回自动编号到存储编号的对照。"""
    current = circles(con, target)
    if current["edited"]:
        ids = {g["id"]: g["id"] for g in current["circles"]}
    else:
        ids = {}
        for g in current["circles"]:
            ids[g["id"]] = con.execute("INSERT INTO circles (target, name, hub) VALUES (?, NULL, ?)", (target, g["hub"])).lastrowid
    for g in current["circles"]:
        con.executemany("INSERT OR REPLACE INTO circle_members VALUES (?, ?, ?)", [(target, m, ids[g["id"]]) for m in g["members"]])
    con.executemany("INSERT OR IGNORE INTO circle_members VALUES (?, ?, NULL)", [(target, m) for m in current["rest"]])
    return ids
