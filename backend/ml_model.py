"""FearlessLens — Calibrated ML Draft Win-Rate Predictor & Feature Attribution.

Trains strictly chronologically (walk-forward features computed ONLY from past games)
to prevent temporal data leakage, evaluates honestly on the final 25% of pro matches
(2026 LCS/LEC splits), and exports explainable production model weights + lookup stats.
"""
from __future__ import annotations

import collections
import json
import math
import pathlib
from collections.abc import Callable
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
DERIVED_DIR = PROJECT_ROOT / "data" / "derived"

FEATURE_NAMES = [
    "team_elo_diff",
    "player_elo_diff",
    "form_diff",
    "player_comfort_diff",
    "player_exp_diff",
    "champ_meta_diff",
    "synergy_diff",
    "counter_diff",
    "fearless_depth_diff",
    "macro_gd_diff",
    "macro_kd_diff",
    "macro_ft_diff",
]

FEATURE_GROUPS = {
    "team_strength": ["team_elo_diff", "player_elo_diff", "form_diff"],
    "player_comfort": ["player_comfort_diff", "player_exp_diff"],
    "draft_meta": ["champ_meta_diff"],
    "matchup_synergy": ["synergy_diff", "counter_diff"],
    "fearless_depth": ["fearless_depth_diff"],
    "macro_dominance": ["macro_gd_diff", "macro_kd_diff", "macro_ft_diff"],
}


def _bayes_rate(wins: float, n: float, prior: float = 0.5, weight: float = 6.0) -> float:
    return (wins + weight * prior) / (n + weight)


