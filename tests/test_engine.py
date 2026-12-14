"""Unit & integration tests for FearlessLens analytics and Fearless Draft engine."""
from __future__ import annotations

import concurrent.futures
import json
import math
import time

import pytest
import zstandard as zstd
from fastapi.testclient import TestClient

import backend.app as app_module
import backend.cloud_bootstrap as cloud_bootstrap
from backend.app import app
from backend.draft_engine import DRAFT_SEQUENCE, ROLES, ScoutingEngine, _aggregate_pro_macro, analyze_team_comp, get_draft_sequence, load_engine
from backend.etl import parse_series_file
from backend.ml_model import ChronologicalTracker, DraftPredictor, FEATURE_NAMES, _bayes_rate


@pytest.fixture(scope="module")
def engine():
    return load_engine()


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_engine_loaded_and_c9_present(engine):
    teams = engine.list_teams()
    assert len(teams) >= 25
    assert teams[0]["team_id"] == "47351"
    assert "Cloud9" in teams[0]["name"]
    assert len(engine.list_champions()) >= 120


def test_role_detection_integrity(engine):
    c9 = engine.get_team_dossier("47351", season="2026")
    roles = [r["role"] for r in c9["roster"]]
    assert roles == list(ROLES)
    by_role = {r["role"]: r["player_name"] for r in c9["roster"]}
    assert by_role["JGL"] == "Blaber"
    assert by_role["TOP"] == "Thanatos"
    assert by_role["SUP"] == "Vulcan"
    assert c9["jungle_macro"]["blue"]["n"] >= 10
    assert c9["jungle_macro"]["red"]["n"] >= 10


def test_flex_role_swap_rebinds_roster_and_recomputes_eval(client, engine):
    flex_picks = [
        item["champion"]
        for item in engine.get_team_dossier("47351")["draft_tendencies"]["flex_picks"]
        if {"MID", "TOP"}.issubset(item["roles"])
    ]
    assert len(flex_picks) >= 2
    opponent_id = engine.list_teams()[1]["team_id"]

    def evaluate(first_role, second_role):
        response = client.post("/api/draft/evaluate", json={
            "blue_team_id": "47351",
            "red_team_id": opponent_id,
            "game_number": 1,
            "fearless_locked": [],
            "blue_bans": [],
            "red_bans": [],
            "blue_picks": [
                {"champion": flex_picks[0], "role": first_role},
                {"champion": flex_picks[1], "role": second_role},
            ],
            "red_picks": [],
            "step_index": 4,
        })
        assert response.status_code == 200
        return response.json()

    original = evaluate("MID", "TOP")
    swapped = evaluate("TOP", "MID")
    original_by_champion = {pick["champion"]: pick for pick in original["blue_picks"]}
    swapped_by_champion = {pick["champion"]: pick for pick in swapped["blue_picks"]}
    roster = engine.team_rosters["47351"]

    assert original_by_champion[flex_picks[0]]["player_id"] == roster["MID"]["player_id"]
    assert original_by_champion[flex_picks[1]]["player_id"] == roster["TOP"]["player_id"]
    assert swapped_by_champion[flex_picks[0]]["player_id"] == roster["TOP"]["player_id"]
    assert swapped_by_champion[flex_picks[1]]["player_id"] == roster["MID"]["player_id"]
    assert swapped_by_champion[flex_picks[0]]["player_name"] == roster["TOP"]["player_name"]
    assert swapped_by_champion[flex_picks[1]]["player_name"] == roster["MID"]["player_name"]
    assert swapped_by_champion[flex_picks[0]]["player_id"] != swapped_by_champion[flex_picks[1]]["player_id"]
    for evaluation in (original, swapped):
        prediction = evaluation["prediction"]
        assert 0 <= prediction["blue_win_pct"] <= 100
        assert 0 <= prediction["red_win_pct"] <= 100
        assert prediction["blue_win_pct"] + prediction["red_win_pct"] == pytest.approx(100.0)
        assert set(evaluation["comp_balance"]) == {"blue", "red"}
        assert "player_comfort" in prediction["breakdown_pp"]


def test_team_dossier_patch_filter_and_recent_audits(client, engine):
    response = client.get("/api/team/47351/dossier?season=2026&patch=16.17")
    assert response.status_code == 200
    dossier = response.json()
    assert dossier["filters"]["patch"] == "16.17"
    assert dossier["filters"]["fallback_used"] is False

    available = dossier["available_patches"]
    patch_names = [item["patch"] for item in available]
    assert patch_names == sorted(patch_names, key=lambda value: tuple(int(part) for part in value.split(".")), reverse=True)
    patch_counts = {item["patch"]: item["games"] for item in available}
    assert "16.17" in patch_counts
    assert dossier["sample_size"] == patch_counts["16.17"]
    assert dossier["sample_size"] > 0

    recent = dossier["recent_matches"]
    assert 0 < len(recent) <= 15
    assert all(match["patch"] == "16.17" for match in recent)
    for match in recent:
        assert match["series_id"]
        assert match["game_number"] >= 1
        assert match["result"] in {"W", "L"}
        assert [pick["role"] for pick in match["champions"]] == list(ROLES)
        assert len(match["champions"]) == 5

    audit_cache = {}
    for match in recent:
        series_id = match["series_id"]
        if series_id not in audit_cache:
            audit_response = client.get(f"/api/series/{series_id}/audit")
            assert audit_response.status_code == 200
            audit_cache[series_id] = audit_response.json()
        assert any(game["game_number"] == match["game_number"] for game in audit_cache[series_id]["games"])


def test_team_dossier_patch_empty_and_side_last_n_filters(client, engine):
    empty_response = client.get("/api/team/47351/dossier?season=2026&patch=999.99")
    assert empty_response.status_code == 200
    empty = empty_response.json()
    assert empty["sample_size"] == 0
    assert empty["recent_matches"] == []
    assert empty["filters"]["fallback_used"] is False

    response = client.get("/api/team/47351/dossier?season=2026&side=blue&last_n=2")
    assert response.status_code == 200
    dossier = response.json()
    expected = engine._filter_team_games("47351", season="2026", side="blue", last_n=2)
    assert dossier["sample_size"] == len(expected) == 2
    assert dossier["filters"]["side"] == "blue"
    assert dossier["filters"]["last_n"] == 2


