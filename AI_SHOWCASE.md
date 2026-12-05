# AI-Powered Workflow Story — Building FearlessLens with PyCharm 2026.3, JetBrains Air & Junie

> Submission for the **Best AI-Powered Workflow Story ($1,000 Bonus Prize)** — *Cloud9 x JetBrains: Sky's The Limit Hackathon 2026*.

## The Challenge: Solo Data Analyst Shipping a Full-Stack Esports Coaching Platform

As a solo builder whose day job is retail analytics (Python, SQL, Power BI) rather than full-time web engineering, my goal was to build a production-grade **League of Legends Macro Scouting & Hard Fearless Draft War Room** grounded in all **1,697 valid pro games** from the official 2025–2026 GRID starter dataset.

Shipping that end-to-end as one person required spanning four disciplines simultaneously:
1. High-throughput `zstandard` streaming ETL (`745` compressed `.jsonl.zst` series -> 62 seconds multi-core parse, zero uncompressed raw files on disk).
2. Leak-free chronological walk-forward ML validation (`65.9%` out-of-sample 2026 accuracy, `0.2199` Brier, `0.6868` ROC-AUC vs `61.5%` Elo-only baseline across `387` matches).
3. Interactive FastAPI + Canvas web frontend (20-step Fearless Draft board, Summoner's Rift coordinate pathing over `map11.png`, 20-step Post-Series Draft Audit with counterfactual `Fork from Step N`).
4. Full-stack feature expansion and regression testing inside **PyCharm 2026.3 + JetBrains Air + Junie**.

---

## Inside PyCharm 2026.3 + JetBrains Air + Junie

Using the hackathon's **JetBrains All Products Pack** and **JetBrains AI Ultimate** licenses, I opened `fearless-lens` in **PyCharm 2026.3.0.2**, attached the local `.venv` Python 3.13 interpreter, and launched **Junie** directly inside the bundled **JetBrains Air** agent workspace.

![PyCharm 2026.3 workspace with JetBrains Air active](docs/images/pycharm_air_workspace.jpg)

### Case Study: Shipping "Champion Matchup & Synergy Explorer" in a Single Junie Session

After building the core War Room, Macro Scouting Map, and Post-Series Draft Audit, coaches still had a friction point: clicking a champion inside a team's Scouting pool or Draft Tendency table didn't show **who plays that champion best globally, which allied combos maximize its win rate, or which champions hard-counter it**.

Instead of context-switching across 6 backend, frontend, and test files manually, I gave **Junie (via JetBrains Air)** a single structured engineering brief:
- Add `GET /api/champion/{name}/profile` in `backend/draft_engine.py` and `backend/app.py` computing global pro games/WR, Blue vs Red side splits, primary & flex roles, top 5 pro players (`n >= 2`), top 5 allied synergies (`n >= 4`), and top 5 hardest counters (`n >= 4`).
- Wire every champion name across the Scouting tables and Draft Tendency cards (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`) to open an accessible dark-theme `<dialog>` modal with drill-down links into synergy and counter champions.
- Add regression tests in `tests/test_engine.py` covering both the new champion profile endpoint (valid + `404` unknown champion) and our **5-slot neutral padding smoothness** in `DraftPredictor` (preventing artificial win-rate cliffs on Pick 1 of partial drafts).

### What Junie Delivered in One Turn

![Junie completing 6-file full-stack feature and passing 7 pytest tests inside JetBrains Air](docs/images/junie_air_session.png)

In a single autonomous turn inside PyCharm 2026.3, Junie:
- Edited all **6 files** cleanly (`backend/draft_engine.py +46`, `backend/app.py +8`, `frontend/index.html +8`, `frontend/styles.css +15`, `frontend/app.js +57/-7`, `tests/test_engine.py +49`).
- Wrote defensive frontend code automatically: HTML-escaped dynamic labels (`escapeHtml`), guarded against out-of-order async fetches (`profileRequest` race-condition counter), and used native `<dialog>` semantics.
- Executed `pytest -q` (**7 passed**) and `git diff --check` (**passed**).
- **Transparently flagged a real environment gap:** Junie explicitly noted that JavaScript syntax linting could not run because `node` was not installed locally—prompting an immediate live browser verification pass.

### Human-in-the-Loop Verification & Polish

Running a live browser test on Junie's changes immediately confirmed **0 console errors** and **0 failed requests**, and surfaced one small visual polish item: adding the Riot Data Dragon champion portrait avatar right beside the modal header title. A 1-line edit completed the polish.

![Champion Matchup & Synergy Explorer modal built by Junie](docs/images/champion_modal.png)

![Post-Series 20-Step Draft Audit & Counterfactual Fork view](docs/images/draft_audit_v2.png)

---

### Case Study #2: Shipping "Team Comp Balance & Archetype Analysis" (Upgraded Reasoning Model in Air)

Purely statistical draft recommenders share a notorious LoL coaching flaw: they can recommend a 4th or 5th AD champion into an all-AD draft, leaving the team exposed to Armor stacking or lacking hard engage.

After generating a curated 173-champion tactical trait catalog (`backend/champion_traits.py`, covering 100% of all 156 GRID champions including 2026 releases `Yunara`, `Zaahen`, `Mel`, and `Ambessa`), I switched **JetBrains Air** to a higher-tier reasoning model (**GPT-6.2 Sol Extra High** under JetBrains AI Ultimate) and delegated full-stack composition integration to **Junie**:
- Built `analyze_team_comp(picks)` in `backend/draft_engine.py` computing AP/AD/Mixed/Utility splits, frontline/engage/waveclear counts, scaling archetype (*Early Skirmish*, *Mid-Game Teamfight*, *Late Scaling*, *Balanced*), a `0–100` balance score, and coach warnings (*Heavy AD — vulnerable to Armor stacking*, *No Frontline*, *Low Hard Engage*, *Weak Waveclear*).
- Wired deterministic composition bonuses/penalties directly into the live PICK recommender (`+3.5` when fixing an AP/AD/frontline/engage deficit; `-4.0` when stacking a 4th pure AD/AP pick) with explicit tag chips (`Fixes AP Damage`, `Adds Frontline`, `Heavy AD Risk`).
- Added compact live Blue/Red Team Comp Balance widgets directly inside the Fearless War Room (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`).
- Expanded `tests/test_engine.py` to **9 passing tests** verifying warning thresholds, balanced comp scoring, pick-advisor adjustments, and both sides of the API response.

![Junie on GPT-6.2 Sol Extra High completing Team Comp Balance across 5 files with 9 pytest tests passing](docs/images/junie_comp_balance_session.jpg)

---

### Case Study #3: Leak-Free Rolling Macro ML Upgrade & 4-Model Chronological Ablation

After deploying our live Render demo, I ran a disciplined walk-forward ML hypothesis sprint in **PyCharm 2026.3 + JetBrains Air / Junie** to test whether adding pre-match team macro dominance features could beat our 9-feature draft baseline on the strict 387-game 2026 out-of-sample split without introducing any data leakage:
- **Feature Engineering (`backend/ml_model.py`):** Added 3 rolling 15-game prior-match macro features inside `ChronologicalTracker` (`macro_gd_diff`: gold diff/min in `k/min`, `macro_kd_diff`: kill diff/min, `macro_ft_diff`: Empirical Bayes First Tower rate) updated strictly *after* extracting game `t` features, plus `C=0.10` regularization and a new `macro_dominance` attribution group (`Macro Dominance` pill in the War Room).
- **Honest 4-Model Ablation Benchmark:** Evaluated four models on the exact same 387-game chronological test split (`2026-02-01` to `2026-10-13`):
  - **FearlessLens Full Macro + Draft (12 feats):** **65.9% Acc**, **0.2199 Brier**, **0.6342 Log Loss**, **0.6868 ROC-AUC** (+4.4 pp over Elo-only).
  - **Draft + Comfort Only (9 feats):** 64.6% Acc, 0.2228 Brier, 0.6410 Log Loss, 0.6772 ROC-AUC.
  - **HistGradientBoosting (depth=3):** 61.8% Acc, 0.2251 Brier, 0.6432 Log Loss, 0.6739 ROC-AUC (honestly showing why regularized linear models beat boosted trees on `n=1,160` training games).
  - **Team + Player Elo Baseline:** 61.5% Acc, 0.2272 Brier, 0.6499 Log Loss, 0.6681 ROC-AUC.
- **Anti-Leakage Unit Test (`tests/test_engine.py`):** Junie added `test_chronological_macro_features_use_prior_15_games_only` verifying strict prior-15-game sliding windows and zero future-game contamination (**11/11 pytest passing**).

![Walk-forward 4-model chronological ablation table in FearlessLens ML & Data tab](docs/images/ml_ablation_v2.png)

---

### Case Study #4: Patch Filter & Recent Match History Drill-Down (With Human-in-the-Loop Layout Catch)

Coaches scouting an opponent before playoffs rarely want cross-meta noise—they need exact **Patch Filtering** (e.g., Patch `16.17` only) and a **Recent Match History** table that links straight into each game's 20-step Draft Audit.

Delegating this sprint to **Junie in PyCharm 2026.3** delivered all **6 files** cleanly (`backend/app.py`, `backend/draft_engine.py`, `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`, `tests/test_engine.py`) with **13/13 pytest passing**—including numeric patch sorting (`16.17` before `16.9`), async race-condition guards (`scoutRequest`/`auditRequest`), dynamic series `<option>` injection for non-featured series, and edge-case tests for empty patches.

**Human-in-the-Loop Catch:** Live browser verification confirmed 0 console errors and working `Audit Draft ↗` drill-down (jumping straight from Cloud9 Kia's `2026-10-03` Patch `16.17` row into Game 4 of series `3000378`), while catching one real responsive layout flaw: Junie's `.recent-matches-table` had `min-width: 1050px`, pushing the rightmost `Audit Draft ↗` column off-screen into a horizontal scrollbar on laptop viewports. Removing the fixed min-width and letting the 5 drafted champions wrap cleanly into two compact rows eliminated all horizontal clipping.

![Recent Match History & Draft Drill-Down filtered to Cloud9 Kia Patch 16.17](docs/images/recent_matches_patch_filter.png)

---

## Key Takeaways: Why JetBrains Air + Junie Worked So Well

| Bottleneck | How PyCharm + Air + Junie Solved It |
|---|---|
| **Cross-stack wiring** (Python FastAPI -> Vanilla JS DOM -> CSS -> pytest) | Junie edited all 6 files atomically with matching JSON schemas and CSS selectors on the first try. |
| **Test discipline under time pressure** | Junie immediately generated unit + API tests (`test_champion_profile_api` and `test_partial_draft_five_slot_padding`) and verified `7/7` green before finishing. |
| **Honest verification boundaries** | Instead of claiming JS was verified without Node, Junie surfaced the gap explicitly so I ran live browser checks and caught the missing portrait avatar before shipping. |
| **Clean VCS & license hygiene** | PyCharm's `.idea/.gitignore` kept local `workspace.xml` untracked while preserving clean project metadata (`.idea/modules.xml`, `.idea/misc.xml`, `.idea/fearless-lens.iml`, `.idea/vcs.xml`), and our strict `.gitignore` kept all proprietary GRID files completely out of git history. |

## Supporting Artifacts in This Repository
- `.idea/` — PyCharm 2026.3 project configuration (`fearless-lens.iml`, `modules.xml`, `misc.xml`, `vcs.xml`, `inspectionProfiles/`).
- `tests/test_engine.py` — 13 automated backend/API/ML/anti-leakage regression tests verified inside PyCharm & Junie.
- `docs/images/` — Unedited screenshots from PyCharm 2026.3, JetBrains Air / Junie, and the live FearlessLens UI.
