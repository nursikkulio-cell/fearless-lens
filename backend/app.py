"""FearlessLens — FastAPI Web Server & Coaching API."""
from __future__ import annotations

import hashlib
import hmac
import os
import pathlib
import threading
from typing import Annotated, Any

from fastapi import FastAPI, Form, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.draft_engine import DRAFT_SEQUENCE, ROLES, ScoutingEngine, get_draft_sequence, load_engine

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
JUDGE_COOKIE = "fl_judge_access"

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


def _judge_token(code: str) -> str:
    return hashlib.sha256(f"fearless-lens::{code}".encode("utf-8")).hexdigest()


def _render_deployment() -> bool:
    return bool(os.environ.get("RENDER_EXTERNAL_URL")) or os.environ.get("RENDER", "").strip().lower() in {"1", "true", "yes"}


def _is_authorized(request: Request) -> bool:
    code = os.environ.get("FEARLESS_JUDGE_CODE", "").strip()
    if not code:
        return not _render_deployment()
    expected = _judge_token(code)
    cookie_val = request.cookies.get(JUDGE_COOKIE, "")
    header_val = request.headers.get("x-judge-code", "")
    cookie_matches = len(cookie_val) == len(expected) and hmac.compare_digest(
        cookie_val.encode("utf-8"), expected.encode("ascii")
    )
    return cookie_matches or hmac.compare_digest(_judge_token(header_val), expected)