def test_c9_pro_macro_telemetry(client, engine):
    response = client.get("/api/team/47351/dossier?season=2026")
    assert response.status_code == 200
    dossier = response.json()
    macro = dossier["pro_macro"]
    assert 0 < macro["gd15_samples"] <= dossier["sample_size"]
    assert 0 < macro["ahead15_n"] + macro["behind15_n"] <= macro["gd15_samples"]
    assert macro["obj_setup_contests"] > 0
    for key in ("ahead15_win_pct", "behind15_comeback_pct", "support_roam_pct", "lane_swap_pct", "obj_setup_60s_pct"):
        assert 0 <= macro[key] <= 100, key
    prox = macro["jungle_prox"]
    shares = {role: prox[f"{role.lower()}_pct"] for role in ("TOP", "MID", "BOT")}
    assert all(0 <= share <= 100 for share in shares.values())
    assert sum(shares.values()) == pytest.approx(100, abs=0.2)
    assert shares[prox["strong_side"]] == max(shares.values())
    assert set(macro["lane_gd15"]) == set(ROLES)
    assert all(isinstance(value, int) for value in macro["lane_gd15"].values())
    assert any(isinstance(player["avg_gd15"], int) for player in dossier["roster"])

    margins = []
    for game in engine._filter_team_games("47351", season="2026"):
        side = "blue" if game["blue_team_id"] == "47351" else "red"
        teams = game["pro_macro"]
        if teams[side]["gd15"] is not None:
            assert teams["blue"]["gd15"] == -teams["red"]["gd15"]
            margins.append(teams[side]["gd15"])
    assert macro["gd15_samples"] == len(margins)
    assert macro["avg_gd15"] == round(sum(margins) / len(margins))


def test_pro_macro_empty_patch(client):
    response = client.get("/api/team/47351/dossier?patch=999.99")
    assert response.status_code == 200
    dossier = response.json()
    assert dossier["sample_size"] == 0
    macro = dossier["pro_macro"]
    for key in ("avg_gd15", "gd15_samples", "ahead15_win_pct", "ahead15_n", "behind15_comeback_pct",
                "behind15_n", "support_roam_pct", "lane_swap_pct", "obj_setup_60s_pct", "obj_setup_contests"):
        assert macro[key] == 0, key
    assert all(macro["jungle_prox"][key] == 0 for key in ("top_pct", "mid_pct", "bot_pct"))
    assert macro["lane_gd15"] == dict.fromkeys(ROLES, 0)
    assert all(player["avg_gd15"] is None for player in dossier["roster"])


