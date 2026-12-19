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

### Case Study #5: Modular Draft Organizer — Flex Role Swap & Draft Playbook (Catching a Real 2026 Pro LoL Rule Edge Case!)

Pro draft prep requires iterating on multiple what-if branches and resolving flex-pick ambiguity (e.g., is `Aurora` or `Jayce` going `TOP` or `MID`?) without losing coach notes between scrim blocks.

In our fifth PyCharm 2026.3 + **JetBrains Air / Junie** sprint, Junie shipped **406 lines across 4 files** (`frontend/app.js`, `frontend/index.html`, `frontend/styles.css`, `tests/test_engine.py`, **14/14 pytest passing**):
- **Flex Role Swap on Pick Cards:** Replaced static role badges with compact `<select>` role pickers that sync resolved roles, atomically swap occupied roles, and trigger live backend re-evaluation (`player_id` / `player_name` rebind + instant ML win-rate update).
- **Draft Playbook (Saved Scenarios & Coach Notes):** Added validated `localStorage` persistence (`fearlessLens.scenarios.v1`), **Load / Delete** scenario cards, and **Export / Import JSON** with strict schema normalization (`normalizeScenario`).

![Junie finishing Sprint 3 inside PyCharm 2026.3 with 14/14 pytest passing and clean GRID data check](docs/images/junie_sprint3_playbook.jpg)

**Human-in-the-Loop Domain Catch (2026 First Selection Rule):** When we tested the full end-to-end flow live in the browser (`Draft Audit` → `Fork from Step 15` on Game 4 of LCS Split 3 `LYON vs Cloud9 Kia` → Flex Role Swap `Ryze MID ↔ Alistar SUP` → `Save Scenario`), `Save Scenario` rejected the draft! Inspecting the live timeline revealed a genuine **2026 competitive LoL rule nuance**: under Season 2026's **First Selection** split rule, **Red Side** (Cloud9 Kia) held First Pick (`step 1: red ban`, `step 7: red pick`), whereas `normalizeScenario()` enforced the pre-2026 Blue-first side sequence (`item.side === expected.side`). Relaxing that 2-line check to accept any valid `"blue" | "red"` draft sequence while keeping strict action/champion/role validation immediately fixed saving and restoring forked 2026 pro drafts (`Reset Series` → `Load` restored Game 4, all 30 Fearless lockouts, and swapped flex roles cleanly with 0 console errors).

![FearlessLens Draft Playbook restoring a forked Game 4 scenario with 30 Fearless lockouts and coach notes](docs/images/draft_playbook_sprint3.png)

---

### Case Study #6: Season 2026 "First Selection" (Red-First-Pick) & Production QA Hardening

Auditing all 1,697 GRID pro games surfaced a major Season 2026 competitive League of Legends rule change: **240 pro games in 2026** used **First Selection**, letting the Red-side team hold First Pick (mirroring the entire 20-step draft order `Blue ↔ Red` in 238/239 20-step Red-first games).

In a final PyCharm 2026.3 + **JetBrains Air / Junie** hardening sprint (**8 files changed**, **17/17 pytest passing**), Junie shipped:
- **Full Season 2026 First Selection Support:** Mirrored 20-step turn generator `get_draft_sequence("red")`, live `FIRST PICK: Blue / Red` toggle in the War Room toolbar, auto-detection when forking any Red-first-pick pro game from `Draft Audit & Replay`, and persistence inside Draft Playbook scenarios.
- **Live QA Bug Fixes:** Eliminated `-0.0 pp` formatting in the factor strip, fixed `Swap Teams` (`⇄`) to immediately refresh active `How to Win Brief` and `Scouting` tabs, added a race-condition guard + clickable `championLink(...)` drill-down inside the Coach Brief, added `Cache-Control: no-cache` on `/` and `/static/*`, and optimized `Dockerfile` layer ordering so frontend updates reuse the cached GRID bootstrap layer on Render.
- **Live Stage UX Polish (Sprint 5):** Added a quick type-ahead **Manual Fearless Lockout Editor** (`+ Lock` / per-chip `×` removal) inside the Series Fearless Lockout Tray and accessible **`ⓘ`** Champion Profile inspector buttons on every AI recommendation card (refactored from nested buttons into clean sibling actions).