JUDGE_GATE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FearlessLens — Hackathon Judge Preview</title>
  <style>
    body { margin:0; min-height:100vh; display:grid; place-items:center; background:#060b14; color:#eef4ff; font-family:system-ui,-apple-system,sans-serif; }
    .box { width:min(420px,92vw); background:#0c1424; border:1px solid rgba(148,179,224,0.22); border-radius:14px; padding:28px; box-shadow:0 20px 50px rgba(0,0,0,0.45); }
    .badge { display:inline-block; font-size:11px; font-weight:700; letter-spacing:0.08em; padding:4px 9px; border-radius:999px; background:rgba(0,180,255,0.16); color:#00b4ff; margin-bottom:10px; }
    h1 { margin:0 0 8px; font-size:22px; }
    p { margin:0 0 18px; font-size:13.5px; color:#8ea2c4; line-height:1.5; }
    input { width:100%; box-sizing:border-box; padding:10px 12px; border-radius:8px; border:1px solid rgba(148,179,224,0.3); background:#121d33; color:#fff; font-size:14px; margin-bottom:12px; }
    button { width:100%; padding:10px 14px; border-radius:8px; border:none; background:#00b4ff; color:#04101f; font-weight:700; font-size:14px; cursor:pointer; }
    button:hover { filter:brightness(1.08); }
    .err { color:#ff4655; font-size:12.5px; margin-bottom:10px; }
    .foot { margin-top:14px; font-size:11.5px; color:#6b7f9f; }
  </style>
</head>
<body>
  <form class="box" method="post" action="/judge-login">
    <span class="badge">SKY'S THE LIMIT 2026 · JUDGE PREVIEW</span>
    <h1>FearlessLens</h1>
    <p>Enter the Hackathon Judge Access Code provided in the Devpost submission to open the interactive LoL Macro Scouting &amp; Fearless Draft War Room.</p>
    {error_html}
    <input type="password" name="code" placeholder="Judge Access Code" autocomplete="off" required autofocus />
    <button type="submit">Open Live Demo</button>
    <div class="foot">Protected per GRID Hackathon Data License (Section 4b — Judges &amp; Organizers preview only).</div>
  </form>
</body>
</html>"""


@app.middleware("http")
async def judge_gate_middleware(request: Request, call_next):
    path = request.url.path
    judge_code = os.environ.get("FEARLESS_JUDGE_CODE", "").strip()
    if not judge_code and _render_deployment():
        detail = "Judge access is not configured for this deployment."
        if path.startswith("/api/"):
            response = JSONResponse({"detail": detail}, status_code=503)
        else:
            response = HTMLResponse(detail, status_code=503)
    elif path in ("/api/health", "/judge-login") or _is_authorized(request):
        response = await call_next(request)
    elif path.startswith("/api/"):
        response = JSONResponse(status_code=401, content={"detail": "Judge access code required"})
    else:
        response = HTMLResponse(JUDGE_GATE_HTML.replace("{error_html}", ""), status_code=200)
    if judge_code or path == "/judge-login" or response.status_code == 503:
        response.headers["Cache-Control"] = "private, no-store"
    elif path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.post("/judge-login")
def judge_login(request: Request, code: str = Form(..., min_length=1, max_length=128)):
    expected_code = os.environ.get("FEARLESS_JUDGE_CODE", "").strip()
    if not expected_code or hmac.compare_digest(_judge_token(code.strip()), _judge_token(expected_code)):
        resp = RedirectResponse(url="/", status_code=303)
        if expected_code:
            forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
            secure = request.url.scheme == "https" or forwarded_proto == "https"
            resp.set_cookie(
                JUDGE_COOKIE,
                _judge_token(expected_code),
                httponly=True,
                secure=secure,
                samesite="lax",
                max_age=86400 * 30,
            )
        return resp
    return HTMLResponse(
        JUDGE_GATE_HTML.replace("{error_html}", '<div class="err">Invalid access code. Please check the Devpost test credentials.</div>'),
        status_code=401,
    )

_ENGINE: ScoutingEngine | None = None
_ENGINE_LOCK = threading.Lock()


def get_engine() -> ScoutingEngine:
    global _ENGINE
    if _ENGINE is None:
        with _ENGINE_LOCK:
            if _ENGINE is None:
                _ENGINE = load_engine()
    return _ENGINE


class PickEntry(BaseModel):
    role: str = Field(default="", pattern=r"^(TOP|JGL|MID|BOT|SUP)?$")
    champion: str = Field(min_length=1, max_length=80)
    player_id: str = Field(default="", max_length=100)
    player_name: str = Field(default="", max_length=100)


class DraftEvalRequest(BaseModel):
    blue_team_id: str = Field(min_length=1, max_length=64)
    red_team_id: str = Field(min_length=1, max_length=64)
    first_pick_side: str = Field(default="blue", pattern="^(blue|red)$")
    game_number: int = Field(default=1, ge=1, le=5)
    fearless_locked: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=40)
    blue_bans: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=5)
    red_bans: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=5)
    blue_picks: list[PickEntry] = Field(default_factory=list, max_length=5)
    red_picks: list[PickEntry] = Field(default_factory=list, max_length=5)
    step_index: int = Field(default=0, ge=0, le=20)


@app.get("/api/health")
def health() -> dict[str, Any]:
    eng = get_engine()
    if os.environ.get("FEARLESS_JUDGE_CODE", "").strip():
        return {"status": "ok"}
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
        "draft_sequence_red": get_draft_sequence("red"),
        "roles": list(ROLES),
        "featured_series": eng.list_featured_series(limit=35),
        "model_validation": eng.model_bundle["validation"],
    }


@app.get("/api/champion/{name}/profile")
def champion_profile(name: str = Path(..., min_length=1, max_length=80)) -> dict[str, Any]:
    try:
        return get_engine().get_champion_profile(name)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/team/{team_id}/dossier")
def team_dossier(
    team_id: str = Path(..., min_length=1, max_length=64),
    season: str = Query(default="all", pattern="^(all|2025|2026)$"),
    side: str = Query(default="all", pattern="^(all|blue|red)$"),
    last_n: int = Query(default=0, ge=0, le=200),
    patch: str = Query(default="all", max_length=20),
) -> dict[str, Any]:
    eng = get_engine()
    try:
        return eng.get_team_dossier(team_id, season=season, side=side, last_n=last_n, patch=patch)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


def _validated_draft_args(req: DraftEvalRequest, eng: ScoutingEngine) -> dict[str, Any]:
    if req.blue_team_id == req.red_team_id:
        raise HTTPException(status_code=422, detail="Blue and Red teams must be different")
    unknown_teams = {req.blue_team_id, req.red_team_id} - eng.teams.keys()
    if unknown_teams:
        raise HTTPException(status_code=404, detail=f"Unknown team: {sorted(unknown_teams)[0]}")
    for picks in (req.blue_picks, req.red_picks):
        roles = [pick.role for pick in picks if pick.role]
        if len(roles) != len(set(roles)):
            raise HTTPException(status_code=422, detail="Each team can assign a role only once")
    current_picks = req.blue_picks + req.red_picks
    current_champions = req.blue_bans + req.red_bans + [pick.champion for pick in current_picks]
    if len(current_champions) != len(set(current_champions)):
        raise HTTPException(status_code=422, detail="A champion may only appear once in the current draft")
    if not set(current_champions + req.fearless_locked).issubset(eng.champions):
        raise HTTPException(status_code=422, detail="Draft contains an unknown champion")
    if {pick.champion for pick in current_picks} & set(req.fearless_locked):
        raise HTTPException(status_code=422, detail="A Fearless-locked champion cannot be picked")
    return {
        "blue_team_id": req.blue_team_id,
        "red_team_id": req.red_team_id,
        "game_number": req.game_number,
        "fearless_locked": req.fearless_locked,
        "blue_bans": req.blue_bans,
        "red_bans": req.red_bans,
        "blue_picks": [{"champion": p.champion, "role": p.role} for p in req.blue_picks],
        "red_picks": [{"champion": p.champion, "role": p.role} for p in req.red_picks],
        "step_index": req.step_index,
        "first_pick_side": req.first_pick_side,
    }


@app.post("/api/draft/evaluate")
def draft_evaluate(req: DraftEvalRequest) -> dict[str, Any]:
    eng = get_engine()
    return eng.evaluate_draft_state(**_validated_draft_args(req, eng))


@app.post("/api/draft/ai-move")
def draft_ai_move(req: DraftEvalRequest) -> dict[str, Any]:
    eng = get_engine()
    args = _validated_draft_args(req, eng)
    try:
        return eng.choose_ai_coach_move(**args)
    except ValueError as error:
        if str(error) == "Draft is already complete":
            raise HTTPException(status_code=422, detail=str(error)) from error
        raise


@app.get("/api/matchup/how-to-win")
def how_to_win(
    our_team_id: str = Query(..., min_length=1, max_length=64),
    opp_team_id: str = Query(..., min_length=1, max_length=64),
) -> dict[str, Any]:
    if our_team_id == opp_team_id:
        raise HTTPException(status_code=422, detail="Teams must be different")
    eng = get_engine()
    try:
        return eng.generate_how_to_win(our_team_id, opp_team_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/series/{series_id}")
def series_replay(series_id: str = Path(..., min_length=1, max_length=100)) -> dict[str, Any]:
    eng = get_engine()
    try:
        return eng.get_series_replay(series_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/series/{series_id}/audit")
def series_audit(series_id: str = Path(..., min_length=1, max_length=100)) -> dict[str, Any]:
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
