"""Play while appearing offline, and time the tracker did not watch."""
from __future__ import annotations

from steamx.analysis.hidden import (
    HIDDEN_CLIENT,
    apply_hidden,
    detect_hidden_play,
    untracked_periods,
)
from steamx.models import PresenceRow

H = 3600.0
T0 = 1_767_571_200.0  # 2026-01-05 00:00 UTC
CS2 = 730


def row(i, state, start_h, end_h, game=None):
    gid = str(game) if game else None
    return PresenceRow(i, "x", state, gid, "Counter-Strike 2" if game else None, "desktop" if state else None,
                       T0 + start_h * H, T0 + end_h * H, False)


def at(hours: float) -> float:
    return T0 + hours * H


def checks_every(start_h: float, end_h: float, step_h: float = 0.5) -> list[float]:
    out, t = [], start_h
    while t <= end_h + 1e-9:
        out.append(at(t))
        t += step_h
    return out


def samples(*points: tuple[float, int], appid: int = CS2) -> list[dict]:
    return [{"appid": appid, "at": at(h), "minutes": m} for h, m in points]


# Offline all day except one visible session 12:00-13:00.
DAY = [row(1, 0, 0, 12), row(2, 1, 12, 13, CS2), row(3, 0, 13, 24)]


def test_playtime_growing_while_offline_is_hidden_play():
    # visible hour explains the 13:00 increase; 20:00-22:00 nothing was visible
    playtime = samples((0, 1000), (13, 1060), (20.5, 1090), (21, 1120), (21.5, 1150), (22, 1180))
    found = detect_hidden_play(DAY, playtime, checks_every(0, 24), names={CS2: "Counter-Strike 2"})
    assert len(found) == 1
    h = found[0]
    assert h.game == "Counter-Strike 2" and h.evidence == {"playtime"}
    # four 30-minute steps; the check interval decides how precisely it can be placed
    assert abs(h.end - at(22)) <= h.margin + 15 * 60 and h.seconds == 120 * 60
    assert at(13) < h.start  # never inside the visible session


def test_hidden_play_counts_as_active_time_everywhere():
    playtime = samples((0, 1000), (13, 1060), (21, 1120))
    found = detect_hidden_play(DAY, playtime, checks_every(0, 24))
    rows = apply_hidden(DAY, found)
    hidden_rows = [r for r in rows if r.client == HIDDEN_CLIENT]
    assert hidden_rows and all(r.state == 1 and r.game_id == str(CS2) for r in hidden_rows)
    # same observed span, more online time
    assert sum(r.duration for r in rows) == sum(r.duration for r in DAY)


def test_visible_play_reported_late_is_not_hidden():
    # the visible session's minutes arrive one check late, in two parts
    playtime = samples((0, 1000), (13.5, 1040), (14, 1060))
    assert detect_hidden_play(DAY, playtime, checks_every(0, 24)) == []


def test_tracker_gap_absorbs_unexplained_playtime():
    rows = [row(1, 0, 0, 18), row(2, 0, 23, 24)]  # tracker off 18:00-23:00
    playtime = samples((1, 1000), (23.5, 1120))
    checks = [at(1), at(17), at(23), at(23.5)]
    assert detect_hidden_play(rows, playtime, checks) == []
    assert [((a - T0) / H, (b - T0) / H) for a, b in untracked_periods(rows, at(0), at(24))] == [(18.0, 23.0)]


def test_untracked_time_is_never_offline():
    rows = [row(1, 0, 0, 10), row(2, 1, 10, 11), row(3, 0, 15, 24)]
    gaps = untracked_periods(rows, at(0), at(24))
    assert [((a - T0) / H, (b - T0) / H) for a, b in gaps] == [(11.0, 15.0)]
    # a 2-minute hiccup is not a gap
    rows = [row(1, 0, 0, 10), row(2, 0, 10 + 2 / 60, 24)]
    assert untracked_periods(rows, at(0), at(24)) == []


def test_without_library_checks_the_window_is_unknown():
    playtime = samples((0, 1000), (21, 1120))
    assert detect_hidden_play(DAY, playtime, checks=[]) == []


def test_online_without_a_game_is_not_hidden_play():
    rows = [row(1, 1, 0, 24)]  # visibly online all day, never in game
    playtime = samples((1, 1000), (10, 1060))
    assert detect_hidden_play(rows, playtime, [at(1), at(9.5), at(10)]) == []


