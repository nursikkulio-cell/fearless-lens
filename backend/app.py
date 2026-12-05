"""FearlessLens — FastAPI Web Server & Coaching API."""
from __future__ import annotations

import pathlib
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.draft_engine import DRAFT_SEQUENCE, ROLES, ScoutingEngine, load_engine

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(
    title="FearlessLens — LoL Macro Scouting & Fearless Draft War Room",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_ENGINE: ScoutingEngine | None = None


def get_engine() -> ScoutingEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = load_engine()
    return _ENGINE


class PickEntry(BaseModel):
    role: str = ""
    champion: str
    player_id: str = ""
    player_name: str = ""


class DraftEvalRequest(BaseModel):
    blue_team_id: str
    red_team_id: str
    game_number: int = Field(default=1, ge=1, le=5)
    fearless_locked: list[str] = Field(default_factory=list)
    blue_bans: list[str] = Field(default_factory=list)
    red_bans: list[str] = Field(default_factory=list)
    blue_picks: list[PickEntry] = Field(default_factory=list)
    red_picks: list[PickEntry] = Field(default_factory=list)
    step_index: int = Field(default=0, ge=0, le=20)


@app.get("/api/health")
def health() -> dict[str, Any]:
    eng = get_engine()
    return {
        "status": "ok",
        "games_loaded": len(eng.games),
        "teams_loaded": len(eng.teams),
        "champions_loaded": len(eng.champions),
        "model_validation": eng.model_bundle["validation"],
    }


@app.get("/api/bootstrap")
def bootstrap() -> dict[str, Any]:
    eng = get_engine()
    return {
        "teams": eng.list_teams(),
        "champions": eng.list_champions(),
        "draft_sequence": DRAFT_SEQUENCE,
        "roles": list(ROLES),
        "featured_series": eng.list_featured_series(limit=35),
        "model_validation": eng.model_bundle["validation"],
    }


@app.get("/api/champion/{name}/profile")
def champion_profile(name: str) -> dict[str, Any]:
    try:
        return get_engine().get_champion_profile(name)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/team/{team_id}/dossier")
def team_dossier(
    team_id: str,
    season: str = Query(default="all", pattern="^(all|2025|2026)$"),
    side: str = Query(default="all", pattern="^(all|blue|red)$"),
    last_n: int = Query(default=0, ge=0, le=200),
) -> dict[str, Any]:
    eng = get_engine()
    try:
        return eng.get_team_dossier(team_id, season=season, side=side, last_n=last_n)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post("/api/draft/evaluate")
def draft_evaluate(req: DraftEvalRequest) -> dict[str, Any]:
    eng = get_engine()
    return eng.evaluate_draft_state(
        blue_team_id=req.blue_team_id,
        red_team_id=req.red_team_id,
        game_number=req.game_number,
        fearless_locked=req.fearless_locked,
        blue_bans=req.blue_bans,
        red_bans=req.red_bans,
        blue_picks=[p.model_dump() for p in req.blue_picks],
        red_picks=[p.model_dump() for p in req.red_picks],
        step_index=req.step_index,
    )


@app.get("/api/matchup/how-to-win")
def how_to_win(our_team_id: str, opp_team_id: str) -> dict[str, Any]:
    eng = get_engine()
    try:
        return eng.generate_how_to_win(our_team_id, opp_team_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/series/{series_id}")
def series_replay(series_id: str) -> dict[str, Any]:
    eng = get_engine()
    try:
        return eng.get_series_replay(series_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/series/{series_id}/audit")
def series_audit(series_id: str) -> dict[str, Any]:
    eng = get_engine()
    try:
        return eng.get_series_audit(series_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.app:app", host="127.0.0.1", port=8000, reload=False)
