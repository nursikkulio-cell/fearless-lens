# FearlessLens — LoL Macro Scouting & Fearless Draft War Room

**Built for the Cloud9 x JetBrains: Sky's The Limit Hackathon 2026 — Category 2 (League of Legends Macro Scouting & Draft Management).**

FearlessLens replaces ad-hoc scouting spreadsheets with an interactive, data-backed coaching platform built on official 2025–2026 GRID pro match feeds (LCK, LEC, LTA, LCS — 1,697 valid pro games, 99.1% Hard Fearless series).

## Key Capabilities

1. **Concentric Bullseye `Coach Dial` (Default 30-Second Stage Screen — All 156 Champions, Zero Scroll)**
   - Designed around the principle *"a watch must read like a watch"*: fits **all 156 League of Legends champions on a single viewport (`1440×900`, `1280×720`, and `900×800`) with zero scrolling and zero overlapping portraits** across 6 concentric precision-spaced rings (`1 + 8 + 18 + 29 + 42 + 58`).
   - **Instant Center-Out Visual Hierarchy:** the `#1` ML recommendation occupies the center bullseye (`Rakan · BAN 99` in **Crimson BAN** mode; `Bard · +1.5%` in **Emerald PICK** mode), next-best options radiate outward (`#2`–`#12`), and all Fearless-locked (`G1`–`G3`), banned (`×`), and picked (`•`) champions automatically recess into the desaturated outer graveyard ring.
   - **360° Watch-Bezel 30-Second Countdown & Plain-English Decision Calls:** integrated outer SVG countdown sweep around the dial bezel, 1-click **`ALL (156) | TOP | JGL | MID | BOT | SUP`** enlarged role zoom, 1-click **`◎ Bullseye Dial` / `▦ 5-Role Grid`** view switch, inline team selectors (`⚔️ Spar vs AI` on any custom matchup + `▶ Pro G4 Replay`), **`QUICK CALLS`** showing plain-English win-probability projections (`31.8% → 33.3% (+1.5%)`), and a shared floating glass inspection card with global pro WR (`n=`) and roster player mastery (`8W-5L · 61.5% WR · n=13`).

2. **Interactive Hard Fearless Draft War Room (BO3 / BO5)**
   - Authentic 20-step competitive pick/ban sequence with automatic **Hard Fearless Lockout** across Games 1–5 AND full **Season 2026 First Selection (`First Pick: Blue / Red`)** support (covering all 240 Red-first-pick pro games in the 2026 GRID dataset).
   - **Live Calibrated ML Win-Rate Predictor** with transparent factor attribution (Team & Player Elo, Blue Side, Macro Dominance, Player Comfort, Patch Meta, Synergy/Counter, Fearless Depth).
   - **Real-Time AI Pick & Ban Recommendations** backed by counterfactual win-rate delta (`+Δ pp`), player mastery records, flex value, **Team Comp Balance** bonuses/penalties (`AP/AD split`, `Frontline`, `Engage`, `Waveclear`, `Scaling`), synergy/counter tags, and one-click **`ⓘ`** Champion Profile inspection right from each card.
   - **Manual Fearless Lockout Quick-Editor:** type-ahead search (`+ Lock`) and per-chip removal (`×`) in the Series Fearless Lockout Tray so coaches can enter or edit prior-game lockouts in seconds during live BO3/BO5 stage prep.
   - **Live Team Comp Balance Widgets:** per-side AP/AD bar, archetype badge, and instant coach comp warnings (*Heavy AD*, *No Frontline*, *Low Hard Engage*).
   - **Flex Role Swap on Pick Cards:** reassign or swap roles (`TOP/JGL/MID/BOT/SUP`) on any drafted champion to resolve flex-pick ambiguity—immediately rebinding roster players and recalculating ML Win Probability, Player Comfort, and Pool-Pinch Radar.
   - **Draft Playbook & Draft Tree Comparator (`Branch A vs Branch B`):** save BO3/BO5 draft branches, coach notes, and Fearless lockouts locally (`localStorage`) with one-click **Load / Delete**, **Export / Import JSON**, and side-by-side **Branch A vs Branch B** comparison (Win% EV delta, Comp Balance scores, factor breakdown, unique picks diff, plus one-click **`Compare Demo Branches`**).
   - **Fearless Pool-Pinch Radar:** detects enemy and ally roles collapsing in Games 3–5 when proven comfort pools drop to ≤1–2 champions.
   - **Live Stage Simulator (`⚔️ Spar G4 vs C9 AI` + `⏱ 30s Stage Shot Clock` + `Coach Draft Grade`):** one-click 60-second Game 4 sparring challenge (`POST /api/draft/ai-move`) letting any coach, judge, or booth fan play out the final 4 clutch Fearless turns against Cloud9's GRID-trained AI Coach and receive an instant **`S / A / B / C` Coach Draft Grade** benchmarked directly against the actual LCS Split 3 Game 4 pro draft.
   - **Dota 2–Inspired `Stage Wall (All 156)` Live Model Heatmap:** full-width single-screen 5-role board (`TOP · JGL · MID · BOT · SUP`) fitting **all 156 LoL champions on one viewport (`1440×900` & `1280×720`) with ZERO scrolling**—Fearless-locked (`G1–G3`), banned (`×`), and picked (`•`) champions visibly grey out in place while our ML model illuminates the highest-EV picks (`+2.7%`) and Pinch Bans (`🔥`) via luminance tiers, with an instant floating glass hover card showing global WR (`n=`) and roster player mastery (`4W-1L · 80% WR · n=5`) for every champion.
   - **Zero-Ambiguity Turn Banner & AI-Sorted Champion Grid (`Sort: Best Fit (AI)`):** color-coded **`🚫 BAN PHASE`** (crimson) vs **`✅ PICK PHASE`** (blue/red) banners with hover action overlays, `Available Only` Fearless filtering (default ON), `Art` (`16:10` Splash) / `Compact` (with WR micro-labels + shared hover card) switcher, and live model ranking (`candidate_rankings`) sorting all available champions best → worst with exact **`+Δ%`** win-chance or **`🔥 PINCH` / `BAN 99`** threat badges directly on every card.
   - **Pro BO5 Series Replay Loader:** jump straight into real 2026 BO5 decider games (e.g., LCS Split 3) with prior-game picks pre-locked.