def test_streamed_telemetry_joins_side_less_deltas_by_player(tmp_path):
    # Delta team/player order differs from the final, role-resolving snapshot.
    events = []

    def record(t, players=(), kind="tick", final=False):
        teams = []
        for i in ((0, 1) if final else (1, 0)):
            roster = [p for p in players if (int(p["id"]) - 1) // 5 == i]
            team = {"id": str(i), "players": roster if final else roster[::-1]}
            if final:
                team.update(side=("blue", "red")[i], won=i == 0)
            teams.append(team)
        game = {"id": "g", "clock": {"currentSeconds": t}, "finished": final, "teams": teams}
        events.append({"type": kind, "includesFullState": final, "seriesState": {"games": [game]}})

    def positions(coords):
        return [{"id": pid, "position": {"x": x, "y": y}} for pid, (x, y) in enumerate(coords, 1)]

    red_fountain = [(14400, 14400)] * 5
    blue = [(3500, 11200), (3650, 11200), (7500, 7500), (4500, 10500), (9500, 8500)]
    for t in range(180, 195):  # Dense fight ticks still credit TOP only once.
        record(t, positions(blue + red_fountain))
    blue[1] = blue[2]
    record(195, positions(blue + red_fountain))
    blue[1] = blue[4] = (4400, 10500)  # Closest to SUP, not BOT.
    record(210, positions(blue + red_fountain))
    blue[1] = blue[3] = (400, 400)
    record(225, positions(blue + red_fountain))

    record(845, [{"id": i, "netWorth": 5000} for i in range(1, 11)])
    record(899, [{"id": i, "totalMoneyEarned": 5000 + (100 * i if i <= 5 else 0)} for i in range(1, 11)])
    record(900, [{"id": i, "netWorth": 0 if i == 10 else 8000} for i in range(1, 11)])
    record(990, positions([(9866, 4414)] * 5 + red_fountain))
    record(1023, kind="player-completed-slayDragon")
    record(1170, positions([(4950, 10400)] * 10))  # Grub wave: tied presence.
    for t in (1200, 1220, 1250):
        record(t, kind="player-completed-slayVoidGrub")
    # The second dragon lacks a complete pre-contest map, not a 1v0 setup win.
    record(1290, [{"id": 1, "position": {"x": 9866, "y": 4414}}, {"id": 6, "position": {"x": 14400, "y": 14400}}])
    record(1320, kind="player-completed-slayDragon")

    items = ["Top Lane Quest", "Jungle Quest", "Mid Lane Quest", "Long Sword", "World Atlas"]
    record(1800, [{"id": str(i), "inventory": {"items": [{"name": items[(i - 1) % 5]}]}}
                  for i in range(1, 11)], final=True)
    path = tmp_path / "synthetic.zst"
    with zstd.open(path, "wt", encoding="utf-8") as stream:
        for event in events:
            stream.write(json.dumps({"events": [event]}) + "\n")
    game, = parse_series_file((str(path), {"series_id": "s", "event": "test", "stage": "test"},
                               {"g": {"game_number": 1, "patch": "16.1", "started_at": "2026-01-01"}}))
    b, r = (game["pro_macro"][s] for s in ("blue", "red"))
    assert (b["gd15"], r["gd15"]) == (1500, -1500)
    for p in game["players"]:
        assert p["gd15"] == (ROLES.index(p["role"]) + 1) * (100 if p["side"] == "blue" else -100)
    assert b["jungle_prox"] == {"top_pct": 33.3, "mid_pct": 33.3, "bot_pct": 33.3, "samples": 3}
    assert (b["support_roam_pct"], b["support_roam_samples"], b["lane_swap"]) == (66.7, 3, True)
    assert (r["jungle_prox"]["samples"], r["support_roam_pct"], r["lane_swap"]) == (0, None, False)
    assert b["setup_contests"] == r["setup_contests"] == 2
    assert (b["setup_wins"], r["setup_wins"]) == (1, 0)


def test_telemetry_aggregation_weights_observations_and_excludes_legacy_games():
    def game(side, winner, margin, n, lane):
        prox = {f"{name}_pct": 100 if name == lane else 0 for name in ("top", "mid", "bot")}
        macro = {"gd15": margin, "jungle_prox": {**prox, "samples": n}, "lane_swap": lane == "top",
                 "support_roam_pct": 100 if lane == "top" else 0, "support_roam_samples": n,
                 "setup_wins": 1, "setup_contests": n}
        return {"blue_team_id": "ours" if side == "blue" else "theirs", "winner_side": winner,
                "pro_macro": {side: macro}, "players": [{"team_id": "ours", "player_id": "p", "role": "MID", "gd15": margin}]}

    games = [game("red", "red", 1000, 1, "top"), game("blue", "red", -1000, 3, "bot"), {"blue_team_id": "ours"}]
    macro, players = _aggregate_pro_macro("ours", games)
    assert macro["gd15_samples"] == 2 and macro["avg_gd15"] == players["p"] == 0
    assert (macro["ahead15_n"], macro["ahead15_win_pct"]) == (1, 100)
    assert (macro["behind15_n"], macro["behind15_comeback_pct"]) == (1, 0)
    assert macro["jungle_prox"] == {"top_pct": 25, "mid_pct": 0, "bot_pct": 75, "samples": 4, "strong_side": "BOT"}
    assert (macro["support_roam_pct"], macro["lane_swap_pct"], macro["obj_setup_60s_pct"]) == (25, 50, 50)


def test_fearless_lockout_respected_in_recommendations(engine):
    teams = engine.list_teams()
    opp_id = teams[1]["team_id"]
    locked = ["Gnar", "K'Sante", "Jarvan IV", "Vi", "Orianna", "Syndra", "Ezreal", "Corki", "Nautilus", "Karma"]
    res = engine.evaluate_draft_state(
        blue_team_id="47351",
        red_team_id=opp_id,
        game_number=2,
        fearless_locked=locked,
        blue_bans=["Azir"],
        red_bans=["Maokai"],
        blue_picks=[],
        red_picks=[],
        step_index=6,  # Blue Pick 1
    )
    assert res["current_turn"]["action"] == "pick"
    assert res["current_turn"]["side"] == "blue"
    assert "macro_dominance" in res["prediction"]["breakdown_pp"]
    rec_champs = {r["champion"] for r in res["recommendations"]}
    assert rec_champs.isdisjoint(set(locked) | {"Azir", "Maokai"})
    assert 0.0 < res["prediction"]["blue_win_prob"] < 1.0


def test_ml_validation_metrics_present(engine):
    val = engine.model_bundle["validation"]
    assert val["test_games"] >= 300
    assert 0.50 <= val["model_accuracy"] <= 0.85
    assert 0.15 <= val["model_brier"] <= 0.30
    assert len(val["ablation"]) >= 4
    assert val["model_brier"] < val["elo_only_brier"]


def test_chronological_macro_features_use_prior_15_games_only():
    tracker = ChronologicalTracker()
    assert tracker.extract_features("blue", "red", [], [])[-3:] == [0.0, 0.0, 0.0]

    def game(index, first_tower=True, duration_s=900):
        return {
            "blue_team_id": "blue",
            "red_team_id": "red",
            "winner_side": "blue",
            "duration_s": duration_s,
            "blue_gold": index * 1000,
            "red_gold": 0,
            "blue_kills": index,
            "red_kills": 0,
            "blue_obj": {"first_tower": first_tower},
            "red_obj": {"first_tower": False},
            "players": [],
        }

    tracker.update(game(5, duration_s=600))
    macro = tracker.extract_features("blue", "red", [], [])[-3:]
    assert macro == pytest.approx([2 * 5 / 15, 2 * 5 / 15, _bayes_rate(1, 1, 0.5, 5) - _bayes_rate(0, 1, 0.5, 5)])
    assert tracker.team_gd["red"] == pytest.approx([-5 / 15])
    assert tracker.team_kd["red"] == pytest.approx([-5 / 15])

    for index in range(1, 17):
        tracker.update(game(index, first_tower=index != 1))
    assert len(tracker.team_gd["blue"]) == 15
    assert tracker.team_gd["blue"] == pytest.approx([index / 15 for index in range(2, 17)])
    assert tracker.team_kd["blue"] == pytest.approx([index / 15 for index in range(2, 17)])
    assert tracker.team_ft["blue"] == [1] * 15


def test_champion_profile_api(client, engine):
    champion = next(c for c in engine.list_champions() if c["games"] >= 10)
    response = client.get(f"/api/champion/{champion['name']}/profile")
    assert response.status_code == 200
    profile = response.json()
    assert profile["name"] == champion["name"]
    assert profile["games"] == champion["games"]
    assert profile["wins"] == champion["wins"]
    assert profile["win_rate"] == champion["win_rate"]
    assert sum(side["games"] for side in profile["sides"].values()) == profile["games"]
    assert sum(side["wins"] for side in profile["sides"].values()) == profile["wins"]
    assert profile["primary_role"] == champion["primary_role"]
    assert profile["flex_roles"] == champion["roles"][1:]
    assert all(p["games"] >= 2 for p in profile["top_players"])
    assert len(profile["top_players"]) <= 5
    for key in ("synergies", "counters"):
        assert len(profile[key]) <= 5
        assert all(p["games"] >= 4 for p in profile[key])
        assert [p["wins"] / p["games"] for p in profile[key]] == sorted(
            (p["wins"] / p["games"] for p in profile[key]), reverse=True
        )
    for pair in profile["counters"]:
        assert engine.model_bundle["counter"][f"{pair['champion']}|{champion['name']}"] == [pair["games"], pair["wins"]]
    assert client.get("/api/champion/DefinitelyNotAChampion/profile").status_code == 404


def test_partial_draft_five_slot_padding():
    bundle = {
        "feature_names": FEATURE_NAMES, "scaler_mean": [0] * len(FEATURE_NAMES),
        "scaler_scale": [1] * len(FEATURE_NAMES), "coef": [0] * len(FEATURE_NAMES),
        "intercept": 0, "team_elo": {"team": 1500}, "player_elo": {"player": 1700},
        "team_form": {}, "player_champ": {"player|Champ": [5, 5]},
        "player_top4": {"player": ["Champ"]}, "champ_stats": {"Champ": [12, 12]},
        "synergy": {}, "counter": {},
    }
    predictor = DraftPredictor(bundle)
    pick = {"champion": "Champ", "player_id": "player"}
    empty = predictor._side_stats("team", [], [])
    partial = predictor._side_stats("team", [pick], [])
    full = predictor._side_stats("team", [pick] * 5, [])
    assert empty["player_elo"] == 1500
    for metric in ("player_elo", "comfort", "exp", "meta", "fearless"):
        assert partial[metric] == pytest.approx((4 * empty[metric] + full[metric]) / 5)
    assert partial["exp"] == pytest.approx((4 * 1.45 + math.log1p(5)) / 5)


def test_live_pool_index_and_matchup_averages(engine):
    radar = engine.compute_pinch_radar("47351", set(), set(), set())
    for row in radar:
        prefix = row["player_id"] + "|"
        records = engine.model_bundle["player_champ"]
        expected = sum(key.startswith(prefix) and games >= 2 for key, (games, _) in records.items())
        assert row["total_proven"] == expected
        for pick in row["remaining_top"]:
            assert records[prefix + pick["champion"]] == [pick["games"], pick["wins"]]

    predictor = DraftPredictor({
        **engine.model_bundle,
        "synergy": {"A|B": [8, 8], "A|C": [4, 2], "B|C": [3, 0]},
        "counter": {"A|X": [8, 0], "B|X": [4, 2], "C|X": [3, 3]},
    })
    stats = predictor._side_stats("47351", [{"champion": c} for c in "ABC"], ["X"])
    # Only the two matchups with at least four observations enter each mean.
    assert stats["synergy"] == pytest.approx(0.125)
    assert stats["counter"] == pytest.approx(-0.125)


def test_analyze_team_comp_warnings_and_balanced_score():
    all_ad = analyze_team_comp([{"champion": name} for name in ("Garen", "Darius", "Jayce", "Zed")])
    assert all_ad["ad_count"] == 4
    assert "Heavy AD — vulnerable to Armor stacking" in all_ad["warnings"]

    balanced = analyze_team_comp([{"champion": name} for name in ("Sion", "Sejuani", "Orianna", "Jinx", "Nautilus")])
    assert balanced["ad_count"] == 2
    assert balanced["ap_count"] == 2
    assert balanced["utility_count"] == 1
    assert balanced["balance_score"] >= 90
    assert balanced["warnings"] == []
    assert balanced["archetype"] == "Balanced"


def test_evaluate_draft_comp_adjustments_are_tagged():
    bundle = {
        "feature_names": FEATURE_NAMES,
        "scaler_mean": [0] * len(FEATURE_NAMES),
        "scaler_scale": [1] * len(FEATURE_NAMES),
        "coef": [0] * len(FEATURE_NAMES),
        "intercept": 0,
        "team_elo": {"blue": 1500, "red": 1500},
        "player_elo": {},
        "team_form": {},
        "player_champ": {},
        "player_top4": {},
        "champ_stats": {},
        "synergy": {},
        "counter": {},
    }
    engine = ScoutingEngine([], bundle)
    engine.team_rosters = {
        side: {role: {"player_id": f"{side}-{role}", "player_name": f"{side} {role}"} for role in ROLES}
        for side in ("blue", "red")
    }
    engine.champions = {"Aurelion Sol", "Kindred", "Leona"}
    engine.champ_roles = {
        "Garen": ["TOP"], "Jayce": ["JGL"], "Zed": ["BOT"],
        "Aurelion Sol": ["MID"], "Kindred": ["MID"], "Leona": ["SUP"],
    }
    engine.champ_global = {champion: [0, 0] for champion in engine.champions}
    engine.champ_bans = {champion: 0 for champion in engine.champions}
    engine.predictor = type("NeutralPredictor", (), {"predict": lambda self, *args: {"blue_win_prob": 0.5, "red_win_prob": 0.5}})()
    engine.compute_pinch_radar = lambda *args: []

    result = engine.evaluate_draft_state(
        blue_team_id="blue",
        red_team_id="red",
        game_number=1,
        fearless_locked=[],
        blue_bans=[],
        red_bans=[],
        blue_picks=[
            {"champion": "Garen", "role": "TOP"},
            {"champion": "Jayce", "role": "JGL"},
            {"champion": "Zed", "role": "BOT"},
        ],
        red_picks=[],
        step_index=10,
    )
    recs = {item["champion"]: item for item in result["recommendations"]}
    assert recs["Aurelion Sol"]["score"] == pytest.approx(3.5)
    assert "Fixes AP Damage" in recs["Aurelion Sol"]["tags"]
    assert recs["Kindred"]["score"] == pytest.approx(-4.0)
    assert "Heavy AD Risk" in recs["Kindred"]["tags"]


def test_api_endpoints(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    b = client.get("/api/bootstrap")
    assert b.status_code == 200
    data = b.json()
    assert len(data["draft_sequence"]) == len(DRAFT_SEQUENCE) == 20
    assert len(data["featured_series"]) >= 10

    opp_id = data["teams"][1]["team_id"]
    draft = client.post("/api/draft/evaluate", json={
        "blue_team_id": "47351",
        "red_team_id": opp_id,
        "blue_picks": [],
        "red_picks": [],
        "step_index": 0,
    })
    assert draft.status_code == 200
    assert set(draft.json()["comp_balance"]) == {"blue", "red"}
    assert draft.json()["comp_balance"]["blue"]["balance_score"] == 0

    htw = client.get("/api/matchup/how-to-win", params={"our_team_id": "47351", "opp_team_id": opp_id})
    assert htw.status_code == 200
    htw_json = htw.json()
    assert len(htw_json["win_conditions"]) == 3
    assert len(htw_json["macro_comparison"]) >= 8
    assert {"60s Pit Setup", "Support Roam"} <= {row["metric"] for row in htw_json["macro_comparison"]}
    assert htw_json["summary"]["our"]["gd15_samples"] > 0
    assert 0 <= htw_json["summary"]["our"]["ahead15_win_pct"] <= 100

    sid = data["featured_series"][0]["series_id"]
    rep = client.get(f"/api/series/{sid}")
    assert rep.status_code == 200
    assert len(rep.json()["games"]) >= 3

    aud = client.get(f"/api/series/{sid}/audit")
    assert aud.status_code == 200
    aud_json = aud.json()
    assert len(aud_json["games"]) >= 3
    g0 = aud_json["games"][0]
    assert len(g0["timeline"]) >= 15
    assert g0["biggest_swing"] is not None


def test_red_first_draft_sequence_mirrors_all_steps():
    blue_sequence = get_draft_sequence("blue")
    red_sequence = get_draft_sequence("red")
    assert blue_sequence is DRAFT_SEQUENCE
    assert len(red_sequence) == 20
    for blue_turn, red_turn in zip(blue_sequence, red_sequence):
        assert red_turn["step"] == blue_turn["step"]
        assert red_turn["phase"] == blue_turn["phase"]
        assert red_turn["action"] == blue_turn["action"]
        assert red_turn["side"] == ("red" if blue_turn["side"] == "blue" else "blue")
        assert red_turn["slot"] == ("R" if blue_turn["slot"].startswith("B") else "B") + blue_turn["slot"][1:]
    assert red_sequence[0]["side"] == "red" and red_sequence[0]["action"] == "ban" and red_sequence[0]["slot"] == "RB1"
    assert red_sequence[6]["side"] == "red" and red_sequence[6]["action"] == "pick" and red_sequence[6]["slot"] == "R1"
    assert red_sequence[19]["side"] == "blue" and red_sequence[19]["action"] == "pick" and red_sequence[19]["slot"] == "B5"


def test_red_first_draft_evaluation_recommends_blue_at_step_seven(client, engine):
    response = client.post("/api/draft/evaluate", json={
        "blue_team_id": "47351",
        "red_team_id": engine.list_teams()[1]["team_id"],
        "first_pick_side": "red",
        "step_index": 7,
        "blue_bans": [],
        "red_bans": [],
        "blue_picks": [],
        "red_picks": [],
    })
    assert response.status_code == 200
    result = response.json()
    assert result["first_pick_side"] == "red"
    assert result["current_turn"]["side"] == "blue"
    assert result["current_turn"]["action"] == "pick"
    assert result["current_turn"]["slot"] == "B1"
    assert result["recommendations"]

    invalid = client.post("/api/draft/evaluate", json={
        "blue_team_id": "47351",
        "red_team_id": engine.list_teams()[1]["team_id"],
        "first_pick_side": "purple",
    })
    assert invalid.status_code == 422


def test_frontend_shell_and_static_assets_are_not_cached(client):
    for path in ("/", "/static/app.js", "/static/styles.css"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-cache"


def test_judge_access_gate(monkeypatch):
    monkeypatch.setenv("FEARLESS_JUDGE_CODE", "test-secret-code")
    c = TestClient(app)
    assert c.get("/api/health").status_code == 200
    assert set(c.get("/api/health").json()) == {"status"}
    assert c.get("/api/bootstrap").status_code == 401
    gate_page = c.get("/")
    assert "Judge Preview" in gate_page.text
    assert gate_page.headers["cache-control"] == "private, no-store"
    assert c.get("/api/bootstrap").headers["cache-control"] == "private, no-store"
    bad = c.post("/judge-login", data={"code": "wrong"}, follow_redirects=False)
    assert bad.status_code == 401
    ok = c.post("/judge-login", data={"code": "test-secret-code"}, follow_redirects=False)
    assert ok.status_code == 303
    assert ok.headers["location"] == "/"
    authorized = c.get("/api/bootstrap")
    assert authorized.status_code == 200
    assert authorized.headers["cache-control"] == "private, no-store"


def test_judge_gate_secure_cookie_and_hosted_fail_closed(monkeypatch):
    monkeypatch.setenv("FEARLESS_JUDGE_CODE", "test-secret-code")
    client = TestClient(app)
    login = client.post(
        "/judge-login",
        data={"code": "test-secret-code"},
        headers={"x-forwarded-proto": "https"},
        follow_redirects=False,
    )
    assert login.status_code == 303
    assert "secure" in login.headers["set-cookie"].lower()
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=lax" in login.headers["set-cookie"].lower()
    direct_login = TestClient(app, base_url="https://testserver").post(
        "/judge-login?next=https://example.invalid", data={"code": "test-secret-code"}, follow_redirects=False,
    )
    assert direct_login.headers["location"] == "/"
    assert "secure" in direct_login.headers["set-cookie"].lower()
    assert client.get("/api/bootstrap", headers={"x-judge-code": "test-secret-code"}).status_code == 200
    assert client.post("/judge-login", data={"code": "código erróneo"}).status_code == 401
    assert client.post("/judge-login", data={"code": "x" * 129}).status_code == 422

    monkeypatch.delenv("FEARLESS_JUDGE_CODE", raising=False)
    monkeypatch.setenv("RENDER", "true")
    assert client.get("/api/bootstrap").status_code == 503
    assert client.get("/api/health").status_code == 503
    assert client.get("/").status_code == 503
    assert client.post("/judge-login", data={"code": "anything"}).status_code == 503


def test_draft_evaluation_validates_teams_bounds_and_duplicate_champions(client, engine):
    opponent_id = engine.list_teams()[1]["team_id"]
    base = {
        "blue_team_id": "47351",
        "red_team_id": opponent_id,
        "blue_bans": [],
        "red_bans": [],
        "blue_picks": [],
        "red_picks": [],
        "step_index": 0,
    }
    assert client.post("/api/draft/evaluate", json={**base, "red_team_id": "unknown-team"}).status_code == 404
    assert client.post("/api/draft/evaluate", json={**base, "red_team_id": "47351"}).status_code == 422
    assert client.post("/api/draft/evaluate", json={**base, "blue_bans": ["Azir"], "red_picks": [{"champion": "Azir"}]}).status_code == 422
    assert client.post("/api/draft/evaluate", json={**base, "blue_bans": ["Azir"] * 6}).status_code == 422
    assert client.post("/api/draft/evaluate", json={**base, "blue_team_id": "x" * 65}).status_code == 422
    for invalid in ({"blue_picks": [{"champion": "NotACatalogChampion"}]},
                    {"red_picks": [{"champion": "Vi", "role": "invalid"}]},
                    {"blue_picks": [{"champion": "Vi"}], "fearless_locked": ["Vi"]},
                    {"fearless_locked": ["Azir"] * 41}):
        assert client.post("/api/draft/evaluate", json={**base, **invalid}).status_code == 422
    assert client.get("/api/matchup/how-to-win?our_team_id=47351&opp_team_id=47351").status_code == 422
    for path in ("/api/team/missing/dossier", "/api/matchup/how-to-win?our_team_id=47351&opp_team_id=missing",
                 "/api/series/missing", "/api/series/missing/audit"):
        assert client.get(path).status_code == 404


def test_draft_roles_are_unique_per_side_and_reserve_explicit_assignments(client, engine):
    payload = {
        "blue_team_id": "47351",
        "red_team_id": engine.list_teams()[1]["team_id"],
        "blue_picks": [{"champion": "Azir", "role": "MID"}, {"champion": "Ahri", "role": "MID"}],
        "red_picks": [{"champion": "Orianna", "role": "MID"}],
        "step_index": 9,
    }
    for endpoint in ("evaluate", "ai-move"):
        assert client.post(f"/api/draft/{endpoint}", json=payload).status_code == 422
    del payload["blue_picks"][0]["role"]
    result = client.post("/api/draft/evaluate", json=payload).json()
    first, second = result["blue_picks"]
    assert first["role"] != second["role"] == result["red_picks"][0]["role"] == "MID"
    assert first["player_id"] != second["player_id"]


def test_red_first_selections_and_responses_use_opportunities(client, engine):
    for side, key, positions in (("red", "first_selections", [0]), ("blue", "responses", [1, 2])):
        games = engine._filter_team_games("47351", season="2026", side=side)
        picks = [[a for a in g["draft_actions"] if a["type"] == "pick"] for g in games]
        red_first = [draft for draft in picks if draft[0]["side"] == "red"]
        data = client.get(f"/api/team/47351/dossier?season=2026&side={side}").json()
        tendencies = data["draft_tendencies"]
        assert tendencies[f"{key}_n"] == len(red_first) > 0
        top = tendencies[key][0]
        count = sum(any(draft[i]["champion"] == top["champion"] for i in positions) for draft in red_first)
        assert top["count"] == count
        assert top["pct"] == round(100 * count / len(red_first), 1)
        presence = sum(bool(g["jungler_paths"].get(side, {}).get("gank_zone")) for g in games)
        assert data["jungle_macro"][side]["presence_n"] == presence > 0


@pytest.mark.parametrize("step,key", [(7, "first_selections"), (8, "responses")])
def test_ai_coach_red_first_habits_follow_pick_order(engine, monkeypatch, step, key):
    monkeypatch.setattr(engine, "_ai_habits_cache", {})
    monkeypatch.setattr(engine, "get_team_dossier", lambda *args, **kwargs: {
        "draft_tendencies": {key: [{"champion": "Vi", "pct": 20.0}]},
    })
    monkeypatch.setattr(engine, "evaluate_draft_state", lambda **kwargs: {
        "current_turn": get_draft_sequence("red")[step - 1],
        "recommendations": [{"champion": "Azir", "score": 2}, {"champion": "Vi", "score": 1}],
    })
    move = engine.choose_ai_coach_move("47351", engine.list_teams()[1]["team_id"], 1,
                                       [], [], [], [], [], step - 1, first_pick_side="red")
    assert move["champion"] == "Vi"
    assert "20.0% historical opening pick" in move["rationale"]


def test_brief_identifies_fallback_and_measured_jungle_starts(client, engine):
    historical = next(t["team_id"] for t in engine.list_teams()
                      if not engine._filter_team_games(t["team_id"], season="2026"))
    brief = client.get(f"/api/matchup/how-to-win?our_team_id={historical}&opp_team_id=47351").json()
    assert brief["our_team"]["fallback_used"] is True
    assert brief["opp_team"]["fallback_used"] is False
    metrics = {row["metric"]: row for row in brief["macro_comparison"]}
    assert sum(metrics[f"{side} win rate"]["opp_samples"] for side in ("Blue", "Red")) == brief["opp_team"]["sample"]
    assert metrics["Game 3–5 win rate"]["our_samples"] == brief["our_fearless_splits"]["G3+"]["games"]
    jungle = next(w["detail"] for w in brief["win_conditions"] if w["badge"] == "JUNGLE PATHING")
    assert "n=" in jungle and "start" in jungle.lower() and "clear)" not in jungle


def test_draft_evaluation_does_not_trust_client_roster_identity(client, engine):
    opponent_id = engine.list_teams()[1]["team_id"]
    response = client.post("/api/draft/evaluate", json={
        "blue_team_id": "47351",
        "red_team_id": opponent_id,
        "blue_picks": [{"champion": "Azir", "role": "MID", "player_id": "not-on-roster", "player_name": "Wrong player"}],
        "red_picks": [],
        "step_index": 7,
    })
    assert response.status_code == 200
    pick = response.json()["blue_picks"][0]
    assert pick["player_id"] == engine.team_rosters["47351"]["MID"]["player_id"]
    assert pick["player_name"] == engine.team_rosters["47351"]["MID"]["player_name"]


@pytest.mark.parametrize(
    ("first_pick_side", "step_index", "expected_action"),
    [
        ("blue", 0, "ban"),
        ("red", 0, "ban"),
        ("blue", 6, "pick"),
        ("red", 6, "pick"),
    ],
)
def test_ai_coach_move_is_legal_for_ban_and_pick_turns(
    client, engine, first_pick_side, step_index, expected_action,
):
    opponent_id = engine.list_teams()[1]["team_id"]
    payload = {
        "blue_team_id": "47351",
        "red_team_id": opponent_id,
        "first_pick_side": first_pick_side,
        "fearless_locked": ["Yuumi"],
        "blue_bans": ["Darius"],
        "red_bans": ["Kalista"],
        "blue_picks": [{"champion": "Azir", "role": "MID"}],
        "red_picks": [{"champion": "Vi", "role": "JGL"}],
        "step_index": step_index,
    }
    response = client.post("/api/draft/ai-move", json=payload)
    assert response.status_code == 200, response.text
    move = response.json()
    turn = get_draft_sequence(first_pick_side)[step_index]
    assert move["step"] == turn["step"]
    assert move["slot"] == turn["slot"]
    assert move["side"] == turn["side"]
    assert move["action"] == expected_action == turn["action"]
    assert move["team_id"] == (payload["blue_team_id"] if turn["side"] == "blue" else opponent_id)
    assert move["champion"] in engine.champions
    unavailable = set(payload["fearless_locked"] + payload["blue_bans"] + payload["red_bans"])
    unavailable.update(pick["champion"] for pick in payload["blue_picks"] + payload["red_picks"])
    assert move["champion"] not in unavailable
    assert isinstance(move["rationale"], str) and move["rationale"].strip()
    assert isinstance(move["pinch_alert"], bool)
    assert isinstance(move["tags"], list)
    if expected_action == "pick":
        assert move["role"] in {"TOP", "JGL", "MID", "BOT", "SUP"}
    else:
        assert move["role"] == ""


def test_ai_coach_move_rejects_complete_draft_and_identical_teams(client, engine):
    opponent_id = engine.list_teams()[1]["team_id"]
    payload = {
        "blue_team_id": "47351",
        "red_team_id": opponent_id,
        "step_index": 20,
    }
    assert client.post("/api/draft/ai-move", json=payload).status_code == 422
    assert client.post(
        "/api/draft/ai-move", json={**payload, "step_index": 0, "red_team_id": "47351"}
    ).status_code == 422


def test_ai_coach_move_uses_legal_role_fallback_when_recommendations_empty(engine, monkeypatch):
    opponent_id = engine.list_teams()[1]["team_id"]
    monkeypatch.setattr(engine, "evaluate_draft_state", lambda **_: {
        "current_turn": {"step": 7, "slot": "B1", "side": "blue", "action": "pick"},
        "is_complete": False,
        "blue_picks": [],
        "red_picks": [],
        "recommendations": [],
    })
    move = engine.choose_ai_coach_move(
        blue_team_id="47351",
        red_team_id=opponent_id,
        game_number=1,
        fearless_locked=["Azir"],
        blue_bans=[],
        red_bans=[],
        blue_picks=[],
        red_picks=[],
        step_index=6,
    )
    assert move["action"] == "pick"
    assert move["role"] in {"TOP", "JGL", "MID", "BOT", "SUP"}
    assert move["champion"] != "Azir"
    assert move["rationale"].startswith("Legal fallback")


def test_ai_coach_ranking_blends_historical_ban_habits(engine, monkeypatch):
    engine._ai_habits_cache.pop("47351", None)
    monkeypatch.setattr(engine, "evaluate_draft_state", lambda **_: {
        "current_turn": {"step": 1, "slot": "BB1", "side": "blue", "action": "ban"},
        "is_complete": False,
        "blue_picks": [],
        "red_picks": [],
        "recommendations": [
            {"champion": "Azir", "score": 1.0, "tags": [], "pinch_alert": False},
            {"champion": "Vi", "score": 1.0, "tags": [], "pinch_alert": False},
        ],
    })
    monkeypatch.setattr(engine, "get_team_dossier", lambda *_args, **_kwargs: {
        "draft_tendencies": {"bans_by": [{"champion": "Vi", "pct": 20.0}]},
    })
    move = engine.choose_ai_coach_move(
        blue_team_id="47351",
        red_team_id=engine.list_teams()[1]["team_id"],
        game_number=1,
        fearless_locked=[],
        blue_bans=[],
        red_bans=[],
        blue_picks=[],
        red_picks=[],
        step_index=0,
    )
    assert move["champion"] == "Vi"
    assert "20.0% historical ban tendency" in move["rationale"]


def test_empty_patch_filter_is_zero_safe(client):
    response = client.get("/api/team/47351/dossier?season=2026&patch=99.99")
    assert response.status_code == 200
    dossier = response.json()
    assert dossier["sample_size"] == 0
    assert dossier["summary"]["win_rate"] == 0
    assert dossier["summary"]["fearless_game_splits"]["G3+"] == {"games": 0, "wins": 0, "win_rate": 0}


def test_engine_cold_start_loads_only_once(monkeypatch):
    calls = 0

    def fake_load_engine():
        nonlocal calls
        calls += 1
        time.sleep(0.02)
        return object()

    monkeypatch.setattr(app_module, "load_engine", fake_load_engine)
    monkeypatch.setattr(app_module, "_ENGINE", None)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        engines = list(executor.map(lambda _: app_module.get_engine(), range(8)))
    assert calls == 1
    assert all(engine is engines[0] for engine in engines)


def test_cloud_bootstrap_confines_feed_paths_and_rejects_partial_downloads(monkeypatch, tmp_path):
    root = tmp_path / "build"
    root.mkdir()
    assert cloud_bootstrap._safe_feed_path(root, "meta/teams.csv") == root / "meta" / "teams.csv"
    for path in ("../escape.zst", "..\\escape.zst", "C:/outside.zst"):
        with pytest.raises(ValueError):
            cloud_bootstrap._safe_feed_path(root, path)

    build_dir = tmp_path / "partial-build"
    monkeypatch.setattr(cloud_bootstrap.tempfile, "mkdtemp", lambda **_: str(build_dir))

    def fake_fetch(args):
        rel, destination = args
        if rel == "lol/series.csv":
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("file\nlol/series/missing.jsonl.zst\n", encoding="utf-8")
            return rel, True
        if rel == "lol/series/missing.jsonl.zst":
            return rel, False
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("metadata", encoding="utf-8")
        return rel, True

    etl_called = False

    def unexpected_etl(**_):
        nonlocal etl_called
        etl_called = True
        raise AssertionError("ETL must not run with an incomplete feed set")

    monkeypatch.setattr(cloud_bootstrap, "_fetch_file", fake_fetch)
    monkeypatch.setattr(cloud_bootstrap, "run_etl", unexpected_etl)
    with pytest.raises(RuntimeError, match="incomplete"):
        cloud_bootstrap.build_ephemeral_demo()
    assert not etl_called
    assert not build_dir.exists()

    def empty_manifest(args):
        rel, destination = args
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("file\n", encoding="utf-8")
        return rel, True

    monkeypatch.setattr(cloud_bootstrap, "_fetch_file", empty_manifest)
    with pytest.raises(RuntimeError, match="No series feeds"):
        cloud_bootstrap.build_ephemeral_demo()
    assert not build_dir.exists()


def test_research_notebook_structure_and_syntax():
    import json
    import pathlib

    nb_path = pathlib.Path(__file__).resolve().parent.parent / "notebooks" / "fearless_macro_research.ipynb"
    assert nb_path.exists()
    raw = nb_path.read_text(encoding="utf-8")
    assert ".zst" not in raw
    assert "c9-stl-2026" not in raw
    nb = json.loads(raw)
    assert nb.get("nbformat") == 4
    cells = nb.get("cells") or []
    md_cells = [c for c in cells if c.get("cell_type") == "markdown"]
    code_cells = [c for c in cells if c.get("cell_type") == "code"]
    assert len(md_cells) >= 4
    assert len(code_cells) >= 4
    for idx, cell in enumerate(code_cells, 1):
        src = "".join(cell.get("source") or [])
        assert src.strip()
        compile(src, f"fearless_macro_research.ipynb#cell-{idx}", "exec")


def test_ml_validation_calibration_ci_and_series_splits(client):
    response = client.get("/api/bootstrap")
    assert response.status_code == 200
    val = response.json()["model_validation"]

    bins = val.get("calibration_bins") or []
    assert len(bins) == 5
    assert sum(b["n"] for b in bins) == val["test_games"]
    assert 0.0 <= val["model_ece"] < 0.12

    ci = val.get("bootstrap_ci_vs_elo") or {}
    assert ci["resamples"] == 2000
    assert ci["acc_ci_low_pp"] > 0.0
    assert ci["brier_ci_low"] > 0.0
    assert ci["p_beats_elo_acc"] > 0.95

    splits = val.get("series_game_splits") or []
    assert len(splits) == 3
    assert sum(s["n"] for s in splits) == val["test_games"]
    deep = next(s for s in splits if "3–5" in s["label"])
    assert deep["model_accuracy"] > deep["elo_accuracy"]


def test_draft_evaluate_candidate_rankings_ban_and_pick(client, engine):
    opponent_id = engine.list_teams()[1]["team_id"]
    base = {
        "blue_team_id": "47351",
        "red_team_id": opponent_id,
        "fearless_locked": ["Ahri", "Lee Sin"],
        "blue_bans": ["Azir"],
        "red_bans": ["Vi"],
    }
    ban_res = client.post("/api/draft/evaluate", json={**base, "step_index": 2})
    assert ban_res.status_code == 200
    ban_data = ban_res.json()
    ban_ranks = ban_data["candidate_rankings"]
    assert len(ban_ranks) == len(engine.champions) - 4
    assert "Ahri" not in ban_ranks and "Azir" not in ban_ranks
    assert sorted(v["rank"] for v in ban_ranks.values()) == list(range(1, len(ban_ranks) + 1))
    top_ban_rec = ban_data["recommendations"][0]["champion"]
    assert ban_ranks[top_ban_rec]["rank"] == 1
    assert ban_ranks[top_ban_rec]["action"] == "ban"
    assert 0 <= ban_ranks[top_ban_rec]["threat"] <= 99

    pick_res = client.post(
        "/api/draft/evaluate",
        json={
            **base,
            "blue_bans": ["Azir", "Gnar", "Orianna"],
            "red_bans": ["Vi", "Rumble", "Sejuani"],
            "step_index": 6,
        },
    )
    assert pick_res.status_code == 200
    pick_data = pick_res.json()
    pick_ranks = pick_data["candidate_rankings"]
    assert len(pick_ranks) == len(engine.champions) - 8
    assert sorted(v["rank"] for v in pick_ranks.values()) == list(range(1, len(pick_ranks) + 1))
    top_pick_rec = pick_data["recommendations"][0]["champion"]
    assert pick_ranks[top_pick_rec]["rank"] == 1
    assert pick_ranks[top_pick_rec]["action"] == "pick"
    assert isinstance(pick_ranks[top_pick_rec]["delta_pp"], (int, float))


@pytest.mark.parametrize("step,action,target", [
    (0, "ban", "blue"), (1, "ban", "red"),
    (6, "pick", "red"), (7, "pick", "blue"),
])
def test_rankings_include_scored_roster_evidence(client, engine, step, action, target):
    teams = {"blue": "47351", "red": engine.list_teams()[1]["team_id"]}
    response = client.post("/api/draft/evaluate", json={
        "blue_team_id": teams["blue"], "red_team_id": teams["red"],
        "first_pick_side": "red", "step_index": step, "fearless_locked": ["Vi"],
    })
    assert response.status_code == 200
    data = response.json()
    ranks = data["candidate_rankings"]
    assert set(ranks) == engine.champions - {"Vi"}
    roster = engine.team_rosters[teams[target]]
    locked = data["unavailable_evidence"]["Vi"]
    assert "rank" not in locked
    assert locked["player_name"] == roster[engine.champ_roles["Vi"][0]]["player_name"]
    coverage = set()
    for champion, rank in ranks.items():
        assert rank["action"] == action
        player = roster[rank["role"]]
        key = f"{player['player_id']}|{champion}"
        games, wins = engine.model_bundle["player_champ"].get(key, (0, 0))
        coverage.add(bool(games))
        assert rank["player_name"] == player["player_name"]
        assert rank["player_games"] == games
        assert rank["player_record"] == (f"{wins}W-{games - wins}L" if games else "")
        assert rank["player_wr"] == (round(100 * wins / games, 1) if games else None)
    assert coverage == {True, False}


@pytest.mark.parametrize("side", ["blue", "red"])
def test_pick_simulation_matches_full_prediction(engine, side):
    blue_id, red_id = "47351", engine.list_teams()[1]["team_id"]

    def pick(team, role, champion):
        return {"champion": champion, "player_id": engine.team_rosters[team][role]["player_id"]}

    blue = [pick(blue_id, "TOP", "Gnar"), pick(blue_id, "JGL", "Vi"), pick(blue_id, "MID", "Ahri")]
    red = [pick(red_id, "TOP", "Jax"), pick(red_id, "JGL", "Sejuani"), pick(red_id, "MID", "Azir")]
    model = engine.predictor
    simulate = model.pick_simulator(blue_id, red_id, blue, red, side)
    for champion in engine.champions - {p["champion"] for p in blue + red}:
        candidate = pick(blue_id if side == "blue" else red_id, "BOT", champion)
        expected = model.predict(
            blue_id, red_id, blue + [candidate] if side == "blue" else blue,
            red + [candidate] if side == "red" else red,
        )
        assert simulate(candidate) == expected[f"{side}_win_prob"]
