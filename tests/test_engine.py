"""Unit & integration tests for FearlessLens analytics and Fearless Draft engine."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.draft_engine import DRAFT_SEQUENCE, ROLES, load_engine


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
    rec_champs = {r["champion"] for r in res["recommendations"]}
    assert rec_champs.isdisjoint(set(locked) | {"Azir", "Maokai"})
    assert 0.0 < res["prediction"]["blue_win_prob"] < 1.0


def test_ml_validation_metrics_present(engine):
    val = engine.model_bundle["validation"]
    assert val["test_games"] >= 300
    assert 0.50 <= val["model_accuracy"] <= 0.85
    assert 0.15 <= val["model_brier"] <= 0.30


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
