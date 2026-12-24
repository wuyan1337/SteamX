"""Play that happened while a profile appeared offline, and time nobody was watching.

Steam shows nothing while someone uses the "Invisible" status or plays in Steam's offline
mode, but the library keeps counting: playtime grows and achievements unlock. Comparing
those with what the tracker saw recovers some of that hidden play.

The rules are conservative on purpose:

* Only time the tracker *observed as offline* can hold hidden play. Time it was not
  watching (tracker stopped, Steam unreachable, profile private) does not, except gaps of up
  to `BRIDGE` with "offline" on both sides. Playtime that could have been earned during a
  longer gap is put down to the gap.
* While a game runs, Steam adds playtime in steps of exactly 30 minutes counted from launch,
  and the remainder on exit. That gives start and end of every session (see `_fit`).
* Visible play of the same game explains playtime first, including play that Steam reports
  up to `LAG` later. Time spent visibly online without a game also counts against hidden
  play, in case Steam simply did not show the game.
* Steam gives the owner of the API key exact "last played" times: the launch, then the exit. When
  they agree with the playtime, they are used as they are, also while visibly online (`_exact`).
* A playtime increase is only used when the library check before it is known, so the window
  it covers is exact (library checks are recorded since schema v3).
* Playtime that only shows up long after it was earned (Steam's offline mode syncing later)
  cannot be placed in time and is left out.

The result is as precise as the library checks are frequent; `margin` says how far off start
and end can be. Playtime mixed with visible play is only placed roughly (no margin).
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise

from ..models import PresenceRow

Interval = tuple[float, float]

HIDDEN_CLIENT = "hidden"  # client marker of presence rows inferred by this module
LAG = 2 * 3600  # Steam can report playtime this long after the play
MIN_HIDDEN = 15 * 60  # smallest unexplained playtime worth reporting
ROUNDING = 60  # playtime counters are whole minutes
VISIBLE_SLACK = 5 * 60  # Steam counts launch time and the tracker polls; visible play is approximate
UNLOCK_LEAD = 10 * 60  # an achievement unlock proves play shortly before it
EXTEND_GAP = 45 * 60  # unlocks this close together belong to one hidden session
NEAR_VISIBLE = 10 * 60  # evidence this close to visible play is not hidden play
COVER_GAP = 180  # presence rows closer than this count as one continuous observation
TICK = 30 * 60  # Steam's playtime step while a game is running
FIT_ERROR = 90  # minute rounding and request delays
BRIDGE = 3600  # an unwatched gap this short, offline on both sides, counts as offline
JOIN_GAP = 180  # hidden blocks of one game closer than this are one session


@dataclass
class HiddenPlay:
    start: float
    end: float
    appid: int | None
    game: str | None
    evidence: set[str] = field(default_factory=set)  # playtime | achievement | last_played
    margin: float | None = None  # start and end are off by at most this; None: rough placement
    online: bool = False  # the profile showed online without a game, not offline
    open: bool = False  # no exit seen: `end` is only how far the playtime reaches

    @property
    def seconds(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def strong(self) -> bool:
        """Two independent kinds of evidence (e.g. playtime grew and an achievement unlocked)."""
        return len(self.evidence & {"playtime", "achievement"}) >= 2 or (
            "playtime" in self.evidence and "last_played" in self.evidence
        )

    def to_dict(self) -> dict:
        return {
            "start": self.start,
            "end": self.end,
            "appid": self.appid,
            "game": self.game,
            "evidence": sorted(self.evidence),
            "strong": self.strong,
            "margin": self.margin,
            "online": self.online,
            "open": self.open,
        }


# --------------------------------------------------------------------------- #
# Interval helpers (all lists sorted and non-overlapping)
# --------------------------------------------------------------------------- #
def merge(intervals: Iterable[Interval], gap: float = 0.0) -> list[Interval]:
    out: list[list[float]] = []
    for a, b in sorted(intervals):
        if b <= a:
            continue
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def subtract(base: Sequence[Interval], cut: Sequence[Interval]) -> list[Interval]:
    out: list[Interval] = []
    cut = merge(cut)
    for a, b in base:
        t = a
        for c, d in cut:
            if d <= t or c >= b:
                continue
            if c > t:
                out.append((t, c))
            t = max(t, d)
            if t >= b:
                break
        if t < b:
            out.append((t, b))
    return out


def clip(intervals: Sequence[Interval], lo: float, hi: float) -> list[Interval]:
    """Parts of sorted, non-overlapping `intervals` inside [lo, hi]."""
    start = max(0, bisect_right(intervals, (lo, float("inf"))) - 1)
    out = []
    for a, b in intervals[start:]:
        if a >= hi:
            break
        if b > lo:
            out.append((max(a, lo), min(b, hi)))
    return out


def length(intervals: Iterable[Interval]) -> float:
    return sum(b - a for a, b in intervals)


def _containing(intervals: Sequence[Interval], t: float) -> Interval | None:
    i = bisect_right(intervals, (t, float("inf"))) - 1
    if i >= 0 and intervals[i][0] <= t <= intervals[i][1]:
        return intervals[i]
    return None


def _near(intervals: Sequence[Interval], t: float, margin: float) -> bool:
    return bool(clip(intervals, t - margin, t + margin))


# --------------------------------------------------------------------------- #
# Coverage
# --------------------------------------------------------------------------- #
def covered(rows: Iterable[PresenceRow]) -> list[Interval]:
    """When the tracker was actually watching this profile."""
    return merge(((r.started_at, r.ended_at) for r in rows), gap=COVER_GAP)


def untracked_periods(rows: Sequence[PresenceRow], since: float, until: float) -> list[Interval]:
    """Stretches inside [since, until] with no observation at all: unknown, never offline."""
    if until <= since:
        return []
    return [(a, b) for a, b in subtract([(since, until)], covered(rows)) if b - a >= COVER_GAP]


# --------------------------------------------------------------------------- #
# Detection
# --------------------------------------------------------------------------- #
def _app(ref: str) -> int | None:
    head = str(ref).split(":", 1)[0]
    return int(head) if head.isdigit() else None


def _take_backward(room: Sequence[Interval], amount: float, anchor: float) -> list[Interval]:
    """`amount` seconds of `room`, as close as possible before `anchor` (then after it)."""
    before = [(a, min(b, anchor)) for a, b in room if a < anchor]
    after = [(max(a, anchor), b) for a, b in room if b > anchor]
    picked: list[Interval] = []
    need = amount
    for a, b in reversed(before):
        if need <= 0:
            break
        take = min(need, b - a)
        picked.append((b - take, b))
        need -= take
    for a, b in after:
        if need <= 0:
            break
        take = min(need, b - a)
        picked.append((a, a + take))
        need -= take
    return merge(picked)


def _take_forward(room: Sequence[Interval], amount: float, start: float) -> list[Interval]:
    """`amount` seconds of `room` from `start` on (a session that went on after a check)."""
    picked: list[Interval] = []
    need = amount
    for a, b in room:
        if b <= start or need <= 0:
            continue
        a = max(a, start)
        take = min(need, b - a)
        picked.append((a, a + take))
        need -= take
    return merge(picked)


def _fit(growths: Iterable[tuple[float, float, float] | None]) -> list[tuple[float, float, float]]:
    """Sessions (start, end, margin) behind playtime growths (check before, check after, seconds).

    A session launched at S shows S+30min, S+60min, ... and the remainder on exit, so each growth
    narrows down S; one that fits no running session starts a new one. None separates growths
    that cannot belong together. When checks are far apart, the last steps before an exit may
    belong to the next session instead: the middle split is used and the margin covers them all.
    """
    out: list[tuple[float, float, float]] = []
    exits: list[tuple[float, float, float] | None] = []  # the growth that ended each session
    cur: tuple[float, float, float] | None = None  # earliest start, latest start, seconds played
    free = float("-inf")  # the previous session ended no earlier than this

    def close() -> None:
        nonlocal cur, free
        if cur:
            a, b, played = cur
            out.append(((a + b) / 2, (a + b) / 2 + played, (b - a) / 2))
            exits.append(last if last and last[2] % TICK else None)
            free, cur = a + played, None

    last: tuple[float, float, float] | None = None
    for growth in growths:
        if growth is None:
            close()
            if exits:
                exits[-1] = None
            continue
        before, after, seconds = growth
        if cur:
            played = cur[2] + seconds
            a, b = max(cur[0], before - played - FIT_ERROR), min(cur[1], after - played + FIT_ERROR)
            if a <= b:
                cur = (a, b, played)
            else:
                close()
        if cur is None:
            b = after - seconds
            cur = (min(b, max(before - seconds, free)), b, seconds)
        last = growth
        if seconds % TICK:
            close()  # a remainder: the game was closed
    last = None
    close()
    for i, exit_growth in enumerate(exits[:-1]):
        if exit_growth is None:
            continue
        (start, end, margin), (next_start, next_end, next_margin) = out[i], out[i + 1]
        before, after, seconds = exit_growth
        if next_start - next_margin > after:
            continue  # the next session was launched after this check
        most = min(seconds - 1, end + margin - before) // TICK
        if most > 0:
            shift, extra = (most + 1) // 2 * TICK, max((most + 1) // 2, most // 2) * TICK
            out[i] = (start, end - shift, margin + extra)
            out[i + 1] = (next_start - shift, next_end, next_margin + extra)
    return out


def _exact(samples: Sequence[dict]) -> list[tuple[int, int, float, float]]:
    """Sessions (launch sample, exit sample, start, end) whose "last played" times match the playtime."""
    out: list[tuple[int, int, float, float]] = []
    launch: int | None = None
    for i in range(1, len(samples)):
        prev, cur = samples[i - 1], samples[i]
        moved = cur.get("last_played") and prev.get("last_played") and cur["last_played"] > prev["last_played"]
        if cur["minutes"] == prev["minutes"]:
            launch = i if moved else launch
        elif launch is not None and moved:
            start, end = float(samples[launch]["last_played"]), float(cur["last_played"])
            if abs(end - start - (cur["minutes"] - samples[launch]["minutes"]) * 60) > FIT_ERROR:
                launch = None
                continue
            if out and out[-1][0] == launch:
                out.pop()
            out.append((launch, i, start, end))
    return out


def detect_hidden_play(
    rows: Sequence[PresenceRow],
    playtime: Sequence[dict],
    checks: Sequence[float],
    unlocks: Iterable[tuple[str, float]] = (),
    last_played: Iterable[tuple[str, float]] = (),
    names: dict[int, str] | None = None,
) -> list[HiddenPlay]:
    """Hidden play found in the evidence. Every interval lies inside observed-offline time.

    rows        - observed presence (inferred rows are ignored)
    playtime    - library playtime samples {"appid", "at", "minutes"} (database.playtime_log)
    checks      - times the library was read (database.library_checks)
    unlocks     - (ref "appid:apiname", unlock time) achievement points
    last_played - (ref "appid:timestamp", timestamp) library "last played" points
    """
    names = names or {}
    rows = sorted((r for r in rows if r.client != HIDDEN_CLIENT), key=lambda r: r.started_at)
    if not rows:
        return []
    watched = covered(rows)
    offline = merge(((r.started_at, r.ended_at) for r in rows if r.state == 0), gap=COVER_GAP)
    bridges = [(a.ended_at, b.started_at) for a, b in pairwise(rows)
               if a.state == b.state == 0 and COVER_GAP < b.started_at - a.ended_at <= BRIDGE]
    watched, offline = merge([*watched, *bridges], gap=COVER_GAP), merge([*offline, *bridges], gap=COVER_GAP)
    visible_any = merge(((r.started_at, r.ended_at) for r in rows if r.state != 0), gap=COVER_GAP)
    online_idle = merge((r.started_at, r.ended_at) for r in rows if r.state != 0 and not (r.game_id or r.game_name))
    visible: dict[str, list[Interval]] = defaultdict(list)
    for r in rows:
        if r.state != 0 and r.game_id:
            visible[str(r.game_id)].append((r.started_at, r.ended_at))
    visible = {k: merge(v, gap=COVER_GAP) for k, v in visible.items()}
    found: list[HiddenPlay] = []

    def claimed(exclude: HiddenPlay | None = None) -> list[Interval]:
        return merge((h.start, h.end) for h in found if h is not exclude and h.end > h.start)

    lp_by_app: dict[int, list[float]] = defaultdict(list)
    for ref, at in last_played:
        app = _app(ref)
        if app is not None:
            lp_by_app[app].append(float(at))
    for values in lp_by_app.values():
        values.sort()

    # -- 1. playtime that visible play cannot explain ---------------------------------
    checks = sorted(float(c) for c in checks)
    by_app: dict[int, list[dict]] = defaultdict(list)
    for sample in playtime:
        by_app[int(sample["appid"])].append(sample)
    for appid, samples in sorted(by_app.items()):
        samples.sort(key=lambda x: x["at"])
        seen = visible.get(str(appid), [])
        lp = lp_by_app.get(appid, [])
        pool: list[list[float]] = []  # [end, seconds left] of visible play not used up yet
        added_until = float("-inf")
        carry = 0.0  # a small unexplained amount from the previous check, if play went on
        session_end: float | None = None  # end of the hidden block placed at the previous check
        growths: list[tuple[float, float, float] | None] = []  # growth earned entirely while offline
        fit_played: list[float] = []  # "last played" times that support those
        exact: set[int] = set()
        for first, last, start, end in _exact(samples):
            exact.update(range(first + 1, last + 1))
            pieces = subtract([(start, end)], seen)
            if length(pieces) < MIN_HIDDEN or sum(length(clip(watched, a, b)) for a, b in pieces) < length(pieces) / 2:
                continue  # it was visible, or nobody was watching
            for a, b in pieces:
                online = length(clip(online_idle, a, b)) > length(clip(offline, a, b))
                found.append(HiddenPlay(a, b, appid, names.get(appid), {"playtime", "last_played"}, ROUNDING, online))
        for n, (prev, cur) in enumerate(pairwise(samples), 1):
            t = float(cur["at"])
            if n in exact:
                pool.clear()
                added_until, carry, session_end = max(added_until, t), 0.0, None
                growths.append(None)
                continue
            i = bisect_left(checks, t) - 1
            if i < 0 or checks[i] < float(prev["at"]) - 1:
                # The window is unknown (data from before library checks were recorded).
                added_until = max(added_until, t)
                pool.clear()
                carry = 0.0
                growths.append(None)
                continue
            t1 = checks[i]
            delta = (int(cur["minutes"]) - int(prev["minutes"])) * 60.0
            lo = min(t1, t - max(delta, 0.0)) - LAG
            hi = t
            for a, b in clip(seen, max(added_until, lo), hi):
                pool.append([b, b - a])
            added_until = max(added_until, hi)
            pool = [p for p in pool if p[0] >= lo and p[1] > 0]
            follows = abs(t1 - float(prev["at"])) < 1  # the counter also grew at the check before
            carried, carry = (carry if follows else 0.0), 0.0
            if not follows:
                session_end = None
            if delta <= 0:
                session_end = None
                continue
            explained = 0.0
            while pool and explained < delta:
                take = min(pool[0][1], delta - explained)
                pool[0][1] -= take
                explained += take
                if pool[0][1] <= 0:
                    pool.pop(0)
            moved = [x for x in lp if float(prev["at"]) < x <= hi]
            seg = _containing(offline, t)
            if not explained and seg and seg[0] <= t1 - delta:
                carry, session_end = 0.0, None
                if moved and max(moved) < lo:
                    growths.append(None)  # "last played" points to long before the window: a late sync
                else:
                    growths.append((t1, t, delta))
                    fit_played += [x for x in moved if not _near(visible_any, x, NEAR_VISIBLE)]
                continue
            growths.append(None)
            slack = ROUNDING + (max(VISIBLE_SLACK, 0.1 * explained) if explained else 0.0)
            unexplained = delta - explained - slack
            unwatched = length(subtract([(lo, hi)], watched))
            # Visibly online without a game while this was earned (Steam adds playtime up to 30
            # minutes late): it was most likely played then, with the game not shown.
            idle = length(clip(online_idle, min(t1, t - delta), hi))
            suspicious = unexplained - unwatched - idle + carried
            if suspicious < MIN_HIDDEN:
                if unwatched <= 0 and idle <= 0:
                    carry = max(0.0, suspicious)  # perhaps the first minutes of a longer session
                continue
            if moved and max(moved) < lo:
                continue  # "last played" points to long before the window: a late sync
            room = subtract(clip(offline, lo, hi), claimed())
            amount = min(suspicious, length(room))
            if amount < MIN_HIDDEN:
                continue
            evidence = {"playtime"}
            if any(lo <= x <= hi and _containing(offline, x) and not _near(visible_any, x, NEAR_VISIBLE) for x in moved):
                evidence.add("last_played")
            # A session already running at the previous check most likely went on from there;
            # otherwise the play is placed as late as possible before this check.
            if session_end is not None and t1 - JOIN_GAP <= session_end <= hi:
                pieces = _take_forward(room, amount, session_end)
                rest = amount - length(pieces)
                if rest > 0:
                    pieces = merge(pieces + _take_backward(subtract(room, pieces), rest, session_end))
            else:
                pieces = _take_backward(room, amount, hi)
            for a, b in pieces:
                found.append(HiddenPlay(a, b, appid, names.get(appid), set(evidence)))
            session_end = max(b for _a, b in pieces) if pieces else None

        fitted = _fit(growths)
        # Only full steps so far and the next one is not overdue: probably still playing.
        running = bool(fitted and growths[-1] and growths[-1][2] % TICK == 0 and rows[-1].state == 0
                       and checks[-1] < fitted[-1][1] + fitted[-1][2] + TICK + FIT_ERROR)
        for start, end, margin in fitted:
            pieces = subtract(clip(offline, start, end), claimed())
            if length(pieces) < MIN_HIDDEN:
                continue
            evidence = {"playtime"}
            if any(start - margin - ROUNDING <= x <= end + margin + ROUNDING for x in fit_played):
                evidence.add("last_played")
            found += [HiddenPlay(a, b, appid, names.get(appid), set(evidence), margin) for a, b in pieces]
            found[-1].open = running and end == fitted[-1][1]

    # -- 2. achievements unlocked while appearing offline -------------------------------
    for ref, unlocked_at in sorted(unlocks, key=lambda x: x[1]):
        at = float(unlocked_at)
        app_id = _app(ref)
        seg = _containing(offline, at)
        if seg is None or _near(visible_any, at, NEAR_VISIBLE):
            continue
        same = [h for h in found if h.appid == app_id and h.start - NEAR_VISIBLE <= at <= h.end + EXTEND_GAP]
        if same:
            h = max(same, key=lambda x: x.end)
            h.evidence.add("achievement")
            if at > h.end:  # kept playing: extend through unclaimed observed-offline time only
                grow = subtract(clip([seg], h.end, at), claimed(exclude=h))
                if len(grow) == 1 and abs(grow[0][0] - h.end) < 1 and abs(grow[0][1] - at) < 1:
                    h.end = at
            continue
        pieces = subtract(clip([seg], at - UNLOCK_LEAD, at), claimed())
        if pieces and abs(pieces[-1][1] - at) < 1 and pieces[-1][1] - pieces[-1][0] >= 60:
            a, b = pieces[-1]
            found.append(HiddenPlay(a, b, app_id, names.get(app_id) if app_id is not None else None, {"achievement"}))

    return _merge_hidden(found)


def _merge_hidden(items: list[HiddenPlay]) -> list[HiddenPlay]:
    out: list[HiddenPlay] = []
    for h in sorted(items, key=lambda x: (x.start, x.end)):
        if h.end - h.start < 60:
            continue
        last = out[-1] if out else None
        fitted = last and last.margin is not None and h.margin is not None  # separate sessions stay separate
        if last and not fitted and last.appid == h.appid and h.start - last.end <= JOIN_GAP:
            last.end = max(last.end, h.end)
            last.evidence |= h.evidence
        else:
            out.append(h)
    return out


def apply_hidden(rows: Sequence[PresenceRow], hidden: Sequence[HiddenPlay]) -> list[PresenceRow]:
    """Presence with hidden play written into the offline rows, so every analysis counts it
    as active (in-game) time. Inferred rows carry client "hidden" and negative ids."""
    spans = sorted((h.start, h.end, h) for h in hidden if h.end > h.start)
    if not spans:
        return list(rows)
    out: list[PresenceRow] = []
    next_id = -1
    for r in rows:
        if r.state != 0 or r.client == HIDDEN_CLIENT:
            out.append(r)
            continue
        t = r.started_at
        for a, b, h in spans:
            a, b = max(a, r.started_at, t), min(b, r.ended_at)
            if b <= a:
                continue
            if a > t:
                out.append(replace(r, started_at=t, ended_at=a, is_open=False))
            out.append(
                PresenceRow(
                    id=next_id,
                    steamid=r.steamid,
                    state=1,
                    game_id=str(h.appid) if h.appid is not None else None,
                    game_name=h.game or (f"App {h.appid}" if h.appid is not None else None),
                    client=HIDDEN_CLIENT,
                    started_at=a,
                    ended_at=b,
                    is_open=False,
                )
            )
            next_id -= 1
            t = b
        if t < r.ended_at:
            out.append(replace(r, started_at=t) if t > r.started_at else r)
    return sorted(out, key=lambda x: (x.started_at, x.ended_at))


def hidden_seconds(hidden: Iterable[HiddenPlay], start: float, end: float) -> float:
    return sum(max(0.0, min(h.end, end) - max(h.start, start)) for h in hidden)