def test_late_sync_from_offline_mode_is_left_out():
    rows = [row(1, 0, 0, 24)]
    playtime = samples((0.5, 1000), (20, 1060))
    checks = [at(0.5), at(19.5), at(20)]
    # "last played" moved to 05:00: the hour was played long before Steam reported it
    assert detect_hidden_play(rows, playtime, checks, last_played=[(f"{CS2}:x", at(5))]) == []
    # moved into the window instead: placed, with both kinds of evidence
    found = detect_hidden_play(rows, playtime, checks, last_played=[(f"{CS2}:x", at(19.9))])
    assert len(found) == 1 and found[0].evidence == {"playtime", "last_played"} and found[0].strong


def test_achievement_unlocked_while_appearing_offline():
    found = detect_hidden_play(DAY, [], [], unlocks=[("440:A", at(5)), ("440:B", at(5.5))], names={440: "TF2"})
    assert len(found) == 1
    assert found[0].game == "TF2" and found[0].evidence == {"achievement"}
    assert found[0].end == at(5.5) and found[0].start < at(5)
    # right next to visible play: clock skew, not hidden play
    assert detect_hidden_play(DAY, [], [], unlocks=[(f"{CS2}:A", at(13.05))]) == []


def test_session_running_across_checks_is_one_block():
    rows = [row(1, 0, 0, 24)]
    # 20:10-22:20 hidden; checks every 30 minutes
    playtime = samples((20, 1000), (21, 1030), (21.5, 1060), (22, 1090), (22.5, 1130))
    found = detect_hidden_play(rows, playtime, checks_every(0, 24))
    assert len(found) == 1
    assert found[0].seconds == 130 * 60 and abs(found[0].start - at(20 + 10 / 60)) <= found[0].margin + 60


def test_two_sessions_are_told_apart():
    # 10 minutes between checks, reads missing 1:42-2:57, presence with short gaps.
    # Real play: 0:20-2:05 and 2:17-3:15. 135+28 minutes would fit the reads too, so the margin covers both.
    rows = [row(1, 0, 0, 1.67), row(2, 0, 2.02, 2.02), row(3, 0, 2.95, 2.95), row(4, 0, 3.19, 6)]
    checks = [at(m / 60) for m in (*range(1, 102, 10), 177, 187, 197, 207)]
    playtime = samples((1 / 60, 1000), (51 / 60, 1030), (81 / 60, 1060), (177 / 60, 1135), (197 / 60, 1163))
    found = detect_hidden_play(rows, playtime, checks)
    assert [h.seconds / 60 for h in found] == [105, 58]
    for h, start, end in zip(found, (20, 137), (125, 195), strict=True):
        assert abs(h.start - at(start / 60)) <= 5 * 60 and abs(h.end - at(end / 60)) <= 5 * 60
        assert 30 * 60 <= h.margin <= 36 * 60


def test_launch_and_exit_times_place_play_while_online():
    # Real case: offline until 14:40, then online with no game shown; 29 minutes played 15:07-15:36.
    m = 1 / 60
    rows = [row(1, 0, 0, 14 + 40 * m), row(2, 1, 14 + 40 * m, 16)]
    checks = [at(x) for x in (10, 13.85, *(15 + (11 + 5 * i) * m for i in range(6)))]
    points = [(10, 1000, 2), (15 + 11 * m, 1000, 15 + 7 * m), (15 + 36 * m, 1029, 15 + 36 * m)]
    playtime = [{"appid": CS2, "at": at(h), "minutes": n, "last_played": at(p)} for h, n, p in points]
    found = detect_hidden_play(rows, playtime, checks)
    assert [(h.start, h.end, h.online) for h in found] == [(at(15 + 7 * m), at(15 + 36 * m), True)]
    # other accounts have no "last played": nothing is made up in the offline time before
    assert detect_hidden_play(rows, [{**p, "last_played": None} for p in playtime], checks) == []
    # the same session shown as playing is not hidden
    shown = [*rows[:1], row(2, 1, 14 + 40 * m, 15 + 7 * m), row(3, 1, 15 + 7 * m, 15 + 36 * m, CS2), row(4, 1, 15 + 36 * m, 16)]
    assert detect_hidden_play(shown, playtime, checks) == []
    # offline all along: hidden, with exact times
    found = detect_hidden_play([row(1, 0, 0, 16)], playtime, checks)
    assert [(h.start, h.online) for h in found] == [(at(15 + 7 * m), False)]
