# FearlessLens submission audit

Audit scope: backend request and judge-gate paths, frontend interpolation/accessibility/print/responsive behavior, Docker/Render configuration, and repository data hygiene. No files under `data/` were edited.

### Critical

- No Critical findings identified in the reviewed paths.

### High

- **Judge credential was committed in the Render Blueprint.** `render.yaml:14-15` now declares `FEARLESS_JUDGE_CODE` as a dashboard-managed secret (`sync: false`) instead of embedding a value. The former value remains in Git history at commit `362b125`; rotate the deployed judge code before submission. This audit does not rewrite shared repository history.
- **Hosted deployments failed open when the judge code was unset.** `backend/app.py:40-53, 90-108, 169-182` now detects Render, returns `503` when hosted access is unconfigured, and returns only `{"status":"ok"}` from health when the judge secret is configured. Local development without the secret remains ungated by design.
- **Judge cookies were not marked Secure behind TLS termination.** `backend/app.py:112-134` now honors the HTTPS request scheme or `X-Forwarded-Proto`, and sets `HttpOnly`, `SameSite=Lax`, and `Secure` as appropriate. Login/header comparisons use fixed-length hashed comparisons; the redirect target is constant `/`, and the form code is bounded to 128 characters.
- **GRID metadata could escape the temporary download root, and partial feed downloads were accepted.** `backend/cloud_bootstrap.py:26-40, 57-91` validates every metadata/feed path against the temporary root and aborts before ETL/training if any listed feed fails or the list is empty.
- **Feed-derived text could be interpreted as HTML in frontend templates.** Dynamic team/player/champion/event/role/coach-note/error text is escaped at template sinks in `frontend/app.js:46-52, 104-125, 349-368, 660-715, 771-823, 891-897, 988-1057, 1137-1210, 1230-1317, 1425-1608`. Avatar fallbacks now travel through a data attribute and are inserted with `textContent` (`frontend/app.js:113-120`); inline image error handlers no longer interpolate feed data.

### Medium

- **Draft API inputs were insufficiently bounded and accepted semantically invalid state.** `backend/app.py:149-167, 207-217, 220-261, 264-280` bounds body/path/query values, validates teams/champions/roles, rejects same-team matchups and repeated current-draft champions, returns 404 for unknown teams/series, and preserves intentionally partial snapshots. Supplied player identity is ignored when the server binds picks to the roster (`backend/app.py:236-246`).
- **Concurrent cold requests could load duplicate engine instances.** `backend/app.py:136-146` now uses a double-checked initialization lock.
- **Zero-game patch results could break the Scouting view.** The server retains bounded numeric patch syntax while permitting a valid but unmatched patch; the view defaults missing `G3+` values to zero (`backend/app.py:207-217`, `frontend/app.js:972-984`). Regression coverage confirms zero sample size and rates remain finite.
- **Rapid repeated draft actions/demo clicks could race.** `frontend/app.js:83, 912-939` serializes draft actions, rejects unavailable/unknown champions and invalid roles before mutating history, and `frontend/app.js:1654-1703` disables the demo control during its load/fork. Demo loading temporarily uses the audit payload without replacing the user's selected audit state.
- **The Brief could print dark-theme text on white paper, and the audit table could force page-wide overflow.** `frontend/styles.css:728-784` supplies print-specific contrast and page-break rules plus a horizontally scrollable audit-table wrapper.
- **Keyboard focus and small-screen navigation were incomplete.** `frontend/index.html:36-42, 48, 267, 272, 353, 366` adds tab/tabpanel relationships; `frontend/app.js:1390-1400, 1786-1804` supports arrow/Home/End navigation; `frontend/styles.css:728-763` adds visible focus and narrow-width layout adjustments. Champion picker tiles are keyboard-operable (`frontend/app.js:891-909`). Native `<dialog>` behavior continues to provide Escape handling and focus management (`frontend/index.html:372-378`, `frontend/app.js:131-166`).
- **Draft Playbook imports could restore duplicate actions or same-team scenarios.** `frontend/app.js:248-300` now rejects same-team snapshots, repeated draft champions, and picks that conflict with prior-game lockouts before rendering/loading.

### Low

- No additional Low findings identified. Residual manual checks are listed below rather than treated as verified defects.

### Repository and deployment evidence

- `.gitignore:1-19` excludes the `data/` tree, GRID feed extensions, and `.env.*` files (except an optional `.env.example`). `.dockerignore:1-17` excludes `data/`, raw feed extensions, local environments, and repository metadata from the Docker build context.
- `Dockerfile:8-17` copies only `backend/` before the optional ephemeral build and copies `frontend/`/docs afterwards. `backend/cloud_bootstrap.py:93-107` removes temporary raw downloads. The generated `data/derived/lol_games_parsed.json` and model are intentionally created inside the image because the application uses the derived dataset at runtime; they are not added to the build context or Git index, and configured `/api/health` does not return their contents.
- `render.yaml:6, 11-15` enables auto-deploy and requires the judge credential to be supplied outside the repository.
- `git ls-files -- data` and `git status --short -- data` returned no entries. `git check-ignore -v data\derived\draft_model.json` confirmed the repository ignore rule.

### Verification and limitations

- Regression suite: `..\.venv\Scripts\python.exe -m pytest -v` — **23 passed** (one existing Starlette/httpx deprecation warning).
- `git diff --check` — passed after the final documentation edit (Git emitted only LF-to-CRLF advisory messages).
- No browser/JavaScript runtime was installed, so interactive XSS payload rendering and actual 1280×720 / narrow viewport or print-preview measurements could not be exercised. CSS/DOM changes were statically reviewed; run those checks in a browser before judging if available.
- Rotate the previously committed judge credential before deployment; `sync: false` prevents future Blueprint disclosure but does not erase Git history.