class ChronologicalTracker:
    """Tracks online Elo, form, macro dominance, champion meta, comfort and matchups."""

    def __init__(self) -> None:
        self.team_elo: dict[str, float] = collections.defaultdict(lambda: 1500.0)
        self.player_elo: dict[str, float] = collections.defaultdict(lambda: 1500.0)
        self.team_recent: dict[str, list[int]] = collections.defaultdict(list)
        self.team_gd: dict[str, list[float]] = collections.defaultdict(list)
        self.team_kd: dict[str, list[float]] = collections.defaultdict(list)
        self.team_ft: dict[str, list[int]] = collections.defaultdict(list)
        # (player_id, champion) -> [games, wins]
        self.player_champ: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0])
        # player_id -> Counter(champion -> games)
        self.player_pools: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        # champion -> [games, wins]
        self.champ_stats: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
        # (champ_a, champ_b) sorted -> [games, wins] (same team synergy)
        self.synergy: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0])
        # (champ_a, champ_b) -> [games, a_wins] (champ_a vs champ_b opposing teams)
        self.counter: dict[tuple[str, str], list[int]] = collections.defaultdict(lambda: [0, 0])

    def _side_metrics(
        self,
        team_id: str,
        players: list[dict[str, Any]],
        opp_champs: list[str],
    ) -> dict[str, float]:
        t_elo = self.team_elo[team_id]
        p_elos = [self.player_elo[p["player_id"]] for p in players] if players else [1500.0]
        p_elo = float(np.mean(p_elos))

        rec = self.team_recent[team_id][-10:]
        form = _bayes_rate(sum(rec), len(rec), prior=0.5, weight=4.0)
        gd_samples = self.team_gd[team_id][-15:]
        kd_samples = self.team_kd[team_id][-15:]
        ft_samples = self.team_ft[team_id][-15:]
        gd = float(np.mean(gd_samples)) if gd_samples else 0.0
        kd = float(np.mean(kd_samples)) if kd_samples else 0.0
        ft = _bayes_rate(sum(ft_samples), len(ft_samples), prior=0.5, weight=5.0)

        comforts = []
        exps = []
        metas = []
        fearless_comfort = []
        own_champs = [p["champion"] for p in players if p.get("champion")]

        for p in players:
            pid = p["player_id"]
            c = p["champion"]
            if not c:
                continue
            gn, gw = self.player_champ[(pid, c)]
            comforts.append(_bayes_rate(gw, gn, prior=0.5, weight=5.0))
            exps.append(math.log1p(gn))

            cn, cw = self.champ_stats[c]
            metas.append(_bayes_rate(cw, cn, prior=0.5, weight=12.0))

            # Is this champion inside the player's proven top-4 pool?
            pool = self.player_pools[pid]
            if pool:
                top4 = {ch for ch, _ in pool.most_common(4)}
                fearless_comfort.append(1.0 if c in top4 else 0.0)
            else:
                fearless_comfort.append(0.5)

        # Pairwise synergy among picked champions
        syn_vals = []
        for i in range(len(own_champs)):
            for j in range(i + 1, len(own_champs)):
                pair = tuple(sorted((own_champs[i], own_champs[j])))
                sn, sw = self.synergy[pair]
                if sn >= 3:
                    syn_vals.append(_bayes_rate(sw, sn, prior=0.5, weight=8.0) - 0.5)

        # Pairwise counters against opponent champions
        cnt_vals = []
        for ca in own_champs:
            for cb in opp_champs:
                if ca == cb:
                    continue
                kn, kw = self.counter[(ca, cb)]
                if kn >= 3:
                    cnt_vals.append(_bayes_rate(kw, kn, prior=0.5, weight=8.0) - 0.5)

        return {
            "team_elo": t_elo,
            "player_elo": p_elo,
            "form": form,
            "gd": gd,
            "kd": kd,
            "ft": ft,
            "comfort": float(np.mean(comforts)) if comforts else 0.5,
            "exp": float(np.mean(exps)) if exps else 0.0,
            "meta": float(np.mean(metas)) if metas else 0.5,
            "synergy": float(np.mean(syn_vals)) if syn_vals else 0.0,
            "counter": float(np.mean(cnt_vals)) if cnt_vals else 0.0,
            "fearless": float(np.mean(fearless_comfort)) if fearless_comfort else 0.5,
        }

    def extract_features(
        self,
        blue_team_id: str,
        red_team_id: str,
        blue_players: list[dict[str, Any]],
        red_players: list[dict[str, Any]],
    ) -> list[float]:
        b_champs = [p["champion"] for p in blue_players if p.get("champion")]
        r_champs = [p["champion"] for p in red_players if p.get("champion")]
        bm = self._side_metrics(blue_team_id, blue_players, r_champs)
        rm = self._side_metrics(red_team_id, red_players, b_champs)
        return [
            (bm["team_elo"] - rm["team_elo"]) / 100.0,
            (bm["player_elo"] - rm["player_elo"]) / 100.0,
            bm["form"] - rm["form"],
            bm["comfort"] - rm["comfort"],
            bm["exp"] - rm["exp"],
            bm["meta"] - rm["meta"],
            bm["synergy"] - rm["synergy"],
            bm["counter"] - rm["counter"],
            bm["fearless"] - rm["fearless"],
            bm["gd"] - rm["gd"],
            bm["kd"] - rm["kd"],
            bm["ft"] - rm["ft"],
        ]

    def update(self, game: dict[str, Any]) -> None:
        blue_id = game["blue_team_id"]
        red_id = game["red_team_id"]
        blue_won = 1.0 if game["winner_side"] == "blue" else 0.0

        # Update Team Elo (with ~20 Elo Blue side prior)
        be = self.team_elo[blue_id]
        re = self.team_elo[red_id]
        exp_b = 1.0 / (1.0 + 10.0 ** ((re - (be + 20.0)) / 400.0))
        k_team = 22.0
        self.team_elo[blue_id] = be + k_team * (blue_won - exp_b)
        self.team_elo[red_id] = re + k_team * ((1.0 - blue_won) - (1.0 - exp_b))

        self.team_recent[blue_id].append(int(blue_won))
        self.team_recent[red_id].append(int(1 - blue_won))

        duration_min = max(15.0, float(game.get("duration_s", 0) or 0) / 60.0)
        gd = (float(game.get("blue_gold", 0) or 0) - float(game.get("red_gold", 0) or 0)) / (1000.0 * duration_min)
        kd = (float(game.get("blue_kills", 0) or 0) - float(game.get("red_kills", 0) or 0)) / duration_min
        blue_ft = int(bool((game.get("blue_obj") or {}).get("first_tower", False)))
        red_ft = int(bool((game.get("red_obj") or {}).get("first_tower", False)))
        for team_id, team_gd, team_kd, team_ft in (
            (blue_id, gd, kd, blue_ft),
            (red_id, -gd, -kd, red_ft),
        ):
            self.team_gd[team_id] = (self.team_gd[team_id] + [team_gd])[-15:]
            self.team_kd[team_id] = (self.team_kd[team_id] + [team_kd])[-15:]
            self.team_ft[team_id] = (self.team_ft[team_id] + [team_ft])[-15:]

        blue_pl = [p for p in game["players"] if p["side"] == "blue"]
        red_pl = [p for p in game["players"] if p["side"] == "red"]

        # Update Player Elo
        if blue_pl and red_pl:
            bp_avg = float(np.mean([self.player_elo[p["player_id"]] for p in blue_pl]))
            rp_avg = float(np.mean([self.player_elo[p["player_id"]] for p in red_pl]))
            exp_bp = 1.0 / (1.0 + 10.0 ** ((rp_avg - (bp_avg + 20.0)) / 400.0))
            k_pl = 16.0
            for p in blue_pl:
                self.player_elo[p["player_id"]] += k_pl * (blue_won - exp_bp)
            for p in red_pl:
                self.player_elo[p["player_id"]] += k_pl * ((1.0 - blue_won) - (1.0 - exp_bp))

        # Update champion, player-champ, synergy, counter
        for side_pl, won in ((blue_pl, int(blue_won)), (red_pl, int(1 - blue_won))):
            champs = [p["champion"] for p in side_pl if p.get("champion")]
            for p in side_pl:
                c = p.get("champion")
                if not c:
                    continue
                pc = self.player_champ[(p["player_id"], c)]
                pc[0] += 1
                pc[1] += won
                self.player_pools[p["player_id"]][c] += 1
                cs = self.champ_stats[c]
                cs[0] += 1
                cs[1] += won
            for i in range(len(champs)):
                for j in range(i + 1, len(champs)):
                    pair = tuple(sorted((champs[i], champs[j])))
                    s = self.synergy[pair]
                    s[0] += 1
                    s[1] += won

        b_champs = [p["champion"] for p in blue_pl if p.get("champion")]
        r_champs = [p["champion"] for p in red_pl if p.get("champion")]
        for bc in b_champs:
            for rc in r_champs:
                if bc == rc:
                    continue
                c_br = self.counter[(bc, rc)]
                c_br[0] += 1
                c_br[1] += int(blue_won)
                c_rb = self.counter[(rc, bc)]
                c_rb[0] += 1
                c_rb[1] += int(1 - blue_won)


