"""FearlessLens — Scouting Dossier, Fearless Draft State Machine, Pool-Pinch Radar & Coach Brief."""
from __future__ import annotations

import collections
import json
import math
import pathlib
from typing import Any

from backend.champion_traits import get_champion_traits
from backend.ml_model import DraftPredictor, _bayes_rate

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
DERIVED_DIR = PROJECT_ROOT / "data" / "derived"
ROLES = ("TOP", "JGL", "MID", "BOT", "SUP")

# Authentic 20-step competitive LoL Pick/Ban sequence
DRAFT_SEQUENCE: list[dict[str, Any]] = [
    {"step": 1, "phase": "Ban Phase 1", "side": "blue", "action": "ban", "slot": "BB1"},
    {"step": 2, "phase": "Ban Phase 1", "side": "red", "action": "ban", "slot": "RB1"},
    {"step": 3, "phase": "Ban Phase 1", "side": "blue", "action": "ban", "slot": "BB2"},
    {"step": 4, "phase": "Ban Phase 1", "side": "red", "action": "ban", "slot": "RB2"},
    {"step": 5, "phase": "Ban Phase 1", "side": "blue", "action": "ban", "slot": "BB3"},
    {"step": 6, "phase": "Ban Phase 1", "side": "red", "action": "ban", "slot": "RB3"},
    {"step": 7, "phase": "Pick Phase 1", "side": "blue", "action": "pick", "slot": "B1"},
    {"step": 8, "phase": "Pick Phase 1", "side": "red", "action": "pick", "slot": "R1"},
    {"step": 9, "phase": "Pick Phase 1", "side": "red", "action": "pick", "slot": "R2"},
    {"step": 10, "phase": "Pick Phase 1", "side": "blue", "action": "pick", "slot": "B2"},
    {"step": 11, "phase": "Pick Phase 1", "side": "blue", "action": "pick", "slot": "B3"},
    {"step": 12, "phase": "Pick Phase 1", "side": "red", "action": "pick", "slot": "R3"},
    {"step": 13, "phase": "Ban Phase 2", "side": "red", "action": "ban", "slot": "RB4"},
    {"step": 14, "phase": "Ban Phase 2", "side": "blue", "action": "ban", "slot": "BB4"},
    {"step": 15, "phase": "Ban Phase 2", "side": "red", "action": "ban", "slot": "RB5"},
    {"step": 16, "phase": "Ban Phase 2", "side": "blue", "action": "ban", "slot": "BB5"},
    {"step": 17, "phase": "Pick Phase 2", "side": "red", "action": "pick", "slot": "R4"},
    {"step": 18, "phase": "Pick Phase 2", "side": "blue", "action": "pick", "slot": "B4"},
    {"step": 19, "phase": "Pick Phase 2", "side": "blue", "action": "pick", "slot": "B5"},
    {"step": 20, "phase": "Pick Phase 2", "side": "red", "action": "pick", "slot": "R5"},
]


def get_draft_sequence(first_pick_side: str = "blue") -> list[dict[str, Any]]:
    if first_pick_side == "blue":
        return DRAFT_SEQUENCE
    if first_pick_side != "red":
        raise ValueError("first_pick_side must be 'blue' or 'red'")
    return [
        {
            **turn,
            "side": "red" if turn["side"] == "blue" else "blue",
            "slot": ("R" if turn["slot"].startswith("B") else "B") + turn["slot"][1:],
        }
        for turn in DRAFT_SEQUENCE
    ]


def _pct(num: float, den: float) -> float:
    return round(100.0 * num / den, 1) if den > 0 else 0.0


def _avg(vals: list[float]) -> float:
    return round(sum(vals) / len(vals), 2) if vals else 0.0


def _aggregate_pro_macro(team_id: str, games: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, int]]:
    """Pool the selected team's observations; each metric has its own denominator."""
    gd15_total = gd15_samples = 0
    ahead_n = ahead_wins = behind_n = behind_wins = 0
    lane_gd: dict[str, list[int]] = {role: [] for role in ROLES}
    player_gd: dict[str, list[int]] = collections.defaultdict(list)
    prox_totals = {lane: 0.0 for lane in ("top", "mid", "bot")}
    prox_samples = roam_samples = swaps = swap_samples = setup_wins = setup_contests = 0
    roam_total = 0.0

    for g in games:
        side = "blue" if g["blue_team_id"] == team_id else "red"
        macro = (g.get("pro_macro") or {}).get(side) or {}
        gd15 = macro.get("gd15")
        if gd15 is not None:
            gd15_total += gd15
            gd15_samples += 1
            if gd15 >= 1000:
                ahead_n += 1
                ahead_wins += g["winner_side"] == side
            elif gd15 <= -1000:
                behind_n += 1
                behind_wins += g["winner_side"] == side

        prox = macro.get("jungle_prox") or {}
        samples = prox.get("samples") or 0
        if samples > 0 and all(prox.get(f"{lane}_pct") is not None for lane in prox_totals):
            for lane in prox_totals:
                prox_totals[lane] += prox[f"{lane}_pct"] * samples
            prox_samples += samples

        roam = macro.get("support_roam_pct")
        samples = macro.get("support_roam_samples") or 0
        if roam is not None and samples > 0:
            roam_total += roam * samples
            roam_samples += samples

        swap = macro.get("lane_swap")
        if isinstance(swap, bool):
            swaps += swap
            swap_samples += 1

        contests = macro.get("setup_contests") or 0
        if contests > 0 and macro.get("setup_wins") is not None:
            setup_wins += macro["setup_wins"]
            setup_contests += contests

        for p in g.get("players") or []:
            margin = p.get("gd15")
            if p.get("team_id") != team_id or margin is None:
                continue
            if p.get("role") in lane_gd:
                lane_gd[p["role"]].append(margin)
            if p.get("player_id"):
                player_gd[p["player_id"]].append(margin)

    pro_macro = {
        "avg_gd15": round(gd15_total / gd15_samples) if gd15_samples else 0,
        "gd15_samples": gd15_samples,
        "ahead15_win_pct": _pct(ahead_wins, ahead_n),
        "ahead15_n": ahead_n,
        "behind15_comeback_pct": _pct(behind_wins, behind_n),
        "behind15_n": behind_n,
        "lane_gd15": {role: round(sum(vals) / len(vals)) if vals else 0 for role, vals in lane_gd.items()},
        "lane_gd15_samples": {role: len(vals) for role, vals in lane_gd.items()},
        "jungle_prox": {
            **{f"{lane}_pct": round(total / prox_samples, 1) if prox_samples else 0.0 for lane, total in prox_totals.items()},
            "strong_side": max(prox_totals, key=prox_totals.__getitem__).upper() if prox_samples else None,
            "samples": prox_samples,
        },
        "support_roam_pct": round(roam_total / roam_samples, 1) if roam_samples else 0.0,
        "support_roam_samples": roam_samples,
        "lane_swap_pct": _pct(swaps, swap_samples),
        "lane_swap_samples": swap_samples,
        "obj_setup_60s_pct": _pct(setup_wins, setup_contests),
        "obj_setup_contests": setup_contests,
    }
    return pro_macro, {pid: round(sum(vals) / len(vals)) for pid, vals in player_gd.items()}


def analyze_team_comp(picks: list[dict[str, str]]) -> dict[str, Any]:
    """Summarize damage, tactical coverage, scaling, and composition risks."""
    counts = {
        "ad_count": 0,
        "ap_count": 0,
        "mixed_count": 0,
        "utility_count": 0,
        "frontline_count": 0,
        "engage_count": 0,
        "waveclear_count": 0,
    }
    scaling_counts = {phase: 0 for phase in ("EARLY", "MID", "LATE")}

    for pick in picks:
        traits = get_champion_traits(pick.get("champion", ""))
        damage_type = traits.get("damage_type")
        if damage_type == "AD":
            counts["ad_count"] += 1
        elif damage_type == "AP":
            counts["ap_count"] += 1
        elif damage_type == "UTILITY":
            counts["utility_count"] += 1
        else:
            counts["mixed_count"] += 1
        counts["frontline_count"] += int(bool(traits.get("frontline")))
        counts["engage_count"] += int(bool(traits.get("engage")))
        counts["waveclear_count"] += int(bool(traits.get("waveclear")))
        phase = traits.get("scaling", "MID")
        if phase in scaling_counts:
            scaling_counts[phase] += 1

    pick_count = len(picks)
    effective_ad = counts["ad_count"] + counts["mixed_count"] * 0.5
    effective_ap = counts["ap_count"] + counts["mixed_count"] * 0.5
    total_damage = effective_ad + effective_ap
    damage_balance = 30.0 * (1.0 - abs(effective_ad - effective_ap) / total_damage) if total_damage else 0.0
    frontline_score = 20.0 if counts["frontline_count"] >= 2 else 14.0 if counts["frontline_count"] else 0.0
    engage_score = 20.0 if counts["engage_count"] >= 2 else 14.0 if counts["engage_count"] else 0.0
    waveclear_score = 15.0 if counts["waveclear_count"] >= 2 else 10.0 if counts["waveclear_count"] else 0.0
    scaling_score = 15.0 * sum(value > 0 for value in scaling_counts.values()) / 3.0
    balance_score = int(round(max(0.0, min(100.0, damage_balance + frontline_score + engage_score + waveclear_score + scaling_score))))

    dominant_phase, dominant_count = max(scaling_counts.items(), key=lambda item: (item[1], item[0]))
    if dominant_count >= 3 and dominant_count > pick_count / 2:
        archetype = {
            "EARLY": "Early Skirmish",
            "MID": "Mid-Game Teamfight",
            "LATE": "Late Scaling",
        }[dominant_phase]
    else:
        archetype = "Balanced"

    warnings = []
    if pick_count >= 3 and counts["ad_count"] >= 3 and counts["ap_count"] == 0:
        warnings.append("Heavy AD — vulnerable to Armor stacking")
    if pick_count >= 3 and counts["ap_count"] >= 3 and counts["ad_count"] == 0:
        warnings.append("Heavy AP — vulnerable to MR stacking")
    if pick_count >= 3 and counts["frontline_count"] == 0:
        warnings.append("No Frontline")
    if pick_count >= 3 and counts["engage_count"] == 0:
        warnings.append("Low Hard Engage")
    if pick_count >= 4 and counts["waveclear_count"] == 0:
        warnings.append("Weak Waveclear")

    return {
        **counts,
        "pick_count": pick_count,
        "scaling_counts": scaling_counts,
        "archetype": archetype,
        "balance_score": balance_score,
        "warnings": warnings,
    }


