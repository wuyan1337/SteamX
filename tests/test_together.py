"""Tracked profiles playing together, and the friends' country counts."""
from __future__ import annotations

from steamx.analysis.together import combine, lobby_spans, partners, same_game_spans
from steamx.models import PresenceRow

A, B = "76561198000000001", "76561198000000002"
H = 3600.0
T0 = 1_767_571_200.0


def game_row(sid, start_h, end_h, game="730", state=1):
    return PresenceRow(0, sid, state, game, "Counter-Strike 2" if game else None, "desktop", T0 + start_h * H, T0 + end_h * H, False)


def sighting(sid, lobby, start_h, end_h, server=None):
    return {"steamid": sid, "lobby": lobby, "server": server, "game_id": "730", "game": "Counter-Strike 2",
            "start": T0 + start_h * H, "end": T0 + end_h * H}


def test_same_lobby_is_confirmed():
    spans = lobby_spans([sighting(A, "L1", 20, 22), sighting(B, "L1", 20.5, 23), sighting(B, "L2", 10, 11)], A, B)
    assert len(spans) == 1 and spans[0].basis == "lobby" and spans[0].confirmed
    assert spans[0].seconds == 1.5 * H


def test_same_game_counts_only_between_friends():
    a = [game_row(A, 20, 22)]
    b = [game_row(B, 21, 23)]
    assert [s.seconds for s in same_game_spans(a, b)] == [H]
    names = {A: "Alice", B: "Bob"}
    rows = {A: a, B: b}
    assert partners(A, {B: names[B]}, rows, [], friends={}) == []  # strangers in the same game
    found = partners(A, {B: names[B]}, rows, [], friends={A: {B}})
    assert found[0].name == "Bob" and found[0].basis == "likely" and found[0].seconds == H


def test_short_overlap_and_other_games_are_ignored():
    assert same_game_spans([game_row(A, 20, 21)], [game_row(B, 20.75, 22)]) == []  # 15 minutes
    assert same_game_spans([game_row(A, 20, 22)], [game_row(B, 20, 22, game="570")]) == []


def test_lobby_sighting_upgrades_a_likely_session():
    spans = combine(same_game_spans([game_row(A, 20, 22)], [game_row(B, 20, 22)])
                    + lobby_spans([sighting(A, "L", 21, 21.5), sighting(B, "L", 21, 21.5)], A, B))
    assert len(spans) == 1 and spans[0].basis == "lobby" and spans[0].seconds == 2 * H