![FearlessLens War Room showing Season 2026 First Selection (Red First Pick) forked at Step 8](docs/images/war_room_first_selection.png)

---

### Case Study #7: Before / After Broadcast Esports UI Polish (Splash Pick Cards, 20-Step Phase Strip & 1-Click C9 Demo)

With our backend and ML model locked in (`65.9%` out-of-sample accuracy, `17/17` tests), I used our final PyCharm 2026.3 + **JetBrains Air / Junie** sprint to elevate the War Room from a clean developer dashboard into an **LCS / LCK broadcast-grade coaching HUD** without adding clutter or breaking any DOM contracts:
- **Pre-Flight Asset Check:** Verified all `156/156` GRID pro champions return HTTP `200` on official Riot Data Dragon Splash Art URLs (`splash/{Key}_0.jpg`), including 2026 releases `Yunara`, `Zaahen`, `Mel`, and `Ambessa`.
- **What Junie Delivered (`3 files`, `+242/-4`, `17/17 pytest` green):** Horizontal **Broadcast Splash Pick Cards** (`B1–B5`, `R1–R5`) with `280ms` lock-in animation on newly added steps, a **20-step Phase Progress Strip** (`BAN P1 · PICK P1 · BAN P2 · PICK P2`) respecting Season 2026 Red-First-Pick order, a live **Win% Delta badge** (`Blue +2.7 pp`), `tabular-nums`, `prefers-reduced-motion`, and a one-click **`⚡ C9 G4 Demo`** button for judges.
- **Human-in-the-Loop Visual Catch:** Inspecting the rendered screenshot revealed that mirroring `.red-board .pick-scrim` to `270deg` darkened the right side while Red-side champion/player names (`Taliyah / Loki`) are left-aligned—placing bright splash highlights directly behind white text. Switching `.red-board .pick-scrim` back to `90deg` immediately restored razor-sharp readability across all 6 splash banners.

*After (Broadcast Splash Pick Cards + 20-Step Phase Strip + 1-Click `⚡ C9 G4 Demo` — compare with "Before" above):*

![FearlessLens Broadcast War Room after Sprint 6 UI polish](docs/images/broadcast_war_room_v2.png)

---

### Case Study #8: Multi-Model Red-Team Security, Accessibility & Reliability Audit (`GPT-6.2 Sol` → `GPT-6.2 Astra Extra High`)

Because **JetBrains Air** lets engineers switch frontier models seamlessly inside one PyCharm workspace, I ran a final independent **Red-Team Audit** using **GPT-6.2 Astra Extra High** to review everything built by **GPT-6.2 Sol** across `backend/`, `frontend/`, `Dockerfile`, `render.yaml`, and `tests/`.

The second model surfaced **5 High** and **7 Medium** real production blind spots (full written audit in [docs/submission-audit.md](docs/submission-audit.md)) and applied surgical fixes backed by **6 new regression tests (`23/23 pytest` passing)**:
- **Credential & Hosted Fail-Closed Hardening:** Removed the hardcoded judge code from public `render.yaml` (`sync: false` dashboard secret), added Render detection that fails **closed** with HTTP `503` if hosted auth is unconfigured, marked auth cookies `Secure` behind Render TLS (`X-Forwarded-Proto`) with `Cache-Control: private, no-store`, and added `.dockerignore` excluding `data/` and `.git/`.
- **Supply-Chain & Concurrency Hardening:** Confined all feed download paths inside `backend/cloud_bootstrap.py` against path traversal, failed fast on partial feed downloads, added a double-checked thread lock around `get_engine()` cold starts, and ignored untrusted client-supplied `player_id`/`player_name` fields in `/api/draft/evaluate`.
- **Frontend XSS, Print & Accessibility Polish:** Escaped every remaining dynamic `innerHTML` sink, replaced inline `onerror` attribute interpolation with `textContent`, serialized rapid draft clicks against races, added clean `@media print` rules for the Coach Brief, and implemented WAI-ARIA `tablist`/`tabpanel` keyboard navigation (`Arrow`/`Home`/`End` + `Escape`).