class ScoutingEngine:
    """In-memory fast coaching analytics & Fearless Draft recommendation engine."""

    def __init__(self, games: list[dict[str, Any]], model_bundle: dict[str, Any]) -> None:
        self.games = games
        self.model_bundle = model_bundle
        self.predictor = DraftPredictor(model_bundle)
        self._ai_habits_cache: dict[str, dict[str, dict[str, float]]] = {}
        # Reuse the same roster pools across every simulated pick, ban and audit.
        self.player_pools: dict[str, dict[str, tuple[int, int]]] = collections.defaultdict(dict)
        for key, (games_played, wins) in model_bundle["player_champ"].items():
            pid, champion = key.split("|", 1)
            if games_played:
                self.player_pools[pid][champion] = (games_played, wins)

        # Build fast lookup indexes
        self.teams: dict[str, dict[str, Any]] = {}
        self.champions: set[str] = set()
        self.champ_role_counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.champ_global: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])  # [games, wins]
        self.champ_bans: collections.Counter = collections.Counter()
        self.player_names: dict[str, str] = {}
        self.series_index: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
        self.events: set[str] = set()
        self.patches: set[str] = set()

        for g in self.games:
            self.series_index[g["series_id"]].append(g)
            self.events.add(g["event"])
            if g.get("patch"):
                self.patches.add(g["patch"])

            for side in ("blue", "red"):
                tid = g[f"{side}_team_id"]
                tname = g[f"{side}_team_name"]
                if tid not in self.teams:
                    self.teams[tid] = {
                        "team_id": tid,
                        "name": tname,
                        "games": 0,
                        "wins": 0,
                        "events": set(),
                        "last_played": g["started_at"],
                    }
                self.teams[tid]["games"] += 1
                if g["winner_side"] == side:
                    self.teams[tid]["wins"] += 1
                self.teams[tid]["events"].add(g["event"])
                if g["started_at"] > self.teams[tid]["last_played"]:
                    self.teams[tid]["last_played"] = g["started_at"]

            for da in g.get("draft_actions") or []:
                c = da["champion"]
                self.champions.add(c)
                if da["type"] == "ban":
                    self.champ_bans[c] += 1

            for p in g.get("players") or []:
                c = p["champion"]
                if not c:
                    continue
                self.champions.add(c)
                self.champ_role_counts[c][p["role"]] += 1
                self.champ_global[c][0] += 1
                if p["side"] == g["winner_side"]:
                    self.champ_global[c][1] += 1
                self.player_names[p["player_id"]] = p["player_name"]

        # Precompute canonical primary role & flex roles per champion
        self.champ_roles: dict[str, list[str]] = {}
        for c in self.champions:
            cnt = self.champ_role_counts[c]
            tot = sum(cnt.values())
            if tot == 0:
                self.champ_roles[c] = ["MID"]
            else:
                roles = [r for r, n in cnt.most_common() if n >= max(2, int(tot * 0.12))]
                self.champ_roles[c] = roles or [cnt.most_common(1)[0][0]]

        # Detect each team's latest active 5-player starting roster
        self.team_rosters: dict[str, dict[str, dict[str, str]]] = {}
        for tid in self.teams:
            self.team_rosters[tid] = self._detect_current_roster(tid)

    def _detect_current_roster(self, team_id: str) -> dict[str, dict[str, str]]:
        t_games = [g for g in self.games if g["blue_team_id"] == team_id or g["red_team_id"] == team_id]
        recent = t_games[-12:]
        role_players: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        for g in recent:
            for p in g["players"]:
                if p["team_id"] == team_id:
                    role_players[p["role"]][(p["player_id"], p["player_name"])] += 1
        roster: dict[str, dict[str, str]] = {}
        for role in ROLES:
            if role_players[role]:
                (pid, pname), cnt = role_players[role].most_common(1)[0]
                roster[role] = {"player_id": pid, "player_name": pname, "recent_games": cnt}
            else:
                roster[role] = {"player_id": "", "player_name": f"{role} Player", "recent_games": 0}
        return roster

    def list_teams(self) -> list[dict[str, Any]]:
        out = []
        for tid, info in self.teams.items():
            if info["games"] < 4:
                continue
            # Infer primary region from event names
            ev_str = " ".join(info["events"])
            region = "LCS / LTA"
            if "LCK" in ev_str:
                region = "LCK"
            elif "LEC" in ev_str:
                region = "LEC"
            elif "LTA South" in ev_str and "LCS" not in ev_str:
                region = "LTA South"
            out.append(
                {
                    "team_id": tid,
                    "name": info["name"],
                    "region": region,
                    "games": info["games"],
                    "wins": info["wins"],
                    "win_rate": _pct(info["wins"], info["games"]),
                    "elo": round(float(self.model_bundle["team_elo"].get(tid, 1500.0))),
                    "last_played": info["last_played"][:10],
                    "roster": self.team_rosters[tid],
                }
            )
        # Put Cloud9 Kia first, then sort by 2026 recency + Elo
        out.sort(key=lambda t: (0 if t["team_id"] == "47351" else 1, -int(t["last_played"].startswith("2026")), -t["elo"]))
        return out

    def list_champions(self) -> list[dict[str, Any]]:
        total_games = max(len(self.games), 1)
        out = []
        for c in sorted(self.champions):
            g_cnt, w_cnt = self.champ_global[c]
            b_cnt = self.champ_bans[c]
            out.append(
                {
                    "name": c,
                    "roles": self.champ_roles.get(c, ["MID"]),
                    "primary_role": self.champ_roles.get(c, ["MID"])[0],
                    "is_flex": len(self.champ_roles.get(c, [])) >= 2,
                    "games": g_cnt,
                    "wins": w_cnt,
                    "win_rate": _pct(w_cnt, g_cnt),
                    "bans": b_cnt,
                    "presence": _pct(g_cnt + b_cnt, total_games),
                }
            )
        out.sort(key=lambda x: (-x["presence"], -x["games"], x["name"]))
        return out

    def get_champion_profile(self, name: str) -> dict[str, Any]:
        if name not in self.champions:
            raise KeyError(f"Unknown champion: {name}")

        sides = {side: {"games": 0, "wins": 0} for side in ("blue", "red")}
        players: dict[str, dict[str, Any]] = {}
        for game in self.games:
            for player in game.get("players") or []:
                if player.get("champion") != name:
                    continue
                won = int(player["side"] == game["winner_side"])
                side = sides[player["side"]]
                side["games"] += 1
                side["wins"] += won
                pid = player["player_id"]
                entry = players.setdefault(pid, {"player_id": pid, "player_name": player["player_name"], "games": 0, "wins": 0})
                entry["games"] += 1
                entry["wins"] += won

        for entry in list(sides.values()) + list(players.values()):
            entry["win_rate"] = _pct(entry["wins"], entry["games"])
        top_players = sorted(
            (p for p in players.values() if p["games"] >= 2),
            key=lambda p: (-p["games"], -p["wins"], p["player_name"]),
        )[:5]

        synergies, counters = [], []
        for key, (games, wins) in self.model_bundle.get("synergy", {}).items():
            a, b = key.split("|", 1)
            if games >= 4 and name in (a, b):
                synergies.append({"champion": b if a == name else a, "games": games, "wins": wins, "win_rate": _pct(wins, games)})
        for key, (games, wins) in self.model_bundle.get("counter", {}).items():
            a, b = key.split("|", 1)
            if games >= 4 and b == name and a != name:
                counters.append({"champion": a, "games": games, "wins": wins, "win_rate": _pct(wins, games)})
        for entries in (synergies, counters):
            entries.sort(key=lambda p: (-p["wins"] / p["games"], -p["games"], p["champion"]))

        games, wins = self.champ_global[name]
        roles = self.champ_roles[name]
        return {
            "name": name, "games": games, "wins": wins, "win_rate": _pct(wins, games),
            "primary_role": roles[0], "flex_roles": roles[1:], "sides": sides,
            "top_players": top_players, "synergies": synergies[:5], "counters": counters[:5],
        }

    def list_featured_series(self, team_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        items = []
        for sid, glist in self.series_index.items():
            if len(glist) < 3:
                continue
            glist_s = sorted(glist, key=lambda x: x["game_number"])
            g0 = glist_s[0]
            if team_id and team_id not in (g0["blue_team_id"], g0["red_team_id"]):
                continue
            t1_id, t1_name = g0["blue_team_id"], g0["blue_team_name"]
            t2_id, t2_name = g0["red_team_id"], g0["red_team_name"]
            t1_w = sum(1 for g in glist_s if g["winner_team_id"] == t1_id)
            t2_w = sum(1 for g in glist_s if g["winner_team_id"] == t2_id)
            items.append(
                {
                    "series_id": sid,
                    "event": g0["event"],
                    "stage": g0["stage"],
                    "patch": g0["patch"],
                    "date": g0["started_at"][:10],
                    "games_count": len(glist_s),
                    "team1_id": t1_id,
                    "team1_name": t1_name,
                    "team2_id": t2_id,
                    "team2_name": t2_name,
                    "score": f"{t1_w}-{t2_w}",
                    "has_c9": "47351" in (t1_id, t2_id),
                }
            )
        items.sort(key=lambda x: (0 if x["has_c9"] else 1, -int(x["games_count"]), x["date"]), reverse=False)
        # Better sort: C9 2026 BO5s first, then newest 4-5 game Fearless series
        items.sort(key=lambda x: (x["has_c9"], x["date"], x["games_count"]), reverse=True)
        return items[:limit]

    def get_series_replay(self, series_id: str) -> dict[str, Any]:
        glist = sorted(self.series_index.get(series_id, []), key=lambda x: x["game_number"])
        if not glist:
            raise KeyError(f"Series {series_id} not found")
        games_out = []
        cumulative_locked: list[str] = []
        for g in glist:
            locked_before = list(cumulative_locked)
            blue_picks = [
                {"role": p["role"], "player_id": p["player_id"], "player_name": p["player_name"], "champion": p["champion"]}
                for p in g["players"] if p["side"] == "blue"
            ]
            red_picks = [
                {"role": p["role"], "player_id": p["player_id"], "player_name": p["player_name"], "champion": p["champion"]}
                for p in g["players"] if p["side"] == "red"
            ]
            pred = self.predictor.predict(g["blue_team_id"], g["red_team_id"], blue_picks, red_picks)
            games_out.append(
                {
                    "game_number": g["game_number"],
                    "game_id": g["game_id"],
                    "patch": g["patch"],
                    "duration_min": round(g["duration_s"] / 60.0, 1),
                    "blue_team_id": g["blue_team_id"],
                    "blue_team_name": g["blue_team_name"],
                    "red_team_id": g["red_team_id"],
                    "red_team_name": g["red_team_name"],
                    "winner_side": g["winner_side"],
                    "blue_kills": g["blue_kills"],
                    "red_kills": g["red_kills"],
                    "draft_actions": g["draft_actions"],
                    "blue_picks": sorted(blue_picks, key=lambda x: ROLES.index(x["role"])),
                    "red_picks": sorted(red_picks, key=lambda x: ROLES.index(x["role"])),
                    "fearless_locked_before": locked_before,
                    "prediction": pred,
                }
            )
            for p in g["players"]:
                if p["champion"] and p["champion"] not in cumulative_locked:
                    cumulative_locked.append(p["champion"])

        g0 = glist[0]
        return {
            "series_id": series_id,
            "event": g0["event"],
            "stage": g0["stage"],
            "date": g0["started_at"][:10],
            "games": games_out,
        }

    def get_series_audit(self, series_id: str) -> dict[str, Any]:
        """Step-by-step 20-turn ML Draft Audit across every game of a real BO3/BO5 series."""
        glist = sorted(self.series_index.get(series_id, []), key=lambda x: x["game_number"])
        if not glist:
            raise KeyError(f"Series {series_id} not found")

        games_audit = []
        cumulative_locked: list[str] = []

        for g in glist:
            locked_before = list(cumulative_locked)
            blue_id = g["blue_team_id"]
            red_id = g["red_team_id"]
            player_by_champ = {
                (p["side"], p["champion"]): {
                    "role": p["role"],
                    "player_id": p["player_id"],
                    "player_name": p["player_name"],
                    "champion": p["champion"],
                }
                for p in g["players"]
                if p.get("champion")
            }

            blue_picks: list[dict[str, str]] = []
            red_picks: list[dict[str, str]] = []
            blue_bans: list[str] = []
            red_bans: list[str] = []

            # Baseline pre-draft (step 0)
            p0 = self.predictor.predict(blue_id, red_id, [], [])
            prev_blue_pct = p0["blue_win_pct"]
            timeline = [
                {
                    "step": 0,
                    "type": "pre_draft",
                    "side": "neutral",
                    "champion": "",
                    "role": "",
                    "player_name": "",
                    "blue_win_pct": prev_blue_pct,
                    "delta_blue_pp": 0.0,
                }
            ]

            biggest_swing = None
            for idx, da in enumerate(g.get("draft_actions") or [], 1):
                side = da["side"]
                atype = da["type"]
                champ = da["champion"]
                role = ""
                pname = ""

                if atype == "ban":
                    if side == "blue":
                        blue_bans.append(champ)
                    else:
                        red_bans.append(champ)
                elif atype == "pick":
                    pinfo = player_by_champ.get((side, champ))
                    if pinfo:
                        role = pinfo["role"]
                        pname = pinfo["player_name"]
                        entry = dict(pinfo)
                    else:
                        role = self.champ_roles.get(champ, ["MID"])[0]
                        entry = {"role": role, "player_id": "", "player_name": role, "champion": champ}
                    if side == "blue":
                        blue_picks.append(entry)
                    else:
                        red_picks.append(entry)

                pred = self.predictor.predict(blue_id, red_id, blue_picks, red_picks)
                cur_blue_pct = pred["blue_win_pct"]
                delta = round(cur_blue_pct - prev_blue_pct, 2)
                step_obj = {
                    "step": idx,
                    "type": atype,
                    "side": side,
                    "champion": champ,
                    "role": role,
                    "player_name": pname,
                    "blue_win_pct": cur_blue_pct,
                    "delta_blue_pp": delta,
                }
                timeline.append(step_obj)
                if atype == "pick" and (biggest_swing is None or abs(delta) > abs(biggest_swing["delta_blue_pp"])):
                    biggest_swing = step_obj
                prev_blue_pct = cur_blue_pct

            final_pred = self.predictor.predict(blue_id, red_id, blue_picks, red_picks)
            draft_shift_blue = round(final_pred["blue_win_pct"] - p0["blue_win_pct"], 2)

            # Pinch radar right before this game starts
            locked_set = set(locked_before)
            pinch_blue = self.compute_pinch_radar(blue_id, locked_set, set(), set())
            pinch_red = self.compute_pinch_radar(red_id, locked_set, set(), set())
            squeezed_roles = [
                f"{g['blue_team_name']} {r['role']} ({r['player_name']}: {r['remaining_proven']} left)"
                for r in pinch_blue if r["status"] in ("CRITICAL", "SQUEEZED")
            ] + [
                f"{g['red_team_name']} {r['role']} ({r['player_name']}: {r['remaining_proven']} left)"
                for r in pinch_red if r["status"] in ("CRITICAL", "SQUEEZED")
            ]

            games_audit.append(
                {
                    "game_number": g["game_number"],
                    "game_id": g["game_id"],
                    "patch": g["patch"],
                    "duration_min": round(g["duration_s"] / 60.0, 1),
                    "blue_team_id": blue_id,
                    "blue_team_name": g["blue_team_name"],
                    "red_team_id": red_id,
                    "red_team_name": g["red_team_name"],
                    "winner_side": g["winner_side"],
                    "winner_team_name": g["blue_team_name"] if g["winner_side"] == "blue" else g["red_team_name"],
                    "blue_kills": g["blue_kills"],
                    "red_kills": g["red_kills"],
                    "pre_draft_blue_pct": p0["blue_win_pct"],
                    "post_draft_blue_pct": final_pred["blue_win_pct"],
                    "draft_shift_blue_pp": draft_shift_blue,
                    "final_breakdown_pp": final_pred["breakdown_pp"],
                    "biggest_swing": biggest_swing,
                    "squeezed_roles": squeezed_roles,
                    "fearless_locked_before": locked_before,
                    "timeline": timeline,
                }
            )

            for p in g["players"]:
                if p.get("champion") and p["champion"] not in cumulative_locked:
                    cumulative_locked.append(p["champion"])

        g0 = glist[0]
        return {
            "series_id": series_id,
            "event": g0["event"],
            "stage": g0["stage"],
            "date": g0["started_at"][:10],
            "games": games_audit,
        }

    def _filter_team_games(
        self,
        team_id: str,
        season: str = "all",
        side: str = "all",
        last_n: int = 0,
        patch: str = "all",
    ) -> list[dict[str, Any]]:
        out = []
        for g in self.games:
            if team_id not in (g["blue_team_id"], g["red_team_id"]):
                continue
            if season in ("2025", "2026") and not g["started_at"].startswith(season):
                continue
            t_side = "blue" if g["blue_team_id"] == team_id else "red"
            if side in ("blue", "red") and t_side != side:
                continue
            if patch != "all" and g.get("patch", "") != patch:
                continue
            out.append(g)
        if last_n > 0:
            out = out[-last_n:]
        return out

    def get_team_dossier(
        self,
        team_id: str,
        season: str = "all",
        side: str = "all",
        last_n: int = 0,
        patch: str = "all",
    ) -> dict[str, Any]:
        if team_id not in self.teams:
            raise KeyError(f"Team {team_id} not found")
        scoped_games = self._filter_team_games(team_id, season=season, side=side)
        patch_counts = collections.Counter(g.get("patch", "") for g in scoped_games if g.get("patch"))

        def patch_sort_key(value: str) -> tuple[bool, tuple[int, ...], str]:
            parts = value.split(".")
            if all(part.isdigit() for part in parts):
                return True, tuple(int(part) for part in parts), value
            return False, (), value

        available_patches = [
            {"patch": patch_name, "games": count}
            for patch_name, count in sorted(patch_counts.items(), key=lambda item: patch_sort_key(item[0]), reverse=True)
        ]
        t_games = self._filter_team_games(team_id, season=season, side=side, patch=patch)
        if last_n > 0:
            t_games = t_games[-last_n:]
        # Fallback to all games if filter yields 0
        fallback_used = False
        if not t_games and patch == "all":
            t_games = self._filter_team_games(team_id, season="all", side="all", last_n=0)
            fallback_used = True

        recent_matches = []
        for g in sorted(
            t_games,
            key=lambda game: (game["started_at"], int(game["game_number"]), str(game["game_id"])),
            reverse=True,
        )[:15]:
            team_side = "blue" if g["blue_team_id"] == team_id else "red"
            opponent_side = "red" if team_side == "blue" else "blue"
            champions_by_role = {
                player["role"]: player.get("champion", "")
                for player in g.get("players", [])
                if player.get("team_id") == team_id
            }
            recent_matches.append(
                {
                    "series_id": g["series_id"],
                    "game_id": g["game_id"],
                    "game_number": g["game_number"],
                    "date": g["started_at"][:10],
                    "patch": g["patch"],
                    "event": g["event"],
                    "stage": g["stage"],
                    "side": team_side,
                    "opponent_id": g[f"{opponent_side}_team_id"],
                    "opponent_name": g[f"{opponent_side}_team_name"],
                    "result": "W" if g["winner_side"] == team_side else "L",
                    "team_kills": g[f"{team_side}_kills"],
                    "opp_kills": g[f"{opponent_side}_kills"],
                    "duration_min": round(g["duration_s"] / 60.0, 1),
                    "champions": [
                        {"role": role, "champion": champions_by_role.get(role, "")}
                        for role in ROLES
                    ],
                }
            )

        n = len(t_games)
        wins = blue_g = blue_w = red_g = red_w = 0
        fb = ft = fd = fg = fh = 0
        dragons_l, grubs_l, barons_l, dur_l, kills_l, vspm_l, fwd_l = [], [], [], [], [], [], []
        sc_top_first = sc_bot_first = 0
        plates_top = plates_mid = plates_bot = 0

        # Draft tendencies
        bans_by: collections.Counter = collections.Counter()
        bans_by_p1: collections.Counter = collections.Counter()
        bans_against: collections.Counter = collections.Counter()
        bans_against_p1: collections.Counter = collections.Counter()
        b1_picks: collections.Counter = collections.Counter()
        r12_picks: collections.Counter = collections.Counter()
        first_selections: collections.Counter = collections.Counter()
        responses: collections.Counter = collections.Counter()
        response_games = 0
        champ_role_team: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        duo_stats: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0])

        # Player champion pools (preferring current roster players)
        roster = self.team_rosters[team_id]
        roster_pids = {info["player_id"] for info in roster.values() if info["player_id"]}
        # (role, player_id, player_name) -> champ -> stats
        player_champ_detail: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)

        # Jungle pathing & early kills
        jgl_trajs: dict[str, list[dict[str, Any]]] = {"blue": [], "red": []}
        jgl_start: dict[str, collections.Counter] = {"blue": collections.Counter(), "red": collections.Counter()}
        jgl_gank: dict[str, collections.Counter] = {"blue": collections.Counter(), "red": collections.Counter()}
        early_kills_pts: list[dict[str, Any]] = []

        # Game-number Fearless breakdown (G1 vs G2 vs G3+)
        gnum_stats: dict[str, list[int]] = {"G1": [0, 0], "G2": [0, 0], "G3+": [0, 0]}

        for g in t_games:
            tside = "blue" if g["blue_team_id"] == team_id else "red"
            won = 1 if g["winner_side"] == tside else 0
            wins += won
            if tside == "blue":
                blue_g += 1
                blue_w += won
            else:
                red_g += 1
                red_w += won

            gk = "G1" if g["game_number"] == 1 else ("G2" if g["game_number"] == 2 else "G3+")
            gnum_stats[gk][0] += 1
            gnum_stats[gk][1] += won

            obj = g[f"{tside}_obj"]
            if g["first_blood_side"] == tside:
                fb += 1
            if obj["first_tower"]:
                ft += 1
            if obj["first_dragon"]:
                fd += 1
            if obj["first_grub"]:
                fg += 1
            if obj["first_herald"]:
                fh += 1
            if obj["first_scuttle_top"]:
                sc_top_first += 1
            if obj["first_scuttle_bot"]:
                sc_bot_first += 1

            dragons_l.append(obj["dragons"])
            grubs_l.append(obj["grubs"])
            barons_l.append(obj["barons"])
            dur_l.append(g["duration_s"] / 60.0)
            kills_l.append(g[f"{tside}_kills"])
            vspm_l.append(g[f"{tside}_vspm"])
            fwd_val = g[f"{tside}_fwd"]
            fwd_l.append(fwd_val * 100.0 if fwd_val <= 1.0 else fwd_val)
            plates_top += obj["plates_top"]
            plates_mid += obj["plates_mid"]
            plates_bot += obj["plates_bot"]

            # Draft actions
            pick_seq_by_champ: dict[str, int] = {}
            # First Selection is independent of map side. Count picks, since skipped
            # bans can shift the feed's action sequence numbers.
            pick_number = 0
            for da in g.get("draft_actions") or []:
                c = da["champion"]
                seq = da["seq"]
                is_ours = da["team_id"] == team_id
                if da["type"] == "ban":
                    if is_ours:
                        bans_by[c] += 1
                        if seq <= 6:
                            bans_by_p1[c] += 1
                    else:
                        bans_against[c] += 1
                        if seq <= 6:
                            bans_against_p1[c] += 1
                elif da["type"] == "pick":
                    pick_number += 1
                    if not is_ours:
                        continue
                    if pick_number == 1:
                        first_selections[c] += 1
                    elif pick_number in (2, 3):
                        responses[c] += 1
                        response_games += int(pick_number == 2)
                    pick_seq_by_champ[c] = seq
                    if seq == 7 and tside == "blue":
                        b1_picks[c] += 1
                    if seq in (8, 9) and tside == "red":
                        r12_picks[c] += 1

            # Players
            team_players = [p for p in g["players"] if p["team_id"] == team_id]
            picked_champs = [p["champion"] for p in team_players if p.get("champion")]
            for i in range(len(picked_champs)):
                for j in range(i + 1, len(picked_champs)):
                    pair = tuple(sorted((picked_champs[i], picked_champs[j])))
                    duo_stats[pair][0] += 1
                    duo_stats[pair][1] += won

            for p in team_players:
                c = p["champion"]
                role = p["role"]
                pid = p["player_id"]
                champ_role_team[c][role] += 1
                if pid in roster_pids:
                    st = player_champ_detail[pid].setdefault(
                        c,
                        {
                            "champion": c,
                            "games": 0,
                            "wins": 0,
                            "blue_g": 0,
                            "blue_w": 0,
                            "red_g": 0,
                            "red_w": 0,
                            "blind_p1": 0,
                            "kills": 0,
                            "deaths": 0,
                            "assists": 0,
                            "dpm_sum": 0.0,
                            "vspm_sum": 0.0,
                            "last_played": g["started_at"][:10],
                        },
                    )
                    st["games"] += 1
                    st["wins"] += won
                    if tside == "blue":
                        st["blue_g"] += 1
                        st["blue_w"] += won
                    else:
                        st["red_g"] += 1
                        st["red_w"] += won
                    if pick_seq_by_champ.get(c, 99) <= 12:
                        st["blind_p1"] += 1
                    st["kills"] += p["kills"]
                    st["deaths"] += p["deaths"]
                    st["assists"] += p["assists"]
                    st["dpm_sum"] += p["dpm"]
                    st["vspm_sum"] += p["vspm"]
                    if g["started_at"][:10] > st["last_played"]:
                        st["last_played"] = g["started_at"][:10]

            # Jungle pathing
            jp = (g.get("jungler_paths") or {}).get(tside)
            if jp and jp.get("traj"):
                if jp.get("start_side"):
                    jgl_start[tside][jp["start_side"]] += 1
                if jp.get("gank_zone"):
                    jgl_gank[tside][jp["gank_zone"]] += 1
                jgl_trajs[tside].append(
                    {
                        "game_id": g["game_id"],
                        "date": g["started_at"][:10],
                        "player": jp["player_name"],
                        "champion": jp["champion"],
                        "won": bool(won),
                        "start_side": jp["start_side"],
                        "gank_zone": jp["gank_zone"],
                        "traj": jp["traj"],
                    }
                )

            # Early kills (keep most recent 40 games so map stays snappy & clean)
            for k in g.get("early_kills") or []:
                early_kills_pts.append(
                    {
                        "side": tside,
                        "is_team_kill": k["side"] == tside,
                        "t": k["t"],
                        "x": k["x"],
                        "y": k["y"],
                    }
                )

        # Keep latest 25 jungle trajectories per side & latest 350 early kills
        for s in ("blue", "red"):
            jgl_trajs[s] = jgl_trajs[s][-25:]
        early_kills_pts = early_kills_pts[-350:]

        # Compute mean jungle path per side (grouped by top-start vs bot-start)
        mean_paths: dict[str, dict[str, list[list[int]]]] = {"blue": {}, "red": {}}
        for s in ("blue", "red"):
            for start_q in ("top", "bot"):
                matching = [t for t in jgl_trajs[s] if t["start_side"] == start_q]
                if not matching:
                    continue
                pts = []
                for b in ("90", "135", "180", "225", "270", "330"):
                    xs = [t["traj"][b][0] for t in matching if b in t["traj"]]
                    ys = [t["traj"][b][1] for t in matching if b in t["traj"]]
                    if xs:
                        pts.append([int(sum(xs) / len(xs)), int(sum(ys) / len(ys)), int(b)])
                if len(pts) >= 2:
                    mean_paths[s][start_q] = pts

        # Assemble roster player pool cards
        pro_macro, player_gd15 = _aggregate_pro_macro(team_id, t_games)
        roster_cards = []
        for role in ROLES:
            rinfo = roster[role]
            pid = rinfo["player_id"]
            pool_raw = list(player_champ_detail.get(pid, {}).values())
            pool_formatted = []
            for st in pool_raw:
                gn = st["games"]
                kda = round((st["kills"] + st["assists"]) / max(1, st["deaths"]), 2)
                wr = _pct(st["wins"], gn)
                pool_formatted.append(
                    {
                        "champion": st["champion"],
                        "games": gn,
                        "wins": st["wins"],
                        "losses": gn - st["wins"],
                        "win_rate": wr,
                        "blue_record": f"{st['blue_w']}-{st['blue_g'] - st['blue_w']}",
                        "red_record": f"{st['red_w']}-{st['red_g'] - st['red_w']}",
                        "blind_pct": _pct(st["blind_p1"], gn),
                        "kda": kda,
                        "dpm": round(st["dpm_sum"] / gn, 0),
                        "vspm": round(st["vspm_sum"] / gn, 2),
                        "signature": gn >= 4 and wr >= 60.0,
                        "last_played": st["last_played"],
                    }
                )
            pool_formatted.sort(key=lambda x: (-x["games"], -x["win_rate"]))
            proven_cnt = sum(1 for x in pool_formatted if x["games"] >= 2)
            total_p_games = sum(x["games"] for x in pool_formatted)
            top3_share = _pct(sum(x["games"] for x in pool_formatted[:3]), total_p_games)
            roster_cards.append(
                {
                    "role": role,
                    "player_id": pid,
                    "player_name": rinfo["player_name"],
                    "games": total_p_games,
                    "avg_gd15": player_gd15.get(pid),
                    "unique_champs": len(pool_formatted),
                    "proven_champs": proven_cnt,
                    "top3_concentration_pct": top3_share,
                    "fearless_risk": "HIGH" if proven_cnt <= 4 or top3_share >= 58 else ("MEDIUM" if proven_cnt <= 6 else "LOW"),
                    "pool": pool_formatted[:12],
                }
            )

        # Flex picks detected for this team
        flex_picks = []
        for c, rcnt in champ_role_team.items():
            roles_list = [(r, cnt) for r, cnt in rcnt.most_common() if cnt >= 1]
            if len(roles_list) >= 2 and sum(cnt for _, cnt in roles_list) >= 3:
                flex_picks.append(
                    {
                        "champion": c,
                        "total": sum(cnt for _, cnt in roles_list),
                        "roles": {r: cnt for r, cnt in roles_list},
                    }
                )
        flex_picks.sort(key=lambda x: -x["total"])

        # Top duos
        top_duos = [
            {
                "pair": list(pair),
                "games": gn,
                "wins": gw,
                "win_rate": _pct(gw, gn),
            }
            for pair, (gn, gw) in duo_stats.items()
            if gn >= 3
        ]
        top_duos.sort(key=lambda x: (-x["games"], -x["win_rate"]))

        total_plates = max(1, plates_top + plates_mid + plates_bot)

        return {
            "team_id": team_id,
            "name": self.teams[team_id]["name"],
            "elo": round(float(self.model_bundle["team_elo"].get(team_id, 1500.0))),
            "filters": {"season": season, "side": side, "patch": patch, "last_n": last_n, "fallback_used": fallback_used},
            "available_patches": available_patches,
            "recent_matches": recent_matches,
            "sample_size": n,
            "pro_macro": pro_macro,
            "summary": {
                "games": n,
                "wins": wins,
                "losses": n - wins,
                "win_rate": _pct(wins, n),
                "blue_games": blue_g,
                "blue_win_rate": _pct(blue_w, blue_g),
                "red_games": red_g,
                "red_win_rate": _pct(red_w, red_g),
                "avg_duration_min": _avg(dur_l),
                "avg_kills": _avg(kills_l),
                "avg_dragons": _avg(dragons_l),
                "avg_grubs": _avg(grubs_l),
                "avg_barons": _avg(barons_l),
                "first_blood_pct": _pct(fb, n),
                "first_tower_pct": _pct(ft, n),
                "first_dragon_pct": _pct(fd, n),
                "first_grub_pct": _pct(fg, n),
                "first_herald_pct": _pct(fh, n),
                "first_scuttle_top_pct": _pct(sc_top_first, n),
                "first_scuttle_bot_pct": _pct(sc_bot_first, n),
                "avg_vspm": _avg(vspm_l),
                "avg_forward_pct": _avg(fwd_l),
                "plate_share": {
                    "top": _pct(plates_top, total_plates),
                    "mid": _pct(plates_mid, total_plates),
                    "bot": _pct(plates_bot, total_plates),
                },
                "fearless_game_splits": {
                    k: {"games": v[0], "wins": v[1], "win_rate": _pct(v[1], v[0])}
                    for k, v in gnum_stats.items()
                },
            },
            "draft_tendencies": {
                "bans_by": [{"champion": c, "count": cnt, "p1_count": bans_by_p1[c], "pct": _pct(cnt, n)} for c, cnt in bans_by.most_common(10)],
                "bans_against": [{"champion": c, "count": cnt, "p1_count": bans_against_p1[c], "pct": _pct(cnt, n)} for c, cnt in bans_against.most_common(10)],
                "b1_first_picks": [{"champion": c, "count": cnt, "pct": _pct(cnt, max(1, blue_g))} for c, cnt in b1_picks.most_common(8)],
                "r12_response_picks": [{"champion": c, "count": cnt, "pct": _pct(cnt, max(1, red_g))} for c, cnt in r12_picks.most_common(8)],
                "first_selections_n": first_selections.total(),
                "first_selections": [{"champion": c, "count": cnt, "pct": _pct(cnt, first_selections.total())}
                                     for c, cnt in first_selections.most_common(8)],
                "responses_n": response_games,
                "responses": [{"champion": c, "count": cnt, "pct": _pct(cnt, response_games)}
                              for c, cnt in responses.most_common(8)],
                "flex_picks": flex_picks[:8],
                "top_duos": top_duos[:8],
            },
            "roster": roster_cards,
            "jungle_macro": {
                "blue": {
                    "n": sum(jgl_start["blue"].values()),
                    "presence_n": jgl_gank["blue"].total(),
                    "top_start_pct": _pct(jgl_start["blue"]["top"], sum(jgl_start["blue"].values())),
                    "bot_start_pct": _pct(jgl_start["blue"]["bot"], sum(jgl_start["blue"].values())),
                    "gank_zone_pct": {
                        z: _pct(jgl_gank["blue"][z], sum(jgl_gank["blue"].values()))
                        for z in ("top", "mid", "bot")
                    },
                    "mean_paths": mean_paths["blue"],
                    "trajectories": jgl_trajs["blue"],
                },
                "red": {
                    "n": sum(jgl_start["red"].values()),
                    "presence_n": jgl_gank["red"].total(),
                    "top_start_pct": _pct(jgl_start["red"]["top"], sum(jgl_start["red"].values())),
                    "bot_start_pct": _pct(jgl_start["red"]["bot"], sum(jgl_start["red"].values())),
                    "gank_zone_pct": {
                        z: _pct(jgl_gank["red"][z], sum(jgl_gank["red"].values()))
                        for z in ("top", "mid", "bot")
                    },
                    "mean_paths": mean_paths["red"],
                    "trajectories": jgl_trajs["red"],
                },
                "early_kills": early_kills_pts,
            },
        }

    def compute_pinch_radar(
        self,
        team_id: str,
        fearless_locked: set[str],
        current_unavailable: set[str],
        picked_roles: set[str],
    ) -> list[dict[str, Any]]:
        """Detect Fearless Draft champion-pool collapse risks for all 5 starting roles."""
        roster = self.team_rosters.get(team_id, {})
        all_blocked = fearless_locked | current_unavailable
        radar = []

        # Compute full pool for each roster player from model_bundle["player_champ"]
        for role in ROLES:
            rinfo = roster.get(role, {})
            pid = rinfo.get("player_id", "")
            pname = rinfo.get("player_name", role)
            pool = [(ch, gn, gw, _pct(gw, gn)) for ch, (gn, gw) in self.player_pools.get(pid, {}).items()]
            pool.sort(key=lambda x: (-x[1], -x[3]))
            proven = [x for x in pool if x[1] >= 2]
            locked_proven = [x for x in proven if x[0] in fearless_locked]
            banned_or_picked = [x for x in proven if x[0] in current_unavailable and x[0] not in fearless_locked]
            remaining_proven = [x for x in proven if x[0] not in all_blocked]

            if role in picked_roles:
                status = "LOCKED_IN"
            elif len(remaining_proven) <= 1 and len(proven) >= 2:
                status = "CRITICAL"
            elif len(remaining_proven) == 2:
                status = "SQUEEZED"
            else:
                status = "HEALTHY"

            pinch_combo = [x[0] for x in remaining_proven[:2]]
            radar.append(
                {
                    "role": role,
                    "player_id": pid,
                    "player_name": pname,
                    "status": status,
                    "total_proven": len(proven),
                    "fearless_lost": len(locked_proven),
                    "current_denied": len(banned_or_picked),
                    "remaining_proven": len(remaining_proven),
                    "remaining_top": [
                        {"champion": x[0], "games": x[1], "wins": x[2], "win_rate": x[3]}
                        for x in remaining_proven[:4]
                    ],
                    "locked_champions": [x[0] for x in locked_proven],
                    "pinch_ban_targets": pinch_combo if status in ("CRITICAL", "SQUEEZED") else [x[0] for x in remaining_proven[:2]],
                }
            )
        return radar

    def evaluate_draft_state(
        self,
        blue_team_id: str,
        red_team_id: str,
        game_number: int,
        fearless_locked: list[str],
        blue_bans: list[str],
        red_bans: list[str],
        blue_picks: list[dict[str, str]],
        red_picks: list[dict[str, str]],
        step_index: int,
        first_pick_side: str = "blue",
    ) -> dict[str, Any]:
        """Score current draft state, compute Pinch Radar, and rank Top 6 AI Ban/Pick actions."""
        draft_sequence = get_draft_sequence(first_pick_side)
        locked_set = set(fearless_locked)
        blue_roster = self.team_rosters.get(blue_team_id, {})
        red_roster = self.team_rosters.get(red_team_id, {})

        # Normalize picks to include player_id from roster
        def hydrate(picks: list[dict[str, str]], roster: dict[str, dict[str, str]]) -> list[dict[str, str]]:
            out = []
            # Do not give an inferred flex pick a later pick's explicit slot.
            used_roles = {p["role"] for p in picks if p.get("role") in ROLES}
            for p in picks:
                c = p.get("champion", "")
                if not c:
                    continue
                role = p.get("role")
                if not role or role not in ROLES:
                    # Infer best unfilled role for this champion
                    cand_roles = [r for r in self.champ_roles.get(c, ["MID"]) if r not in used_roles]
                    role = cand_roles[0] if cand_roles else next((r for r in ROLES if r not in used_roles), "MID")
                used_roles.add(role)
                rinfo = roster.get(role, {})
                out.append(
                    {
                        "role": role,
                        "champion": c,
                        "player_id": p.get("player_id") or rinfo.get("player_id", ""),
                        "player_name": p.get("player_name") or rinfo.get("player_name", role),
                    }
                )
            return out

        b_picks = hydrate(blue_picks, blue_roster)
        r_picks = hydrate(red_picks, red_roster)
        comp_balance = {
            "blue": analyze_team_comp(b_picks),
            "red": analyze_team_comp(r_picks),
        }

        cur_unavail = set(blue_bans) | set(red_bans) | {p["champion"] for p in b_picks} | {p["champion"] for p in r_picks}
        all_unavail = locked_set | cur_unavail

        # Current win probability
        pred = self.predictor.predict(blue_team_id, red_team_id, b_picks, r_picks)

        b_roles_filled = {p["role"] for p in b_picks}
        r_roles_filled = {p["role"] for p in r_picks}

        blue_pinch = self.compute_pinch_radar(blue_team_id, locked_set, cur_unavail, b_roles_filled)
        red_pinch = self.compute_pinch_radar(red_team_id, locked_set, cur_unavail, r_roles_filled)

        # Next action recommendations + full model ranking for every available champion
        recommendations: list[dict[str, Any]] = []
        candidate_rankings: dict[str, dict[str, Any]] = {}
        current_turn = draft_sequence[step_index] if 0 <= step_index < len(draft_sequence) else None

        if current_turn:
            act_side = current_turn["side"]
            act_type = current_turn["action"]
            opp_side = "red" if act_side == "blue" else "blue"
            our_team_id = blue_team_id if act_side == "blue" else red_team_id
            opp_team_id = red_team_id if act_side == "blue" else blue_team_id
            our_roster = blue_roster if act_side == "blue" else red_roster
            opp_roster = red_roster if act_side == "blue" else blue_roster
            our_picks = b_picks if act_side == "blue" else r_picks
            opp_picks = r_picks if act_side == "blue" else b_picks
            our_open_roles = [r for r in ROLES if r not in (b_roles_filled if act_side == "blue" else r_roles_filled)]
            opp_open_roles = [r for r in ROLES if r not in (r_roles_filled if act_side == "blue" else b_roles_filled)]
            opp_pinch = red_pinch if act_side == "blue" else blue_pinch
            opp_pinch_by_role = {x["role"]: x for x in opp_pinch}

            if act_type == "ban":
                scored = []
                for role in opp_open_roles:
                    pinfo = opp_roster.get(role, {})
                    pid = pinfo.get("player_id", "")
                    pname = pinfo.get("player_name", role)
                    pradar = opp_pinch_by_role.get(role, {})
                    rem_proven = pradar.get("remaining_proven", 5)

                    # Candidate champions from this enemy player's pool + top meta for role
                    cands = set(self.player_pools.get(pid, {}))
                    # Add top 12 global role champions
                    role_meta = sorted(
                        (c for c in self.champions if role in self.champ_roles.get(c, [])),
                        key=lambda c: -(self.champ_global[c][0] + self.champ_bans[c]),
                    )[:12]
                    cands.update(role_meta)

                    for ch in cands:
                        if ch in all_unavail:
                            continue
                        gn, gw = self.model_bundle["player_champ"].get(f"{pid}|{ch}", [0, 0]) if pid else [0, 0]
                        p_wr = _bayes_rate(gw, gn, 0.5, 5.0)
                        cn, cw = self.champ_global[ch]
                        meta_pres = (cn + self.champ_bans[ch]) / max(1, len(self.games))

                        # Synergy denial with already picked enemy champs
                        syn_threat = 0.0
                        syn_partner = None
                        for ep in opp_picks:
                            a, b = sorted((ch, ep["champion"]))
                            sn, sw = self.model_bundle["synergy"].get(f"{a}|{b}", [0, 0])
                            if sn >= 4:
                                d = _bayes_rate(sw, sn, 0.5, 8.0) - 0.5
                                if d > syn_threat:
                                    syn_threat = d
                                    syn_partner = ep["champion"]

                        # Fearless pinch multiplier: banning one of the last <=3 proven picks on an open role is HUGE!
                        pinch_bonus = 0.0
                        is_pinch = False
                        if gn >= 2 and rem_proven <= 3:
                            pinch_bonus = 28.0 if rem_proven <= 2 else 14.0
                            is_pinch = True

                        threat_score = (
                            (gn * 5.2)
                            + ((p_wr - 0.5) * 80.0 * min(1.0, gn / 4.0))
                            + (meta_pres * 45.0)
                            + (syn_threat * 90.0)
                            + pinch_bonus
                        )

                        # Build crisp coach rationale
                        reasons = []
                        if gn >= 2:
                            reasons.append(f"{pname} has {gw}W-{gn-gw}L ({_pct(gw, gn):.0f}% WR) on {ch}")
                        else:
                            reasons.append(f"High-priority {role} meta threat ({_pct(cn + self.champ_bans[ch], len(self.games)):.0f}% presence)")
                        if is_pinch:
                            reasons.append(f"FEARLESS PINCH: leaves {pname} with only {max(0, rem_proven - 1)} proven comfort pick(s)")
                        elif syn_partner and syn_threat >= 0.03:
                            reasons.append(f"Denies strong {ch}+{syn_partner} combo")

                        scored.append(
                            {
                                "champion": ch,
                                "action": "ban",
                                "target_role": role,
                                "target_player": pname,
                                "score": round(threat_score, 1),
                                "record": f"{gw}W-{gn-gw}L" if gn > 0 else "Meta Ban",
                                "win_rate": _pct(gw, gn) if gn > 0 else _pct(cw, cn),
                                "games": gn,
                                "pinch_alert": is_pinch,
                                "reason": " · ".join(reasons),
                            }
                        )

                # Deduplicate by champion keeping highest score
                best_by_champ: dict[str, dict[str, Any]] = {}
                for item in scored:
                    c = item["champion"]
                    if c not in best_by_champ or item["score"] > best_by_champ[c]["score"]:
                        best_by_champ[c] = item
                recommendations = sorted(best_by_champ.values(), key=lambda x: (-x["score"], x["champion"], x["target_role"]))[:6]

                # Score every remaining available champion so the picker grid can sort Best -> Worst
                all_ban_ranked: list[dict[str, Any]] = []
                for ch in self.champions:
                    if ch in all_unavail:
                        continue
                    existing = best_by_champ.get(ch)
                    if existing:
                        all_ban_ranked.append(
                            {
                                "champion": ch,
                                "score": float(existing["score"]),
                                "role": existing["target_role"],
                                "pinch_alert": bool(existing["pinch_alert"]),
                                "off_role": False,
                            }
                        )
                    else:
                        cn, _ = self.champ_global[ch]
                        meta_pres = (cn + self.champ_bans[ch]) / max(1, len(self.games))
                        roles_c = self.champ_roles.get(ch, [])
                        matching_role = next((r for r in opp_open_roles if r in roles_c), None)
                        off_role = matching_role is None
                        base_threat = round(meta_pres * 45.0 - (12.0 if off_role else 0.0), 1)
                        all_ban_ranked.append(
                            {
                                "champion": ch,
                                "score": base_threat,
                                "role": matching_role or (roles_c[0] if roles_c else ""),
                                "pinch_alert": False,
                                "off_role": off_role,
                            }
                        )
                all_ban_ranked.sort(key=lambda x: (x["off_role"], -x["score"], x["champion"]))
                max_threat = max((max(x["score"], 0.0) for x in all_ban_ranked), default=1.0) or 1.0
                for rank_idx, entry in enumerate(all_ban_ranked, start=1):
                    threat_idx = int(round(max(0.0, min(99.0, (max(entry["score"], 0.0) / max_threat) * 99.0))))
                    candidate_rankings[entry["champion"]] = {
                        "rank": rank_idx,
                        "action": "ban",
                        "score": round(entry["score"], 1),
                        "threat": threat_idx,
                        "delta_pp": None,
                        "role": entry["role"],
                        "pinch_alert": entry["pinch_alert"],
                        "off_role": entry["off_role"],
                    }

            else:
                # PICK recommendation: evaluate counterfactual ML win probability + comfort + flex!
                base_prob = pred["blue_win_prob"] if act_side == "blue" else pred["red_win_prob"]
                if hasattr(self.predictor, "pick_simulator"):
                    simulate_pick = self.predictor.pick_simulator(blue_team_id, red_team_id, b_picks, r_picks, act_side)
                else:
                    # Keep supporting predictors that implement only predict().
                    def simulate_pick(pick: dict[str, str]) -> float:
                        blue = b_picks + [pick] if act_side == "blue" else b_picks
                        red = r_picks + [pick] if act_side == "red" else r_picks
                        return self.predictor.predict(blue_team_id, red_team_id, blue, red)[f"{act_side}_win_prob"]

                scored = []
                for role in our_open_roles:
                    pinfo = our_roster.get(role, {})
                    pid = pinfo.get("player_id", "")
                    pname = pinfo.get("player_name", role)

                    cands = set(self.player_pools.get(pid, {}))
                    role_meta = sorted(
                        (c for c in self.champions if role in self.champ_roles.get(c, [])),
                        key=lambda c: (-(self.champ_global[c][0] + self.champ_bans[c]), c),
                    )[:10]
                    cands.update(role_meta)

                    for ch in sorted(cands):
                        if ch in all_unavail:
                            continue
                        new_pick = {"role": role, "champion": ch, "player_id": pid, "player_name": pname}
                        sim_prob = simulate_pick(new_pick)
                        delta_pp = round((sim_prob - base_prob) * 100.0, 2)
                        gn, gw = self.model_bundle["player_champ"].get(f"{pid}|{ch}", [0, 0]) if pid else [0, 0]
                        cn, cw = self.champ_global[ch]
                        is_flex = len(self.champ_roles.get(ch, [])) >= 2
                        flex_bonus = 2.0 if (is_flex and current_turn["step"] <= 11) else 0.0

                        # Check best synergy and best counter tags
                        tags = []
                        if is_flex and current_turn["step"] <= 11:
                            tags.append(f"Flex ({'/'.join(self.champ_roles[ch][:2])})")
                        for op in our_picks:
                            a, b = sorted((ch, op["champion"]))
                            sn, sw = self.model_bundle["synergy"].get(f"{a}|{b}", [0, 0])
                            if sn >= 5 and _pct(sw, sn) >= 56.0:
                                tags.append(f"Synergy w/ {op['champion']} ({_pct(sw, sn):.0f}%)")
                                break
                        for ep in opp_picks:
                            kn, kw = self.model_bundle["counter"].get(f"{ch}|{ep['champion']}", [0, 0])
                            if kn >= 5 and _pct(kw, kn) >= 56.0:
                                tags.append(f"Counters {ep['champion']} ({_pct(kw, kn):.0f}%)")
                                break

                        composite = (delta_pp * 10.0) + (min(gn, 10) * 1.4) + flex_bonus
                        comp_tags = []
                        comp_adjustment = 0.0
                        current_comp = comp_balance[act_side]
                        if len(our_picks) >= 2:
                            traits = get_champion_traits(ch)
                            damage_type = traits.get("damage_type")
                            if current_comp["ap_count"] == 0 and damage_type in ("AP", "MIXED"):
                                comp_adjustment += 3.5
                                comp_tags.append("Fixes AP Damage")
                            if current_comp["ad_count"] == 0 and damage_type in ("AD", "MIXED"):
                                comp_adjustment += 3.5
                                comp_tags.append("Fixes AD Damage")
                            if current_comp["frontline_count"] == 0 and traits.get("frontline"):
                                comp_adjustment += 3.5
                                comp_tags.append("Adds Frontline")
                            if current_comp["engage_count"] == 0 and traits.get("engage"):
                                comp_adjustment += 3.5
                                comp_tags.append("Adds Engage")
                            if current_comp["ad_count"] >= 3 and damage_type == "AD":
                                comp_adjustment -= 4.0
                                comp_tags.append("Heavy AD Risk")
                            if current_comp["ap_count"] >= 3 and damage_type == "AP":
                                comp_adjustment -= 4.0
                                comp_tags.append("Heavy AP Risk")
                        composite += comp_adjustment
                        reasons = []
                        if gn >= 2:
                            reasons.append(f"{pname}: {gw}W-{gn-gw}L ({_pct(gw, gn):.0f}% WR)")
                        else:
                            reasons.append(f"Pro meta WR {_pct(cw, cn):.0f}% (n={cn})")
                        if tags:
                            reasons.append(" · ".join(tags[:2]))
                        else:
                            reasons.append(f"Draft EV {delta_pp:+.2f} pp")

                        scored.append(
                            {
                                "champion": ch,
                                "action": "pick",
                                "target_role": role,
                                "target_player": pname,
                                "score": round(composite, 1),
                                "win_pct_if_picked": round(sim_prob * 100.0, 1),
                                "delta_pp": delta_pp,
                                "record": f"{gw}W-{gn-gw}L" if gn > 0 else f"Pro {cw}W-{cn-cw}L",
                                "win_rate": _pct(gw, gn) if gn > 0 else _pct(cw, cn),
                                "games": gn,
                                "is_flex": is_flex,
                                "tags": tags + comp_tags,
                                "reason": " · ".join(reasons),
                            }
                        )

                best_by_champ = {}
                for item in scored:
                    c = item["champion"]
                    if c not in best_by_champ or item["score"] > best_by_champ[c]["score"]:
                        best_by_champ[c] = item
                recommendations = sorted(best_by_champ.values(), key=lambda x: (-x["score"], x["champion"], x["target_role"]))[:6]

                # Score every remaining available champion so the picker grid sorts Best -> Worst by counterfactual model EV
                all_pick_ranked: list[dict[str, Any]] = []
                fallback_role = our_open_roles[0] if our_open_roles else ROLES[0]
                for ch in self.champions:
                    if ch in all_unavail:
                        continue
                    existing = best_by_champ.get(ch)
                    if existing:
                        all_pick_ranked.append(
                            {
                                "champion": ch,
                                "score": float(existing["score"]),
                                "delta_pp": float(existing["delta_pp"]),
                                "role": existing["target_role"],
                                "off_role": False,
                            }
                        )
                    else:
                        roles_c = self.champ_roles.get(ch, [])
                        matching_role = next((r for r in our_open_roles if r in roles_c), None)
                        off_role = matching_role is None
                        eval_role = matching_role or fallback_role
                        pinfo = our_roster.get(eval_role, {})
                        pid = pinfo.get("player_id", "")
                        pname = pinfo.get("player_name", eval_role)
                        new_pick = {"role": eval_role, "champion": ch, "player_id": pid, "player_name": pname}
                        sim_prob = simulate_pick(new_pick)
                        delta_pp = round((sim_prob - base_prob) * 100.0, 2)
                        gn, _ = self.model_bundle["player_champ"].get(f"{pid}|{ch}", [0, 0]) if pid else [0, 0]
                        composite = (delta_pp * 10.0) + (min(gn, 10) * 1.4) - (18.0 if off_role else 0.0)
                        all_pick_ranked.append(
                            {
                                "champion": ch,
                                "score": round(composite, 1),
                                "delta_pp": delta_pp,
                                "role": eval_role,
                                "off_role": off_role,
                            }
                        )
                all_pick_ranked.sort(key=lambda x: (x["off_role"], -x["score"], x["champion"]))
                for rank_idx, entry in enumerate(all_pick_ranked, start=1):
                    candidate_rankings[entry["champion"]] = {
                        "rank": rank_idx,
                        "action": "pick",
                        "score": round(entry["score"], 1),
                        "threat": None,
                        "delta_pp": entry["delta_pp"],
                        "role": entry["role"],
                        "pinch_alert": False,
                        "off_role": entry["off_role"],
                    }

        # Bind evidence to the same role that was scored, including fallback
        # candidates outside the six recommendations. Bans target the other team.
        unavailable_evidence = {}
        if current_turn:
            roster = opp_roster if act_type == "ban" else our_roster
            # Locked and used portraits are inspectable but must never be ranked.
            unavailable_evidence = {
                ch: {"role": self.champ_roles[ch][0]} for ch in all_unavail if ch in self.champ_roles
            }
            for pool in (candidate_rankings, unavailable_evidence):
                for ch, entry in pool.items():
                    player = roster.get(entry["role"], {})
                    gn, gw = self.player_pools.get(player.get("player_id"), {}).get(ch, (0, 0))
                    entry.update(
                        player_name=player.get("player_name", entry["role"]),
                        player_games=int(gn),
                        player_record=f"{gw}W-{gn - gw}L" if gn else "",
                        player_wr=_pct(gw, gn) if gn else None,
                    )

        return {
            "game_number": game_number,
            "step_index": step_index,
            "first_pick_side": first_pick_side,
            "current_turn": current_turn,
            "is_complete": step_index >= len(draft_sequence),
            "prediction": pred,
            "blue_picks": b_picks,
            "red_picks": r_picks,
            "comp_balance": comp_balance,
            "fearless_locked_count": len(locked_set),
            "pinch_radar": {
                "blue": blue_pinch,
                "red": red_pinch,
            },
            "recommendations": recommendations,
            "candidate_rankings": candidate_rankings,
            "unavailable_evidence": unavailable_evidence,
        }

    def choose_ai_coach_move(
        self,
        blue_team_id: str,
        red_team_id: str,
        game_number: int,
        fearless_locked: list[str],
        blue_bans: list[str],
        red_bans: list[str],
        blue_picks: list[dict[str, str]],
        red_picks: list[dict[str, str]],
        step_index: int,
        first_pick_side: str = "blue",
    ) -> dict[str, Any]:
        """Choose a legal move, modestly favoring the acting team's historical draft habits."""
        eval_res = self.evaluate_draft_state(
            blue_team_id=blue_team_id,
            red_team_id=red_team_id,
            game_number=game_number,
            fearless_locked=fearless_locked,
            blue_bans=blue_bans,
            red_bans=red_bans,
            blue_picks=blue_picks,
            red_picks=red_picks,
            step_index=step_index,
            first_pick_side=first_pick_side,
        )
        current_turn = eval_res.get("current_turn")
        if eval_res.get("is_complete") or current_turn is None:
            raise ValueError("Draft is already complete")

        act_side = current_turn["side"]
        act_type = current_turn["action"]
        acting_team_id = blue_team_id if act_side == "blue" else red_team_id
        team = self.teams[acting_team_id]
        if acting_team_id not in self._ai_habits_cache:
            tendencies = self.get_team_dossier(acting_team_id, season="all").get("draft_tendencies", {})
            self._ai_habits_cache[acting_team_id] = {
                key: {item["champion"]: float(item.get("pct", 0.0)) for item in tendencies.get(key, [])}
                for key in ("bans_by", "first_selections", "responses")
            }
        habits = self._ai_habits_cache[acting_team_id]

        unavailable = set(fearless_locked) | set(blue_bans) | set(red_bans)
        unavailable.update(pick.get("champion", "") for pick in blue_picks + red_picks)
        legal_recommendations = [
            rec for rec in eval_res.get("recommendations", [])
            if rec.get("champion") in self.champions and rec.get("champion") not in unavailable
        ]

        habit_key = None
        if act_type == "ban":
            habit_key = "bans_by"
        elif act_type == "pick" and current_turn["step"] in (7, 8, 9):
            habit_key = "first_selections" if current_turn["step"] == 7 else "responses"

        ranked = []
        for rec in legal_recommendations:
            habit_pct = habits.get(habit_key, {}).get(rec["champion"], 0.0) if habit_key else 0.0
            blended_score = float(rec.get("score", 0.0)) + (0.35 if act_type == "ban" else 0.30) * habit_pct
            ranked.append((blended_score, rec))
        ranked.sort(key=lambda item: (-item[0], item[1]["champion"], item[1].get("target_role", "")))

        chosen = ranked[0][1] if ranked else None
        if chosen is None:
            if act_type == "pick":
                side_picks = eval_res["blue_picks"] if act_side == "blue" else eval_res["red_picks"]
                filled_roles = {pick["role"] for pick in side_picks}
                open_role = next((role for role in ROLES if role not in filled_roles), None)
                if open_role is None:
                    raise ValueError("No open role remains for a pick")
                candidates = [
                    champion for champion in self.champions
                    if champion not in unavailable and open_role in self.champ_roles.get(champion, [])
                ]
                candidates.sort(key=lambda champion: (
                    -(self.champ_global[champion][0] + self.champ_bans[champion]), champion
                ))
                champion = candidates[0] if candidates else None
                chosen = {"champion": champion, "target_role": open_role, "tags": [], "pinch_alert": False}
            else:
                candidates = [champion for champion in self.champions if champion not in unavailable]
                candidates.sort(key=lambda champion: (
                    -(self.champ_global[champion][0] + self.champ_bans[champion]), champion
                ))
                champion = candidates[0] if candidates else None
                chosen = {"champion": champion, "target_role": "", "tags": [], "pinch_alert": False}
            if not chosen.get("champion"):
                raise ValueError("No legal champion remains")
            rationale = "Legal fallback: highest-presence available champion"
            if act_type == "pick":
                rationale += f" for the open {chosen['target_role']} role"
        else:
            champion = chosen["champion"]
            habit_pct = habits.get(habit_key, {}).get(champion, 0.0) if habit_key else 0.0
            if habit_pct > 0:
                habit_label = "historical ban" if act_type == "ban" else "historical opening pick"
                rationale = f"{habit_pct:.1f}% {habit_label} tendency, balanced with the live draft recommendation"
            else:
                rationale = chosen.get("reason") or "Best legal live draft recommendation"

        return {
            "step": current_turn["step"],
            "slot": current_turn["slot"],
            "side": act_side,
            "action": act_type,
            "team_id": acting_team_id,
            "team_name": team["name"],
            "champion": chosen["champion"],
            "role": chosen.get("target_role", "") if act_type == "pick" else "",
            "rationale": rationale,
            "pinch_alert": bool(chosen.get("pinch_alert", False)),
            "tags": chosen.get("tags", []),
        }

    def generate_how_to_win(self, our_team_id: str, opp_team_id: str) -> dict[str, Any]:
        """Generate a concrete, data-backed pre-series coach game plan."""
        our = self.get_team_dossier(our_team_id, season="2026")
        opp = self.get_team_dossier(opp_team_id, season="2026")
        our_macro = our["pro_macro"]
        opp_macro = opp["pro_macro"]

        # Head-to-head history across full dataset
        h2h_games = [
            g for g in self.games
            if {g["blue_team_id"], g["red_team_id"]} == {our_team_id, opp_team_id}
        ]
        our_h2h_w = sum(1 for g in h2h_games if g["winner_team_id"] == our_team_id)

        # Build sharp win conditions
        win_conditions = []

        # 1. Side & Objective comparison (Void Grubs vs First Dragon)
        os_sum = our["summary"]
        op_sum = opp["summary"]
        if op_sum["first_dragon_pct"] - op_sum["first_grub_pct"] >= 10:
            win_conditions.append(
                {
                    "title": "Trade Dragon for Void Grubs",
                    "badge": "MACRO OBJECTIVE",
                    "detail": (
                        f"{opp['name']} prioritizes First Dragon ({op_sum['first_dragon_pct']}%) over First Void Grubs "
                        f"({op_sum['first_grub_pct']}%, n={op_sum['games']}). If they move to Dragon, take Grubs "
                        f"on the opposite side and pressure the top tower."
                    ),
                }
            )
        elif op_sum["first_grub_pct"] - op_sum["first_dragon_pct"] >= 10:
            win_conditions.append(
                {
                    "title": "Take Dragon if they move top",
                    "badge": "MACRO OBJECTIVE",
                    "detail": (
                        f"{opp['name']} leans heavily toward Void Grubs ({op_sum['first_grub_pct']}%) vs First Dragon "
                        f"({op_sum['first_dragon_pct']}%, n={op_sum['games']}). Push the bottom lane by 5:00 "
                        f"so you can reach Dragon first."
                    ),
                }
            )
        else:
            win_conditions.append(
                {
                    "title": "Get to the river first",
                    "badge": "MACRO OBJECTIVE",
                    "detail": (
                        f"{opp['name']} converts First Tower {op_sum['first_tower_pct']}% and First Blood {op_sum['first_blood_pct']}% "
                        f"(n={op_sum['games']}). Pick laners who can push early and help the jungler in the river."
                    ),
                }
            )

        # 2. Jungle pathing callout
        op_jgl_name = next((r["player_name"] for r in opp["roster"] if r["role"] == "JGL"), "Opponent Jungler")
        path_notes = []
        for side in ("blue", "red"):
            path = opp["jungle_macro"][side]
            if not path["n"]:
                continue
            path_notes.append(
                f"{side.title()} starts (n={path['n']}) · {path['top_start_pct']}% top, {path['bot_start_pct']}% bot."
            )
        if path_notes:
            path_notes.append("Ward the river by 3:15 to check where the jungler goes next.")
        else:
            path_notes.append("No opening-clear samples are available.")

        prox = opp_macro["jungle_prox"]
        if prox["strong_side"] is not None:
            lane = prox["strong_side"]
            path_notes.append(f"{lane} had the most jungle attention ({prox[lane.lower() + '_pct']}%, n={prox['samples']} observations).")
        if opp_macro["support_roam_samples"]:
            path_notes.append(f"Support roam: {opp_macro['support_roam_pct']}% of {opp_macro['support_roam_samples']} samples.")
        if opp_macro["lane_swap_samples"]:
            path_notes.append(f"Lane swap: {opp_macro['lane_swap_pct']}% of {opp_macro['lane_swap_samples']} observed games.")
        win_conditions.append(
            {
                "title": f"Track {op_jgl_name}'s Opening Clear",
                "badge": "JUNGLE PATHING",
                "detail": " ".join(path_notes),
            }
        )

        # 3. Fearless Draft Pool Pinch Target!
        opp_vulnerable = sorted(
            opp["roster"],
            key=lambda r: (r["proven_champs"], -r["top3_concentration_pct"]),
        )
        weakest = opp_vulnerable[0] if opp_vulnerable else None
        if weakest:
            top_picks = ", ".join(f"{c['champion']} ({c['wins']}-{c['losses']})" for c in weakest["pool"][:3])
            win_conditions.append(
                {
                    "title": f"Limit {weakest['player_name']}'s options in Games 3–5",
                    "badge": "FEARLESS PINCH",
                    "detail": (
                        f"{weakest['player_name']} played {weakest['proven_champs']} champions at least twice. "
                        f"Top three ({weakest['top3_concentration_pct']}% of picks) · {top_picks}. "
                        f"After Game 2, check which of those remain and ban one in the second round."
                    ),
                }
            )

        # Ban script (Top 3 Must-Respect Opponent Champions)
        threat_list = []
        for r in opp["roster"]:
            for c in r["pool"]:
                if c["games"] >= 2:
                    score = c["games"] * 4.5 + (c["win_rate"] - 50.0) * 0.6
                    threat_list.append(
                        {
                            "champion": c["champion"],
                            "player": r["player_name"],
                            "role": r["role"],
                            "record": f"{c['wins']}W-{c['losses']}L ({c['win_rate']}%)",
                            "score": score,
                        }
                    )
        threat_list.sort(key=lambda x: -x["score"])

        # Our team's signature power picks
        our_powers = []
        for r in our["roster"]:
            for c in r["pool"]:
                if c["games"] >= 3 and c["win_rate"] >= 55.0:
                    our_powers.append(
                        {
                            "champion": c["champion"],
                            "player": r["player_name"],
                            "role": r["role"],
                            "record": f"{c['wins']}W-{c['losses']}L ({c['win_rate']}%)",
                            "score": c["games"] * 3 + c["win_rate"],
                        }
                    )
        our_powers.sort(key=lambda x: -x["score"])

        # Side win-rate edge
        side_note = (
            f"{our['name']} Blue WR {os_sum['blue_win_rate']}% vs Red WR {os_sum['red_win_rate']}% | "
            f"{opp['name']} Blue WR {op_sum['blue_win_rate']}% vs Red WR {op_sum['red_win_rate']}%."
        )

        # Baseline pre-draft Elo win probability
        pre_blue = self.predictor.predict(our_team_id, opp_team_id, [], [])
        pre_red = self.predictor.predict(opp_team_id, our_team_id, [], [])

        return {
            "our_team": {"team_id": our_team_id, "name": our["name"], "elo": our["elo"], "sample": our["sample_size"],
                         "fallback_used": our["filters"]["fallback_used"]},
            "opp_team": {"team_id": opp_team_id, "name": opp["name"], "elo": opp["elo"], "sample": opp["sample_size"],
                         "fallback_used": opp["filters"]["fallback_used"]},
            "summary": {
                team: {key: macro[key] for key in ("avg_gd15", "gd15_samples", "ahead15_win_pct", "ahead15_n")}
                for team, macro in (("our", our_macro), ("opp", opp_macro))
            },
            "head_to_head": {
                "games": len(h2h_games),
                "our_wins": our_h2h_w,
                "opp_wins": len(h2h_games) - our_h2h_w,
                "recent": [
                    {
                        "date": g["started_at"][:10],
                        "event": g["event"],
                        "game_number": g["game_number"],
                        "patch": g["patch"],
                        "winner": g["blue_team_name"] if g["winner_side"] == "blue" else g["red_team_name"],
                        "our_side": "blue" if g["blue_team_id"] == our_team_id else "red",
                        "series_id": g["series_id"],
                    }
                    for g in h2h_games[-8:]
                ],
            },
            "pre_draft_odds": {
                "our_blue_win_pct": pre_blue["blue_win_pct"],
                "our_red_win_pct": pre_red["red_win_pct"],
            },
            "side_note": side_note,
            "win_conditions": win_conditions,
            "priority_bans": threat_list[:5],
            "our_power_picks": our_powers[:5],
            "opp_flex_alerts": opp["draft_tendencies"]["flex_picks"][:4],
            "opp_fearless_splits": op_sum["fearless_game_splits"],
            "our_fearless_splits": os_sum["fearless_game_splits"],
            "macro_comparison": [
                {"metric": "Overall Win Rate", "our": os_sum["win_rate"], "opp": op_sum["win_rate"], "unit": "%", "max": 100},
                {"metric": "Blue win rate", "our": os_sum["blue_win_rate"], "opp": op_sum["blue_win_rate"],
                 "our_samples": os_sum["blue_games"], "opp_samples": op_sum["blue_games"], "unit": "%", "max": 100},
                {"metric": "Red win rate", "our": os_sum["red_win_rate"], "opp": op_sum["red_win_rate"],
                 "our_samples": os_sum["red_games"], "opp_samples": op_sum["red_games"], "unit": "%", "max": 100},
                {"metric": "First Void Grubs", "our": os_sum["first_grub_pct"], "opp": op_sum["first_grub_pct"], "unit": "%", "max": 100},
                {"metric": "First Dragon", "our": os_sum["first_dragon_pct"], "opp": op_sum["first_dragon_pct"], "unit": "%", "max": 100},
                {"metric": "First Blood", "our": os_sum["first_blood_pct"], "opp": op_sum["first_blood_pct"], "unit": "%", "max": 100},
                {"metric": "First Tower", "our": os_sum["first_tower_pct"], "opp": op_sum["first_tower_pct"], "unit": "%", "max": 100},
                {
                    "metric": "60s Pit Setup", "our": our_macro["obj_setup_60s_pct"], "opp": opp_macro["obj_setup_60s_pct"],
                    "our_samples": our_macro["obj_setup_contests"], "opp_samples": opp_macro["obj_setup_contests"], "unit": "%", "max": 100,
                },
                {
                    "metric": "Support Roam", "our": our_macro["support_roam_pct"], "opp": opp_macro["support_roam_pct"],
                    "our_samples": our_macro["support_roam_samples"], "opp_samples": opp_macro["support_roam_samples"], "unit": "%", "max": 100,
                },
                {"metric": "Game 3–5 win rate", "our": os_sum["fearless_game_splits"]["G3+"]["win_rate"],
                 "opp": op_sum["fearless_game_splits"]["G3+"]["win_rate"], "unit": "%", "max": 100,
                 "our_samples": os_sum["fearless_game_splits"]["G3+"]["games"],
                 "opp_samples": op_sum["fearless_game_splits"]["G3+"]["games"]},
            ],
        }


def load_engine() -> ScoutingEngine:
    games_path = DERIVED_DIR / "lol_games_parsed.json"
    model_path = DERIVED_DIR / "draft_model.json"
    if not games_path.exists() or not model_path.exists():
        raise RuntimeError(
            "Derived data not built yet. Run `python -m backend.etl` and `python -m backend.ml_model` first."
        )
    games = json.loads(games_path.read_text(encoding="utf-8"))
    bundle = json.loads(model_path.read_text(encoding="utf-8"))
    return ScoutingEngine(games, bundle)
