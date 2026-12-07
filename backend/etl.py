"""FearlessLens — Streaming ETL pipeline for GRID LoL official hackathon data.

Reads directly from STL_DATA_DIR (default: ../grid_data or ../stl-hackathon-2026-grid-starter)
using zstandard streaming without decompressing .jsonl files to disk.
Writes derived tables strictly into gitignored data/derived/.
"""
from __future__ import annotations

import collections
import concurrent.futures
import csv
import json
import math
import os
import pathlib
import statistics
import sys
import time
from typing import Any

import zstandard as zstd

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_DATA_CANDIDATES = [
    pathlib.Path(os.environ["STL_DATA_DIR"]) if os.environ.get("STL_DATA_DIR") else None,
    PROJECT_ROOT.parent / "stl-hackathon-2026-grid-starter",
    PROJECT_ROOT.parent / "grid_data",
]
DERIVED_DIR = PROJECT_ROOT / "data" / "derived"

ROLES = ("TOP", "JGL", "MID", "BOT", "SUP")
SUPPORT_ITEMS = {
    "world atlas",
    "runic compass",
    "bounty of worlds",
    "dream maker",
    "celestial opposition",
    "bloodsong",
    "solstice sleigh",
    "zaz'zak's realmspike",
}
PATH_BUCKETS = (90, 135, 180, 225, 270, 330)  # seconds 1:30 .. 5:30
TimedPositions = dict[int, dict[str, tuple[float, float]]]
SLAY_TYPES = {"player-completed-slayDragon": "dragon", "player-completed-slayVoidGrub": "grub"}
PITS = {"dragon": (9866, 4414), "grub": (4950, 10400)}


def resolve_data_dir(explicit: str | None = None) -> pathlib.Path:
    if explicit:
        p = pathlib.Path(explicit)
        if p.exists():
            return p
    for cand in DEFAULT_DATA_CANDIDATES:
        if cand and cand.exists():
            return cand
    raise FileNotFoundError(
        "GRID starter dataset not found. Set STL_DATA_DIR to your local clone of "
        "stl-hackathon-2026-grid-starter."
    )


def _unit_kill_map(player: dict[str, Any]) -> dict[str, int]:
    return {
        u.get("unitName", ""): int(u.get("count", 0) or 0)
        for u in (player.get("unitKills") or [])
    }


def _inventory_names(player: dict[str, Any]) -> set[str]:
    inv = player.get("inventory") or {}
    items = inv.get("items") or []
    return {str(it.get("name", "")).strip().lower() for it in items if it.get("name")}