![Independent Red-Team Audit running on GPT-6.2 Astra Extra High inside PyCharm 2026.3 JetBrains Air](docs/images/astra_redteam_audit.jpg)

---

### Case Study #9: Tier-1 Pro Telemetry from Raw GRID 10-Player Coordinates (`Jungle Proximity`, `Support Roam`, `Lane Swap`, `GD@15`, `60s Objective Setup`)

Standard esports dashboards stop at box-score totals (kills, dragons, plates). Real Tier-1 coaching staffs (Cloud9, Oracle's Elixir, LCK/LEC) scout **map geometry and 15-minute tempo**.

Inspecting raw GRID `.jsonl.zst` streams revealed ~325 full 10-player `(x, y)` coordinate snapshots per game plus exact `netWorth`/`totalMoneyEarned` at `15:00` (`sec=897..900`), alongside a subtle GRID pitfall: delta events omit `team["side"]`, requiring intermediate snapshots to be keyed strictly by `player_id` and joined at game assembly.

In **PyCharm 2026.3 + JetBrains Air**, we extended our streaming 1-pass `zstandard` ETL (`backend/etl.py`, `backend/draft_engine.py`, `frontend/*`, `tests/test_engine.py` — **27/27 pytest passing**, `1,697/1,697` coverage, `1,682` `@15m` snapshots, `367` pro lane swaps detected):
- **Jungle Proximity (`2:00–14:00`, 15s time-buckets):** Uncovered that Cloud9 Kia funnels `90.5%` jungle proximity into Mid/Bot (`50.0%` Mid, `40.5%` Bot, `9.5%` Top) while `Thanatos` still averages **`+184g @15`** on weak-side Top.
- **@15m Tempo & Closing:** Cloud9 Kia converts **`90.3%`** of `+1k @15` leads (`n=31`), vs `16.7%` comebacks when behind `-1k @15`; Gen.G Esports posts **`+744g @15`**, **`Chovy +377g`**, **`Ruler +321g`**, **`43.4%` Support Roam**, and **`24.3%` Lane Swaps**.
- **60-Second Objective Setup Control:** Measures pit champion presence `30–60s` prior to every Dragon and Void Grub contest (`359` contests for C9 in 2026).

![Tier-1 Pro Macro Identity card showing Cloud9 Kia 2026 Jungle Proximity, @15m Tempo, 60s Objective Setup, and Lane-by-Lane GD@15](docs/images/pro_macro_telemetry.png)

---

### Case Study #10: Live Stage Simulator — `⚔️ Spar vs Enemy AI Coach` + `30s Stage Shot Clock`

Real pro staffs rehearse Fearless drafts under stage pressure—**30 seconds per turn** against an opponent who punishes shallow pools. Using **PyCharm 2026.3 + JetBrains Air**, we added a deterministic, GRID-grounded opponent simulator (`POST /api/draft/ai-move`, `choose_ai_coach_move` with cached team draft habits, **34/34 pytest passing**):
- **Opponent-Specific Draft Personality:** Blends live counterfactual EV with the opponent team's actual historical GRID ban rates (`bans_by`) and early openers (`b1_first_picks`, `r12_response_picks`) while strictly respecting Fearless lockouts and 2026 Red-First-Pick turn order.
- **Stage Pressure UX:** Coaches toggle `⚔️ vs Red AI` / `⚔️ vs Blue AI` and `⏱ 30s Clock`. In live browser verification on Game 4 (`LYON vs Cloud9 Kia`), **Cloud9 Kia AI** automatically executed consecutive `R4` (`Bard` · Vulcan) and `R5` (`Kalista` · Tactical—saving Tactical's sole remaining proven Fearless pick!), logged every move's rationale in `LIVE AI COACH LOG`, and reset the 30-second countdown cleanly with 0 console errors.

![FearlessLens Live Stage Simulator sparring against Cloud9 Kia AI under the 30s Stage Shot Clock](docs/images/ai_coach_sparring.png)

---

### Case Study #11: Draft Tree Branch Comparator (`Branch A vs Branch B`) & Reproducible Research Notebook (`PyCharm Scientific / DataSpell`)

Pro coaching staffs evaluate **branching Draft Trees** rather than isolated linear drafts, and validate macro hypotheses in reproducible notebooks.
- **Side-by-Side Draft Tree Diff:** Added `Compare` toggles across Draft Playbook cards plus a one-click **`Compare Demo Branches`** button that simulates two complete 20/20 Game 4 branches (`Branch A — Pinch Bot Pool` vs `Branch B — Deny Support Synergy`), comparing Win% EV (`65.7%` vs `66.6%`, `+0.9 pp`), Team Comp Balance (`85/100` vs `86/100`), factor attribution, and unique picks highlighted in gold (`0` console errors, zero overflow).
- **Reproducible JetBrains Scientific / DataSpell Notebook (`notebooks/fearless_macro_research.ipynb`):** Clean nbformat-4 Jupyter notebook reproducing all 4 empirical findings locally (100% Hard Fearless compliance across 556 multi-game series, Season 2026 First Selection Blue vs Red splits, Tier-1 `GD@15` / `60s Setup` team rankings, and 4-model walk-forward ML ablation), validated by automated AST/compilation testing (**35/35 pytest passing**).

![Side-by-side Draft Tree Branch Comparison (Branch A vs Branch B) inside FearlessLens Draft Playbook](docs/images/draft_tree_compare.png)

---

### Case Study #12: Escaping the "AI Dark-Navy Slop" Trap — Two-Pass Multimodal Riot VisionOS Structural Redesign

Before recording the demo, I stepped back as a critical user: our earlier `#060b14` navy + neon-cyan `#00b4ff` glow palette looked too much like hundreds of default AI-generated hackathon dashboards. Crucially, this took **two honest iterations** inside **PyCharm 2026.3 + JetBrains Air** (`3 frontend files`, zero backend changes, **35/35 pytest** green):
- **Pass #1 (Palette + Tactical Gauges — Not Enough!):** Replaced navy/neon styles with smoky obsidian glass, bespoke SVG Hex-Lens mark, `Outfit` typography, and **12-segment circular SVG score gauges + 4-block Frontline/Engage/Waveclear meters + `Early · Mid · Late` power-curve bars** in `Team Comp Balance`. Visually cleaner, yet structurally it still looked like a stacked top-bar web app.
- **Pass #2 (True Structural Spatial Redesign via Multimodal Reference):** Attached our Riot VisionOS reference mockup directly inside **JetBrains Air** and restructured the entire DOM architecture into a single floating frosted-glass spatial window (`border-radius: 26px`, `backdrop-filter: blur(30px)`) framed over a lush blurred Riot champion splash backdrop (`Ahri_0.jpg` default, dynamically switching to the latest drafted champion):
  - Consolidated all match controls (`Matchup`, `Series & Rules`, `Stage Simulator`, `Quick Actions`) into a dedicated **`260px` Left Frosted Sidebar**—eliminating the old double-stacked `.topbar` + `.toolbar-card`.
  - Moved navigation into a **floating viewport-fixed Bottom Glass Pill Dock** (`.nav-tabs`) with full WAI-ARIA keyboard wrap and white-paper `@media print` isolation.
  - Promoted `#champGrid` to **16:10 widescreen Riot Splash Art champion cards** with uppercase titles, role badges, pro `WR%`, Fearless desaturation, and automatic portrait fallback.
- **Live Browser Visual QA Caught 4 Real Micro-Bugs Before Shipping:** Inspecting the rendered `1440×900` screenshot immediately surfaced 4 subtle polish gaps that static tests could never catch: (1) cramped side-by-side team selects in the `260px` sidebar → stacked full-width (`227px`) single-line dropdowns with centered `⇄` swap pill, (2) edge-to-edge `.app-shell` hiding the ambient splash frame on `1440px` laptops → framed to `min(1480px, calc(100% - 40px))`, (3) narrow `.scenario-card-head` squeezing saved Draft Playbook titles vertically → stacked cleanly above metadata chips, and (4) open pick slots `B4/B5` displaying a duplicate `Roster SUP: Isles` label instead of the remaining unassigned roles → fixed `renderPicks()` to filter unassigned roles (`Roster TOP: Dhokla`, `Roster BOT: Berserker`). Final re-check confirmed `0` console errors, `0` failed requests, `0` horizontal overflow across all 5 tabs, and **35/35 pytest passing**.

![FearlessLens 30-Second Stage Cockpit in Riot VisionOS Frosted Glass — symmetrical Top 3 AI Calls above Available-Only 16:10 splash cards](docs/images/visionos_glass_redesign.png)

---

### Case Study #13: From Feature-Rich Dashboard to "30-Second Stage Cockpit" (Progressive Disclosure & Cognitive Load Reduction)

Even after the VisionOS visual overhaul, a candid usability critique from the coach's perspective revealed a critical UX flaw: under a real **30-second LCS stage timer**, the War Room was still showing too much secondary chrome at once (pushing AI calls below the fold, cluttering `#champGrid` with 30 unselectable grey Fearless-locked tiles, and stacking 3 deep-analysis cards vertically below the draft). We ran a focused Progressive Disclosure sprint (markup + state wiring built in **JetBrains Air / Junie** via `wireTabList()`, `renderRecommendations()`, `Available Only`, and `Art/Compact` view state, followed by spatial CSS finishing and live container-breakpoint calibration):
- **Decision-First Above-the-Fold Hierarchy (`1440×900`):** Slimmed the 20-step phase strip to a single ribbon, tucked the 7 ML factor pills behind a 1-click **`Model Breakdown ▾`** drawer, and promoted **Top 3 AI Calls** into a symmetrical **3-column horizontal strip (`Rakan | Neeko | Kalista`)** directly above the champion picker (with `Show all (6)` on demand).
- **Zero-Noise Picker (`Available Only` ON by default + `Art / Compact` Switcher):** Automatically hides all 30 Fearless-locked + 12 used champions during Game 4–5 so coaches only scan live, pickable champions (`114 available · 30 locked hidden · 12 used hidden`), with one-click switching between rich 16:10 Riot Splash Art (`Art`) and a 5-column dense portrait rapid-picker (`Compact`).
- **Decluttered Sidebar & Unified Bottom Tools Dock:** Grouped rare simulator/replay/reset controls inside a collapsible **`Stage & Sim ▾`** drawer (with live `Red 1st · AI Spar · 30s` status pill) and unified `Pool-Pinch Radar`, `Fearless Lockouts (30)`, and `Playbook & Branch Diff` into a single 3-tab WAI-ARIA glass dock—preserving 100% of analytical depth while cutting above-the-fold visual noise in half (`0` console errors, `0` failed requests, **35/35 pytest** green).
- **Judge-Mindset Evidence Clarity & 60-Second `⚔️ Spar G4 vs C9 AI` Challenge:** Replaced technical War Room jargon (`Brier 0.2199` moved behind a clickable `65.9% Verified · n=387 Pro Games ↗` link to `ML & Data`), surfaced explicit sample sizes (`n=`) on every champion card (`48% · n=394`), `Model Breakdown` provenance footer, and a non-truncated plain-English **`TOP CALL`** banner above the 3 AI cards. Promoted a 1-click **`⚔️ Spar G4 vs C9 AI`** sidebar button so any coach, judge, or booth fan can play the final 4 clutch Game 4 Fearless turns in under 60 seconds and earn an instant **`Coach Draft Grade (S / A / B / C)`** benchmarked directly against the actual LCS Split 3 Game 4 pro draft from GRID (`0` console errors, `35/35 pytest` green).

![FearlessLens 60-Second Game 4 Sparring vs Cloud9 AI Coach — instant Coach Draft Grade (20/20) vs actual LCS pro draft](docs/images/coach_draft_grade.png)

- **Zero-Ambiguity Turn Banner, AI-Ranked Champion Grid & Statistical Rigor:** Added color-coded **`🚫 BAN PHASE`** vs **`✅ PICK PHASE`** banners with hover overlays (`🚫 BAN` / `+ PICK`), backend full-pool counterfactual `candidate_rankings` (`5.5 ms` BAN / `33.7 ms` PICK) powering default **`Sort: Best Fit (AI)`** with live `+Δ%` / `🔥 PINCH` / `BAN 99` badges on every champion card, plus a **Reliability Calibration SVG Curve (`ECE = 4.9%`)**, **95% Paired Bootstrap CI vs Elo** (`+4.4 pp [1.3, +7.5]`, beats Elo `99.7%`), and **Game 1 / Game 2 / Deep Fearless Game 3–5 (`+5.7 pp`)** series-depth validation on `ML & Data` (**37/37 pytest** green, `0` console errors).

![FearlessLens Walk-Forward ML Calibration Curve, 95% Bootstrap CI & Fearless Series-Depth Validation](docs/images/ml_calibration_validation.png)

---

### Case Study #14: Multi-Model "Council" Peer Review (Coach & Judge Audit via Codex — `38/50 → 44/50`, `43/43 pytest`)

Inspired directly by JetBrains PM Gleb Melnikov's Dec 9 office-hours recommendation (*peer-reviewing agent output with an independent model "council"*), we ran a fresh, zero-context **2-person Cloud9 Head Coach + Hackathon Judge audit** via **Codex** (`docs/codex-coach-audit.md`) across all 5 official judging criteria (`1440×900`, `1280×720`, `900×800`, and A4/Letter print):
- **5 Real P1 Defects Caught & Fixed (0 P0s):**
  1. **Role Collision Protection:** Filtering `MID` after `Ryze` (MID) was already locked could bind a second champion to the same role — fixed both draft endpoints to reject duplicate team roles (`HTTP 422`) and commit each card's scored role cleanly.
  2. **AI Turn Ownership & Cross-Tab Demo Launch:** Locked all `#champGrid` tiles while Opponent AI Coach is thinking, paused automation cleanly on `Fork from Step N`, and enabled sidebar demos (`⚡ C9 G4 Demo`, `⚔️ Spar G4 vs C9 AI`) from any tab.
  3. **Season 2026 First Selection Pick-Order Accuracy & Red-Side Map Population:** Fixed Red-only scouting filter to switch automatically to Red Jungle paths instead of displaying `0 Blue starts`, and aligned opener tendencies & AI habits with true pick order (capturing Cloud9's 31 Red First Selections across 44 Red-side games in 2026).
  4. **Evidence Precision & Performance:** Verified all 3,394 full/partial ML predictions bit-for-bit after optimizing `DraftPredictor` inference (`p95 < 22 ms` across BAN/PICK/AI endpoints), separated projected EV from historical outcomes, and verified 1-page A4/Letter Coach Brief print.
  5. **Responsive 1080px Stacking + 3 Visual Upgrades:** Prevented center-column squeeze at `1080px`, upgraded **Draft Audit** with an interactive click/keyboard-navigable swing chart opening on the biggest turning point with direct fork, and enlarged the **Summoner's Rift Tactical Map** to `490×490 px` with distinct solid/dashed jungle paths and selectable kill/death layers (**43/43 pytest** green, `0` console errors).

![FearlessLens Tier-1 10-Player Telemetry & Enlarged 490px Summoner's Rift Tactical Map](docs/images/tactical_map_v2.png)

---

### Case Study #15: Dota 2–Inspired Single-Screen `Stage Wall (All 156)` with Live ML Luminance Heatmap (`49/49 pytest`, `18.44 ms` p95)

Drawing directly from Dota 2's iconic single-screen Captain's Mode draft stage, we wanted a zero-scroll, zero-click-friction stage view where a coach under a **30-second Bo5 timer** can see **all 156 League of Legends champions simultaneously** and literally *watch* Hard Fearless lockouts erode each role pool while our ML model spotlights the strongest live moves:
- **Zero-Scroll 5-Role All-156 Wall (`TOP · JGL · MID · BOT · SUP`):** Verified at both `1440×900` and `1280×720` with all 156 portraits fitting cleanly above the floating bottom pill dock (`0` vertical scroll, `0` horizontal overflow). Prior-game Fearless lockouts (`G1`/`G2`/`G3`), bans (`×`), and picks (`•`) grey out in place while top ML calls glow with emerald (`+2.7%`) or crimson/gold (`🔥 PINCH`, `99`) luminance tiers—plus an optional `Sort by model` / `Restore A–Z` toggle.
- **Shared Floating Glass Inspection Card (`#champHoverCard`) & Upgraded `War Room Compact`:** Enriched backend `candidate_rankings` with player-specific GRID mastery (`player_name`, `player_record`, `player_wr`, `player_games`) while keeping p95 latency at **`18.44 ms`** across 800 live requests and matching all 21 Game 4 model predictions bit-for-bit. Hovering any of the 156 tiles (on `Stage Wall` or `War Room Compact`) opens a viewport-clamped glass card with splash preview, model signal, global pro WR (`n=`), and roster player record (**49/49 pytest** passing, `0` console errors).

![FearlessLens Stage Wall (All 156) — zero-scroll 5-role Hard Fearless board with live ML luminance heatmap and glass inspection tooltip](docs/images/stage_wall_156.png)

---

### Case Study #16: Minimalist Concentric Bullseye "Coach Dial" Watch Face — Single-Screen All-156 Draft Radar (`49/49 pytest`, `0` overlaps)

Stepping back with a BI-analyst lens (*"people drown in 30-panel dashboards; a watch should read like a watch"*), we asked: **what if the landing screen gave a coach every single champion in League of Legends on one calm, zero-scroll radial watch face—where your eye hits the `#1` decision in under 2 seconds?** Inspired by concentric radial infographics, we designed and shipped **Coach Dial** as the default landing screen (frontend-only, preserving 100% of all 5 secondary analytical tabs, the 5-Role Grid toggle, and all 157 existing DOM IDs):
- **6-Ring Exact Radial Packing (`1 + 8 + 18 + 29 + 42 + 58 = 156` champions, `0` overlaps):** Every circular portrait is placed with tangent-projected collision relaxation so zero click targets ever overlap at `1440×900` (`676 px` dial), `1280×720` (`564 px`), or `900×800` (`445 px`) with `0` horizontal/vertical scroll.
- **Instant Crimson BAN vs Emerald PICK Polarity + 360° Watch-Bezel Shot Clock:** The entire concentric halo shifts automatically between **Crimson (`BAN` — center `#1 Rakan · BAN 99`, outer rim greyed with `G1`/`G2`/`G3`/`×`)** and **Emerald (`PICK` — center `#1 Bard · +1.5%`, plain-English `31.8% → 33.3% (+1.5%)` Quick Calls)**, framed by a live 360° SVG countdown bezel sweeping clockwise during 30-second stage turns.
- **Live Browser QA Caught a Subtle Timer Carry-Over Edge Case:** Testing `⚔️ Spar vs AI` → `▶ Pro G4 Replay` live in the browser caught that an active Spar shot clock carried over into manual replay inspection (`⏱ 8s · Pause` instead of resetting to idle `▶ Start 30s`). Fixing `forkAuditAtStep()`, `loadSelectedReplay()`, and reset handlers ensured clean timer isolation across every workflow (`49/49 pytest` green, `0` console errors, `0` failed HTTP requests).

![FearlessLens Coach Dial (Crimson BAN) — 6 concentric rings, 360° golden countdown bezel, #1 Rakan bullseye & 30 greyed outer-ring Fearless locks](docs/images/coach_dial_ban.png)

![FearlessLens Coach Dial (Emerald PICK) — #1 Bard (+1.5%) center bullseye, plain-English Win% projections & 47 outer-ring unavailable champions](docs/images/coach_dial_pick.png)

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
- `tests/test_engine.py` — 49 automated backend/API/ML/calibration/ranking/stage-wall/role-integrity/security/telemetry/AI-coach/notebook regression tests verified across PyCharm, JetBrains Air & Codex.
- `notebooks/fearless_macro_research.ipynb` — Reproducible quantitative research notebook for PyCharm Scientific / JetBrains DataSpell (zero raw GRID data committed).
- `docs/submission-audit.md` & `docs/codex-coach-audit.md` — Independent multi-model Red-Team & Coach/Judge peer-review audit reports.
- `docs/images/` — Unedited screenshots from PyCharm 2026.3, JetBrains Air / Junie, and the live FearlessLens UI.
