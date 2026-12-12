# FearlessLens | Coach and judge audit

**13 December 2026 · Category 2 · Local build**

**Stage verdict.** With 30 champions locked, should LYON ban Rakan or Neeko against Cloud9? Start there. The coach can inspect the player's record, compare both drafts and rehearse the final four decisions.

## Independent scores

| Criterion | Before / 10 | After / 10 | Basis |
|---|---:|---:|---|
| Technological implementation | 8 | 9 | Role integrity, pick-order evidence and chronological validation of complete drafts |
| Design | 7 | 9 | Laptop controls fit and both charts adapt to the viewport |
| Potential impact | 7 | 9 | Rehearsal now preserves the coach's decision. Team adoption is untested |
| Quality of the idea | 9 | 9 | Fearless pool pressure connects scouting, rehearsal and replay |
| Presentation and compliance | 7 | 8 | MIT, GRID terms, printable evidence and JetBrains story present. Public visibility, hosted access and final video unverified |

## Defects fixed

No P0 reproduced. Five P1 findings affected decisions or evidence.

- **Role collision.** Filtering MID after Ryze assigned Anivia to the same player. Cards commit the scored role. Both draft endpoints reject duplicates and reserve explicit roles.
- **Turn ownership.** AI turns left 113 cards clickable. After sparring, a Step 18 fork advanced automatically. The picker waits for AI, audit forks pause automation and sidebar demos work from other tabs.
- **Wrong population.** Red-only LYON showed zero Blue starts instead of 19 Red starts. The map follows filters. Scouting and AI count openers by pick order, including C9's 31 first selections in 44 Red-side games in 2026.
- **Misleading evidence.** The brief now reports measured starts and actual sample periods. The UI separates projections from outcomes and removes an unsupported bootstrap p-value.
- **Clipping.** At 1080 px the center column shrank to 144 px and validation tables overlapped. Responsive stacking keeps controls and evidence accessible.

## Three visual upgrades

1. **War Room.** Team, action and evidence sit together. New turns return to the best-ranked cards. The spar counts down to a visible grade.
2. **Draft Audit.** The chart opens on the biggest swing. Click or use arrow keys to inspect and fork before a step. Invalid replay histories disable affected forks.
3. **Tactical map.** The laptop plot grew from 280 to 477 CSS pixels. Distinct paths, endpoints and selectable kill and death layers separate overlapping events. Plot counts and full-filter rates have separate labels.

## Verification

- Headless Edge at 1440×900, 1280×720 and 900×800. All five tabs, draft controls, three tools, four bans into picks, four human moves to grade A, both fork routes, patch 16.17, profiles and ML evidence passed. Automated runs cannot establish first-time reading speed. The final ML card cleared the dock by at least 70 px. C9–LYON printed on one A4 or Letter page in either team order.
- 37 baseline tests and 43 final tests passed. All 3,394 full and partial prediction comparisons matched. No GRID files tracked.
- Local HTTP p95 over 40 warm calls per case was 6.0 ms for a G4 ban, 21.1 ms for a pick and 19.5 ms for AI. One AI request took 56.2 ms. Audit, dossier and brief p95 stayed below 19 ms.

## Demo cuts · 2:45 total

1. **0:00–0:40** Explain the 30 lockouts and show Vulcan's Rakan record. Ask which ban to use.
2. **0:40–1:45** Play LYON's four turns against C9. Pause on the grade and explain the projected difference between branches in percentage points.
3. **1:45–2:45** Isolate one C9 jungle start, open the recent G4 audit and fork the Trundle swing. Close in PyCharm with the 387-game holdout and one regression test where human review caught an AI mistake.