3. **Post-Series Draft Audit & Counterfactual Fork**
   - Step-by-step **20-Turn Win-Probability Swing Chart** across every game of a real BO3/BO5 series.
   - Highlights the single **Biggest Draft Turning Point** (`+Δ pp`) and Fearless pool squeeze entering Games 3–5.
   - One-click **Fork from Step N** loads that exact series state (prior Fearless lockouts + draft steps `1..N-1`) straight into the War Room to test *"What if we drafted differently?"*.

4. **Automated Macro Scouting & Summoner's Rift Tactical Map**
   - Filter by Team, Season (2025 / 2026 / All), Side (Blue / Red), and exact **Patch** (`16.17`, `16.15`, `15.17`, etc., sorted newest-first) with explicit sample sizes (`n`).
   - **Coordinate-Based Jungler Pathing (1:30–5:30):** plots real GRID `(x, y)` opening clears over the official Summoner's Rift minimap split by Top-Start vs Bot-Start on Blue & Red side, plus 3:30–4:30 sector presence and 0–14 min early kill heatmaps.
   - **Tier-1 Pro Macro Identity:** samples player positions in 15-second buckets to compare jungle proximity, support roaming, early lane swaps, and presence before dragon and grub contests. The closest complete gold snapshot within one minute of 15:00 supplies team, lane, and player gold differences; lead conversion and comeback rates use a 1,000-gold threshold. These are scouting summaries, not inputs from the current game to the pre-draft predictor.
   - **Objective & Lane Pressure Fingerprint:** Void Grubs vs First Dragon priority, Top vs Bot Scuttle control, Top/Mid/Bot turret plate share, and Fearless Game 1 / Game 2 / Game 3+ win-rate splits.
   - **Starting Roster Champion Pools:** auto-detected 5-role assignments with Games, W-L, WR%, Blind-Pick %, KDA, Signature badges, and Fearless risk flags.
   - **Recent Match History & Draft Drill-Down:** latest 15 filtered matches with date, patch, event, opponent, side, score/duration, clickable 5-champ drafts, and one-click **`Audit Draft ↗`** jumping straight to that exact game in Draft Audit & Replay.

5. **One-Click "How to Win" Coach Match Brief**
   - Head-to-head history, **Side-by-Side Macro Comparison Mirror Bars**, quantified win conditions (Macro Objective, Jungle Pathing, Fearless Pinch Target), Phase 1 priority ban script, signature power picks, and printable 1-page coach sheet.

6. **Champion Matchup & Synergy Explorer** *(Built with JetBrains Air & Junie inside PyCharm 2026.3)*
   - Click any champion in Scouting tables or Draft Tendency cards to open a dark-theme profile modal with global pro WR, Blue vs Red splits, primary/flex roles, top pro players, best allied synergies (`n>=4`), and hardest counters (`n>=4`) with interactive drill-down.

## Built with JetBrains Tools

This project was developed, tested, and extended using **PyCharm 2026.3.0.2**, **JetBrains Air**, and **Junie** (JetBrains AI Ultimate), independently peer-reviewed via multi-model council audits ([docs/submission-audit.md](docs/submission-audit.md) & [docs/codex-coach-audit.md](docs/codex-coach-audit.md)), plus a reproducible Jupyter research notebook ([notebooks/fearless_macro_research.ipynb](notebooks/fearless_macro_research.ipynb)) ready for **PyCharm Scientific / DataSpell**. See **[AI_SHOWCASE.md](AI_SHOWCASE.md)** for the full 16-sprint AI-Powered Workflow Story and verification walkthrough (`49/49 pytest`, `18.44 ms` p95 API latency).

