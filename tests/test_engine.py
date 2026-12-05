"""Unit & integration tests for FearlessLens analytics and Fearless Draft engine."""
from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.draft_engine import DRAFT_SEQUENCE, ROLES, ScoutingEngine, analyze_team_comp, get_draft_sequence, load_engine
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
    assert c.get("/api/bootstrap").status_code == 401
    assert "Judge Preview" in c.get("/").text
    bad = c.post("/judge-login", data={"code": "wrong"}, follow_redirects=False)
    assert bad.status_code == 401
    ok = c.post("/judge-login", data={"code": "test-secret-code"}, follow_redirects=False)
    assert ok.status_code == 303
    assert c.get("/api/bootstrap").status_code == 200