def train_and_evaluate(games: list[dict[str, Any]]) -> dict[str, Any]:
    """Build walk-forward features, run strict 75/25 chronological backtest, fit final model."""
    tracker = ChronologicalTracker()
    X_all: list[list[float]] = []
    y_all: list[int] = []
    dates: list[str] = []
    game_numbers: list[int] = []

    for g in games:
        blue_pl = [p for p in g["players"] if p["side"] == "blue"]
        red_pl = [p for p in g["players"] if p["side"] == "red"]
        feats = tracker.extract_features(g["blue_team_id"], g["red_team_id"], blue_pl, red_pl)
        X_all.append(feats)
        y_all.append(1 if g["winner_side"] == "blue" else 0)
        dates.append(g["started_at"])
        game_numbers.append(int(g.get("game_number", 1) or 1))
        tracker.update(g)

    X = np.array(X_all, dtype=float)
    y = np.array(y_all, dtype=int)

    # Skip warm-up first 150 games so Elo/champ stats stabilize before training
    warmup = min(150, len(games) // 6)
    split = warmup + int((len(games) - warmup) * 0.75)

    X_train, y_train = X[warmup:split], y[warmup:split]
    X_test, y_test = X[split:], y[split:]

    scaler_eval = StandardScaler()
    X_tr_s = scaler_eval.fit_transform(X_train)
    X_te_s = scaler_eval.transform(X_test)

    clf_eval = LogisticRegression(C=0.10, max_iter=1000)
    clf_eval.fit(X_tr_s, y_train)
    probs = clf_eval.predict_proba(X_te_s)[:, 1]

    # Compare all ablations against the exact same chronological out-of-sample set.
    draft_clf = LogisticRegression(C=0.10, max_iter=1000)
    draft_clf.fit(X_tr_s[:, :9], y_train)
    draft_probs = draft_clf.predict_proba(X_te_s[:, :9])[:, 1]

    hist_clf = HistGradientBoostingClassifier(
        max_depth=3,
        learning_rate=0.03,
        max_iter=120,
        min_samples_leaf=30,
        l2_regularization=5.0,
        random_state=42,
    )
    hist_clf.fit(X_train, y_train)
    hist_probs = hist_clf.predict_proba(X_test)[:, 1]

    elo_clf = LogisticRegression(C=0.5, max_iter=500)
    elo_clf.fit(X_tr_s[:, :2], y_train)
    elo_probs = elo_clf.predict_proba(X_te_s[:, :2])[:, 1]

    def score_model(name: str, model_probs: np.ndarray) -> dict[str, Any]:
        return {
            "name": name,
            "accuracy": round(float(np.mean((model_probs >= 0.5) == y_test)), 4),
            "brier": round(float(brier_score_loss(y_test, model_probs)), 4),
            "logloss": round(float(log_loss(y_test, model_probs)), 4),
            "auc": round(float(roc_auc_score(y_test, model_probs)), 4),
        }

    ablation = [
        score_model("FearlessLens Full Macro + Draft (12 feats)", probs),
        score_model("Draft + Comfort Only (9 feats)", draft_probs),
        score_model("HistGradientBoosting (depth=3)", hist_probs),
        score_model("Team + Player Elo Baseline", elo_probs),
    ]

    # Blue-side constant prior baseline
    blue_prior = float(np.mean(y_train))
    prior_probs = np.full_like(probs, blue_prior)

    # 1. Reliability / Calibration Curve (5 equal-frequency quintile bins on held-out 2026 games)
    order = np.argsort(probs)
    n_bins = min(5, max(1, len(probs) // 10))
    calibration_bins: list[dict[str, Any]] = []
    ece = 0.0
    for idx_bin in np.array_split(order, n_bins):
        if len(idx_bin) == 0:
            continue
        p_bin = probs[idx_bin]
        y_bin = y_test[idx_bin]
        pred_mean = float(np.mean(p_bin))
        actual_rate = float(np.mean(y_bin))
        ece += (len(idx_bin) / max(1, len(y_test))) * abs(pred_mean - actual_rate)
        calibration_bins.append(
            {
                "label": f"{round(float(np.min(p_bin)) * 100)}–{round(float(np.max(p_bin)) * 100)}%",
                "pred_pct": round(pred_mean * 100.0, 1),
                "actual_pct": round(actual_rate * 100.0, 1),
                "n": int(len(idx_bin)),
            }
        )

    # 2. Paired Bootstrap 95% CI vs Elo-Only Baseline (deterministic seed, 2,000 resamples)
    rng = np.random.default_rng(42)
    n_test = len(y_test)
    model_hit = ((probs >= 0.5) == y_test).astype(float)
    elo_hit = ((elo_probs >= 0.5) == y_test).astype(float)
    model_sq = (probs - y_test) ** 2
    elo_sq = (elo_probs - y_test) ** 2
    eps = 1e-12
    p_clip = np.clip(probs, eps, 1.0 - eps)
    e_clip = np.clip(elo_probs, eps, 1.0 - eps)
    model_ll_vec = -(y_test * np.log(p_clip) + (1 - y_test) * np.log(1.0 - p_clip))
    elo_ll_vec = -(y_test * np.log(e_clip) + (1 - y_test) * np.log(1.0 - e_clip))

    if n_test > 0:
        boot_idx = rng.integers(0, n_test, size=(2000, n_test))
        acc_diffs = (model_hit[boot_idx].mean(axis=1) - elo_hit[boot_idx].mean(axis=1)) * 100.0
        brier_gains = elo_sq[boot_idx].mean(axis=1) - model_sq[boot_idx].mean(axis=1)
        ll_gains = elo_ll_vec[boot_idx].mean(axis=1) - model_ll_vec[boot_idx].mean(axis=1)
        bootstrap_ci = {
            "resamples": 2000,
            "acc_diff_pp": round(float((model_hit.mean() - elo_hit.mean()) * 100.0), 2),
            "acc_ci_low_pp": round(float(np.percentile(acc_diffs, 2.5)), 2),
            "acc_ci_high_pp": round(float(np.percentile(acc_diffs, 97.5)), 2),
            "p_beats_elo_acc": round(float(np.mean(acc_diffs > 0.0)), 4),
            "brier_gain": round(float(elo_sq.mean() - model_sq.mean()), 4),
            "brier_ci_low": round(float(np.percentile(brier_gains, 2.5)), 4),
            "brier_ci_high": round(float(np.percentile(brier_gains, 97.5)), 4),
            "p_beats_elo_brier": round(float(np.mean(brier_gains > 0.0)), 4),
            "logloss_gain": round(float(elo_ll_vec.mean() - model_ll_vec.mean()), 4),
            "logloss_ci_low": round(float(np.percentile(ll_gains, 2.5)), 4),
            "logloss_ci_high": round(float(np.percentile(ll_gains, 97.5)), 4),
        }
    else:
        bootstrap_ci = {}

    # 3. Series-Context Accuracy Breakdown (Game 1 vs Game 2 vs Fearless Game 3-5)
    test_gnums = np.array(game_numbers[split:], dtype=int)
    series_game_splits: list[dict[str, Any]] = []
    for label, mask in (
        ("Game 1 (Fresh Pool)", test_gnums == 1),
        ("Game 2 (10 Locked)", test_gnums == 2),
        ("Game 3–5 (Fearless Deep)", test_gnums >= 3),
    ):
        cnt = int(np.sum(mask))
        if cnt == 0:
            continue
        series_game_splits.append(
            {
                "label": label,
                "n": cnt,
                "model_accuracy": round(float(np.mean((probs[mask] >= 0.5) == y_test[mask])), 4),
                "elo_accuracy": round(float(np.mean((elo_probs[mask] >= 0.5) == y_test[mask])), 4),
                "model_brier": round(float(brier_score_loss(y_test[mask], probs[mask])), 4),
                "elo_brier": round(float(brier_score_loss(y_test[mask], elo_probs[mask])), 4),
            }
        )

    metrics = {
        "total_games": len(games),
        "warmup_games": warmup,
        "train_games": int(len(y_train)),
        "test_games": int(len(y_test)),
        "test_period": f"{dates[split][:10]} to {dates[-1][:10]}",
        "model_accuracy": ablation[0]["accuracy"],
        "model_brier": ablation[0]["brier"],
        "model_logloss": ablation[0]["logloss"],
        "model_auc": ablation[0]["auc"],
        "model_ece": round(float(ece), 4),
        "elo_only_accuracy": ablation[3]["accuracy"],
        "elo_only_brier": ablation[3]["brier"],
        "elo_only_logloss": ablation[3]["logloss"],
        "blue_prior_rate": round(blue_prior, 4),
        "blue_prior_brier": round(float(brier_score_loss(y_test, prior_probs)), 4),
        "ablation": ablation,
        "calibration_bins": calibration_bins,
        "bootstrap_ci_vs_elo": bootstrap_ci,
        "series_game_splits": series_game_splits,
    }

    # Final production model fit on all post-warmup games
    scaler_prod = StandardScaler()
    X_prod_s = scaler_prod.fit_transform(X[warmup:])
    clf_prod = LogisticRegression(C=0.10, max_iter=1000)
    clf_prod.fit(X_prod_s, y[warmup:])

    # Export compact model weights & online lookup state for real-time inference
    # Keep synergy/counter pairs with n >= 4 to stay super compact
    synergy_compact = {
        f"{a}|{b}": [n, w]
        for (a, b), (n, w) in tracker.synergy.items()
        if n >= 4
    }
    counter_compact = {
        f"{a}|{b}": [n, w]
        for (a, b), (n, w) in tracker.counter.items()
        if n >= 4
    }
    player_champ_compact = {
        f"{pid}|{c}": [n, w]
        for (pid, c), (n, w) in tracker.player_champ.items()
        if n >= 1
    }

    model_bundle = {
        "feature_names": FEATURE_NAMES,
        "scaler_mean": [round(float(v), 6) for v in scaler_prod.mean_],
        "scaler_scale": [round(float(v), 6) for v in scaler_prod.scale_],
        "coef": [round(float(v), 6) for v in clf_prod.coef_[0]],
        "intercept": round(float(clf_prod.intercept_[0]), 6),
        "validation": metrics,
        "team_elo": {k: round(float(v), 1) for k, v in tracker.team_elo.items()},
        "player_elo": {k: round(float(v), 1) for k, v in tracker.player_elo.items()},
        "team_form": {
            k: round(_bayes_rate(sum(v[-10:]), len(v[-10:]), 0.5, 4.0), 4)
            for k, v in tracker.team_recent.items()
        },
        "team_macro": {
            team_id: {
                "gd": round(float(np.mean(tracker.team_gd[team_id][-15:])), 6),
                "kd": round(float(np.mean(tracker.team_kd[team_id][-15:])), 6),
                "ft": round(_bayes_rate(sum(tracker.team_ft[team_id][-15:]), len(tracker.team_ft[team_id][-15:]), 0.5, 5.0), 6),
            }
            for team_id in tracker.team_gd
        },
        "champ_stats": {k: [n, w] for k, (n, w) in tracker.champ_stats.items()},
        "player_champ": player_champ_compact,
        "player_top4": {
            pid: [ch for ch, _ in cnt.most_common(4)]
            for pid, cnt in tracker.player_pools.items()
        },
        "synergy": synergy_compact,
        "counter": counter_compact,
    }
    return model_bundle


class DraftPredictor:
    """Fast real-time draft win-rate & explainable factor breakdown engine."""

    def __init__(self, bundle: dict[str, Any]) -> None:
        self.b = bundle
        self.mean = np.array(bundle["scaler_mean"], dtype=float)
        self.scale = np.array(bundle["scaler_scale"], dtype=float)
        self.scale[self.scale == 0] = 1.0
        self.coef = np.array(bundle["coef"], dtype=float)
        self.intercept = float(bundle["intercept"])
        self.idx = {name: i for i, name in enumerate(bundle["feature_names"])}

    def _side_stats(
        self,
        team_id: str,
        picks: list[dict[str, str]],
        opp_champs: list[str],
    ) -> dict[str, float]:
        t_elo = float(self.b["team_elo"].get(team_id, 1500.0))
        picked_elos = [float(self.b["player_elo"].get(p["player_id"], t_elo)) for p in picks if p.get("player_id")]
        # Pad unfilled slots (up to 5) with neutral team priors so partial drafts (e.g. 1 pick vs 0 picks)
        # do not produce artificial step-function cliffs on step 7; at 5 picks this is identical to full 5v5.
        n_open = max(0, 5 - len(picked_elos))
        # These tiny lists are averaged for both sides of every candidate.
        # Avoid allocating NumPy arrays for each individual mean.
        picked_elos.extend([t_elo] * n_open)
        p_elo = sum(picked_elos) / len(picked_elos)
        form = float(self.b["team_form"].get(team_id, 0.5))
        macro = self.b.get("team_macro", {}).get(team_id, {})
        gd = float(macro.get("gd", 0.0))
        kd = float(macro.get("kd", 0.0))
        ft = float(macro.get("ft", 0.5))

        comforts, exps, metas, fl = [], [], [], []
        own_champs = [p["champion"] for p in picks if p.get("champion")]
        for p in picks:
            c = p.get("champion")
            pid = p.get("player_id")
            if not c:
                continue
            if pid:
                gn, gw = self.b["player_champ"].get(f"{pid}|{c}", [0, 0])
                comforts.append(_bayes_rate(gw, gn, 0.5, 5.0))
                exps.append(math.log1p(gn))
                top4 = self.b["player_top4"].get(pid, ())
                fl.append(1.0 if c in top4 else (0.5 if not top4 else 0.0))
            cn, cw = self.b["champ_stats"].get(c, [0, 0])
            metas.append(_bayes_rate(cw, cn, 0.5, 12.0))

        # Pad remaining unfilled champion slots with neutral pro baseline priors
        n_unpicked = max(0, 5 - len(own_champs))
        comforts.extend([0.5] * n_unpicked)
        exps.extend([1.45] * n_unpicked)  # median pro familiarity ~3.3 games
        metas.extend([0.5] * n_unpicked)
        fl.extend([0.5] * n_unpicked)

        syn_vals = []
        for i in range(len(own_champs)):
            for j in range(i + 1, len(own_champs)):
                a, b = sorted((own_champs[i], own_champs[j]))
                sn, sw = self.b["synergy"].get(f"{a}|{b}", [0, 0])
                if sn >= 4:
                    syn_vals.append(_bayes_rate(sw, sn, 0.5, 8.0) - 0.5)

        return {
            "team_elo": t_elo,
            "player_elo": p_elo,
            "form": form,
            "gd": gd,
            "kd": kd,
            "ft": ft,
            "comfort": sum(comforts) / len(comforts) if comforts else 0.5,
            "exp": sum(exps) / len(exps) if exps else 0.0,
            "meta": sum(metas) / len(metas) if metas else 0.5,
            "synergy": sum(syn_vals) / len(syn_vals) if syn_vals else 0.0,
            "counter": self._counter_mean(own_champs, opp_champs),
            "fearless": sum(fl) / len(fl) if fl else 0.5,
        }

    def _counter_mean(self, own_champs: list[str], opp_champs: list[str]) -> float:
        cnt_vals = []
        for ca in own_champs:
            for cb in opp_champs:
                if ca == cb:
                    continue
                kn, kw = self.b["counter"].get(f"{ca}|{cb}", (0, 0))
                if kn >= 4:
                    cnt_vals.append(_bayes_rate(kw, kn, 0.5, 8.0) - 0.5)
        return sum(cnt_vals) / len(cnt_vals) if cnt_vals else 0.0

    def _score(self, bm: dict[str, float], rm: dict[str, float]) -> tuple[float, np.ndarray]:
        raw = np.array(
            [
                (bm["team_elo"] - rm["team_elo"]) / 100.0,
                (bm["player_elo"] - rm["player_elo"]) / 100.0,
                bm["form"] - rm["form"],
                bm["comfort"] - rm["comfort"],
                bm["exp"] - rm["exp"],
                bm["meta"] - rm["meta"],
                bm["synergy"] - rm["synergy"],
                bm["counter"] - rm["counter"],
                bm["fearless"] - rm["fearless"],
                bm["gd"] - rm["gd"],
                bm["kd"] - rm["kd"],
                bm["ft"] - rm["ft"],
            ],
            dtype=float,
        )
        z = (raw - self.mean) / self.scale
        contribs = z * self.coef
        logit = self.intercept + float(np.sum(contribs))
        blue_prob = 1.0 / (1.0 + math.exp(-max(-10.0, min(10.0, logit))))
        return blue_prob, contribs

    def pick_simulator(
        self,
        blue_team_id: str,
        red_team_id: str,
        blue_picks: list[dict[str, str]],
        red_picks: list[dict[str, str]],
        side: str,
    ) -> Callable[[dict[str, str]], float]:
        """Score one turn's alternative picks without generating a breakdown for each."""
        blue = side == "blue"
        team, opponent = (blue_team_id, red_team_id) if blue else (red_team_id, blue_team_id)
        ours, theirs = (blue_picks, red_picks) if blue else (red_picks, blue_picks)
        own_champs = [p["champion"] for p in ours]
        opp_champs = [p["champion"] for p in theirs]
        # Only the counter matchups change for the team that isn't picking.
        fixed = self._side_stats(opponent, theirs, [])

        def simulate(pick: dict[str, str]) -> float:
            own = self._side_stats(team, ours + [pick], opp_champs)
            other = {**fixed, "counter": self._counter_mean(opp_champs, own_champs + [pick["champion"]])}
            prob, _ = self._score(own, other) if blue else self._score(other, own)
            return round(prob if blue else 1.0 - prob, 4)

        return simulate

    def predict(
        self,
        blue_team_id: str,
        red_team_id: str,
        blue_picks: list[dict[str, str]],
        red_picks: list[dict[str, str]],
    ) -> dict[str, Any]:
        b_champs = [p["champion"] for p in blue_picks if p.get("champion")]
        r_champs = [p["champion"] for p in red_picks if p.get("champion")]
        bm = self._side_stats(blue_team_id, blue_picks, r_champs)
        rm = self._side_stats(red_team_id, red_picks, b_champs)
        blue_prob, contribs = self._score(bm, rm)

        # Convert log-odds group contributions into approximate percentage point deltas
        # around 50% (dp/dlogit ≈ 0.25 at p=0.5, scaled smoothly by p*(1-p))
        slope = max(0.12, blue_prob * (1.0 - blue_prob))
        breakdown = {
            "side_advantage": round(self.intercept * slope * 100.0, 2),
        }
        for grp, feats in FEATURE_GROUPS.items():
            grp_logit = sum(float(contribs[self.idx[f]]) for f in feats)
            breakdown[grp] = round(grp_logit * slope * 100.0, 2)

        return {
            "blue_win_prob": round(blue_prob, 4),
            "red_win_prob": round(1.0 - blue_prob, 4),
            "blue_win_pct": round(blue_prob * 100.0, 1),
            "red_win_pct": round((1.0 - blue_prob) * 100.0, 1),
            "breakdown_pp": breakdown,
            "blue_elo": round(bm["team_elo"], 0),
            "red_elo": round(rm["team_elo"], 0),
        }


if __name__ == "__main__":
    games_path = DERIVED_DIR / "lol_games_parsed.json"
    games = json.loads(games_path.read_text(encoding="utf-8"))
    bundle = train_and_evaluate(games)
    out_path = DERIVED_DIR / "draft_model.json"
    out_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    print("[ML] Chronological Validation:", json.dumps(bundle["validation"], indent=2))
    print("[ML] Feature weights:", dict(zip(FEATURE_NAMES, bundle["coef"])))