![FearlessLens Coach Dial — Crimson BAN Mode with 360° Countdown Bezel, #1 Rakan Bullseye & 30 Outer-Ring Fearless Lockouts](docs/images/coach_dial_ban.png)

![FearlessLens Coach Dial — Emerald PICK Mode with #1 Bard (+1.5%), Plain-English Win% Quick Calls & 47 Outer-Ring Unavailable Champions](docs/images/coach_dial_pick.png)

![FearlessLens Stage Wall (All 156) — Single-Screen 5-Role Model Heatmap & Glass Inspection Card](docs/images/stage_wall_156.png)

![FearlessLens 30-Second Stage Cockpit — PICK Phase Banner & AI-Ranked 16:10 Splash Grid](docs/images/visionos_glass_redesign.png)

![FearlessLens 60-Second Spar G4 vs Cloud9 AI Coach Draft Grade (20/20)](docs/images/coach_draft_grade.png)

![FearlessLens Tier-1 GRID 10-Player Telemetry & Enlarged Summoner's Rift Tactical Map](docs/images/tactical_map_v2.png)

![FearlessLens Walk-Forward ML Validation, Calibration Curve & 95% Bootstrap CI](docs/images/ml_calibration_validation.png)

![FearlessLens Post-Series Draft Audit](docs/images/draft_audit_v2.png)

## Walk-Forward ML Validation & Statistical Significance (Zero Leakage)

Evaluated chronologically on the final 25% of valid pro matches (**387 out-of-sample 2026 games**, Feb–Oct 2026), computing every feature strictly from prior games:

| Model | Accuracy | Brier Score ↓ | Log Loss ↓ | ROC-AUC ↑ |
|---|---:|---:|---:|---:|
| **FearlessLens Full Macro + Draft (12 feats)** | **65.9%** | **0.2199** | **0.6342** | **0.6868** |
| Draft + Comfort Only (9 feats) | 64.6% | 0.2228 | 0.6410 | 0.6772 |
| HistGradientBoosting (depth=3) | 61.8% | 0.2251 | 0.6432 | 0.6739 |
| Team + Player Elo Baseline | 61.5% | 0.2272 | 0.6499 | 0.6681 |

- **95% Paired Bootstrap CI vs Elo Baseline (`2,000` resamples, `n=387`):** **`+4.4 pp`** accuracy lift (`95% CI [+1.3, +7.5]`, beats Elo in **`99.7%`** of resamples); **`+0.0073`** Brier improvement (`95% CI [+0.0015, +0.0130]`, beats Elo in **`99.3%`** of resamples); **Expected Calibration Error (`ECE`) = `4.9%`** across 5 equal-frequency quintiles (`n=77–78`/bin).
- **Hard Fearless Series-Depth Validation:** Our largest out-of-sample edge over Elo occurs in deep Fearless games (**Game 3–5, `n=105`: `64.8%` vs `59.0%` Elo, `+5.7 pp`**, Brier `0.2216` vs `0.2330`), alongside Game 1 (`n=152`: `63.8%` vs `58.6%`, `+5.3 pp`) and Game 2 (`n=130`: `69.2%` vs `66.9%`, `+2.3 pp`).

## Quickstart & GRID Data Terms Compliance

> **GRID Data Governance (Sky's The Limit Hackathon 2026):** All statistical and machine-learning modeling uses exclusively the official approved [`stl-hackathon-2026-grid-starter`](https://github.com/cloud9esports/stl-hackathon-2026-grid-starter) dataset under Cloud9 × GRID hackathon terms. Proprietary GRID files are **never** committed to this repository (loaded locally via `STL_DATA_DIR` or ephemerally during cloud Docker builds and immediately purged after ETL). Any production deployment beyond the hackathon would require a standard commercial GRID data agreement.

```bash
# 1. Clone GRID data sibling folder (sparse LoL + meta only, ~360 MB)
git clone --filter=blob:none --sparse https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git ../stl-hackathon-2026-grid-starter
cd ../stl-hackathon-2026-grid-starter && git sparse-checkout set lol meta && cd ../fearless-lens

# 2. Install dependencies
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Stream-parse GRID feeds & train chronological ML model (writes to gitignored data/derived/)
python -m backend.etl
python -m backend.ml_model

# 4. Run tests & start web app
pytest -v
python -m backend.app
# Open http://127.0.0.1:8000
```

## Disclaimer & License

Code is released under the [MIT License](LICENSE). Match data is provided by GRID for the Sky's The Limit 2026 Hackathon. League of Legends is a trademark of Riot Games, Inc. This project is not endorsed by Riot Games.
