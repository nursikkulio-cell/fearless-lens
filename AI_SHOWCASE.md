# AI-Powered Workflow Story — Building FearlessLens with PyCharm 2026.3, JetBrains Air & Junie

> Submission for the **Best AI-Powered Workflow Story ($1,000 Bonus Prize)** — *Cloud9 x JetBrains: Sky's The Limit Hackathon 2026*.

## The Challenge: Solo Data Analyst Shipping a Full-Stack Esports Coaching Platform

As a solo builder whose day job is retail analytics (Python, SQL, Power BI) rather than full-time web engineering, my goal was to build a production-grade **League of Legends Macro Scouting & Hard Fearless Draft War Room** grounded in all **1,697 valid pro games** from the official 2025–2026 GRID starter dataset.

Shipping that end-to-end as one person required spanning four disciplines simultaneously:
1. High-throughput `zstandard` streaming ETL (`745` compressed `.jsonl.zst` series -> 62 seconds multi-core parse, zero uncompressed raw files on disk).
2. Leak-free chronological walk-forward ML validation (`64.9%` out-of-sample 2026 accuracy vs `61.5%` Elo-only baseline across `387` matches).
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

## Key Takeaways: Why JetBrains Air + Junie Worked So Well

| Bottleneck | How PyCharm + Air + Junie Solved It |
|---|---|
| **Cross-stack wiring** (Python FastAPI -> Vanilla JS DOM -> CSS -> pytest) | Junie edited all 6 files atomically with matching JSON schemas and CSS selectors on the first try. |
| **Test discipline under time pressure** | Junie immediately generated unit + API tests (`test_champion_profile_api` and `test_partial_draft_five_slot_padding`) and verified `7/7` green before finishing. |
| **Honest verification boundaries** | Instead of claiming JS was verified without Node, Junie surfaced the gap explicitly so I ran live browser checks and caught the missing portrait avatar before shipping. |
| **Clean VCS & license hygiene** | PyCharm's `.idea/.gitignore` kept local `workspace.xml` untracked while preserving clean project metadata (`.idea/modules.xml`, `.idea/misc.xml`, `.idea/fearless-lens.iml`, `.idea/vcs.xml`), and our strict `.gitignore` kept all proprietary GRID files completely out of git history. |

## Supporting Artifacts in This Repository
- `.idea/` — PyCharm 2026.3 project configuration (`fearless-lens.iml`, `modules.xml`, `misc.xml`, `vcs.xml`, `inspectionProfiles/`).
- `tests/test_engine.py` — 7 automated backend/API/ML regression tests verified inside PyCharm & Junie.
- `docs/images/` — Unedited screenshots from PyCharm 2026.3, JetBrains Air / Junie, and the live FearlessLens UI.