def _assign_roles(
    players: list[dict[str, Any]],
    early_xy: dict[str, list[tuple[float, float]]],
) -> dict[str, str]:
    """Deterministically assign TOP, JGL, MID, BOT, SUP for a 5-player LoL team."""
    if len(players) != 5:
        return {str(p.get("id")): ROLES[i % 5] for i, p in enumerate(players)}

    assigned: dict[str, str] = {}
    remaining = list(players)

    # 1. Jungler: highest neutralMinion kills (or Jungle Quest Reward)
    def jgl_score(p: dict[str, Any]) -> tuple[int, int]:
        inv = _inventory_names(p)
        uk = _unit_kill_map(p)
        has_q = 1 if any("jungle quest" in it for it in inv) else 0
        return (has_q, uk.get("neutralMinion", 0))

    jgl = max(remaining, key=jgl_score)
    assigned[str(jgl["id"])] = "JGL"
    remaining = [p for p in remaining if p["id"] != jgl["id"]]

    # 2. Support: support quest item or lowest minion CS + highest vision
    def sup_score(p: dict[str, Any]) -> tuple[int, int, float]:
        inv = _inventory_names(p)
        uk = _unit_kill_map(p)
        has_sup_item = 1 if (inv & SUPPORT_ITEMS) else 0
        minions = uk.get("minion", 0)
        vis = float(p.get("visionScore", 0) or 0)
        return (has_sup_item, -minions, vis)

    sup = max(remaining, key=sup_score)
    assigned[str(sup["id"])] = "SUP"
    remaining = [p for p in remaining if p["id"] != sup["id"]]

    # 3. Remaining 3 laners: TOP, MID, BOT
    # Use Season 16 lane quest rewards if present, else median early (y - x)
    # Summoner's Rift: Top = top-left (y - x large positive), Mid = center (~0), Bot = bottom-right (y - x large negative)
    lane_scores: list[tuple[float, dict[str, Any]]] = []
    quest_hints: dict[str, str] = {}
    for p in remaining:
        pid = str(p["id"])
        inv = _inventory_names(p)
        if any("top lane quest" in it for it in inv):
            quest_hints[pid] = "TOP"
        elif any("mid lane quest" in it for it in inv):
            quest_hints[pid] = "MID"
        pts = early_xy.get(pid) or []
        if pts:
            diffs = sorted(y - x for x, y in pts)
            med_diff = diffs[len(diffs) // 2]
        else:
            med_diff = 0.0
        lane_scores.append((med_diff, p))

    # First lock unambiguous quest hints
    used_roles = set()
    leftover = []
    for diff, p in lane_scores:
        pid = str(p["id"])
        hint = quest_hints.get(pid)
        if hint and hint not in used_roles:
            assigned[pid] = hint
            used_roles.add(hint)
        else:
            leftover.append((diff, p))

    # Assign remaining among {"TOP", "MID", "BOT"} ordered from highest (y-x) to lowest
    open_roles = [r for r in ("TOP", "MID", "BOT") if r not in used_roles]
    leftover.sort(key=lambda item: item[0], reverse=True)
    for role, (_, p) in zip(open_roles, leftover):
        assigned[str(p["id"])] = role

    return assigned


def _classify_zone(x: float, y: float) -> str:
    """Classify Summoner's Rift coordinate into top / mid / bot sector."""
    diff = y - x
    if diff > 2200:
        return "top"
    if diff < -2200:
        return "bot"
    return "mid"


def _parse_objectives(team: dict[str, Any]) -> dict[str, Any]:
    out = {
        "dragons": 0,
        "first_dragon": False,
        "grubs": 0,
        "first_grub": False,
        "heralds": 0,
        "first_herald": False,
        "barons": 0,
        "first_baron": False,
        "towers": 0,
        "first_tower": False,
        "scuttle_top": 0,
        "first_scuttle_top": False,
        "scuttle_bot": 0,
        "first_scuttle_bot": False,
        "plates_top": 0,
        "plates_mid": 0,
        "plates_bot": 0,
    }
    for obj in team.get("objectives") or []:
        t = str(obj.get("type", ""))
        cnt = int(obj.get("completionCount", 0) or 0)
        first = bool(obj.get("completedFirst", False))
        if t == "slayDragon":
            out["dragons"] = cnt
            out["first_dragon"] = first
        elif t == "slayVoidGrub":
            out["grubs"] = cnt
            out["first_grub"] = first
        elif t == "slayRiftHerald":
            out["heralds"] = cnt
            out["first_herald"] = first
        elif t == "slayBaron":
            out["barons"] = cnt
            out["first_baron"] = first
        elif t == "destroyTower":
            out["towers"] = cnt
            out["first_tower"] = first
        elif t == "slayRiftScuttlerTop":
            out["scuttle_top"] = cnt
            out["first_scuttle_top"] = first
        elif t == "slayRiftScuttlerBot":
            out["scuttle_bot"] = cnt
            out["first_scuttle_bot"] = first
        elif t.startswith("destroyTurretPlateTop"):
            out["plates_top"] += cnt
        elif t.startswith("destroyTurretPlateMid"):
            out["plates_mid"] += cnt
        elif t.startswith("destroyTurretPlateBot"):
            out["plates_bot"] += cnt
    return out


def _lane_macro(timed_pos: TimedPositions, by_role: dict[str, str], fountain: tuple[int, int]) -> dict[str, Any]:
    credits = {"top": 0, "mid": 0, "bot": 0}
    roam = roam_samples = 0
    early_offsets = []
    for bucket, positions in timed_pos.items():
        if not 8 <= bucket <= 56:
            continue
        top, jgl, mid, bot, sup = (positions.get(by_role.get(role)) for role in ROLES)
        if jgl is not None and math.dist(jgl, fountain) >= 2600:
            # Either half of the duo can represent bot lane, but credit only one lane.
            nearest, distance = None, math.inf
            for lane, pt in (("top", top), ("mid", mid), ("bot", bot), ("bot", sup)):
                if pt is not None:
                    d = math.dist(jgl, pt)
                    if d < distance:
                        nearest, distance = lane, d
            if nearest is not None and distance <= 3200:
                credits[nearest] += 1

        if bucket >= 12 and sup is not None and bot is not None:
            if math.dist(sup, fountain) >= 2600 and math.dist(bot, fountain) >= 2600:
                roam_samples += 1
                if math.dist(sup, bot) > 3200 and (
                    sup[1] - sup[0] > -2200
                    or (mid is not None and math.dist(sup, mid) < 3500)
                    or (jgl is not None and math.dist(sup, jgl) < 3200)
                ):
                    roam += 1

        duo = bot if bot is not None else sup
        if bucket <= 20 and duo is not None:
            early_offsets.append(duo[1] - duo[0])

    samples = sum(credits.values())
    return {
        "jungle_prox": {**{f"{lane}_pct": round(100 * n / samples, 1) if samples else 0
                          for lane, n in credits.items()}, "samples": samples},
        "support_roam_pct": round(100 * roam / roam_samples, 1) if roam_samples else None,
        "support_roam_samples": roam_samples,
        "lane_swap": statistics.median(early_offsets) > 1800 if len(early_offsets) >= 3 else None,
    }


def _compute_pro_macro(
    timed_pos: TimedPositions,
    gold_by_pid: dict[str, int] | None,
    obj_slays: list[dict[str, Any]],
    blue_roles: dict[str, str],
    red_roles: dict[str, str],
) -> tuple[dict[str, dict[str, Any]], dict[str, int | None]]:
    """Reduce one game's PID-keyed 15s buckets, complete gold snapshot and slay times."""
    blue = {role: pid for pid, role in blue_roles.items()}
    red = {role: pid for pid, role in red_roles.items()}
    macro = {
        "blue": _lane_macro(timed_pos, blue, (400, 400)),
        "red": _lane_macro(timed_pos, red, (14400, 14400)),
    }
    for team in macro.values():
        team.update(gd15=None, setup_wins=0, setup_contests=0)

    roster = blue_roles.keys() | red_roles.keys()
    gd15_by_pid: dict[str, int | None] = dict.fromkeys(roster)
    if (len(blue_roles) == len(red_roles) == 5 and len(roster) == 10 and gold_by_pid
            and gold_by_pid.keys() == roster and all(g > 0 for g in gold_by_pid.values())):
        lead = sum(gold_by_pid[p] for p in blue_roles) - sum(gold_by_pid[p] for p in red_roles)
        macro["blue"]["gd15"], macro["red"]["gd15"] = lead, -lead
        for role in blue.keys() & red.keys():
            b, r = blue[role], red[role]
            diff = gold_by_pid[b] - gold_by_pid[r]
            gd15_by_pid[b], gd15_by_pid[r] = diff, -diff

    last_grub = None
    for slay in sorted(obj_slays, key=lambda s: s["t"]):
        t, kind = slay["t"], slay["type"]
        if kind == "grub":
            same_contest = last_grub is not None and t - last_grub <= 45
            last_grub = t
            if same_contest:
                continue
        pit = PITS[kind]
        balance = 0
        observed = False
        # Compare both sides over the same observed buckets; summing counts has
        # the same winner as comparing averages with that common denominator.
        for bucket in range(math.ceil((t - 60) / 15), (t - 15) // 15 + 1):
            pos = timed_pos.get(bucket)
            if not pos or len(roster) != 10 or not roster.issubset(pos):
                continue
            observed = True
            balance += sum(math.dist(pos[p], pit) <= 3200 for p in blue_roles)
            balance -= sum(math.dist(pos[p], pit) <= 3200 for p in red_roles)
        if observed:
            for team in macro.values():
                team["setup_contests"] += 1
            if balance:
                macro["blue" if balance > 0 else "red"]["setup_wins"] += 1
    return macro, gd15_by_pid


def parse_series_file(args: tuple[str, dict[str, Any], dict[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Stream one .jsonl.zst LoL series file and return structured per-game dicts."""
    zst_path_str, series_meta, valid_games_meta = args
    zst_path = pathlib.Path(zst_path_str)
    if not zst_path.exists():
        return []

    # Track per-session states to handle rare 2-session files (e.g. 2885343) cleanly
    session_idx = 0
    session_last_full: dict[int, dict[str, Any]] = {}
    # Per (session, game_id): early lane positions (120..540s), jungler path buckets, early kills
    early_xy: dict[tuple[int, str], dict[str, list[tuple[float, float]]]] = collections.defaultdict(
        lambda: collections.defaultdict(list)
    )
    # Closest sample to each path bucket: (session, game_id) -> pid -> bucket -> (abs_err, x, y)
    path_samples: dict[tuple[int, str], dict[str, dict[int, tuple[int, float, float]]]] = collections.defaultdict(
        lambda: collections.defaultdict(dict)
    )
    # Early kill locations (0..840s): (session, game_id) -> list of {t, killer_team_side_or_id, x, y, victim_id}
    early_kills: dict[tuple[int, str], list[dict[str, Any]]] = collections.defaultdict(list)
    timed_pos: dict[tuple[int, str], TimedPositions] = collections.defaultdict(dict)
    gold15_snap: dict[tuple[int, str], tuple[int, dict[str, int]]] = {}
    obj_slays: dict[tuple[int, str], list[dict[str, Any]]] = collections.defaultdict(list)
    # Track rolled back game IDs per session
    rolled_back: dict[int, set[str]] = collections.defaultdict(set)

    last_clock: dict[tuple[int, str], int] = {}
    last_pos_sample_clk: dict[tuple[int, str], int] = {}

    with zstd.open(zst_path, "rt", encoding="utf-8") as fh:
        for line in fh:
            env = json.loads(line)
            if env.get("sequenceNumber") == 1:
                # Start of a new feed session
                if any(ev.get("type") == "grid-started-feed" for ev in env.get("events", [])):
                    session_idx += 1
            if session_idx == 0:
                session_idx = 1

            for ev in env.get("events") or []:
                etype = ev.get("type", "")
                ss = ev.get("seriesState") or {}
                games = ss.get("games") or []

                if etype == "series-!started-game":
                    t_id = (ev.get("target") or {}).get("id")
                    if t_id:
                        rolled_back[session_idx].add(str(t_id))
                    continue

                if ev.get("includesFullState") and games:
                    session_last_full[session_idx] = ss

                if not games:
                    continue

                # Determine the active game object in this event
                g = games[-1] if len(games) == 1 else next(
                    (gx for gx in reversed(games) if gx.get("started") and not gx.get("finished")),
                    games[-1],
                )
                gid = str(g.get("id", ""))
                if not gid or gid in rolled_back[session_idx]:
                    continue
                key = (session_idx, gid)
                clk = (g.get("clock") or {}).get("currentSeconds")
                if clk is not None:
                    last_clock[key] = int(clk)
                cur_clock = last_clock.get(key)

                # Record early positions (sampled at most once every 10s per game for speed!)
                if cur_clock is not None and 60 <= cur_clock <= 540:
                    prev_clk = last_pos_sample_clk.get(key, -999)
                    if cur_clock - prev_clk >= 10:
                        teams_in_g = g.get("teams") or []
                        has_any_pos = False
                        for tm in teams_in_g:
                            for pl in tm.get("players") or []:
                                pos = pl.get("position")
                                if pos and pos.get("x") is not None and pos.get("y") is not None:
                                    has_any_pos = True
                                    pid = str(pl.get("id", ""))
                                    x, y = float(pos["x"]), float(pos["y"])
                                    if 120 <= cur_clock <= 540:
                                        early_xy[key][pid].append((x, y))
                                    for b in PATH_BUCKETS:
                                        err = abs(cur_clock - b)
                                        if err <= 20:
                                            prev_b = path_samples[key][pid].get(b)
                                            if prev_b is None or err < prev_b[0]:
                                                path_samples[key][pid][b] = (err, x, y)
                        if has_any_pos:
                            last_pos_sample_clk[key] = cur_clock

                if cur_clock is not None and 120 <= cur_clock <= 1440:
                    teams_in_g = g.get("teams") or []
                    if teams_in_g:
                        buckets = timed_pos[key]
                        bucket = cur_clock // 15
                        positions = buckets.get(bucket)
                        if positions is None:
                            positions = buckets[bucket] = {}
                        if len(positions) < 10:
                            for tm in teams_in_g:
                                for pl in tm.get("players") or []:
                                    pos = pl.get("position")
                                    if not pos or pl.get("id") is None:
                                        continue
                                    pid = str(pl["id"])
                                    if pid not in positions and pos.get("x") is not None and pos.get("y") is not None:
                                        positions[pid] = (float(pos["x"]), float(pos["y"]))

                        if 840 <= cur_clock <= 960:
                            err = abs(cur_clock - 900)
                            best = gold15_snap.get(key)
                            if (best is None or err < best[0]) and len(teams_in_g) == 2 and all(
                                len(tm.get("players") or []) == 5 for tm in teams_in_g
                            ):
                                gold = {
                                    str(pl["id"]): int(pl.get("netWorth") or pl.get("totalMoneyEarned") or 0)
                                    for tm in teams_in_g for pl in tm["players"] if pl.get("id") is not None
                                }
                                if len(gold) == 10 and min(gold.values()) > 0:
                                    gold15_snap[key] = (err, gold)

                if etype in SLAY_TYPES and cur_clock is not None and 0 < cur_clock <= 1440:
                    obj_slays[key].append({"t": cur_clock, "type": SLAY_TYPES[etype]})

                # Record early kills (0..840s = first 14 minutes)
                if etype == "player-killed-player" and cur_clock is not None and 0 < cur_clock <= 840:
                    actor_id = str((ev.get("actor") or {}).get("id", ""))
                    target_id = str((ev.get("target") or {}).get("id", ""))
                    kill_x = kill_y = None
                    killer_team_id = None
                    for tm in g.get("teams") or []:
                        for pl in tm.get("players") or []:
                            pid = str(pl.get("id", ""))
                            if pid == actor_id:
                                killer_team_id = str(tm.get("id", ""))
                            if pid == target_id:
                                pos = pl.get("position")
                                if pos and pos.get("x") is not None and pos.get("y") is not None:
                                    kill_x, kill_y = round(float(pos["x"])), round(float(pos["y"]))
                    if kill_x is not None and kill_y is not None:
                        early_kills[(session_idx, gid)].append(
                            {
                                "t": cur_clock,
                                "killer_team_id": killer_team_id,
                                "x": kill_x,
                                "y": kill_y,
                            }
                        )

    # Now assemble valid games from the final full state of each session
    results: list[dict[str, Any]] = []
    for s_idx, final_ss in session_last_full.items():
        if not final_ss.get("valid", True):
            continue
        for g in final_ss.get("games") or []:
            gid = str(g.get("id", ""))
            if not gid or gid in rolled_back[s_idx]:
                continue
            meta_g = valid_games_meta.get(gid)
            if not meta_g:
                continue
            if not g.get("finished"):
                continue
            teams = g.get("teams") or []
            if len(teams) != 2:
                continue

            blue_t = next((t for t in teams if t.get("side") == "blue"), teams[0])
            red_t = next((t for t in teams if t.get("side") == "red"), teams[1])
            team_side_by_id = {str(blue_t["id"]): "blue", str(red_t["id"]): "red"}

            duration_s = int((g.get("clock") or {}).get("currentSeconds") or 0)
            winner_side = "blue" if blue_t.get("won") else ("red" if red_t.get("won") else None)
            if winner_side is None:
                continue

            # Draft actions ordered by sequenceNumber
            draft_actions = []
            for da in sorted(g.get("draftActions") or [], key=lambda d: int(d.get("sequenceNumber", 0))):
                drafter_id = str((da.get("drafter") or {}).get("id", ""))
                champ_name = str((da.get("draftable") or {}).get("name", "")).strip()
                if not champ_name:
                    continue
                draft_actions.append(
                    {
                        "seq": int(da.get("sequenceNumber", 0)),
                        "type": str(da.get("type", "")),
                        "team_id": drafter_id,
                        "side": team_side_by_id.get(drafter_id, ""),
                        "champion": champ_name,
                    }
                )

            key = (s_idx, gid)
            blue_roles = _assign_roles(blue_t.get("players") or [], early_xy[key])
            red_roles = _assign_roles(red_t.get("players") or [], early_xy[key])
            gold_snap = gold15_snap.get(key)
            pro_macro, gd15_by_pid = _compute_pro_macro(
                timed_pos.get(key, {}), gold_snap[1] if gold_snap else None,
                obj_slays.get(key, []), blue_roles, red_roles,
            )

            players_out = []
            jungler_paths: dict[str, Any] = {}
            for tm, role_map in ((blue_t, blue_roles), (red_t, red_roles)):
                tid = str(tm["id"])
                side = team_side_by_id[tid]
                for pl in tm.get("players") or []:
                    pid = str(pl["id"])
                    role = role_map.get(pid, "MID")
                    uk = _unit_kill_map(pl)
                    pname = str(pl.get("name", "")).strip()
                    cname = str((pl.get("character") or {}).get("name", "")).strip()
                    players_out.append(
                        {
                            "team_id": tid,
                            "team_name": str(tm.get("name", "")).strip(),
                            "side": side,
                            "player_id": pid,
                            "player_name": pname,
                            "role": role,
                            "gd15": gd15_by_pid.get(pid),
                            "champion": cname,
                            "kills": int(pl.get("kills", 0) or 0),
                            "deaths": int(pl.get("deaths", 0) or 0),
                            "assists": int(pl.get("killAssistsGiven", 0) or 0),
                            "cs": uk.get("minion", 0) + uk.get("neutralMinion", 0),
                            "neutral_cs": uk.get("neutralMinion", 0),
                            "dpm": round(float(pl.get("damagePerMinute", 0) or 0), 1),
                            "gpm": round(float(pl.get("moneyPerMinute", 0) or 0), 1),
                            "vspm": round(float(pl.get("visionScorePerMinute", 0) or 0), 2),
                            "kp": round(float(pl.get("killParticipation", 0) or 0), 3),
                            "fwd": round(float(pl.get("forwardPercentage", 0) or 0), 3),
                        }
                    )
                    if role == "JGL":
                        ps = path_samples[key].get(pid, {})
                        traj = {}
                        for b in PATH_BUCKETS:
                            if b in ps:
                                traj[str(b)] = [round(ps[b][1]), round(ps[b][2])]
                        # Classify start quadrant (90s or 135s) and 3:30-4:30 presence zone (225s/270s)
                        start_pt = traj.get("90") or traj.get("135")
                        gank_pt = traj.get("225") or traj.get("270") or traj.get("180")
                        start_side = None
                        if start_pt:
                            start_side = "top" if (start_pt[1] - start_pt[0]) >= 0 else "bot"
                        gank_zone = _classify_zone(gank_pt[0], gank_pt[1]) if gank_pt else None
                        jungler_paths[side] = {
                            "team_id": tid,
                            "player_id": pid,
                            "player_name": pname,
                            "champion": cname,
                            "start_side": start_side,
                            "gank_zone": gank_zone,
                            "traj": traj,
                        }

            blue_obj = _parse_objectives(blue_t)
            red_obj = _parse_objectives(red_t)

            # Map early kills to side
            kills_out = []
            for k in early_kills[key]:
                kills_out.append(
                    {
                        "t": k["t"],
                        "side": team_side_by_id.get(k["killer_team_id"] or "", ""),
                        "x": k["x"],
                        "y": k["y"],
                    }
                )

            results.append(
                {
                    "series_id": str(series_meta["series_id"]),
                    "game_id": gid,
                    "game_number": int(meta_g["game_number"]),
                    "event": str(series_meta["event"]),
                    "stage": str(series_meta["stage"]),
                    "patch": str(meta_g["patch"]),
                    "started_at": str(meta_g["started_at"]),
                    "duration_s": duration_s,
                    "blue_team_id": str(blue_t["id"]),
                    "blue_team_name": str(blue_t.get("name", "")).strip(),
                    "red_team_id": str(red_t["id"]),
                    "red_team_name": str(red_t.get("name", "")).strip(),
                    "winner_side": winner_side,
                    "winner_team_id": str(blue_t["id"] if winner_side == "blue" else red_t["id"]),
                    "blue_kills": int(blue_t.get("kills", 0) or 0),
                    "red_kills": int(red_t.get("kills", 0) or 0),
                    "blue_gold": int(blue_t.get("netWorth", 0) or 0),
                    "red_gold": int(red_t.get("netWorth", 0) or 0),
                    "first_blood_side": "blue" if blue_t.get("firstKill") else ("red" if red_t.get("firstKill") else None),
                    "blue_fwd": round(float(blue_t.get("forwardPercentage", 0) or 0), 3),
                    "red_fwd": round(float(red_t.get("forwardPercentage", 0) or 0), 3),
                    "blue_vspm": round(float(blue_t.get("visionScorePerMinute", 0) or 0), 2),
                    "red_vspm": round(float(red_t.get("visionScorePerMinute", 0) or 0), 2),
                    "blue_obj": blue_obj,
                    "red_obj": red_obj,
                    "pro_macro": pro_macro,
                    "draft_actions": draft_actions,
                    "players": players_out,
                    "jungler_paths": jungler_paths,
                    "early_kills": kills_out,
                }
            )
    return results


def run_etl(data_dir: pathlib.Path | None = None, workers: int | None = None) -> pathlib.Path:
    data_dir = data_dir or resolve_data_dir()
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    series_rows = list(csv.DictReader((data_dir / "lol" / "series.csv").open(encoding="utf-8")))
    games_rows = list(csv.DictReader((data_dir / "meta" / "games.csv").open(encoding="utf-8")))
    teams_rows = list(csv.DictReader((data_dir / "meta" / "teams.csv").open(encoding="utf-8")))

    # Canonical latest team name per team_id
    canonical_team: dict[str, str] = {}
    for tr in teams_rows:
        if tr.get("title") == "lol":
            canonical_team[str(tr["team_id"])] = str(tr["name"]).strip()

    valid_by_series: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    for g in games_rows:
        if g.get("title") == "lol" and g.get("session_valid", "").lower() == "true" and g.get("finished", "").lower() == "true":
            valid_by_series[str(g["series_id"])][str(g["game_id"])] = g

    tasks = []
    for sr in series_rows:
        sid = str(sr["series_id"])
        if sid not in valid_by_series:
            continue
        zst_path = data_dir / sr["file"]
        if zst_path.exists():
            tasks.append((str(zst_path), sr, valid_by_series[sid]))

    print(f"[ETL] Parsing {len(tasks)} valid LoL GRID series from {data_dir} ...", flush=True)
    all_games: list[dict[str, Any]] = []
    max_w = workers or max(1, min(os.cpu_count() or 4, 8))

    with concurrent.futures.ProcessPoolExecutor(max_workers=max_w) as ex:
        for i, chunk in enumerate(ex.map(parse_series_file, tasks, chunksize=4), 1):
            all_games.extend(chunk)
            if i % 100 == 0 or i == len(tasks):
                print(f"  [{i}/{len(tasks)}] parsed {len(all_games)} games ({time.time()-t0:.1f}s)", flush=True)

    # Normalize canonical team names & sort chronologically
    for g in all_games:
        g["blue_team_name"] = canonical_team.get(g["blue_team_id"], g["blue_team_name"])
        g["red_team_name"] = canonical_team.get(g["red_team_id"], g["red_team_name"])
        for p in g["players"]:
            p["team_name"] = canonical_team.get(p["team_id"], p["team_name"])

    all_games.sort(key=lambda g: (g["started_at"], g["series_id"], g["game_number"]))

    # Role consistency sanity smoothing across each player's career majority role (flag anomalies)
    player_role_counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for g in all_games:
        for p in g["players"]:
            player_role_counts[p["player_id"]][p["role"]] += 1

    # Save structured per-game dataset (gitignored!)
    out_path = DERIVED_DIR / "lol_games_parsed.json"
    out_path.write_text(json.dumps(all_games, ensure_ascii=False), encoding="utf-8")

    # Quick validation stats
    draft_ok = sum(1 for g in all_games if len(g["draft_actions"]) == 20)
    jgl_ok = sum(1 for g in all_games if "blue" in g["jungler_paths"] and "red" in g["jungler_paths"])
    print(
        f"[ETL] DONE: {len(all_games)} games saved to {out_path} "
        f"({out_path.stat().st_size/1024/1024:.1f} MB) in {time.time()-t0:.1f}s | "
        f"full_20_draft={draft_ok}/{len(all_games)} | jgl_paths={jgl_ok}/{len(all_games)}"
    )
    return out_path


if __name__ == "__main__":
    explicit = sys.argv[1] if len(sys.argv) > 1 else None
    run_etl(resolve_data_dir(explicit))
