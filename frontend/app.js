/* FearlessLens — Interactive Frontend Application */

const DDRAGON_VER = "16.23.1";
const CHAMP_KEY_MAP = {
  "Wukong": "MonkeyKing",
  "K'Sante": "KSante",
  "Kai'Sa": "Kaisa",
  "Kha'Zix": "Khazix",
  "Cho'Gath": "Chogath",
  "Vel'Koz": "Velkoz",
  "Rek'Sai": "RekSai",
  "Bel'Veth": "Belveth",
  "Kog'Maw": "KogMaw",
  "LeBlanc": "Leblanc",
  "Dr. Mundo": "DrMundo",
  "Renata Glasc": "Renata",
  "Nunu & Willump": "Nunu",
  "Jarvan IV": "JarvanIV",
  "Lee Sin": "LeeSin",
  "Xin Zhao": "XinZhao",
  "Twisted Fate": "TwistedFate",
  "Tahm Kench": "TahmKench",
  "Aurelion Sol": "AurelionSol",
  "Miss Fortune": "MissFortune",
  "Master Yi": "MasterYi",
};

function champImgUrl(name) {
  if (!name) return "";
  const key = CHAMP_KEY_MAP[name] || name.replace(/[^A-Za-z0-9]/g, "");
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/champion/${key}.png`;
}

function champSplashUrl(name) {
  if (!name) return "";
  const key = CHAMP_KEY_MAP[name] || name.replace(/[^A-Za-z0-9]/g, "");
  return `https://ddragon.leagueoflegends.com/cdn/img/champion/splash/${key}_0.jpg`;
}

function champInitials(name) {
  if (!name) return "?";
  const parts = name.split(/[\s']+/).filter(Boolean);
  return parts.length >= 2 ? (parts[0][0] + parts[1][0]).toUpperCase() : name.slice(0, 2).toUpperCase();
}

function renderAvatarHtml(name, cls = "champ-avatar") {
  if (!name) return `<div class="${cls}">—</div>`;
  const url = champImgUrl(name);
  const ini = champInitials(name);
  return `<div class="${cls}"><img src="${url}" alt="${escapeHtml(name)}" data-fallback="${escapeHtml(ini)}" /></div>`;
}

const state = {
  bootstrap: null,
  blueTeamId: "47351",
  redTeamId: "",
  gameNumber: 1,
  firstPickSide: "blue",
  sparMode: "manual",
  stageClockEnabled: false,
  aiCoachLog: [],
  comparedScenarioIds: [],
  // Per-game history: { 1: [...champs], 2: [...champs], ... }
  seriesLockedByGame: {},
  // Current game draft actions stack: [{step, side, action, champion, role}]
  history: [],
  lastEval: null,
  champRoleFilter: "ALL",
  champSearch: "",
  availableOnly: true,
  pickerView: "art",
  wallSortByModel: false,
  dialRole: "ALL",
  champSort: "ai",
  proBenchmark: null,
  // Scouting tab state
  scoutTeamId: "",
  scoutSeason: "2026",
  scoutSide: "all",
  scoutPatch: "all",
  scoutDossier: null,
  mapMode: "jungle-blue",
  // Audit tab state
  auditSeriesId: "",
  auditData: null,
  auditGameIdx: 0,
};

let scoutRequest = 0;
let auditRequest = 0;
let draftEvalRequest = 0;
let briefRequest = 0;
let draftActionPending = false;
let lastBlueWinPct = null;
let lastDraftRender = null;
let aiTurnToken = 0;
let aiTurnTimer = null;
let aiMoveController = null;
let stageClockTimer = null;
let stageClockEndAt = 0;
let pausedShot = null;
let aiTurnPaused = false;
let demoLoadToken = 0;
let replayLoadToken = 0;
let compareRequest = 0;
const PLAYBOOK_STORAGE_KEY = "fearlessLens.scenarios.v1";

// Preload official Summoner's Rift minimap from Riot Data Dragon
const riftMapImg = new Image();
riftMapImg.crossOrigin = "anonymous";
let riftMapReady = false;
riftMapImg.onload = () => {
  riftMapReady = true;
  if (state.scoutDossier) drawRiftMap();
};
riftMapImg.src = `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/map/map11.png`;

async function apiGet(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function safePercent(value) {
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, Math.min(100, number)) : 0;
}

document.addEventListener("error", (event) => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement)) return;
  if (image.dataset.portrait && image.dataset.portraitTried !== "true") {
    image.dataset.portraitTried = "true";
    image.src = image.dataset.portrait;
    return;
  }
  if (!image.dataset.fallback) return;
  const fallback = image.dataset.fallback;
  const parent = image.parentElement;
  image.remove();
  if (parent) parent.textContent = fallback;
}, true);

function championLink(name) {
  return `<button type="button" class="champion-link" data-profile-champion="${escapeHtml(name)}">${escapeHtml(name)}</button>`;
}

let profileRequest = 0;
async function openChampionProfile(name) {
  const dialog = document.getElementById("championProfileDialog");
  const title = document.getElementById("championProfileTitle");
  const content = document.getElementById("championProfileContent");
  const request = ++profileRequest;
  title.textContent = name;
  content.innerHTML = `<p class="muted">Loading champion profile…</p>`;
  if (!dialog.open) dialog.showModal();
  try {
    const p = await apiGet(`/api/champion/${encodeURIComponent(name)}/profile`);
    if (request !== profileRequest || !dialog.open) return;
    title.innerHTML = `<span style="display:inline-flex;align-items:center;gap:10px;">${renderAvatarHtml(p.name || name)}<span>${escapeHtml(p.name || name)}</span></span>`;
    const record = (x) => x && x.games != null ? `${escapeHtml(x.wins ?? "—")} wins / ${escapeHtml(x.games)} games · ${escapeHtml(x.win_rate ?? "—")}% WR` : "No data";
    const list = (items, label) => Array.isArray(items) && items.length
      ? items.map((x) => `<div class="profile-row"><span>${label(x)}</span><span>${record(x)}</span></div>`).join("")
      : `<p class="muted">No data</p>`;
    const roles = Array.isArray(p.flex_roles) ? p.flex_roles.join(", ") : p.flex_roles;
    content.innerHTML = `
      <div class="profile-summary">
        <div><span class="muted">Overall</span><strong>${record(p)}</strong></div>
        <div><span class="muted">Primary role</span><strong>${escapeHtml(p.primary_role || "—")}</strong></div>
        <div><span class="muted">Flex roles</span><strong>${escapeHtml(roles || "—")}</strong></div>
      </div>
      <div class="profile-grid">
        <section class="tend-box"><h4>Side splits</h4><div class="profile-row"><span>Blue</span><span>${record(p.sides?.blue)}</span></div><div class="profile-row"><span>Red</span><span>${record(p.sides?.red)}</span></div></section>
        <section class="tend-box"><h4>Top players</h4>${list(p.top_players, (x) => escapeHtml(x.player_name))}</section>
        <section class="tend-box"><h4>Synergies</h4>${list(p.synergies, (x) => championLink(x.champion))}</section>
        <section class="tend-box"><h4>Counters</h4><p class="muted">Opponent win rate against ${escapeHtml(p.name || name)}</p>${list(p.counters, (x) => championLink(x.champion))}</section>
      </div>`;
  } catch (error) {
    if (request === profileRequest && dialog.open) content.innerHTML = `<p class="profile-error">Unable to load champion profile. Please try again.</p>`;
  }
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("[data-profile-champion]");
  if (link) openChampionProfile(link.dataset.profileChampion);
});
document.getElementById("championProfileClose").addEventListener("click", () => document.getElementById("championProfileDialog").close());
document.getElementById("championProfileDialog").addEventListener("close", () => { profileRequest++; });

async function apiPost(path, body, signal) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

function getCurrentDraftCollections(history = state.history) {
  const blueBans = [];
  const redBans = [];
  const bluePicks = [];
  const redPicks = [];
  for (const item of history) {
    if (item.action === "ban") {
      if (item.side === "blue") blueBans.push(item.champion);
      else redBans.push(item.champion);
    } else {
      const entry = { champion: item.champion, role: item.role || "" };
      if (item.side === "blue") bluePicks.push(entry);
      else redPicks.push(entry);
    }
  }
  return { blueBans, redBans, bluePicks, redPicks };
}

function getAllFearlessLocked(gameNumber = state.gameNumber, seriesLockedByGame = state.seriesLockedByGame) {
  const locked = [];
  for (const [gnum, champs] of Object.entries(seriesLockedByGame)) {
    if (Number(gnum) < gameNumber) {
      for (const champion of champs) {
        if (!locked.includes(champion)) locked.push(champion);
      }
    }
  }
  return locked;
}

function buildDraftPayload(snapshot = null) {
  const draft = snapshot || state;
  const { blueBans, redBans, bluePicks, redPicks } = getCurrentDraftCollections(draft.history);
  return {
    blue_team_id: draft.blueTeamId,
    red_team_id: draft.redTeamId,
    first_pick_side: draft.firstPickSide || "blue",
    game_number: draft.gameNumber,
    fearless_locked: getAllFearlessLocked(draft.gameNumber, draft.seriesLockedByGame),
    blue_bans: blueBans,
    red_bans: redBans,
    blue_picks: bluePicks,
    red_picks: redPicks,
    step_index: draft.history.length,
  };
}

function cancelDraftAutomation({ pauseAi = false } = {}) {
  aiTurnToken++;
  if (aiTurnTimer !== null) clearTimeout(aiTurnTimer);
  aiTurnTimer = null;
  if (stageClockTimer !== null) clearInterval(stageClockTimer);
  stageClockTimer = null;
  stageClockEndAt = 0;
  if (aiMoveController) aiMoveController.abort();
  aiMoveController = null;
  updateStageClockBadge(null);
  if (pauseAi) aiTurnPaused = true;
}

function isAiTurn(side) {
  return (state.sparMode === "coach-blue" && side === "red") ||
    (state.sparMode === "coach-red" && side === "blue");
}

function updateStageOptionsHint() {
  const hint = document.getElementById("stageOptionsHint");
  if (!hint) return;
  hint.textContent = [
    state.firstPickSide === "red" && "Red 1st",
    state.sparMode !== "manual" && "AI Spar",
    state.stageClockEnabled && "30s",
  ].filter(Boolean).join(" · ");
}

function updateSparControls() {
  updateStageOptionsHint();
  document.querySelectorAll("#sparModePills .pill").forEach((button) => {
    const active = button.dataset.sparmode === state.sparMode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  for (const clockButton of document.querySelectorAll("#stageClockToggle, #wallClock")) {
    clockButton.classList.toggle("active", state.stageClockEnabled);
    clockButton.setAttribute("aria-pressed", String(state.stageClockEnabled));
  }
  const sparring = state.sparMode !== "manual";
  for (const sparBtn of document.querySelectorAll("#wallSparBtn, #sparCurrentBtn")) {
    sparBtn.classList.toggle("active", sparring);
    sparBtn.setAttribute("aria-pressed", String(sparring));
  }
  const wallSparBtn = document.getElementById("wallSparBtn");
  if (wallSparBtn) {
    const oppName = teamById(state.sparMode === "coach-red" ? state.blueTeamId : state.redTeamId)?.name || "AI";
    wallSparBtn.textContent = sparring ? "⚔️ Stop Spar" : "⚔️ Spar vs AI";
    wallSparBtn.title = sparring ? `Stop sparring against ${oppName}` : "Coach Blue against Red with a 30s clock";
  }
  const sparCurrentBtn = document.getElementById("sparCurrentBtn");
  if (sparCurrentBtn) {
    const oppName = teamById(state.sparMode === "coach-red" ? state.blueTeamId : state.redTeamId)?.name || "AI";
    sparCurrentBtn.textContent = sparring ? `⚔️ Sparring vs ${oppName} AI (Stop)` : "⚔️ Spar This Match";
  }
}

function renderAiCoachLog() {
  const log = document.getElementById("aiCoachLog");
  if (!log) return;
  log.innerHTML = state.aiCoachLog.length
    ? `<div class="ai-coach-log-title">Live AI Coach Log</div>${state.aiCoachLog.slice(0, 8).map((entry) => `
        <div class="ai-coach-log-entry">
          <span class="ai-coach-log-side ${entry.side === "red" ? "red" : ""}">${escapeHtml(entry.slot)} · ${escapeHtml(String(entry.side || "").toUpperCase())}</span>
          <span class="ai-coach-log-move">${escapeHtml(entry.team_name)} ${entry.source === "clock" ? "" : "AI "}${escapeHtml(entry.action)} ${escapeHtml(entry.champion)}</span>
          <span class="ai-coach-log-rationale">${escapeHtml(entry.rationale)}</span>
        </div>`).join("")}`
    : "";
}

function appendCoachLog(entry) {
  state.aiCoachLog.unshift(entry);
  state.aiCoachLog = state.aiCoachLog.slice(0, 8);
  renderAiCoachLog();
}

function teamById(tid) {
  return (state.bootstrap?.teams || []).find((t) => t.team_id === tid);
}

function getActiveDraftSequence(firstPickSide = state.firstPickSide) {
  const sequence = firstPickSide === "red"
    ? state.bootstrap?.draft_sequence_red
    : state.bootstrap?.draft_sequence;
  if (sequence) return sequence;
  return (state.bootstrap?.draft_sequence || []).map((turn) => firstPickSide === "red"
    ? {
      ...turn,
      side: turn.side === "blue" ? "red" : "blue",
      slot: `${turn.slot.startsWith("B") ? "R" : "B"}${turn.slot.slice(1)}`,
    }
    : turn);
}

function updateFirstPickControls() {
  document.querySelectorAll("#firstPickPills .pill").forEach((button) => {
    button.classList.toggle("active", button.dataset.firstpick === state.firstPickSide);
  });
  const blueHint = document.getElementById("blueDraftHint");
  const redHint = document.getElementById("redDraftHint");
  if (blueHint) blueHint.textContent = state.firstPickSide === "blue" ? "First Pick (B1)" : "Counter Pick (B5)";
  if (redHint) redHint.textContent = state.firstPickSide === "red" ? "First Pick (R1)" : "Counter Pick (R5)";
  updateStageOptionsHint();
}

function cloneDraftData(value) {
  return JSON.parse(JSON.stringify(value));
}

function setPlaybookStatus(message, isError = false) {
  const status = document.getElementById("playbookStatus");
  if (!status) return;
  status.textContent = message;
  status.className = `muted${isError ? " playbook-error" : ""}`;
}

function normalizeScenario(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const teams = new Set((state.bootstrap?.teams || []).map((team) => String(team.team_id)));
  const champions = new Set((state.bootstrap?.champions || []).map((champion) => champion.name));
  const roles = state.bootstrap?.roles || [];
  if (typeof value.id !== "string" || !value.id.trim() || value.id.length > 120) return null;
  if (typeof value.name !== "string" || !value.name.trim() || value.name.length > 160) return null;
  if (typeof value.notes !== "string" || value.notes.length > 4000) return null;
  const inferredFirstPick = Array.isArray(value.history) && value.history[0]?.side === "red" ? "red" : "blue";
  const firstPickSide = value.firstPickSide == null ? inferredFirstPick : value.firstPickSide;
  if (!["blue", "red"].includes(firstPickSide)) return null;
  if (!teams.has(String(value.blueTeamId)) || !teams.has(String(value.redTeamId))) return null;
  if (String(value.blueTeamId) === String(value.redTeamId)) return null;
  if (!Number.isInteger(value.gameNumber) || value.gameNumber < 1 || value.gameNumber > 5) return null;
  const savedAt = new Date(value.savedAt);
  if (!Number.isFinite(savedAt.getTime())) return null;
  if (!value.seriesLockedByGame || typeof value.seriesLockedByGame !== "object" || Array.isArray(value.seriesLockedByGame)) return null;
  const seriesLockedByGame = {};
  for (const [game, locked] of Object.entries(value.seriesLockedByGame)) {
    if (!/^[1-5]$/.test(game) || !Array.isArray(locked) || locked.length > 10 || !locked.every((champion) => typeof champion === "string" && champions.has(champion))) return null;
    seriesLockedByGame[game] = [...new Set(locked)];
  }
  if (!Array.isArray(value.history) || value.history.length > 20) return null;
  const history = [];
  const sequence = getActiveDraftSequence(firstPickSide);
  for (let index = 0; index < value.history.length; index++) {
    const item = value.history[index];
    const expected = sequence[index];
    if (!item || typeof item !== "object" || !expected || item.side !== expected.side || item.action !== expected.action) return null;
    if (typeof item.champion !== "string" || !champions.has(item.champion)) return null;
    let role = item.role == null ? "" : item.role;
    if (typeof role !== "string" || (role && !roles.includes(role))) return null;
    // Older saves allowed a role filter to assign a second copy of the same role.
    if (role && history.some((pick) => pick.side === item.side && pick.role === role)) role = "";
    if (item.step != null && item.step !== expected.step) return null;
    history.push({ step: expected.step, side: item.side, action: expected.action, champion: item.champion, role });
  }
  const historyChampions = history.map((item) => item.champion);
  if (new Set(historyChampions).size !== historyChampions.length) return null;
  const lockedChampions = new Set(Object.entries(seriesLockedByGame)
    .filter(([game]) => Number(game) < value.gameNumber)
    .flatMap(([, locked]) => locked));
  if (history.some((item) => item.action === "pick" && lockedChampions.has(item.champion))) return null;
  return {
    id: value.id.trim(),
    name: value.name.trim(),
    notes: value.notes,
    savedAt: savedAt.toISOString(),
    blueTeamId: String(value.blueTeamId),
    redTeamId: String(value.redTeamId),
    gameNumber: value.gameNumber,
    firstPickSide,
    seriesLockedByGame,
    history,
  };
}

function readSavedScenarios() {
  try {
    const raw = localStorage.getItem(PLAYBOOK_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      setPlaybookStatus("Saved playbook data is malformed; save a new scenario to replace it.", true);
      return [];
    }
    const scenarios = [];
    const ids = new Set();
    let skipped = 0;
    for (const candidate of parsed) {
      const scenario = normalizeScenario(candidate);
      if (!scenario || ids.has(scenario.id)) {
        skipped++;
        continue;
      }
      ids.add(scenario.id);
      scenarios.push(scenario);
    }
    if (skipped) setPlaybookStatus(`${skipped} invalid or duplicate saved scenario(s) were ignored.`, true);
    return scenarios;
  } catch (error) {
    setPlaybookStatus("Saved playbook data is unavailable or malformed; the current draft is unchanged.", true);
    return [];
  }
}

function writeSavedScenarios(scenarios) {
  try {
    localStorage.setItem(PLAYBOOK_STORAGE_KEY, JSON.stringify(scenarios));
    return true;
  } catch (error) {
    setPlaybookStatus("Unable to save scenarios in this browser's local storage.", true);
    return false;
  }
}

function renderSavedScenarios() {
  const list = document.getElementById("savedScenariosList");
  if (!list) return;
  const scenarios = readSavedScenarios();
  state.comparedScenarioIds = state.comparedScenarioIds.filter((id) => scenarios.some((scenario) => scenario.id === id)).slice(-2);
  if (!scenarios.length) {
    list.innerHTML = `<div class="scenario-empty">No saved scenarios yet. Save the current draft branch to add it to your playbook.</div>`;
    void updateBranchComparison(scenarios);
    return;
  }
  list.innerHTML = scenarios.map((scenario) => {
    const blueName = teamById(scenario.blueTeamId)?.name || "Blue";
    const redName = teamById(scenario.redTeamId)?.name || "Red";
    const lockedCount = Object.values(scenario.seriesLockedByGame).reduce((total, picks) => total + picks.length, 0);
    const savedDate = new Date(scenario.savedAt).toLocaleString();
    const notesPreview = scenario.notes.length > 180 ? `${scenario.notes.slice(0, 180)}…` : scenario.notes;
    const badge = `${blueName} vs ${redName} · G${scenario.gameNumber} · ${scenario.history.length}/20 steps · ${lockedCount} locked`;
    return `
      <article class="scenario-card">
        <div class="scenario-card-head">
          <strong class="scenario-card-name">${escapeHtml(scenario.name)}</strong>
          <span class="scenario-card-badge">${escapeHtml(badge)}</span>
        </div>
        <div class="scenario-card-meta"><span>${escapeHtml(savedDate)}</span></div>
        <p class="scenario-card-notes">${escapeHtml(notesPreview || "No coach notes added.")}</p>
        <div class="scenario-card-actions">
          <button type="button" class="btn btn-ghost btn-sm ${state.comparedScenarioIds.includes(scenario.id) ? "active-compare" : ""}" data-scenario-action="compare" data-scenario-id="${escapeHtml(scenario.id)}">${state.comparedScenarioIds.includes(scenario.id) ? "Comparing ✓" : "Compare"}</button>
          <button type="button" class="btn btn-secondary btn-sm" data-scenario-action="load" data-scenario-id="${escapeHtml(scenario.id)}">Load</button>
          <button type="button" class="btn btn-danger-ghost btn-sm" data-scenario-action="delete" data-scenario-id="${escapeHtml(scenario.id)}">Delete</button>
        </div>
      </article>`;
  }).join("");
  void updateBranchComparison(scenarios);
}

function formatCompareNumber(value, digits = 1) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(digits) : "—";
}

function renderComparedPicks(branchA, branchB, side) {
  const key = `${side}_picks`;
  const picksA = branchA[key] || [];
  const picksB = branchB[key] || [];
  const namesA = new Set(picksA.map((pick) => pick.champion));
  const namesB = new Set(picksB.map((pick) => pick.champion));
  const chips = (picks, otherNames) => picks.length
    ? picks.map((pick) => `<span class="branch-pick-chip ${otherNames.has(pick.champion) ? "" : "unique"}">${escapeHtml(pick.champion)}${pick.role ? ` · ${escapeHtml(pick.role)}` : ""}</span>`).join("")
    : `<span class="muted">No picks yet</span>`;
  return `<div class="branch-pick-diff"><div><strong>Branch A · ${side.toUpperCase()}</strong><div class="branch-pick-chips">${chips(picksA, namesB)}</div></div><div><strong>Branch B · ${side.toUpperCase()}</strong><div class="branch-pick-chips">${chips(picksB, namesA)}</div></div></div>`;
}

function renderComparedComp(comp, side) {
  const value = comp?.[side] || {};
  const mixed = Number(value.mixed_count) || 0;
  const ad = (Number(value.ad_count) || 0) + mixed * 0.5;
  const ap = (Number(value.ap_count) || 0) + mixed * 0.5;
  const warnings = Array.isArray(value.warnings) && value.warnings.length
    ? value.warnings.map((warning) => `<span class="branch-warning">${escapeHtml(warning)}</span>`).join("")
    : `<span class="muted">No coach warnings</span>`;
  return `<div class="branch-comp-row"><strong>${side.toUpperCase()} · ${escapeHtml(value.balance_score ?? "—")}/100</strong><span>${escapeHtml(value.archetype || "—")} · AD ${formatCompareNumber(ad, 1)} / AP ${formatCompareNumber(ap, 1)}</span><div class="branch-warnings">${warnings}</div></div>`;
}

function renderBranchComparison(scenarioA, scenarioB, evalA, evalB) {
  const predA = evalA.prediction || {};
  const predB = evalB.prediction || {};
  const blueA = Number(predA.blue_win_pct);
  const blueB = Number(predB.blue_win_pct);
  const delta = Number.isFinite(blueA) && Number.isFinite(blueB) ? Number((blueA - blueB).toFixed(1)) : null;
  const deltaLabel = delta === null ? "Blue EV unavailable" : Math.abs(delta) < 0.05
    ? "Even Blue EV · Δ 0.0 pp"
    : `Branch ${delta > 0 ? "A" : "B"} +${Math.abs(delta).toFixed(1)} pp Blue EV`;
  const lockCount = (scenario) => Object.entries(scenario.seriesLockedByGame)
    .filter(([game]) => Number(game) < scenario.gameNumber)
    .reduce((total, [, champions]) => total + champions.length, 0);
  const meta = (scenario) => `G${scenario.gameNumber} · ${lockCount(scenario)} Fearless locks · First pick ${scenario.firstPickSide.toUpperCase()}`;
  const factorLabels = {
    player_comfort: "Player Comfort",
    matchup_synergy: "Synergy/Counter",
    fearless_depth: "Fearless Depth",
    macro_dominance: "Macro Dominance",
  };
  const factorValue = (prediction, key) => {
    const value = Number(prediction.breakdown_pp?.[key]);
    if (!Number.isFinite(value)) return "—";
    return `${value > 0 ? "+" : ""}${value.toFixed(1)} pp`;
  };
  const branchCard = (scenario, evaluation, prediction, label) => `
    <article class="branch-compare-card">
      <div class="branch-compare-card-head"><span class="branch-label">${label}</span><strong>${escapeHtml(scenario.name)}</strong></div>
      <div class="branch-meta">${escapeHtml(meta(scenario))}</div>
      <div class="branch-probabilities"><span>Blue <strong>${formatCompareNumber(prediction.blue_win_pct)}%</strong></span><span>Red <strong>${formatCompareNumber(prediction.red_win_pct)}%</strong></span></div>
      <div class="branch-compare-section"><h5>Team Comp Balance</h5>${renderComparedComp(evaluation.comp_balance, "blue")}${renderComparedComp(evaluation.comp_balance, "red")}</div>
      <div class="branch-compare-section"><h5>Key Factor Attribution</h5><div class="branch-factors">${Object.entries(factorLabels).map(([key, title]) => `<span>${title}<strong>${factorValue(prediction, key)}</strong></span>`).join("")}</div></div>
    </article>`;
  return `
    <div class="branch-compare-header"><div><h4>Draft Tree Branch Comparison: Branch A vs Branch B</h4><span class="branch-delta">${escapeHtml(deltaLabel)}</span></div><button type="button" class="btn btn-ghost btn-sm" data-branch-compare-clear>Clear Comparison</button></div>
    <div class="branch-compare-grid">${branchCard(scenarioA, evalA, predA, "BRANCH A")}${branchCard(scenarioB, evalB, predB, "BRANCH B")}</div>
    <div class="branch-compare-section branch-draft-diff"><h5>Drafted Champions Diff · Unique picks highlighted</h5>${renderComparedPicks(evalA, evalB, "blue")}${renderComparedPicks(evalA, evalB, "red")}</div>`;
}

async function updateBranchComparison(scenarios = readSavedScenarios()) {
  const panel = document.getElementById("branchComparePanel");
  if (!panel) return;
  const selected = state.comparedScenarioIds.map((id) => scenarios.find((scenario) => scenario.id === id)).filter(Boolean);
  if (selected.length !== 2) {
    compareRequest++;
    panel.innerHTML = "";
    return;
  }
  const request = ++compareRequest;
  panel.innerHTML = `<div class="branch-compare-loading">Evaluating both draft branches…</div>`;
  try {
    const [evalA, evalB] = await Promise.all(selected.map((scenario) => apiPost("/api/draft/evaluate", buildDraftPayload(scenario))));
    if (request !== compareRequest) return;
    panel.innerHTML = renderBranchComparison(selected[0], selected[1], evalA, evalB);
  } catch (error) {
    if (request !== compareRequest) return;
    panel.innerHTML = `<div class="branch-compare-error">Unable to compare branches: ${escapeHtml(error.message || "evaluation failed")}</div>`;
  }
}

function createScenarioId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `scenario-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function saveCurrentScenario({ quick = false } = {}) {
  const blueName = teamById(state.blueTeamId)?.name || "Blue";
  const redName = teamById(state.redTeamId)?.name || "Red";
  const nameInput = document.getElementById("scenarioNameInput");
  const notesInput = document.getElementById("scenarioNotesInput");
  const name = (!quick && nameInput.value.trim()) || `${blueName} vs ${redName} · G${state.gameNumber} (${state.history.length}/20)`;
  const scenario = normalizeScenario({
    id: createScenarioId(),
    name,
    notes: quick ? "" : notesInput.value,
    savedAt: new Date().toISOString(),
    blueTeamId: state.blueTeamId,
    redTeamId: state.redTeamId,
    gameNumber: state.gameNumber,
    firstPickSide: state.firstPickSide,
    seriesLockedByGame: cloneDraftData(state.seriesLockedByGame),
    history: cloneDraftData(state.history),
  });
  if (!scenario) {
    setPlaybookStatus("This draft state could not be saved as a valid scenario.", true);
    return;
  }
  const scenarios = readSavedScenarios();
  scenarios.unshift(scenario);
  if (writeSavedScenarios(scenarios)) {
    renderSavedScenarios();
    setPlaybookStatus(`Saved “${scenario.name}” to this browser.`, false);
    return true;
  }
}

async function loadSavedScenario(id) {
  const scenario = readSavedScenarios().find((item) => item.id === id);
  if (!scenario) {
    setPlaybookStatus("That saved scenario is unavailable or invalid.", true);
    renderSavedScenarios();
    return;
  }
  cancelDraftAutomation();
  state.sparMode = "manual";
  state.proBenchmark = null;
  aiTurnPaused = false;
  state.aiCoachLog = [];
  state.lastEval = null;
  state.blueTeamId = scenario.blueTeamId;
  state.redTeamId = scenario.redTeamId;
  state.gameNumber = scenario.gameNumber;
  state.firstPickSide = scenario.firstPickSide || "blue";
  state.seriesLockedByGame = cloneDraftData(scenario.seriesLockedByGame);
  state.history = cloneDraftData(scenario.history);
  resetDraftRenderBaseline();
  document.getElementById("blueTeamSelect").value = state.blueTeamId;
  document.getElementById("redTeamSelect").value = state.redTeamId;
  updateFirstPickControls();
  updateSparControls();
  document.getElementById("scenarioNameInput").value = scenario.name;
  document.getElementById("scenarioNotesInput").value = scenario.notes;
  setPlaybookStatus(`Loaded “${scenario.name}”.`);
  await evaluateAndRenderDraft();
}

function deleteSavedScenario(id) {
  const scenarios = readSavedScenarios().filter((scenario) => scenario.id !== id);
  if (!writeSavedScenarios(scenarios)) return;
  state.comparedScenarioIds = state.comparedScenarioIds.filter((scenarioId) => scenarioId !== id);
  renderSavedScenarios();
  setPlaybookStatus("Scenario deleted from this browser.");
}

function toggleComparedScenario(id) {
  if (state.comparedScenarioIds.includes(id)) {
    state.comparedScenarioIds = state.comparedScenarioIds.filter((scenarioId) => scenarioId !== id);
  } else {
    if (state.comparedScenarioIds.length >= 2) state.comparedScenarioIds.shift();
    state.comparedScenarioIds.push(id);
  }
  renderSavedScenarios();
}

async function seedDemoBranches() {
  const button = document.getElementById("seedBranchesBtn");
  if (button.disabled) return;
  const request = ++compareRequest;
  button.disabled = true;
  button.textContent = "Loading Branches…";
  setPlaybookStatus("Loading the C9 Game 4 audit and generating two legal branches…");
  try {
    let seriesId = "3000378";
    let auditData = null;
    let gameIndex = -1;
    try {
      auditData = await apiGet(`/api/series/${seriesId}/audit`);
      gameIndex = auditData.games.findIndex((game) => Number(game.game_number) === 4);
    } catch (error) {
      auditData = null;
    }
    if (!auditData || gameIndex < 0) {
      const fallback = (state.bootstrap?.featured_series || []).find((series) =>
        String(series.series_id) !== seriesId && Number(series.games_count) >= 4
      );
      if (!fallback) throw new Error("No featured series with at least four games is available.");
      seriesId = String(fallback.series_id);
      auditData = await apiGet(`/api/series/${encodeURIComponent(seriesId)}/audit`);
      gameIndex = auditData.games.findIndex((game) => Number(game.game_number) === 4);
    }
    if (gameIndex < 0) throw new Error("The selected series has no Game 4 audit.");
    const snapshot = buildAuditForkSnapshot(auditData, gameIndex, 13);
    if (!snapshot) throw new Error("The Game 4 audit could not be converted into a draft branch.");
    const payload = buildDraftPayload(snapshot);
    const evaluation = await apiPost("/api/draft/evaluate", payload);
    if (request !== compareRequest) return;
    const turn = evaluation.current_turn;
    const unavailable = new Set([
      ...payload.fearless_locked,
      ...payload.blue_bans,
      ...payload.red_bans,
      ...payload.blue_picks.map((pick) => pick.champion),
      ...payload.red_picks.map((pick) => pick.champion),
    ]);
    const recommendations = (evaluation.recommendations || []).filter((rec) =>
      rec.champion && !unavailable.has(rec.champion)
    );
    const alternatives = [];
    for (const rec of recommendations) {
      if (!alternatives.some((item) => item.champion === rec.champion)) alternatives.push(rec);
      if (alternatives.length === 2) break;
    }
    if (!turn || alternatives.length < 2) throw new Error("The audit state has fewer than two legal recommendations to compare.");
    const savedAt = new Date().toISOString();
    const branchSpecs = [
      { id: "demo-branch-a", name: `Branch A — Ban ${alternatives[0].champion}`, notes: "Follow the top recommendation through the remaining Game 4 bans and picks." },
      { id: "demo-branch-b", name: `Branch B — Ban ${alternatives[1].champion}`, notes: "Open with the second ban and favor second-choice picks where available." },
    ];
    const branches = await Promise.all(branchSpecs.map(async (spec, index) => {
      const branchSnapshot = { ...cloneDraftData(snapshot), history: cloneDraftData(snapshot.history) };
      let branchEval = evaluation;
      while (branchSnapshot.history.length < 20) {
        const branchTurn = branchEval.current_turn;
        if (!branchTurn) throw new Error("A generated branch ended before the draft was complete.");
        const used = new Set([
          ...getAllFearlessLocked(branchSnapshot.gameNumber, branchSnapshot.seriesLockedByGame),
          ...getCurrentDraftCollections(branchSnapshot.history).blueBans,
          ...getCurrentDraftCollections(branchSnapshot.history).redBans,
          ...getCurrentDraftCollections(branchSnapshot.history).bluePicks.map((pick) => pick.champion),
          ...getCurrentDraftCollections(branchSnapshot.history).redPicks.map((pick) => pick.champion),
        ]);
        const legal = (branchEval.recommendations || []).filter((rec) => rec.champion && !used.has(rec.champion));
        const preference = branchTurn.action === "pick" || branchSnapshot.history.length === 12 ? index : 0;
        const rec = legal[preference] || legal[0];
        if (!rec) throw new Error("No legal recommendation remains while generating a demo branch.");
        branchSnapshot.history.push({
          step: branchTurn.step,
          side: branchTurn.side,
          action: branchTurn.action,
          champion: rec.champion,
          role: branchTurn.action === "pick" ? rec.target_role || "" : "",
        });
        if (branchSnapshot.history.length < 20) {
          branchEval = await apiPost("/api/draft/evaluate", buildDraftPayload(branchSnapshot));
          if (request !== compareRequest) return null;
        }
      }
      const scenario = normalizeScenario({
        ...branchSnapshot,
        ...spec,
        savedAt,
        history: branchSnapshot.history,
      });
      if (!scenario) throw new Error("A generated branch failed draft validation.");
      return scenario;
    }));
    if (request !== compareRequest) return;
    if (branches.some((branch) => !branch)) return;
    const generatedIds = new Set(branchSpecs.map((spec) => spec.id));
    const existing = readSavedScenarios().filter((scenario) => !generatedIds.has(scenario.id));
    if (!writeSavedScenarios([...branches, ...existing])) return;
    state.comparedScenarioIds = branches.map((branch) => branch.id);
    renderSavedScenarios();
    setPlaybookStatus(`Generated and selected two Game 4 branches from Series ${seriesId}.`);
  } catch (error) {
    if (request === compareRequest) setPlaybookStatus(`Unable to generate demo branches: ${error.message || "audit unavailable"}`, true);
  } finally {
    button.disabled = false;
    button.textContent = "Compare Demo Branches";
  }
}

function exportSavedScenarios() {
  try {
    const payload = {
      version: 1,
      exportedAt: new Date().toISOString(),
      scenarios: readSavedScenarios(),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "fearless-lens-playbook.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
    setPlaybookStatus(`Exported ${payload.scenarios.length} scenario(s) as JSON.`);
  } catch (error) {
    setPlaybookStatus("Unable to export the playbook JSON.", true);
  }
}

async function importScenariosFile(file) {
  if (!file) return;
  try {
    const parsed = JSON.parse(await file.text());
    const candidates = Array.isArray(parsed) ? parsed : parsed && Array.isArray(parsed.scenarios) ? parsed.scenarios : null;
    if (!candidates) throw new Error("Expected a JSON array or an object containing a scenarios array.");
    const scenarios = readSavedScenarios();
    const ids = new Set(scenarios.map((scenario) => scenario.id));
    let imported = 0;
    let skipped = 0;
    for (const candidate of candidates) {
      const scenario = normalizeScenario(candidate);
      if (!scenario || ids.has(scenario.id)) {
        skipped++;
        continue;
      }
      ids.add(scenario.id);
      scenarios.push(scenario);
      imported++;
    }
    if (imported && !writeSavedScenarios(scenarios)) return;
    renderSavedScenarios();
    setPlaybookStatus(`Imported ${imported} scenario(s); skipped ${skipped} invalid or duplicate item(s).`);
  } catch (error) {
    setPlaybookStatus(`Unable to import JSON: ${error.message || "invalid file"}`, true);
  }
}

/* ==================== DRAFT WAR ROOM ==================== */

async function evaluateAndRenderDraft() {
  cancelDraftAutomation();
  const request = ++draftEvalRequest;
  const res = await apiPost("/api/draft/evaluate", buildDraftPayload());
  if (request !== draftEvalRequest) return;
  state.lastEval = res;
  renderDraftUI(res);
}

function updateStageClockBadge(remaining) {
  const badge = document.getElementById("stageClockBadge");
  const clock = document.getElementById("wallClock");
  const running = remaining !== null;
  const arc = document.getElementById("dialArc");
  const paused = pausedShot && pausedShot.ev === state.lastEval && !state.stageClockEnabled;
  const milliseconds = running ? stageClockEndAt - Date.now() : paused ? pausedShot.ms : 30000;
  arc.setAttribute("stroke-dashoffset", Math.max(0, Math.min(30, 30 - milliseconds / 1000)));
  arc.classList.toggle("running", running);
  const turn = state.lastEval?.current_turn;
  const aiThinking = Boolean(turn && !state.lastEval?.is_complete && isAiTurn(turn.side) && !aiTurnPaused);
  badge.textContent = running ? `⏱ ${remaining}s` : "";
  badge.className = `stage-clock-badge${running ? " active" : ""}`;
  if (state.lastEval?.is_complete) {
    clock.textContent = "Clock off";
  } else if (paused) {
    clock.textContent = `▶ Resume ${Math.ceil(milliseconds / 1000)}s`;
  } else if (running) {
    clock.textContent = `⏱ ${remaining}s · Pause`;
  } else if (aiThinking) {
    clock.textContent = "🤖 AI Turn…";
  } else if (state.stageClockEnabled) {
    clock.textContent = "⏱ 30s · Pause";
  } else {
    clock.textContent = "▶ Start 30s";
  }
  for (const el of [badge, clock, arc]) {
    el.classList.toggle("critical", running && remaining <= 5);
    el.classList.toggle("warning", running && remaining > 5 && remaining <= 10);
  }
}

function isDraftView() {
  return Boolean(document.querySelector("#tab-draft.active, #tab-stagewall.active"));
}

function scheduleDraftAutomation(ev) {
  cancelDraftAutomation();
  if (!ev || ev.is_complete || !ev.current_turn || !state.stageClockEnabled && state.sparMode === "manual") return;
  if (!isDraftView()) return;
  if (Number(ev.step_index) !== state.history.length) return;

  const turn = ev.current_turn;
  if (isAiTurn(turn.side)) {
    if (aiTurnPaused) return;
    const enemy = teamById(turn.side === "blue" ? state.blueTeamId : state.redTeamId)?.name || `${turn.side} side`;
    document.getElementById("advisorSub").textContent = `${enemy} AI Coach is thinking…`;
    document.getElementById("showAllRecsBtn").hidden = true;
    const callout = document.getElementById("coachCalloutBanner");
    if (callout) callout.innerHTML = "";
    const recList = document.getElementById("recommendationsList");
    recList.classList.remove("report-mode");
    recList.innerHTML = `<div class="ai-thinking-banner">🤖 ${escapeHtml(enemy)} AI Coach is thinking…</div>`;
    const token = aiTurnToken;
    aiTurnTimer = setTimeout(async () => {
      if (token !== aiTurnToken || !isDraftView()) return;
      const controller = new AbortController();
      aiMoveController = controller;
      try {
        const move = await apiPost("/api/draft/ai-move", buildDraftPayload(), controller.signal);
        if (token !== aiTurnToken || state.history.length !== Number(ev.step_index) ||
            !isDraftView()) return;
        const activeTurn = getActiveDraftSequence()[state.history.length];
        if (!activeTurn || move.step !== activeTurn.step || move.side !== activeTurn.side || move.action !== activeTurn.action) return;
        const logEntry = {
          step: move.step,
          slot: move.slot,
          side: move.side,
          action: move.action === "ban" ? "banned" : "picked",
          champion: move.champion,
          team_name: move.team_name,
          rationale: move.rationale,
          source: "ai",
        };
        const applied = await applyDraftAction(move.champion, move.role, { fromAi: true });
        if (applied) appendCoachLog(logEntry);
        else if (token === aiTurnToken) {
          aiTurnPaused = true;
          if (state.lastEval) renderDraftUI(state.lastEval);
        }
      } catch (error) {
        if (error.name === "AbortError" || token !== aiTurnToken) return;
        aiTurnPaused = true;
        renderDraftUI(ev);
        document.getElementById("advisorSub").textContent = "AI Coach unavailable — choose a recommendation manually.";
      } finally {
        if (aiMoveController === controller) aiMoveController = null;
      }
    }, 650);
    return;
  }

  if (!state.stageClockEnabled) return;
  const token = aiTurnToken;
  stageClockEndAt = Date.now() + (pausedShot?.ev === ev ? pausedShot.ms : 30000);
  pausedShot = null;
  const tick = () => {
    if (token !== aiTurnToken || state.lastEval !== ev || state.history.length !== Number(ev.step_index) ||
        !isDraftView()) return;
    const remaining = Math.max(0, Math.ceil((stageClockEndAt - Date.now()) / 1000));
    if (remaining > 0) {
      updateStageClockBadge(remaining);
      return;
    }
    if (draftActionPending) {
      stageClockEndAt = Date.now() + 100;
      updateStageClockBadge(1);
      return;
    }
    if (stageClockTimer !== null) clearInterval(stageClockTimer);
    stageClockTimer = null;
    updateStageClockBadge(null);
    const rec = state.lastEval?.recommendations?.[0];
    if (!rec) return;
    const logEntry = {
      step: turn.step,
      slot: turn.slot,
      side: turn.side,
      action: turn.action === "ban" ? "banned" : "picked",
      champion: rec.champion,
      team_name: "Shot clock",
      rationale: `Shot clock expired — auto-locked ${rec.champion}`,
      source: "clock",
    };
    void applyDraftAction(rec.champion, rec.target_role || "").then((applied) => {
      if (applied) appendCoachLog(logEntry);
    });
  };
  tick();
  if (state.lastEval === ev && state.history.length === Number(ev.step_index)) {
    stageClockTimer = setInterval(tick, 250);
  }
}

function synchronizeResolvedPickRoles(side) {
  const resolvedPicks = side === "blue" ? state.lastEval?.blue_picks || [] : state.lastEval?.red_picks || [];
  const historyPicks = state.history.filter((item) => item.side === side && item.action === "pick");
  const roles = state.bootstrap?.roles || [];
  historyPicks.forEach((item, index) => {
    let role = resolvedPicks[index]?.role;
    if (!roles.includes(role)) role = item.role;
    if (!roles.includes(role)) {
      const champion = state.bootstrap?.champions?.find((entry) => entry.name === item.champion);
      role = champion?.roles?.find((candidate) => roles.includes(candidate));
    }
    item.role = roles.includes(role) ? role : roles[index % Math.max(roles.length, 1)] || "MID";
  });
  return historyPicks;
}

async function handleFlexRoleChange(event) {
  const select = event.target.closest(".role-swap-select");
  if (!select) return;
  const side = select.dataset.side;
  const pickIndex = Number(select.dataset.pickIndex);
  if (!["blue", "red"].includes(side) || !Number.isInteger(pickIndex)) return;
  const picks = synchronizeResolvedPickRoles(side);
  const pick = picks[pickIndex];
  const newRole = select.value;
  if (!pick || !(state.bootstrap?.roles || []).includes(newRole)) return;
  const oldRole = pick.role;
  if (newRole === oldRole) return;
  const otherPick = picks.find((item, index) => index !== pickIndex && item.role === newRole);
  if (otherPick) otherPick.role = oldRole;
  pick.role = newRole;
  await evaluateAndRenderDraft();
}

function resetDraftRenderBaseline() {
  lastBlueWinPct = null;
  lastDraftRender = null;
  const badge = document.getElementById("wbDeltaBadge");
  if (badge) {
    badge.textContent = "";
    badge.className = "wb-delta";
  }
}

function updateAmbientSplash(ev) {
  const latest = state.history.slice().reverse().find((move) => move.action === "pick");
  const candidates = [latest, ...ev.blue_picks, ...ev.red_picks];
  const pick = candidates.find((item) => item?.champion &&
    state.bootstrap.champions.some(({ name }) => name === item.champion));
  const backdrop = document.getElementById("ambientBackdrop");
  const defaultChampion = state.bootstrap.champions.some(({ name }) => name === "Ahri") ? "Ahri" : "";
  const champion = pick?.champion || defaultChampion;
  backdrop.style.setProperty("--ambient-splash", champion ? `url("${champSplashUrl(champion)}")` : "none");
  backdrop.classList.toggle("has-splash", Boolean(champion));
}

function compScoreGauge(value) {
  const score = Math.round(safePercent(value));
  const filled = Math.round(score * 12 / 100);
  const tone = score >= 70 ? "high" : score >= 40 ? "mid" : "low";
  const segments = Array.from({ length: 12 }, (_, i) =>
    `<path class="comp-gauge-segment${i < filled ? " lit" : ""}" d="M18 3a15 15 0 0 1 4.64 0.74" transform="rotate(${i * 30} 18 18)"/>`
  ).join("");
  return `<svg class="comp-score-gauge ${tone}" width="36" height="36" viewBox="0 0 36 36" role="img" aria-label="Balance score: ${score} out of 100" focusable="false">
    ${segments}<text class="comp-gauge-value" x="18" y="18" text-anchor="middle" dominant-baseline="central">${score}</text>
  </svg>`;
}

function buildCoachEvidence(r) {
  const games = Number(r.games) || 0;
  const player = r.target_player ? escapeHtml(r.target_player) : "";
  if (r.action === "ban") {
    if (r.pinch_alert) {
      return games > 0
        ? `PINCH · ${player || "Enemy"} ${escapeHtml(r.record)} (n=${games})`
        : `FEARLESS PINCH · squeezes ${escapeHtml(r.target_role || "enemy")} pool`;
    }
    return games > 0
      ? `${player ? `${player} · ` : ""}${escapeHtml(r.win_rate)}% WR (n=${games})`
      : `High-priority meta ban (${escapeHtml(r.win_rate)}% WR)`;
  }
  if (games > 0) {
    return `${player ? `${player} ` : ""}${escapeHtml(r.record)} (n=${games})`;
  }
  return escapeHtml(r.record || "Pro meta");
}

function buildCoachCalloutHtml(ev, top) {
  if (!top) return "";
  const isBan = top.action === "ban";
  const games = Number(top.games) || 0;
  const player = top.target_player ? `${escapeHtml(top.target_player)}'s ` : "";
  let headline = "";
  if (isBan) {
    if (top.pinch_alert) {
      headline = `Ban <strong>${escapeHtml(top.champion)}</strong> to cut ${player}remaining options${games > 0 ? ` (${escapeHtml(top.record)}, n=${games})` : ""}.`;
    } else if (games > 0) {
      headline = `Ban <strong>${escapeHtml(top.champion)}</strong> — denies ${player}${escapeHtml(top.record)} (${escapeHtml(top.win_rate)}% WR, n=${games}).`;
    } else {
      headline = `Ban <strong>${escapeHtml(top.champion)}</strong> — top meta denial target (${escapeHtml(top.win_rate)}% WR).`;
    }
  } else {
    const sign = Number(top.delta_pp) >= 0 ? "+" : "";
    const delta = `${sign}${Number(top.delta_pp).toFixed(1)} pp`;
    const sample = games > 0 ? ` · ${player}${escapeHtml(top.record)} (n=${games})` : ` · ${escapeHtml(top.record)}`;
    headline = `Pick <strong>${escapeHtml(top.champion)}</strong> (${escapeHtml(top.target_role)}) · ${escapeHtml(top.win_pct_if_picked)}% win chance (${delta})${sample}.`;
  }
  const cls = top.pinch_alert ? "pinch" : isBan ? "ban" : "pick";
  return `<div class="coach-callout-inner ${cls}">
    <span class="coach-callout-tag">${top.pinch_alert ? "PINCH CALL" : "TOP CALL"}</span>
    <span class="coach-callout-text">${headline}</span>
  </div>`;
}

function buildDraftReportCardHtml(ev, compact = false) {
  const ourSide = state.sparMode === "coach-red" ? "red" : "blue";
  const oppSide = ourSide === "blue" ? "red" : "blue";
  const ourTeam = teamById(ourSide === "blue" ? state.blueTeamId : state.redTeamId);
  const ourName = ourTeam?.name || (ourSide === "blue" ? "Blue Side" : "Red Side");
  const ourPct = ourSide === "blue" ? Number(ev.prediction.blue_win_pct) : Number(ev.prediction.red_win_pct);
  const ourComp = ev.comp_balance?.[ourSide] || { balance_score: 75, archetype: "Balanced", warnings: [] };
  const compScore = Math.round(safePercent(ourComp.balance_score ?? ourComp.score ?? 75));
  const oppPinch = ev.pinch_radar?.[oppSide] || [];
  const squeezedRoles = oppPinch.filter((item) => item.status && item.status !== "HEALTHY").length;

  const bench = state.proBenchmark &&
    state.proBenchmark.blueTeamId === state.blueTeamId &&
    state.proBenchmark.redTeamId === state.redTeamId &&
    Number(state.proBenchmark.gameNumber) === Number(state.gameNumber)
    ? state.proBenchmark
    : null;
  const benchOurPct = bench
    ? (ourSide === "blue" ? Number(bench.actualFinalBluePct) : Number((100 - bench.actualFinalBluePct).toFixed(1)))
    : null;
  const vsProDelta = benchOurPct !== null && Number.isFinite(benchOurPct)
    ? Number((ourPct - benchOurPct).toFixed(1))
    : null;

  const warningCount = (ourComp.warnings || []).length;
  const composite = ourPct * 0.65 + compScore * 0.35 - warningCount * 4
    + (vsProDelta !== null ? Math.max(-6, Math.min(8, vsProDelta * 1.5)) : 0);
  const grade = composite >= 74 ? "S" : composite >= 65 ? "A" : composite >= 56 ? "B" : "C";
  const gradeTone = grade === "S" || grade === "A" ? "high" : grade === "B" ? "mid" : "low";
  const gradeLabel = grade === "S" ? "Stage-Ready Draft" : grade === "A" ? "Strong Coach Call" : grade === "B" ? "Playable Draft" : "High-Risk Draft";

  let verdict = "";
  if (vsProDelta !== null) {
    const cmpText = vsProDelta > 0.1
      ? `projects ${vsProDelta.toFixed(1)} percentage points above the pro ${escapeHtml(bench.label)} draft`
      : vsProDelta < -0.1
        ? `projects ${Math.abs(vsProDelta).toFixed(1)} percentage points below the pro ${escapeHtml(bench.label)} draft`
        : `matches the projected chance for the pro ${escapeHtml(bench.label)} draft`;
    verdict = `${escapeHtml(ourName)} ${cmpText} with a ${escapeHtml(ourComp.archetype || "Balanced")} composition (${compScore}/100) across ${escapeHtml(ev.fearless_locked_count)} Fearless locks.`;
  } else {
    const warnNote = warningCount > 0 ? ` Watch out: ${escapeHtml(ourComp.warnings[0])}.` : " Clean damage profile & frontline balance.";
    verdict = `${escapeHtml(ourName)} finishes at ${ourPct.toFixed(1)}% projected win chance (${compScore}/100 ${escapeHtml(ourComp.archetype || "Balanced")} comp).${warnNote}`;
  }

  const thirdChipLabel = vsProDelta !== null ? "vs Real Pro Draft" : "Fearless Pressure";
  const thirdChipVal = vsProDelta !== null
    ? `${vsProDelta >= 0 ? "+" : ""}${vsProDelta.toFixed(1)} pp (${benchOurPct.toFixed(1)}% pro)`
    : `${squeezedRoles} enemy role${squeezedRoles === 1 ? "" : "s"} pinched`;
  const thirdChipCls = vsProDelta !== null ? (vsProDelta >= 0 ? "pos" : "neg") : (squeezedRoles > 0 ? "pos" : "");
  const nextGame = Math.min(5, Number(state.gameNumber) + 1);
  if (compact) {
    return `<span class="wall-medal ${gradeTone}">${grade}</span>
      <strong>Coach Draft Grade · ${escapeHtml(ourName)}</strong>
      <span>Win <b>${ourPct.toFixed(1)}%</b></span>
      <span>Balance <b>${compScore}/100</b></span>
      <span>${thirdChipLabel} <b class="${thirdChipCls}">${thirdChipVal}</b></span>
      <div class="wall-grade-actions">
        ${state.gameNumber < 5 ? '<button type="button" class="btn btn-gold" data-report-action="next-game">Lock Picks → Next Game</button>' : "<strong>Series complete</strong>"}
        <button type="button" class="btn btn-secondary" data-report-action="save-playbook">Save to Playbook</button>
      </div>`;
  }

  return `<div class="draft-report-card">
    <div class="draft-report-top">
      <div class="draft-grade-badge ${gradeTone}" aria-label="Draft grade ${grade}">${grade}</div>
      <div class="draft-report-head">
        <div class="draft-report-title">${gradeLabel} · ${escapeHtml(ourName)}</div>
        <p class="draft-report-verdict">${verdict}</p>
      </div>
    </div>
    <div class="draft-report-kpis">
      <div class="draft-report-kpi">
        <span class="kpi-k">Final Win Chance</span>
        <strong class="kpi-v">${ourPct.toFixed(1)}%</strong>
      </div>
      <div class="draft-report-kpi">
        <span class="kpi-k">Comp Balance</span>
        <strong class="kpi-v">${compScore}/100 · ${escapeHtml(ourComp.archetype || "Balanced")}</strong>
      </div>
      <div class="draft-report-kpi">
        <span class="kpi-k">${thirdChipLabel}</span>
        <strong class="kpi-v ${thirdChipCls}">${thirdChipVal}</strong>
      </div>
    </div>
    <div class="draft-report-actions">
      ${ev.game_number < 5 ? `<button type="button" class="btn btn-gold btn-sm" data-report-action="next-game">Lock Picks → Game ${nextGame}</button>` : ""}
      <button type="button" class="btn btn-secondary btn-sm" data-report-action="save-playbook">Save to Playbook</button>
    </div>
  </div>`;
}

function renderRecommendations(ev, expanded = false) {
  const list = document.getElementById("recommendationsList");
  const toggle = document.getElementById("showAllRecsBtn");
  const callout = document.getElementById("coachCalloutBanner");
  const recs = ev.recommendations || [];
  const turn = ev.current_turn;
  const showAll = expanded && recs.length > 3;
  toggle.hidden = ev.is_complete || recs.length <= 3;
  toggle.setAttribute("aria-expanded", String(showAll));
  toggle.textContent = showAll ? "Top 3" : `Show all (${recs.length})`;
  list.classList.toggle("expanded", showAll);
  list.classList.toggle("report-mode", Boolean(ev.is_complete));
  list.scrollTop = 0;
  const team = turn && teamById(turn.side === "blue" ? state.blueTeamId : state.redTeamId);
  document.getElementById("advisorTitle").textContent = ev.is_complete ? "Coach Draft Grade (20/20)"
    : `${team.name} · ${turn.action.toUpperCase()} · ${turn.slot}`;
  document.getElementById("advisorSub").textContent = ev.is_complete
    ? "Model estimate · grade includes team balance and draft risks"
    : "AI suggestions · Click a card to lock it in";
  if (ev.is_complete) {
    if (callout) callout.innerHTML = "";
    list.innerHTML = buildDraftReportCardHtml(ev);
    return;
  }
  if (!recs.length) {
    if (callout) callout.innerHTML = "";
    list.innerHTML = `<div class="muted">No recommended calls. Choose an available champion below.</div>`;
    return;
  }

  if (callout) callout.innerHTML = buildCoachCalloutHtml(ev, recs[0]);

  list.innerHTML = (showAll ? recs : recs.slice(0, 3)).map((r, index) => {
    const isBan = r.action === "ban";
    const isPinch = Boolean(r.pinch_alert);
    const metric = isBan
      ? (isPinch ? "PINCH BAN" : `BAN · ${r.record}`)
      : `${Number(r.delta_pp) >= 0 ? "+" : ""}${Number(r.delta_pp).toFixed(1)} pp`;
    const evidence = buildCoachEvidence(r);
    const tags = (r.tags || []).slice(0, 2).map((tag) => {
      const cls = tag.startsWith("Fixes ") || tag.startsWith("Adds ") ? "comp-fix" : tag.startsWith("Heavy ") ? "comp-risk" : "";
      return `<span class="rec-tag ${cls}">${escapeHtml(tag)}</span>`;
    }).join("");
    return `<div class="rec-card ${isPinch ? "pinch-card" : ""}">
      <button type="button" class="rec-main-action" data-champ="${escapeHtml(r.champion)}" data-role="${escapeHtml(r.target_role || "")}" aria-label="${isBan ? "Ban" : "Pick"} ${escapeHtml(r.champion)}" aria-describedby="rec-reason-${index}">
        ${renderAvatarHtml(r.champion)}
        <span class="rec-body">
          <span class="rec-top">
            <span class="rec-name">${escapeHtml(r.champion)} <span class="role-tag">${escapeHtml(r.target_role)}</span></span>
            <span class="rec-delta ${isBan ? (isPinch ? "pinch-tag" : "ban-tag") : ""}" title="${escapeHtml(isBan ? r.record : `${r.win_pct_if_picked}% projected win chance`)}">${escapeHtml(metric)}</span>
          </span>
          <span class="rec-reason" id="rec-reason-${index}" title="${escapeHtml(r.reason)}">${evidence}</span>
          ${tags ? `<span class="rec-tags">${tags}</span>` : ""}
        </span>
      </button>
      <button type="button" class="rec-info-btn" data-profile-champion="${escapeHtml(r.champion)}" title="Inspect ${escapeHtml(r.champion)} matchups &amp; synergies" aria-label="Inspect ${escapeHtml(r.champion)} profile">ⓘ</button>
    </div>`;
  }).join("");
}

function renderDraftUI(ev) {
  updateAmbientSplash(ev);
  const blueTeam = teamById(state.blueTeamId);
  const redTeam = teamById(state.redTeamId);
  const status = document.getElementById("liveDemoStatus");
  const lockButton = document.getElementById("lockGameBtn");
  lockButton.disabled = ev.game_number >= 5;
  lockButton.textContent = lockButton.disabled ? "Game 5 · Final game" : "Lock Picks → Next Game";
  status.className = "live-demo-status";
  if (state.sparMode !== "manual") {
    const team = state.sparMode === "coach-blue" ? blueTeam : redTeam;
    const remaining = getActiveDraftSequence().slice(ev.step_index).filter(t => !isAiTurn(t.side)).length;
    status.textContent = ev.is_complete ? "Spar complete · See your grade"
      : `You coach ${team.name} · ${remaining} turn${remaining === 1 ? "" : "s"} left`;
  } else {
    status.textContent = state.proBenchmark && state.proBenchmark.gameNumber === state.gameNumber &&
      state.proBenchmark.blueTeamId === state.blueTeamId && state.proBenchmark.redTeamId === state.redTeamId
      ? `Game ${ev.game_number} · ${ev.fearless_locked_count} Fearless locks · You control both teams` : "";
  }
  const renderContext = `${state.blueTeamId}|${state.redTeamId}|${state.gameNumber}|${state.firstPickSide}`;
  const previousRender = lastDraftRender;
  const historyExtendedByOne = Boolean(
    previousRender && previousRender.context === renderContext &&
    state.history.length === previousRender.history.length + 1 &&
    previousRender.history.every((item, index) => {
      const current = state.history[index];
      return current && item.step === current.step && item.side === current.side &&
        item.action === current.action && item.champion === current.champion;
    })
  );
  const justAddedAction = historyExtendedByOne ? state.history[state.history.length - 1] : null;

  document.getElementById("wbBlueName").textContent = blueTeam?.name || "Blue";
  document.getElementById("wbRedName").textContent = redTeam?.name || "Red";
  document.getElementById("blueBoardTitle").textContent = blueTeam?.name || "Blue";
  document.getElementById("redBoardTitle").textContent = redTeam?.name || "Red";
  document.getElementById("pinchBlueTitle").textContent = `${blueTeam?.name || "Blue"} Pool Health`;
  document.getElementById("pinchRedTitle").textContent = `${redTeam?.name || "Red"} Pool Health`;
  updateFirstPickControls();
  updateSparControls();

  const pred = ev.prediction;
  document.getElementById("wbBlueElo").textContent = `Elo ${pred.blue_elo}`;
  document.getElementById("wbRedElo").textContent = `Elo ${pred.red_elo}`;
  document.getElementById("wbBluePct").textContent = `${pred.blue_win_pct}%`;
  document.getElementById("wbRedPct").textContent = `${pred.red_win_pct}%`;
  document.getElementById("wbBlueFill").style.width = `${pred.blue_win_pct}%`;

  const blueWinPct = Number(pred.blue_win_pct);
  const deltaBadge = document.getElementById("wbDeltaBadge");
  const delta = lastBlueWinPct === null ? null : Number((blueWinPct - lastBlueWinPct).toFixed(1));
  if (historyExtendedByOne && delta !== null && Math.abs(delta) >= 0.1) {
    deltaBadge.textContent = `Blue ${delta > 0 ? "+" : ""}${delta.toFixed(1)} pp`;
    deltaBadge.className = `wb-delta ${delta > 0 ? "positive" : "negative"}`;
  } else {
    deltaBadge.textContent = "";
    deltaBadge.className = "wb-delta";
  }
  lastBlueWinPct = blueWinPct;

  const turnPill = document.getElementById("activeTurnPill");
  if (ev.is_complete) {
    turnPill.textContent = `GAME ${ev.game_number} DRAFT COMPLETE`;
    turnPill.className = "turn-pill done-turn";
  } else {
    const t = ev.current_turn;
    turnPill.textContent = `STEP ${t.step}/20 · ${t.side.toUpperCase()} ${t.action.toUpperCase()} (${t.slot})`;
    turnPill.className = `turn-pill ${t.side === "red" ? "red-turn" : ""}`;
  }

  const phaseStrip = document.getElementById("draftPhaseStrip");
  const sequence = getActiveDraftSequence();
  const phases = [
    { label: "BAN P1", from: 1, to: 6 },
    { label: "PICK P1", from: 7, to: 12 },
    { label: "BAN P2", from: 13, to: 16 },
    { label: "PICK P2", from: 17, to: 20 },
  ];
  phaseStrip.innerHTML = phases.map((phase) => {
    const turns = sequence.filter((turn) => turn.step >= phase.from && turn.step <= phase.to);
    const pips = turns.map((turn) => {
      const completed = state.history.find((item) => Number(item.step) === Number(turn.step));
      const isCurrent = !completed && Number(ev.current_turn?.step) === Number(turn.step);
      const actionType = completed?.action || turn.action;
      const tooltip = completed
        ? `Step ${turn.step} · ${completed.side.toUpperCase()} ${actionType.toUpperCase()}: ${completed.champion}`
        : `Step ${turn.step} · ${turn.side.toUpperCase()} ${turn.action.toUpperCase()}${turn.slot ? ` (${turn.slot})` : ""}`;
      const pipClass = completed ? `completed ${escapeHtml(completed.side)}` : isCurrent ? "current" : "upcoming";
      return `<span class="draft-step-pip ${pipClass}" title="${escapeHtml(tooltip)}" aria-label="${escapeHtml(tooltip)}">${turn.step}</span>`;
    }).join("");
    return `<div class="draft-phase-group ${turns.length === 4 ? "four-step" : "six-step"}"><span class="draft-phase-label">${escapeHtml(phase.label)}</span><div class="draft-phase-pips">${pips}</div></div>`;
  }).join("");

  // Factor attribution pills
  const labels = {
    team_strength: "Team & Player Elo",
    side_advantage: "Blue Side",
    player_comfort: "Player Comfort",
    draft_meta: "Patch Meta",
    matchup_synergy: "Synergy/Counter",
    fearless_depth: "Fearless Depth",
    macro_dominance: "Macro Dominance",
  };
  const fStrip = document.getElementById("factorStrip");
  fStrip.innerHTML = Object.entries(pred.breakdown_pp)
    .map(([k, v]) => {
      const val = Math.abs(v) < 0.05 ? 0 : v;
      const sign = val > 0 ? "+" : "";
      const cls = val > 0.15 ? "pos" : val < -0.15 ? "neg" : "";
      return `<span class="factor-pill ${cls}">${escapeHtml(labels[k] || k)}: ${sign}${val.toFixed(1)} pp</span>`;
    })
    .join("");
  const fProv = document.getElementById("factorProvenance");
  if (fProv) {
    const totalGames = Number(state.bootstrap?.model_validation?.total_games) || 0;
    const bGames = Number(blueTeam?.games) || 0;
    const rGames = Number(redTeam?.games) || 0;
    fProv.textContent = `Evidence: ${totalGames.toLocaleString()} GRID pro games · ${blueTeam?.name || "Blue"} (n=${bGames}) vs ${redTeam?.name || "Red"} (n=${rGames}) · ${ev.fearless_locked_count} Fearless locks`;
  }

  // Game pills active state
  document.querySelectorAll("#gamePills .pill").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.game) === state.gameNumber);
  });

  // Render Bans & Picks
  const { blueBans, redBans } = getCurrentDraftCollections();
  const activeTurn = ev.current_turn;

  function renderBans(containerId, bans, side) {
    const el = document.getElementById(containerId);
    let html = "";
    for (let i = 0; i < 5; i++) {
      const c = bans[i];
      const isActive = activeTurn && activeTurn.side === side && activeTurn.action === "ban" && i === bans.length;
      if (c) {
        const justLocked = justAddedAction?.action === "ban" && justAddedAction.side === side && i === bans.length - 1;
        html += `<div class="ban-slot filled ${justLocked ? "just-locked" : ""}"><img src="${champImgUrl(c)}" alt="${escapeHtml(c)}" onerror="this.remove();" /><span class="ban-x">×</span><span class="ban-lbl">${escapeHtml(c)}</span></div>`;
      } else {
        html += `<div class="ban-slot ${isActive ? "active-slot" : ""}">B${i + 1}</div>`;
      }
    }
    el.innerHTML = html;
  }
  renderBans("blueBansRow", blueBans, "blue");
  renderBans("redBansRow", redBans, "red");

  function renderPicks(containerId, picks, side) {
    const el = document.getElementById(containerId);
    const roster = (side === "blue" ? blueTeam : redTeam)?.roster || {};
    const roles = state.bootstrap.roles || [];
    const assignedRoles = new Set(picks.map((x) => x?.role).filter(Boolean));
    const openRoles = roles.filter((r) => !assignedRoles.has(r));
    let html = "";
    for (let i = 0; i < 5; i++) {
      const p = picks[i];
      const isActive = activeTurn && activeTurn.side === side && activeTurn.action === "pick" && i === picks.length;
      if (p) {
        const roleOptions = roles.map((role) => `<option value="${escapeHtml(role)}" ${role === p.role ? "selected" : ""}>${escapeHtml(role)}</option>`).join("");
        const justLocked = justAddedAction?.action === "pick" && justAddedAction.side === side && i === picks.length - 1;
        html += `
          <div class="pick-slot filled ${justLocked ? "just-locked" : ""}">
            <img class="pick-splash" src="${champSplashUrl(p.champion)}" alt="" loading="lazy" onerror="this.remove();" />
            <div class="pick-scrim"></div>
            <div class="pick-info">
              <div class="pick-role-row">
                <span class="pick-champ-name">${escapeHtml(p.champion)}</span>
                <select class="role-swap-select" data-side="${side}" data-pick-index="${i}" aria-label="Assign role for ${escapeHtml(p.champion)}">${roleOptions}</select>
              </div>
              <div class="pick-player-name">${escapeHtml(p.player_name)}</div>
            </div>
          </div>`;
      } else {
        const slotLbl = `${side === "blue" ? "B" : "R"}${i + 1}`;
        const defaultRole = openRoles[i - picks.length] || roles[i] || "";
        const hintName = roster[defaultRole]?.player_name || "";
        html += `
          <div class="pick-slot ${isActive ? "active-slot" : ""}">
            <div class="champ-avatar">${slotLbl}</div>
            <div class="pick-info">
              <div class="pick-role-row">
                <span class="pick-champ-name" style="color:var(--muted)">${isActive ? "Selecting..." : "Open Pick"}</span>
                <span class="role-tag">${slotLbl}</span>
              </div>
              <div class="pick-player-name">${hintName ? `Roster ${escapeHtml(defaultRole)}: ${escapeHtml(hintName)}` : ""}</div>
            </div>
          </div>`;
      }
    }
    el.innerHTML = html;
  }
  renderPicks("bluePicksList", ev.blue_picks, "blue");
  renderPicks("redPicksList", ev.red_picks, "red");

  function renderCompBalance(containerId, comp) {
    const el = document.getElementById(containerId);
    if (!comp) {
      el.innerHTML = "";
      return;
    }
    const ad = Number(comp.ad_count) + Number(comp.mixed_count) * 0.5;
    const ap = Number(comp.ap_count) + Number(comp.mixed_count) * 0.5;
    const damageTotal = ad + ap;
    const adPct = damageTotal ? safePercent(Math.round((ad / damageTotal) * 100)) : 0;
    const apPct = damageTotal ? 100 - adPct : 0;
    const warnings = comp.warnings || [];
    const warningHtml = warnings.length
      ? warnings.map((warning) => `<span class="comp-warning ${warning.startsWith("Heavy") || warning === "No Frontline" ? "risk" : ""}">${escapeHtml(warning)}</span>`).join("")
      : `<span class="comp-clear">No major risks</span>`;
    const phases = [["Early", "Early Skirmish"], ["Mid", "Mid-Game Teamfight"], ["Late", "Late Scaling"]];
    const powerCurve = phases.map(([label, archetype]) =>
      `<span class="comp-power-phase${comp.archetype === archetype ? " active" : ""}">${label}</span>`
    ).join("");
    const statBars = [["Frontline", comp.frontline_count], ["Engage", comp.engage_count], ["Waveclear", comp.waveclear_count]].map(([label, value]) => {
      const count = Number.isInteger(value) && value >= 0 ? value : 0;
      const segments = Array.from({ length: 4 }, (_, i) => i < count ? '<i class="filled"></i>' : "<i></i>").join("");
      return `<div class="comp-stat"><span>${label} <strong>${count}</strong></span><span class="comp-stat-meter" aria-hidden="true">${segments}</span></div>`;
    }).join("");
    el.innerHTML = `
      <div class="comp-balance-head">
        <span class="comp-balance-title">Team Comp Balance</span>
        ${compScoreGauge(comp.balance_score)}
      </div>
      <div class="comp-damage-labels"><span>AD ${adPct}%</span><span>AP ${apPct}%</span></div>
      <div class="comp-damage-track ${damageTotal ? "" : "empty"}" aria-label="AD ${adPct} percent, AP ${apPct} percent">
        <span class="comp-damage-ad" style="width:${adPct}%"></span>
        <span class="comp-damage-ap" style="width:${apPct}%"></span>
      </div>
      <div class="comp-stat-grid">${statBars}</div>
      <div class="comp-badges">
        <span class="comp-badge archetype">${escapeHtml(comp.archetype)}</span>
      </div>
      <div class="comp-power-curve${comp.archetype === "Balanced" ? " balanced" : ""}" role="img" aria-label="Power curve: ${escapeHtml(comp.archetype)}">${powerCurve}</div>
      <div class="comp-warnings">${warningHtml}</div>`;
  }
  renderCompBalance("blueCompBalance", ev.comp_balance?.blue);
  renderCompBalance("redCompBalance", ev.comp_balance?.red);

  // Render AI Recommendations
  document.getElementById("fearlessLockedBadge").textContent = `${ev.fearless_locked_count} Fearless Locked`;
  document.getElementById("toolLockCount").textContent = `(${ev.fearless_locked_count})`;
  renderTurnActionBanner(ev, blueTeam, redTeam);
  renderRecommendations(ev);

  // Render Champion Picker Grid
  renderChampGrid();

  // Render Pinch Radar
  function renderPinch(elId, items) {
    document.getElementById(elId).innerHTML = items
      .map((p) => {
        const remStr = p.remaining_top.map((c) => `${c.champion} (${c.wins}-${c.games - c.wins})`).join(", ") || "No proven picks left";
        return `
          <div class="pinch-row ${escapeHtml(p.status)}">
            <div>
              <div><span class="role-tag">${escapeHtml(p.role)}</span> <strong>${escapeHtml(p.player_name)}</strong> <span class="muted">(${escapeHtml(p.remaining_proven)}/${escapeHtml(p.total_proven)} proven left)</span></div>
              <div class="muted" style="font-size:11px;margin-top:2px;">Remaining: ${escapeHtml(remStr)}</div>
            </div>
            <span class="status-badge ${escapeHtml(p.status)}">${escapeHtml(p.status.replace("_", " "))}</span>
          </div>`;
      })
      .join("");
  }
  renderPinch("pinchBlueList", ev.pinch_radar.blue);
  renderPinch("pinchRedList", ev.pinch_radar.red);

  // Render Fearless Lockout Tray
  const tray = document.getElementById("fearlessTray");
  const entries = Object.entries(state.seriesLockedByGame)
    .filter(([g, arr]) => Number(g) < state.gameNumber && arr.length > 0)
    .sort((a, b) => Number(a[0]) - Number(b[0]));
  if (!entries.length) {
    tray.innerHTML = `<div class="muted">No champions locked yet (Game ${state.gameNumber}). Complete a draft and click <strong>Lock Picks &rarr; Next Game</strong>, or load a real Pro BO5 series above to see Game 3–5 Fearless pressure in action.</div>`;
  } else {
    tray.innerHTML = entries
      .map(
        ([g, arr]) => `
        <div class="tray-game-group">
          <div class="tray-game-label">GAME ${escapeHtml(g)} LOCKED (${escapeHtml(arr.length)} champions)</div>
          <div class="tray-chips">${arr.map((c) => `<span class="tray-chip"><span>${escapeHtml(c)}</span><button type="button" class="tray-unlock-btn" data-unlock-game="${escapeHtml(g)}" data-unlock-champ="${escapeHtml(c)}" aria-label="Unlock ${escapeHtml(c)} from Game ${escapeHtml(g)}">×</button></span>`).join("")}</div>
        </div>`
      )
      .join("");
  }

  lastDraftRender = {
    context: renderContext,
    history: state.history.map(({ step, side, action, champion }) => ({ step, side, action, champion })),
  };
  updateSparControls();
  renderAiCoachLog();
  if (document.querySelector("#tab-stagewall.active")) renderStageWall(ev);
  scheduleDraftAutomation(ev);
  if (ev.is_complete && justAddedAction && document.getElementById("tab-draft").classList.contains("active")) {
    document.querySelector(".advisor-panel").scrollIntoView({ block: "nearest" });
  }
}

async function addManualFearlessLock() {
  const input = document.getElementById("manualLockInput");
  const championName = input.value.trim();
  const champion = (state.bootstrap?.champions || []).find((item) => item.name.toLowerCase() === championName.toLowerCase());
  if (!champion) {
    input.setCustomValidity("Choose a champion from the list.");
    input.reportValidity();
    return;
  }

  const priorGame = String(Math.max(1, state.gameNumber - 1));
  const locked = state.seriesLockedByGame[priorGame] || [];
  if (state.history.some((action) => action.action === "pick" && action.champion === champion.name)) {
    input.setCustomValidity("This champion is already picked in the current game.");
    input.reportValidity();
    return;
  }
  if (!locked.includes(champion.name) && (locked.length >= 10 || getAllFearlessLocked().includes(champion.name))) {
    input.setCustomValidity("Each prior game can lock up to ten distinct, previously unlocked champions.");
    input.reportValidity();
    return;
  }
  input.setCustomValidity("");
  if (state.gameNumber === 1) state.gameNumber = 2;
  if (!locked.includes(champion.name)) state.seriesLockedByGame[priorGame] = [...locked, champion.name];
  input.value = "";
  await evaluateAndRenderDraft();
}

function renderTurnActionBanner(ev, blueTeam, redTeam) {
  const banner = document.getElementById("turnActionBanner");
  const advisor = document.querySelector(".advisor-panel");
  const picker = document.querySelector(".champ-picker-panel");
  if (!banner) return;
  const turn = ev?.current_turn;
  const modeCls = ev?.is_complete
    ? "mode-complete"
    : turn?.action === "ban"
      ? "mode-ban"
      : turn?.side === "red"
        ? "mode-pick-red"
        : "mode-pick-blue";
  [banner, advisor, picker].forEach((el) => {
    if (!el) return;
    el.classList.remove("mode-ban", "mode-pick-blue", "mode-pick-red", "mode-complete");
    el.classList.add(modeCls);
  });
  if (ev?.is_complete || !turn) {
    banner.innerHTML = `<span class="turn-mode-pill">✓ DONE</span><span class="turn-mode-msg">Draft complete (20/20) — review your Coach Draft Grade above.</span>`;
    return;
  }
  const actingName = turn.side === "blue" ? (blueTeam?.name || "Blue") : (redTeam?.name || "Red");
  const ban = turn.action === "ban";
  const action = isAiTurn(turn.side) && !aiTurnPaused
    ? "AI is choosing · wait for your turn"
    : ban ? "Remove a champion for both teams" : "Add a champion to this team";
  banner.innerHTML = `<span class="turn-mode-pill">${ban ? "🚫 BAN PHASE" : "✅ PICK PHASE"}</span>
    <span class="turn-mode-msg"><strong>${escapeHtml(actingName)}</strong> · ${action}</span>`;
}

function championStatus(name) {
  const locked = Object.entries(state.seriesLockedByGame)
    .find(([game, names]) => Number(game) < state.gameNumber && names.includes(name));
  if (locked) return { label: `Fearless locked in G${locked[0]}`, mark: `G${locked[0]}` };
  const move = state.history.find((item) => item.champion === name);
  if (move?.action === "ban") return { label: "Banned", mark: "✕" };
  if (move) return { label: "Picked", mark: "●" };
  return { label: state.lastEval?.is_complete ? "Unused" : "Available", mark: "" };
}

function draftTier(rk) {
  if (!rk) return "";
  const ban = rk.action === "ban";
  if (rk.rank <= 3 || (ban && rk.pinch_alert && rk.rank <= 5)) return "tier-top";
  if (!rk.off_role && (ban ? rk.threat >= 25 : rk.delta_pp >= 0)) return "tier-good";
  return "tier-low";
}

function pickDelta(rk) {
  return `${rk.delta_pp >= 0 ? "+" : ""}${Number(rk.delta_pp).toFixed(1)}%`;
}

function microScorePill(rk) {
  if (!rk) return "";
  const ban = rk.action === "ban";
  const tone = ban ? (rk.pinch_alert ? "pinch" : "threat") : (rk.delta_pp < 0 ? "neg" : "pos");
  const value = ban ? (rk.pinch_alert ? "🔥" : rk.threat) : pickDelta(rk);
  return `<span class="tile-score-pill ${tone}">${escapeHtml(value)}</span>`;
}

function wallPortrait(name, priority) {
  // Keep a readable tile while the portrait is in flight on a cold browser cache.
  const initials = escapeHtml(champInitials(name));
  return `${initials}<img src="${champImgUrl(name)}" alt="" fetchpriority="${priority}" data-fallback="${initials}">`;
}

// Radii and diameters are percentages of the dial, independent of viewport size.
const dialLayouts = new Map();

function dialLayout(count, filtered) {
  const key = `${filtered}-${count}`;
  if (dialLayouts.has(key)) return dialLayouts.get(key);
  // [capacity, radius, diameter, initial offset in slots]
  const rings = filtered
    ? [[1, 0, 16], [7, count <= 22 ? 21 : 18, 11.5], [14, count <= 22 ? 40 : 32, 9], [count - 22, 44, 7.5]]
    : [[1, 0, 13.4], [8, 14, 8.9, .25], [18, 23.3, 6.9, .5], [29, 31.4, 6, .5],
       [42, 38.7, 5.1, .5], [58, 45.6, 4.4, .5]];
  const points = [];
  function rotate(p, angle) {
    p.angle += angle;
    p.x = p.radius * Math.cos(p.angle);
    p.y = p.radius * Math.sin(p.angle);
  }
  rings.forEach(([capacity, radius, diameter, offset = 0], ring) => {
    const n = Math.min(capacity, count - points.length);
    for (let i = 0; i < n; i++) {
      // Space square hit boxes evenly along the dominant axis of each octant.
      const t = 8 * (i + offset) / n;
      const octant = Math.floor(t);
      const axis = octant + octant % 2;
      const p = { ring, radius, diameter, angle: -Math.PI / 2 };
      rotate(p, axis * Math.PI / 4 + Math.asin((t - axis) / Math.SQRT2));
      points.push(p);
    }
  });

  // Near a diagonal, neighboring rings can still touch at the corners. Project
  // the separation onto the two tangents, preserving both specified radii.
  const pairs = [];
  points.forEach((p, i) => {
    for (let j = 0; j < i; j++) {
      const q = points[j];
      if (Math.hypot(p.x - q.x, p.y - q.y) < p.diameter + q.diameter) pairs.push([p, q]);
    }
  });
  for (let pass = 0; pass < 48; pass++) {
    let settled = true;
    for (const [p, q] of pairs) {
      const dx = p.x - q.x, dy = p.y - q.y;
      const horizontal = Math.abs(dx) > Math.abs(dy);
      const distance = horizontal ? dx : dy;
      const overlap = (p.diameter + q.diameter) / 2 + .025 - Math.abs(distance);
      if (overlap < .001) continue;
      const a = horizontal ? -p.y : p.x;
      const b = horizontal ? -q.y : q.x;
      const step = Math.sign(distance) * overlap / (a * a + b * b);
      rotate(p, a * step);
      rotate(q, -b * step);
      settled = false;
    }
    if (settled) break;
  }
  const layout = { points, radii: rings.filter(([n]) => n > 0).map(([, radius]) => radius) };
  dialLayouts.set(key, layout);
  return layout;
}

function renderCoachDial(pool, ev, statuses, waiting) {
  const filtered = state.dialRole !== "ALL";
  const { points, radii } = dialLayout(pool.length, filtered);
  const dial = document.getElementById("coachDial");
  dial.classList.toggle("filtered", filtered);
  document.getElementById("dialRings").innerHTML = radii.map((radius, i) => {
    const edge = i === radii.length - 1 ? 484 : 5 * (radius + radii[i + 1]);
    return `<circle cx="500" cy="500" r="${edge}" class="band-${i}"/>`;
  }).reverse().join("");
  const nodes = document.getElementById("dialNodes");
  nodes.setAttribute("aria-busy", String(waiting));
  const focused = nodes.querySelector(":focus-visible")?.dataset.champ;
  nodes.innerHTML = pool.map(({ name }, i) => {
    const { ring, x, y, diameter } = points[i];
    const rk = ev.candidate_rankings[name];
    const { mark, label } = statuses.get(name);
    const disabled = Boolean(mark || ev.is_complete || waiting);
    const score = !rk ? "" : rk.action === "pick" ? pickDelta(rk) : rk.pinch_alert ? "🔥 PINCH" : `BAN ${rk.threat}`;
    let badge = "";
    if (mark) badge = `<span class="dial-mark">${escapeHtml(mark)}</span>`;
    else if (!ring) badge = `<span class="dial-best"><b>${escapeHtml(name)}</b><strong>${escapeHtml(score)}</strong></span>`;
    else if (rk && (ring === 1 || i < 12)) badge = `<span class="dial-rank">#${i + 1}</span>`;
    const accessible = rk ? `${name} · #${rk.rank} · ${score}` : `${name} · ${label}`;
    return `<button type="button" class="dial-node${mark ? " tier-dead" : ""}" data-ring="${ring}" data-champ="${escapeHtml(name)}"
        aria-label="${escapeHtml(accessible)}" aria-disabled="${disabled}"
        style="left:${50 + x}%;top:${50 + y}%;width:${diameter}%">
        <span class="dial-disc"><span class="dial-art">${wallPortrait(name, ring <= 1 ? "high" : "auto")}</span>${badge}</span>
      </button>`;
  }).join("");
  if (focused) nodes.querySelector(`[data-champ="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
}

function wallTeamHtml(ev, side) {
  const turn = ev.current_turn;
  const teamId = side === "blue" ? state.blueTeamId : state.redTeamId;
  const otherTeamId = side === "blue" ? state.redTeamId : state.blueTeamId;
  const options = state.bootstrap.teams
    .map((t) => `<option value="${escapeHtml(t.team_id)}"${t.team_id === teamId ? " selected" : ""}${t.team_id === otherTeamId ? " disabled" : ""}>${escapeHtml(t.name)}</option>`)
    .join("");
  const slots = (action) => {
    const moves = state.history.filter((item) => item.side === side && item.action === action);
    return Array.from({ length: 5 }, (_, i) => {
      const ch = moves[i]?.champion;
      const active = turn?.side === side && turn.action === action && i === moves.length;
      const label = ch || `${action === "ban" ? "B" : "P"}${i + 1}`;
      return `<span class="wall-slot${active ? " active-slot" : ""}" title="${escapeHtml(label)}" aria-label="${action} ${escapeHtml(label)}">
        ${ch ? wallPortrait(ch, "high") : label}
      </span>`;
    }).join("");
  };
  return `<div class="wall-team-title">
      <span class="wall-caption">${side} side</span>
      <select class="wall-team-select" data-wall-side="${side}" aria-label="${side} team">${options}</select>
    </div>
    <div class="wall-estimate">
      <span class="wall-win-readout"><b>${safePercent(ev.prediction[`${side}_win_pct`]).toFixed(1)}%</b> WIN</span>
      <span class="wall-balance">Comp<br>Balance ${compScoreGauge(ev.comp_balance[side].balance_score)}</span>
    </div>
    <div class="wall-lineup">
      <div class="wall-picks"><span class="wall-caption">Picks</span>${slots("pick")}</div>
      <div class="wall-bans"><span class="wall-caption">Bans</span>${slots("ban")}</div>
    </div>`;
}

function pickProjection(ev, rk) {
  const pct = safePercent(ev.prediction[`${ev.current_turn.side}_win_pct`]);
  const next = safePercent(pct + Number(rk.delta_pp));
  return `${pct.toFixed(1)}% → ${next.toFixed(1)}% (${pickDelta(rk)})`;
}

function renderStageWall(ev) {
  hideChampHover();
  const turn = ev.current_turn;
  const waiting = Boolean(turn && isAiTurn(turn.side) && !aiTurnPaused);
  const names = { blue: teamById(state.blueTeamId)?.name || "Blue", red: teamById(state.redTeamId)?.name || "Red" };
  const ban = turn?.action === "ban";
  const panel = document.getElementById("tab-stagewall");
  const dial = panel.dataset.view === "dial";
  panel.dataset.mode = ev.is_complete ? "complete" : ban ? "ban" : turn.side;
  document.getElementById("wallBlue").innerHTML = wallTeamHtml(ev, "blue");
  document.getElementById("wallRed").innerHTML = wallTeamHtml(ev, "red");
  document.getElementById("wallBlueFill").style.width = `${safePercent(ev.prediction.blue_win_pct)}%`;
  document.getElementById("wallTurn").textContent = ev.is_complete ? "✓ COMPLETE (20/20)"
    : `${ban ? "🚫 BAN" : "✅ PICK"} · ${names[turn.side]} (${turn.slot})`;
  document.getElementById("wallUndoBtn").disabled = !state.history.length;
  document.getElementById("wallClock").disabled = ev.is_complete;
  const grade = document.getElementById("wallGrade");
  grade.hidden = !ev.is_complete;
  grade.innerHTML = ev.is_complete ? buildDraftReportCardHtml(ev, true) : "";
  const sort = document.getElementById("wallSort");
  sort.hidden = dial;
  sort.setAttribute("aria-pressed", String(state.wallSortByModel));
  sort.textContent = state.wallSortByModel ? "Restore A–Z" : "Sort by model";
  sort.disabled = ev.is_complete;
  document.getElementById("dialRoles").hidden = !dial;
  document.getElementById("dialStage").hidden = !dial;
  document.getElementById("stageWallGrid").hidden = dial;
  document.getElementById("wallProgress").textContent = `G${ev.game_number} · ${ev.step_index}/20`;
  const statuses = new Map(state.bootstrap.champions.map(({ name }) => [name, championStatus(name)]));
  const remaining = [...statuses.values()].filter((status) => !status.mark).length;
  document.getElementById("wallStatus").textContent = waiting ? "AI thinking…"
    : `${remaining} left · ${ev.fearless_locked_count} locked`;

  // The dial and its shortcuts share one ordering, including in a filtered lane.
  const ranks = ev.candidate_rankings;
  const pool = state.bootstrap.champions.filter((c) => !dial || state.dialRole === "ALL" || c.primary_role === state.dialRole);
  const rank = ({ name }) => ranks[name]?.rank ?? (statuses.get(name).mark ? statuses.size + 1 : statuses.size);
  pool.sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, "en"));
  const enemy = turn && names[turn.side === "blue" ? "red" : "blue"];
  document.getElementById("wallTurnExplain").textContent = ev.is_complete ? "Draft complete"
    : waiting ? `${names[turn.side]} is choosing`
    : isAiTurn(turn.side) ? "AI paused · Choose a move"
    : ban ? `Ban a threat from ${enemy}` : `Pick for ${names[turn.side]}`;
  const calls = document.getElementById("wallTopCalls");
  calls.innerHTML = pool.filter(({ name }) => ranks[name]).slice(0, 3).map(({ name }, i) => {
    const rk = ranks[name];
    const detail = ban ? (rk.pinch_alert ? "🔥 Pinch Ban" : `Threat ${rk.threat}/99`) : pickProjection(ev, rk);
    return `<button type="button" class="wall-call-chip" data-call-champ="${escapeHtml(name)}" data-call-role="${escapeHtml(rk.role)}" ${waiting ? "disabled" : ""}>
      <span class="wall-call-rank">#${i + 1}</span>
      <span class="wall-call-art">${wallPortrait(name, "high")}</span>
      <span><strong>${escapeHtml(name)}</strong><span class="wall-call-detail">${escapeHtml(detail)}</span></span>
    </button>`;
  }).join("");
  if (!calls.childElementCount && !ev.is_complete) calls.textContent = "No champions left in this role.";
  if (dial) {
    renderCoachDial(pool, ev, statuses, waiting);
    return;
  }
  renderRoleGrid(ev, statuses, waiting);
}

function renderRoleGrid(ev, statuses, waiting) {
  const turn = ev.current_turn;
  const grid = document.getElementById("stageWallGrid");
  const focused = grid.querySelector(".wall-tile:focus-visible")?.dataset.champ;
  const ranks = ev.candidate_rankings;
  const filled = new Set(turn ? ev[`${turn.side}_picks`].map((pick) => pick.role) : []);
  grid.innerHTML = state.bootstrap.roles.map((role) => {
    const champs = state.bootstrap.champions.filter((c) => c.primary_role === role);
    champs.sort((a, b) => {
      const diff = state.wallSortByModel ? (ranks[a.name]?.rank ?? statuses.size + 1) - (ranks[b.name]?.rank ?? statuses.size + 1) : 0;
      return diff || a.name.localeCompare(b.name, "en");
    });
    const count = champs.filter((c) => !statuses.get(c.name).mark).length;
    const roleState = turn?.action !== "pick" ? "" : filled.has(role) ? "FILLED" : "OPEN";
    const tiles = champs.map(({ name }) => {
      const status = statuses.get(name);
      const rk = ranks[name];
      const tier = status.mark ? "tier-dead" : draftTier(rk);
      const blocked = Boolean(status.mark || ev.is_complete || waiting);
      const rankPin = !status.mark && rk && rk.rank <= 3
        ? `<span class="wall-rank-pin">#${rk.rank}</span>`
        : "";
      const showPill = !status.mark && rk && (tier === "tier-top" || rk.rank <= 12);
      const badge = status.mark ? `<span class="wall-mark">${escapeHtml(status.mark)}</span>`
        : showPill ? microScorePill(rk) : "";
      return `<button type="button" class="wall-tile ${tier}" data-champ="${escapeHtml(name)}"
          aria-label="${escapeHtml(name)} · ${escapeHtml(status.label)}" aria-disabled="${blocked}">
          <span class="wall-face"><span class="wall-art">${wallPortrait(name, tier === "tier-top" ? "high" : "auto")}</span>${rankPin}${badge}</span>
          <span class="wall-name">${escapeHtml(name)}</span>
        </button>`;
    }).join("");
    return `<section class="wall-role" data-role="${escapeHtml(role)}">
        <h3><span>${escapeHtml(role)}</span><small class="${roleState.toLowerCase()}">${roleState}</small>
          <b>${count}/${champs.length}</b></h3>
        <div class="wall-pool"><div style="width:${100 * count / champs.length}%"></div></div>
        <div class="wall-tiles">${tiles}</div>
      </section>`;
  }).join("");
  if (focused) grid.querySelector(`[data-champ="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
}

let inspectedTile = null;

function hideChampHover() {
  inspectedTile?.removeAttribute("aria-describedby");
  inspectedTile = null;
  document.getElementById("champHoverCard").hidden = true;
}

function positionChampHover() {
  if (!inspectedTile) return;
  const card = document.getElementById("champHoverCard");
  const rect = inspectedTile.getBoundingClientRect();
  const w = card.offsetWidth, h = card.offsetHeight;
  const limitX = document.documentElement.clientWidth - w - 8;
  const limitY = document.querySelector(".nav-tabs").getBoundingClientRect().top - h - 8;
  const gap = inspectedTile.matches(".dial-node") ? 10 + rect.width * .11 : 10;
  let x = rect.right + gap, y = rect.top + (rect.height - h) / 2;
  if (x > limitX) x = rect.left - w - gap;
  if (x < 8) {
    x = rect.left + (rect.width - w) / 2;
    y = rect.bottom + 8 <= limitY ? rect.bottom + 8 : rect.top - h - 8;
  }
  card.style.left = `${Math.max(8, Math.min(limitX, x))}px`;
  card.style.top = `${Math.max(8, Math.min(limitY, y))}px`;
}

function showChampHover(tile) {
  const name = tile.dataset.champ;
  const c = state.bootstrap.champions.find((champ) => champ.name === name);
  const ev = state.lastEval;
  if (!c || !ev) return;
  hideChampHover();
  const rk = ev.candidate_rankings[name];
  const player = rk || ev.unavailable_evidence?.[name];
  const status = championStatus(name);
  const rec = ev.recommendations.find((item) => item.champion === name);
  let rationale = rec?.tags?.slice(0, 2).join(" · ");
  if (rk?.pinch_alert) {
    const target = ev.current_turn.side === "blue" ? "red" : "blue";
    const pool = ev.pinch_radar[target].find((item) => item.role === rk.role);
    if (pool) {
      const left = Math.max(0, pool.remaining_proven - 1);
      rationale = `Leaves ${rk.player_name} with ${left} proven pick${left === 1 ? "" : "s"}.`;
    }
  }
  const turnSide = ev.current_turn?.side || "blue";
  const actingTeam = teamById(turnSide === "blue" ? state.blueTeamId : state.redTeamId)?.name || (turnSide === "blue" ? "Blue" : "Red");
  const oppTeam = teamById(turnSide === "blue" ? state.redTeamId : state.blueTeamId)?.name || (turnSide === "blue" ? "Red" : "Blue");
  let model = ev.is_complete ? "Draft complete" : "Outside the available pool";
  if (rk) {
    if (rk.action === "ban") {
      model = `#${rk.rank} BAN vs ${oppTeam} · Threat ${rk.threat}/99${rk.pinch_alert ? " · 🔥 FEARLESS PINCH" : ""}`;
    } else {
      const verb = rk.delta_pp > 0 ? "Boosts" : rk.delta_pp < 0 ? "Drops" : "Holds";
      model = `#${rk.rank} PICK · ${verb} ${actingTeam} · ${pickProjection(ev, rk)}`;
    }
  }
  const record = player?.player_games
    ? `${player.player_record} · ${player.player_wr}% WR · n=${player.player_games}` : "No prior pro games on roster";
  const card = document.getElementById("champHoverCard");
  card.innerHTML = `<div class="inspect-head">
      <span class="inspect-art" style="background-image:url('${champImgUrl(name)}')"><img src="${champSplashUrl(name)}" data-portrait="${champImgUrl(name)}" data-fallback="${escapeHtml(champInitials(name))}" alt=""></span>
      <div><strong>${escapeHtml(name)}</strong>
        <div>${escapeHtml(c.primary_role)}${c.roles.length > 1 ? ` · Flex ${escapeHtml(c.roles.slice(1).join("/"))}` : ""}</div>
        <b class="${status.mark ? "used" : ""}">${escapeHtml(status.label)}</b></div>
    </div>
    <div class="inspect-signal ${rk?.action || ""}">${escapeHtml(model)}${rk?.off_role ? " · Off-role" : ""}
      ${rationale ? `<div>${escapeHtml(rationale)}</div>` : ""}</div>
    <div class="inspect-global">Global pro <strong>${c.games ? Number(c.win_rate).toFixed(1) + "%" : "—"} WR · n=${Number(c.games)}</strong></div>
    ${player ? `<div class="inspect-player"><strong>${escapeHtml(player.player_name || "Roster")}</strong>
      <span>${ev.current_turn?.action === "ban" ? "Target" : "Acting"} · ${escapeHtml(player.role)}</span></div>
      <div>${escapeHtml(record)}</div>` : ""}`;
  inspectedTile = tile;
  tile.setAttribute("aria-describedby", card.id);
  card.hidden = false;
  positionChampHover();
}

function wireDraftGrids() {
  for (const grid of document.querySelectorAll("#champGrid, #stageWallGrid, #dialNodes")) {
    grid.addEventListener("click", (event) => {
      const tile = event.target.closest("button[data-champ]");
      if (!tile || tile.disabled || tile.getAttribute("aria-disabled") === "true") return;
      const name = tile.dataset.champ;
      // Commit the role used to score the displayed delta, even under a role filter.
      applyDraftAction(name, state.lastEval?.candidate_rankings[name]?.role || "");
    });
    // Focusing a distant Compact tile scrolls new portraits under a stationary
    // pointer. Only real pointer movement should override that focused tile.
    for (const type of ["pointermove", "focusin", "pointerout", "focusout"]) {
      grid.addEventListener(type, (event) => {
        const tile = event.target.closest(".dial-node, .wall-tile, .compact .champ-tile");
        if (!tile || tile.contains(event.relatedTarget)) return;
        if (type === "pointermove" || type === "focusin") {
          if (tile !== inspectedTile) showChampHover(tile);
        } else if (tile === inspectedTile) hideChampHover();
      });
    }
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideChampHover();
  });
  document.addEventListener("scroll", () => {
    if (!inspectedTile) return;
    if (!inspectedTile.matches(":focus, :hover")) return hideChampHover();
    const rect = inspectedTile.getBoundingClientRect();
    const grid = inspectedTile.closest("#champGrid, #stageWallGrid, #dialNodes").getBoundingClientRect();
    if (rect.bottom <= Math.max(0, grid.top) || rect.top >= Math.min(innerHeight, grid.bottom)) hideChampHover();
    else positionChampHover();
  }, true);
  window.addEventListener("resize", hideChampHover);
}

function renderChampGrid() {
  hideChampHover();
  const grid = document.getElementById("champGrid");
  grid.scrollTop = 0;
  const lockedSet = new Set(getAllFearlessLocked());
  const usedSet = new Set(state.history.map((h) => h.champion));
  const q = state.champSearch.trim().toLowerCase();
  const roleF = state.champRoleFilter;
  const ev = state.lastEval;
  const rankings = ev?.candidate_rankings || {};
  const waiting = ev?.current_turn && isAiTurn(ev.current_turn.side) && !aiTurnPaused;
  const compact = state.pickerView === "compact";
  grid.inert = Boolean(waiting && !compact);

  const matches = (state.bootstrap?.champions || []).filter((c) => {
    if (q && !c.name.toLowerCase().includes(q)) return false;
    if (roleF !== "ALL" && !c.roles.includes(roleF)) return false;
    return true;
  });

  const complete = state.history.length >= 20;
  grid.dataset.turnMode = complete ? "done" : (ev?.current_turn?.action || "pick");
  const locked = matches.filter((c) => lockedSet.has(c.name)).length;
  const available = matches.filter((c) => !lockedSet.has(c.name) && !usedSet.has(c.name));
  const used = matches.length - locked - available.length;
  const suffix = state.availableOnly ? " hidden" : "";
  document.getElementById("pickerCount").textContent = [
    `${complete ? 0 : available.length} available`,
    locked && `${locked} locked${suffix}`,
    used && `${used} used${suffix}`,
  ].filter(Boolean).join(" · ");

  grid.classList.toggle("compact", compact);
  const rawList = !state.availableOnly ? matches : complete ? [] : available;
  const list = [...rawList];
  if (state.champSort === "ai" && Object.keys(rankings).length > 0) {
    list.sort((a, b) => {
      const aDis = lockedSet.has(a.name) || usedSet.has(a.name) ? 1 : 0;
      const bDis = lockedSet.has(b.name) || usedSet.has(b.name) ? 1 : 0;
      if (aDis !== bDis) return aDis - bDis;
      const ra = rankings[a.name]?.rank ?? 9999;
      const rb = rankings[b.name]?.rank ?? 9999;
      return ra - rb;
    });
  } else if (state.champSort === "winrate") {
    list.sort((a, b) => {
      const aRel = Number(a.games) >= 5 ? 1 : 0;
      const bRel = Number(b.games) >= 5 ? 1 : 0;
      if (aRel !== bRel) return bRel - aRel;
      return (Number(b.win_rate) - Number(a.win_rate)) || (Number(b.games) - Number(a.games));
    });
  } else if (state.champSort === "name") {
    list.sort((a, b) => a.name.localeCompare(b.name));
  }

  if (!list.length) {
    grid.innerHTML = `<p class="muted picker-empty">${complete ? "Draft complete." : "No matching champions. Try another filter or turn off Available Only."}</p>`;
    return;
  }
  grid.innerHTML = list
    .map((c) => {
      const isLocked = lockedSet.has(c.name);
      const isUsed = usedSet.has(c.name);
      const disabled = isLocked || isUsed || complete || waiting;
      const badge = isLocked ? `<span class="lock-pill">G</span>` : "";
      const rk = compact || !disabled ? rankings[c.name] : null;
      const role = escapeHtml(rk?.action === "pick" ? rk.role : c.primary_role || "—");
      const rate = Number(c.win_rate);
      const games = Number(c.games) || 0;
      const winRate = games > 0 && Number.isFinite(rate)
        ? compact ? `${Math.round(rate)}%` : `${rate}% · n=${games}` : "—";
      let scorePill = "";
      if (compact) {
        scorePill = microScorePill(rk);
      } else if (rk) {
        if (rk.action === "pick" && rk.delta_pp !== null && Number.isFinite(Number(rk.delta_pp))) {
          const d = Number(rk.delta_pp);
          const sign = d >= 0 ? "+" : "";
          const cls = d >= 0.4 ? "pos" : d <= -0.4 ? "neg" : "neutral";
          const prefix = rk.rank <= 3 ? `#${rk.rank} ` : "";
          scorePill = `<span class="tile-score-pill ${cls}" title="Estimated change in win chance (percentage points)">${prefix}${sign}${d.toFixed(1)} pp</span>`;
        } else if (rk.action === "ban") {
          if (rk.pinch_alert) {
            scorePill = `<span class="tile-score-pill pinch" title="Fearless Pool-Pinch Ban Target">🔥 PINCH</span>`;
          } else if (Number(rk.threat) >= 55) {
            const prefix = rk.rank <= 3 ? `#${rk.rank} ` : "";
            scorePill = `<span class="tile-score-pill threat" title="Enemy Ban Threat Index (0-99)">${prefix}BAN ${escapeHtml(rk.threat)}</span>`;
          } else {
            scorePill = `<span class="tile-score-pill neutral" title="Enemy Ban Threat Index (0-99)">BAN ${escapeHtml(rk.threat)}</span>`;
          }
        }
      }
      return `
        <button type="button" class="champ-tile ${disabled ? "disabled" : ""} ${isLocked ? "fearless-locked" : ""} ${rk && rk.rank <= 3 ? "ai-top-fit" : ""}" data-champ="${escapeHtml(c.name)}" data-role="${role}" ${disabled ? (compact ? 'aria-disabled="true"' : "disabled") : ""}>
          ${badge}${scorePill}
          <span class="tile-img" aria-hidden="true"><img src="${compact ? champImgUrl(c.name) : champSplashUrl(c.name)}" alt="" ${compact ? "" : `data-portrait="${champImgUrl(c.name)}"`} data-fallback="${escapeHtml(champInitials(c.name))}" loading="lazy" /></span>
          <span class="tile-meta">
            <span class="tile-name" title="${compact ? "" : escapeHtml(`${c.name} (${(c.roles || []).join("/")})`)}">${escapeHtml(c.name.toUpperCase())}</span>
            <span class="tile-details"><span class="tile-role">${rk?.action === "pick" && rk.off_role ? "Off · " : ""}${role}</span><span class="tile-wr">${winRate}</span></span>
          </span>
        </button>`;
    })
    .join("");
}

async function applyDraftAction(champion, roleHint = "", { fromAi = false } = {}) {
  if (draftActionPending || state.history.length >= 20) return false;
  const turn = getActiveDraftSequence()[state.history.length];
  const knownChampion = state.bootstrap?.champions?.some((item) => item.name === champion);
  if (!turn || state.lastEval?.current_turn?.step !== turn.step || !knownChampion ||
      getAllFearlessLocked().includes(champion) || state.history.some((item) => item.champion === champion)) return false;
  if (turn.action === "pick" && roleHint && !(state.bootstrap?.roles || []).includes(roleHint)) return false;
  if (isAiTurn(turn.side) && !aiTurnPaused && !fromAi) return false;
  cancelDraftAutomation();
  aiTurnPaused = false;
  draftActionPending = true;
  const action = {
    step: turn.step,
    side: turn.side,
    action: turn.action,
    champion,
    role: turn.action === "pick" ? roleHint : "",
  };
  let actionApplied = true;
  state.history.push(action);
  try {
    await evaluateAndRenderDraft();
  } catch (error) {
    actionApplied = false;
    if (state.history[state.history.length - 1] === action) {
      state.history.pop();
      state.aiCoachLog = state.aiCoachLog.filter((entry) => Number(entry.step) !== action.step);
      renderAiCoachLog();
      aiTurnPaused = true;
      if (state.lastEval) renderDraftUI(state.lastEval);
      document.getElementById("liveDemoStatus").textContent = "Draft action was not evaluated. Please try again.";
      document.getElementById("wallStatus").textContent = "Draft action failed. Try again.";
    }
  } finally {
    draftActionPending = false;
  }
  return actionApplied;
}

/* ==================== MACRO SCOUTING & SUMMONER'S RIFT MAP ==================== */

function signedGold(value) {
  return `${value > 0 ? "+" : ""}${value}g`;
}

function goldDirection(value) {
  return value > 0 ? "ahead" : value < 0 ? "behind" : "even";
}

function renderProMacro(macro) {
  const hasSample = (n) => Number.isSafeInteger(n) && n > 0;
  const hasGold = (value, n) => hasSample(n) && Number.isFinite(value);
  const hasRate = (value, n) => hasSample(n) && Number.isFinite(value) && value >= 0 && value <= 100;
  const track = (width, direction = "") => `
    <div class="pro-macro-track${direction ? " diverging" : ""}" aria-hidden="true">
      <span class="${direction}" style="width:${safePercent(width)}%"></span>
    </div>`;
  const metric = (label, text, n, plot = "", unit = "", direction = "") => `
    <div class="pro-macro-metric">
      <span>${escapeHtml(label)} <small>n=${Number.isSafeInteger(n) && n >= 0 ? n : "—"}${unit}</small></span>
      <strong class="${direction}">${escapeHtml(text)}</strong>${plot}
    </div>`;
  const rate = (label, value, n, unit) => hasRate(value, n)
    ? metric(label, `${value}%`, n, track(value), unit)
    : metric(label, "—", n, "", unit);

  const jungle = macro.jungle_prox ?? {};
  const lanes = ["TOP", "MID", "BOT"];
  const share = (lane) => jungle[`${lane.toLowerCase()}_pct`];
  const side = jungle.strong_side;
  const strongSide = lanes.includes(side) && hasRate(share(side), jungle.samples) && share(side) > 0 ? side : "—";
  document.getElementById("proMacroProximity").innerHTML = lanes.map((lane) => rate(lane, share(lane), jungle.samples)).join("")
    + `<div class="pro-macro-side">Strong side: <strong>${escapeHtml(strongSide)}</strong></div>`;

  document.getElementById("proMacroTempo").innerHTML = [
    metric("Avg GD@15", hasGold(macro.avg_gd15, macro.gd15_samples) ? signedGold(macro.avg_gd15) : "—", macro.gd15_samples, "", "", goldDirection(macro.avg_gd15)),
    rate("Ahead +1k@15 win rate", macro.ahead15_win_pct, macro.ahead15_n),
    rate("Behind −1k@15 comeback", macro.behind15_comeback_pct, macro.behind15_n),
  ].join("");
  document.getElementById("proMacroMobility").innerHTML = [
    rate("Support roam (3–14m)", macro.support_roam_pct, macro.support_roam_samples),
    rate("Lane swap (2–5m)", macro.lane_swap_pct, macro.lane_swap_samples),
    rate("60s pre-objective pit control", macro.obj_setup_60s_pct, macro.obj_setup_contests, " contests"),
  ].join("");

  const roles = ["TOP", "JGL", "MID", "BOT", "SUP"].map((role) => {
    const n = macro.lane_gd15_samples?.[role];
    const value = macro.lane_gd15?.[role];
    return { role, n, gold: hasGold(value, n) ? value : null };
  });
  const maxGold = Math.max(1, ...roles.map(({ gold }) => Math.abs(gold ?? 0)));
  document.getElementById("proMacroLanes").innerHTML = roles.map(({ role, n, gold }) => gold === null
    ? metric(role, "—", n)
    : metric(role, signedGold(gold), n, track(Math.abs(gold) / maxGold * 50, goldDirection(gold)))
  ).join("");
}

async function loadAndRenderScouting() {
  const request = ++scoutRequest;
  const tid = state.scoutTeamId || state.redTeamId || state.blueTeamId;
  const dossierUrl = () => {
    const params = new URLSearchParams({
      season: state.scoutSeason,
      side: state.scoutSide,
      patch: state.scoutPatch,
    });
    return `/api/team/${encodeURIComponent(tid)}/dossier?${params}`;
  };
  let d = await apiGet(dossierUrl());
  if (request !== scoutRequest) return;
  const availablePatches = Array.isArray(d.available_patches) ? d.available_patches : [];
  if (state.scoutPatch !== "all" && !availablePatches.some((item) => item.patch === state.scoutPatch)) {
    state.scoutPatch = "all";
    d = await apiGet(dossierUrl());
    if (request !== scoutRequest) return;
  }
  const patchSelect = document.getElementById("scoutPatchSelect");
  patchSelect.innerHTML = `<option value="all">All Patches</option>${availablePatches
    .map((item) => `<option value="${escapeHtml(item.patch)}">Patch ${escapeHtml(item.patch)} (${escapeHtml(item.games)})</option>`)
    .join("")}`;
  patchSelect.value = state.scoutPatch;
  state.scoutDossier = d;

  document.getElementById("scoutSampleBadge").textContent =
    `n = ${d.sample_size} games${d.filters.fallback_used ? " (all-time fallback)" : ""}`;

  const s = d.summary;
  const g3 = s.fearless_game_splits["G3+"];
  document.getElementById("scoutKpiGrid").innerHTML = [
    { lbl: "Win Rate", val: `${s.win_rate}%`, sub: `${s.wins}W – ${s.losses}L (Elo ${d.elo})` },
    { lbl: "Blue vs Red WR", val: `${s.blue_win_rate}% / ${s.red_win_rate}%`, sub: `Blue n=${s.blue_games} · Red n=${s.red_games}` },
    { lbl: "First Void Grubs", val: `${s.first_grub_pct}%`, sub: `Avg ${s.avg_grubs} grubs / game` },
    { lbl: "First Dragon", val: `${s.first_dragon_pct}%`, sub: `Avg ${s.avg_dragons} dragons / game` },
    { lbl: "First Blood / Tower", val: `${s.first_blood_pct}% / ${s.first_tower_pct}%`, sub: `Avg dur ${s.avg_duration_min} min` },
    { lbl: "Scuttle Top / Bot", val: `${s.first_scuttle_top_pct}% / ${s.first_scuttle_bot_pct}%`, sub: `Early river control` },
    { lbl: "Fearless G3+ WR", val: `${g3.win_rate}%`, sub: `${g3.wins}W–${g3.games - g3.wins}L (n=${g3.games})` },
    { lbl: "Vision / Forward", val: `${s.avg_vspm}`, sub: `Forward ${s.avg_forward_pct}%` },
  ]
    .map((k) => `<div class="kpi-card"><div class="kpi-label">${escapeHtml(k.lbl)}</div><div class="kpi-val">${escapeHtml(k.val)}</div><div class="kpi-sub">${escapeHtml(k.sub)}</div></div>`)
    .join("");
  renderProMacro(d.pro_macro ?? {});

  // Draft tendencies
  const dt = d.draft_tendencies;
  const rowList = (items, fmt) =>
    items.length ? items.slice(0, 6).map((x) => `<div class="tend-row"><span>${fmt(x)[0]}</span><span class="mono-chip">${fmt(x)[1]}</span></div>`).join("") : `<div class="muted">No data</div>`;

  document.getElementById("draftTendenciesGrid").innerHTML = `
    <div class="tend-box"><h4>Most Banned Against ${escapeHtml(d.name)}</h4>${rowList(dt.bans_against, (x) => [championLink(x.champion), `${escapeHtml(x.count)} (${escapeHtml(x.pct)}%)`])}</div>
    <div class="tend-box"><h4>Most Banned By ${escapeHtml(d.name)}</h4>${rowList(dt.bans_by, (x) => [championLink(x.champion), `${escapeHtml(x.count)} (${escapeHtml(x.pct)}%)`])}</div>
    <div class="tend-box"><h4>First pick · n=${escapeHtml(dt.first_selections_n)}</h4>${rowList(dt.first_selections, (x) => [championLink(x.champion), `${escapeHtml(x.count)} (${escapeHtml(x.pct)}%)`])}</div>
    <div class="tend-box"><h4>First response · n=${escapeHtml(dt.responses_n)}</h4>${rowList(dt.responses, (x) => [championLink(x.champion), `${escapeHtml(x.count)} (${escapeHtml(x.pct)}%)`])}</div>
    <div class="tend-box"><h4>Detected Flex Picks</h4>${rowList(dt.flex_picks, (x) => [championLink(x.champion), Object.entries(x.roles).map(([r,n]) => `${escapeHtml(r)}:${escapeHtml(n)}`).join(" ")])}</div>
    <div class="tend-box"><h4>Signature Champion Duos</h4>${rowList(dt.top_duos, (x) => [x.pair.map(championLink).join(" + "), `${escapeHtml(x.wins)}-${escapeHtml(x.games - x.wins)} (${escapeHtml(x.win_rate)}%)`])}</div>
  `;

  // Roster Champion Pools
  document.getElementById("rosterPoolsGrid").innerHTML = d.roster
    .map(
      (r) => `
      <div class="player-pool-card">
        <div class="pool-head">
          <div><span class="role-tag">${escapeHtml(r.role)}</span> <strong>${escapeHtml(r.player_name)}</strong></div>
          ${Number.isFinite(r.avg_gd15) ? `<span class="gd15-pill ${goldDirection(r.avg_gd15)}">GD@15 ${escapeHtml(signedGold(r.avg_gd15))}</span>` : ""}
          <span class="status-badge ${r.fearless_risk === "HIGH" ? "CRITICAL" : r.fearless_risk === "MEDIUM" ? "SQUEEZED" : "HEALTHY"}">
            ${escapeHtml(r.proven_champs)} proven · ${escapeHtml(r.fearless_risk)} risk
          </span>
        </div>
        <table class="pool-table">
          <thead><tr><th>Champion</th><th>W-L</th><th>WR%</th><th>Blind%</th><th>KDA</th></tr></thead>
          <tbody>
            ${r.pool
              .slice(0, 7)
              .map(
                (c) => `
              <tr>
                <td>${c.signature ? `<span class="sig-dot" title="Signature pick"></span>` : ""}${championLink(c.champion)}</td>
                <td style="font-family:var(--font-mono)">${escapeHtml(c.wins)}-${escapeHtml(c.losses)}</td>
                <td style="font-family:var(--font-mono);color:${c.win_rate >= 60 ? "var(--green)" : c.win_rate <= 40 ? "var(--red)" : "var(--text)"}">${escapeHtml(c.win_rate)}%</td>
                <td style="font-family:var(--font-mono)">${escapeHtml(c.blind_pct)}%</td>
                <td style="font-family:var(--font-mono)">${escapeHtml(c.kda)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`
    )
    .join("");

  const recentMatches = Array.isArray(d.recent_matches) ? d.recent_matches : [];
  document.getElementById("recentMatchesWrap").innerHTML = recentMatches.length
    ? `<div class="recent-matches-table-wrap">
        <table class="recent-matches-table">
          <thead><tr><th>Date</th><th>Patch</th><th>Event</th><th>Opponent</th><th>Side</th><th>Score / Result</th><th>Drafted 5</th><th>Audit</th></tr></thead>
          <tbody>${recentMatches.map((match) => {
            const result = match.result === "W" ? "W" : "L";
            const champions = (match.champions || []).map((pick) => `
              <span class="recent-draft-pick"><span class="recent-draft-role">${escapeHtml(pick.role)}</span>${pick.champion ? championLink(pick.champion) : "—"}</span>`).join("");
            return `
              <tr>
                <td>${escapeHtml(match.date)}</td>
                <td>${escapeHtml(match.patch)}</td>
                <td>${escapeHtml(match.event)}</td>
                <td>${escapeHtml(match.opponent_name)}</td>
                <td>${escapeHtml(match.side).toUpperCase()}</td>
                <td><span class="recent-match-result ${result === "W" ? "win" : "loss"}">${result}</span><span class="recent-match-score">${escapeHtml(match.team_kills)}-${escapeHtml(match.opp_kills)} · ${escapeHtml(match.duration_min)}m</span></td>
                <td><div class="recent-draft-picks">${champions}</div></td>
                <td><button type="button" class="audit-draft-btn" data-audit-series="${escapeHtml(match.series_id)}" data-audit-game="${escapeHtml(match.game_number)}" data-audit-date="${escapeHtml(match.date)}" data-audit-event="${escapeHtml(match.event)}" data-audit-stage="${escapeHtml(match.stage)}">Audit Draft ↗</button></td>
              </tr>`;
          }).join("")}</tbody>
        </table>
      </div>`
    : `<div class="recent-matches-empty">No recent matches for the selected filters.</div>`;

  const side = d.filters.fallback_used ? "all" : d.filters.side;
  if (state.mapMode !== "kills") {
    const current = state.mapMode === "jungle-red" ? "red" : "blue";
    const other = current === "red" ? "blue" : "red";
    if (side !== "all") state.mapMode = `jungle-${side}`;
    else if (!d.jungle_macro[current].n && d.jungle_macro[other].n) state.mapMode = `jungle-${other}`;
  }
  document.querySelectorAll(".map-toggles .pill").forEach(button => {
    button.disabled = side !== "all" && !["kills", `jungle-${side}`].includes(button.dataset.mapmode);
  });
  updateMapLayers();
}

let mapLayer = "both";

function updateMapLayers() {
  mapLayer = "both";
  document.querySelectorAll(".map-toggles .pill").forEach(button => {
    const active = button.dataset.mapmode === state.mapMode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  const d = state.scoutDossier;
  const kills = state.mapMode === "kills";
  const side = state.mapMode === "jungle-blue" ? "blue" : "red";
  const samples = kills ? d.jungle_macro.early_kills : d.jungle_macro[side].trajectories.filter(t => t.start_side);
  const first = samples.filter(item => kills ? item.is_team_kill : item.start_side === "top").length;
  const second = samples.length - first;
  const legend = document.getElementById("mapLegend");
  const layers = kills
    ? [["kill", "● Kills", first], ["death", "× Deaths", second]]
    : [["top", "━ Top start", first], ["bot", "┄ Bot start", second]];
  legend.innerHTML = layers.map(([id, text, count]) =>
    `<button type="button" class="pill" data-layer="${id}" aria-pressed="true" ${count ? "" : "disabled"}>${text} · ${count}</button>`
  ).join("");
  document.getElementById("mapSample").textContent = kills
    ? `${d.name} · Latest ${samples.length} events before 14:00 · Select a layer to isolate it`
    : `${d.name} · Mean positions from the latest ${samples.length} classified ${side}-side paths · 1:30–5:30`;
  drawRiftMap();
}

function drawRiftMap() {
  const d = state.scoutDossier;
  const canvas = document.getElementById("riftCanvas");
  if (!d || !canvas.clientWidth) return;
  const { ctx, width: W, height: H } = canvasFrame(canvas);
  // Summoner's Rift GRID bounds: x in [0, 15000], y in [-300, 14700]
  const toPx = (x, y) => [(x / 15000) * W, H - ((y + 300) / 15000) * H];

  ctx.clearRect(0, 0, W, H);
  // Real Summoner's Rift minimap underlay with tactical dark scrim (fallback to vector schematic)
  if (riftMapReady) {
    ctx.drawImage(riftMapImg, 0, 0, W, H);
    ctx.fillStyle = "rgba(8, 12, 23, 0.57)";
    ctx.fillRect(0, 0, W, H);
  } else {
    ctx.fillStyle = "#081220";
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = "rgba(148,179,224,0.07)";
    ctx.lineWidth = 1;
    for (let i = 1; i < 6; i++) {
      ctx.beginPath(); ctx.moveTo((W / 6) * i, 0); ctx.lineTo((W / 6) * i, H); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, (H / 6) * i); ctx.lineTo(W, (H / 6) * i); ctx.stroke();
    }
    ctx.strokeStyle = "rgba(0, 180, 255, 0.16)";
    ctx.lineWidth = 34;
    ctx.beginPath();
    ctx.moveTo(...toPx(2200, 12800));
    ctx.lineTo(...toPx(12800, 2200));
    ctx.stroke();
    ctx.strokeStyle = "rgba(148, 179, 224, 0.22)";
    ctx.lineWidth = 14;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath(); ctx.moveTo(...toPx(1200, 2000)); ctx.lineTo(...toPx(1200, 13400)); ctx.lineTo(...toPx(13000, 13400)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(...toPx(2000, 1200)); ctx.lineTo(...toPx(13500, 1200)); ctx.lineTo(...toPx(13500, 13000)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(...toPx(1500, 1500)); ctx.lineTo(...toPx(13500, 13500)); ctx.stroke();
  }

  // Keep landmark labels outside the central crossing of the two mean paths.
  const marker = (gx, gy, label, color, offset) => {
    const [x, y] = toPx(gx, gy);
    ctx.font = "700 11px 'JetBrains Mono', monospace";
    ctx.textAlign = "center";
    const w = ctx.measureText(label).width + 12;
    const cx = Math.min(W - w / 2 - 3, Math.max(w / 2 + 3, x));
    ctx.beginPath();
    ctx.arc(x, y, 6, 0, Math.PI * 2);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.beginPath();
    ctx.roundRect(cx - w / 2, y + offset - 9, w, 18, 6);
    ctx.fillStyle = "rgba(10,13,19,.88)";
    ctx.fill();
    ctx.fillStyle = color;
    ctx.fillText(label, cx, y + offset + 4);
  };
  marker(1300, 1300, "BLUE", "#8cd2ff", -19);
  marker(13700, 13700, "RED", "#ffa1ae", 19);
  marker(5000, 10400, "GRUBS", "#deb9ff", -19);
  marker(9800, 4400, "DRAGON", "#ffdf88", 19);

  const sidebar = document.getElementById("mapStatsSidebar");
  const bars = (title, rows, unit = "%") => `<div class="stat-box"><h4>${escapeHtml(title)}</h4>
    ${rows.map(([label, value, color, pct = value]) => `<div class="bar-row">
      <span class="bar-lbl">${label}</span>
      <div class="bar-bg"><div class="bar-fg" style="background:${color};width:${safePercent(pct)}%"></div></div>
      <span class="bar-val">${escapeHtml(value)}${unit}</span>
    </div>`).join("")}</div>`;
  const ps = d.summary.plate_share;
  const plates = bars("Turret plate share", [["Top", ps.top, "var(--blue)"], ["Mid", ps.mid, "var(--gold)"], ["Bot", ps.bot, "var(--red)"]]);
  const visible = layer => mapLayer === "both" || mapLayer === layer;
  if (state.mapMode === "kills") {
    const pts = d.jungle_macro.early_kills || [];
    const kills = pts.filter(k => k.is_team_kill).length;
    const deaths = pts.length - kills;
    canvas.setAttribute("aria-label", `${d.name} before 14 minutes · ${kills} kills, ${deaths} deaths. Layer: ${mapLayer}`);
    const r = W < 350 ? 3 : 4;
    ctx.lineCap = "round";
    for (const k of pts) {
      if (!visible(k.is_team_kill ? "kill" : "death")) continue;
      const [x, y] = toPx(k.x, k.y);
      ctx.beginPath();
      if (k.is_team_kill) {
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(78,240,181,.78)";
        ctx.fill();
      } else {
        ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r);
        ctx.moveTo(x + r, y - r); ctx.lineTo(x - r, y + r);
      }
      ctx.strokeStyle = "rgba(5,12,18,.68)";
      ctx.lineWidth = k.is_team_kill ? 1 : 3.5;
      ctx.stroke();
      if (!k.is_team_kill) {
        ctx.strokeStyle = "#ff8696";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    }
    sidebar.innerHTML = (pts.length ? bars("Early events", [
      ["Kills", kills, "var(--green)", 100 * kills / pts.length],
      ["Deaths", deaths, "var(--red)", 100 * deaths / pts.length],
    ], "") : '<p class="muted">No early events recorded for these filters.</p>') + plates;
    return;
  }

  const sideKey = state.mapMode === "jungle-blue" ? "blue" : "red";
  const jm = d.jungle_macro[sideKey];
  const buckets = ["90", "135", "180", "225", "270", "330"];
  const colors = { top: "#65d6ff", bot: "#ffd27d" };
  canvas.setAttribute("aria-label", `${d.name} on ${sideKey} · Mean jungle positions · ${mapLayer} starts. Ring marks the first sample, solid dot the last.`);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  for (const tr of jm.trajectories) {
    if (!tr.start_side || !visible(tr.start_side)) continue;
    ctx.strokeStyle = colors[tr.start_side] + "20";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    for (const b of buckets) {
      if (tr.traj[b]) ctx.lineTo(...toPx(...tr.traj[b]));
    }
    ctx.stroke();
  }

  for (const key of ["top", "bot"]) {
    const path = jm.mean_paths[key];
    if (!path || !visible(key)) continue;
    const pixels = path.map(([x, y]) => toPx(x, y));
    ctx.beginPath();
    for (const pt of pixels) ctx.lineTo(...pt);
    ctx.strokeStyle = "#101624";
    ctx.lineWidth = 6;
    ctx.stroke();
    ctx.strokeStyle = colors[key];
    ctx.lineWidth = 3;
    if (key === "bot") ctx.setLineDash([6, 5]);
    ctx.stroke();
    ctx.setLineDash([]);
    pixels.forEach(([x, y], index) => {
      const start = index === 0, end = index === pixels.length - 1;
      ctx.beginPath();
      ctx.arc(x, y, start ? 7 : end ? 6 : 3, 0, Math.PI * 2);
      ctx.fillStyle = start ? "#101624" : colors[key];
      ctx.fill();
      ctx.strokeStyle = start ? colors[key] : end ? "#fff" : "#101624";
      ctx.lineWidth = start ? 3 : end ? 2 : 1;
      ctx.stroke();
    });
  }

  const side = sideKey === "blue" ? "Blue" : "Red";
  const starts = jm.n ? bars(`${side} starts · n=${jm.n}`, [
    ["Top", jm.top_start_pct, colors.top], ["Bot", jm.bot_start_pct, colors.bot],
  ]) : `<p class="muted">No ${side} starts for these filters.</p>`;
  const presence = jm.presence_n ? bars(`Sector 3:30–4:30 · n=${jm.presence_n}`, [
    ["Top", jm.gank_zone_pct.top, "var(--blue)"], ["Mid", jm.gank_zone_pct.mid, "var(--gold)"],
    ["Bot", jm.gank_zone_pct.bot, "var(--red)"],
  ]) : '<p class="muted">No sector samples.</p>';
  sidebar.innerHTML = starts + presence + plates;
}
/* ==================== HOW TO WIN COACH BRIEF ==================== */

async function loadAndRenderBrief() {
  const request = ++briefRequest;
  const ourTeamId = state.blueTeamId;
  const oppTeamId = state.redTeamId;
  const headline = document.getElementById("briefHeadline");
  const content = document.getElementById("briefContent");
  content.innerHTML = `<div class="card muted">Loading pre-series coach brief…</div>`;
  try {
    const data = await apiGet(`/api/matchup/how-to-win?our_team_id=${encodeURIComponent(ourTeamId)}&opp_team_id=${encodeURIComponent(oppTeamId)}`);
    if (request !== briefRequest) return;
    headline.textContent = `How to Win: ${data.our_team.name} vs ${data.opp_team.name}`;

    const h2h = data.head_to_head;
    const tempoSummary = (team) => {
      const summary = data.summary?.[team];
      if (!summary?.gd15_samples) return "No GD@15 sample";
      const conversion = summary.ahead15_n ? `${summary.ahead15_win_pct}% (n=${summary.ahead15_n})` : "—";
      return `Gold lead at 15 min ${signedGold(summary.avg_gd15)} (n=${summary.gd15_samples}) · Wins from 1k ahead ${conversion}`;
    };
    const sample = team => `${team.name} · ${team.fallback_used ? "all seasons" : "2026"} (n=${team.sample})`;
    const deep = split => split.games ? `${split.win_rate}%` : "—";
    const ours = data.our_fearless_splits["G3+"], theirs = data.opp_fearless_splits["G3+"];
    content.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">Head-to-Head (25–26)</div><div class="kpi-val">${escapeHtml(h2h.our_wins)} – ${escapeHtml(h2h.opp_wins)}</div><div class="kpi-sub">Total ${escapeHtml(h2h.games)} pro games</div></div>
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(data.our_team.name)} (On Blue)</div><div class="kpi-val" style="color:var(--blue)">${escapeHtml(data.pre_draft_odds.our_blue_win_pct)}%</div><div class="kpi-sub">Pre-draft vs ${escapeHtml(data.opp_team.name)} (Red)</div></div>
      <div class="kpi-card"><div class="kpi-label">${escapeHtml(data.our_team.name)} (On Red)</div><div class="kpi-val" style="color:var(--gold)">${escapeHtml(data.pre_draft_odds.our_red_win_pct)}%</div><div class="kpi-sub">Pre-draft vs ${escapeHtml(data.opp_team.name)} (Blue)</div></div>
      <div class="kpi-card"><div class="kpi-label">Game 3–5 win rate</div><div class="kpi-val">${escapeHtml(deep(ours))} vs ${escapeHtml(deep(theirs))}</div><div class="kpi-sub">Our n=${escapeHtml(ours.games)} · Opponent n=${escapeHtml(theirs.games)}</div></div>
    </div>

    <div class="wc-grid">
      ${data.win_conditions
        .map(
          (w) => `
        <div class="wc-card">
          <div class="wc-badge">${escapeHtml(w.badge)}</div>
          <h3>${escapeHtml(w.title)}</h3>
          <p class="muted" style="color:#c9d8f2;font-size:13px;">${escapeHtml(w.detail)}</p>
        </div>`
        )
        .join("")}
    </div>

    <div class="card">
      <div class="panel-head">
        <div>
          <h3>Side-by-Side Macro Comparison: ${escapeHtml(data.our_team.name)} vs ${escapeHtml(data.opp_team.name)}</h3>
          <span class="muted">${escapeHtml(sample(data.our_team))} vs ${escapeHtml(sample(data.opp_team))}</span>
        </div>
      </div>
      <p class="muted">${escapeHtml(data.our_team.name)}: ${escapeHtml(tempoSummary("our"))}<br>${escapeHtml(data.opp_team.name)}: ${escapeHtml(tempoSummary("opp"))}</p>
      <div class="mirror-list">
        ${(data.macro_comparison || [])
          .map(
            (m) => `
          <div class="mirror-row">
            <span class="mirror-val blue">${m.our_samples === 0 ? "—" : escapeHtml(`${m.our}${m.unit}`)}</span>
            <div class="mirror-track left"><div class="mirror-fill-blue" style="width:${safePercent(m.our)}%"></div></div>
            <span class="mirror-lbl">${escapeHtml(m.metric)}${m.our_samples != null ? `<small> n=${escapeHtml(m.our_samples)} / ${escapeHtml(m.opp_samples)}</small>` : ""}</span>
            <div class="mirror-track"><div class="mirror-fill-red" style="width:${safePercent(m.opp)}%"></div></div>
            <span class="mirror-val red">${m.opp_samples === 0 ? "—" : escapeHtml(`${m.opp}${m.unit}`)}</span>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="brief-two">
      <div class="card">
        <h3>Phase 1 Priority Ban Targets (Deny ${escapeHtml(data.opp_team.name)})</h3>
        <div style="margin-top:8px;">
          ${data.priority_bans
            .map(
              (b) => `<div class="tend-row"><span>${championLink(b.champion)} <span class="role-tag">${escapeHtml(b.role)}</span> ${escapeHtml(b.player)}</span><span class="mono-chip" style="color:var(--red)">${escapeHtml(b.record)}</span></div>`
            )
            .join("")}
        </div>
      </div>
      <div class="card">
        <h3>${escapeHtml(data.our_team.name)} Signature Power Picks</h3>
        <div style="margin-top:8px;">
          ${data.our_power_picks
            .map(
              (p) => `<div class="tend-row"><span>${championLink(p.champion)} <span class="role-tag">${escapeHtml(p.role)}</span> ${escapeHtml(p.player)}</span><span class="mono-chip" style="color:var(--green)">${escapeHtml(p.record)}</span></div>`
            )
            .join("")}
        </div>
      </div>
    </div>

    <div class="card">
      <h3>Recent Head-to-Head Games &amp; Side Notes</h3>
      <p class="muted" style="margin:6px 0 10px;">${escapeHtml(data.side_note)}</p>
      ${
        h2h.recent.length
          ? `<table class="metric-table"><thead><tr><th>Date</th><th>Event</th><th>Game</th><th>Patch</th><th>Our Side</th><th>Winner</th></tr></thead><tbody>
              ${h2h.recent
                .map(
                  (g) => `<tr><td style="font-family:var(--font-mono)">${escapeHtml(g.date)}</td><td>${escapeHtml(g.event)}</td><td>G${escapeHtml(g.game_number)}</td><td>${escapeHtml(g.patch)}</td><td>${escapeHtml(g.our_side).toUpperCase()}</td><td><strong>${escapeHtml(g.winner)}</strong></td></tr>`
                )
                .join("")}
            </tbody></table>`
          : `<div class="muted">No direct head-to-head games between these two teams in the 2025–2026 GRID dataset.</div>`
      }
    </div>
    `;
  } catch (error) {
    if (request !== briefRequest) return;
    headline.textContent = "How to Win Brief";
    content.innerHTML = `<div class="card muted">Unable to load the pre-series coach brief. Please try again.</div>`;
  }
}

/* ==================== METHODOLOGY TAB ==================== */

function renderCalibrationSvg(bins) {
  if (!Array.isArray(bins) || !bins.length) return "";
  const W = 380, H = 210, padL = 40, padR = 16, padT = 16, padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const sx = (pct) => padL + (Math.max(0, Math.min(100, pct)) / 100) * plotW;
  const sy = (pct) => padT + (1 - Math.max(0, Math.min(100, pct)) / 100) * plotH;
  const gridTicks = [0, 25, 50, 75, 100].map((t) => {
    const x = sx(t).toFixed(1), y = sy(t).toFixed(1);
    return `
      <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="rgba(255,255,255,0.08)" stroke-width="1"/>
      <line x1="${x}" y1="${padT}" x2="${x}" y2="${H - padB}" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>
      <text x="${padL - 6}" y="${Number(y) + 3}" text-anchor="end" fill="#9aa8c4" font-size="9" font-family="JetBrains Mono, monospace">${t}%</text>
      <text x="${x}" y="${H - padB + 14}" text-anchor="middle" fill="#9aa8c4" font-size="9" font-family="JetBrains Mono, monospace">${t}%</text>`;
  }).join("");
  const pts = bins.map((b) => `${sx(b.pred_pct).toFixed(1)},${sy(b.actual_pct).toFixed(1)}`).join(" ");
  const dots = bins.map((b, idx) => {
    const cx = sx(b.pred_pct), cy = sy(b.actual_pct);
    const above = idx % 2 === 1;
    const dx = idx === 3 ? -8 : idx === 4 ? 4 : 0;
    const labelY = above ? cy - 9 : cy + 15;
    return `
      <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="5" fill="#46a3ff" stroke="#ffffff" stroke-width="1.5">
        <title>${escapeHtml(b.label)} (n=${escapeHtml(b.n)}): Predicted ${escapeHtml(b.pred_pct)}% vs Actual ${escapeHtml(b.actual_pct)}%</title>
      </circle>
      <text x="${(cx + dx).toFixed(1)}" y="${labelY.toFixed(1)}" text-anchor="middle" fill="#e6eeff" font-size="9" font-family="JetBrains Mono, monospace">${escapeHtml(b.actual_pct)}%</text>`;
  }).join("");
  return `
    <svg class="calibration-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Probability calibration reliability diagram across 5 held-out quintiles">
      ${gridTicks}
      <line x1="${sx(0)}" y1="${sy(0)}" x2="${sx(100)}" y2="${sy(100)}" stroke="rgba(235,194,110,0.6)" stroke-width="1.5" stroke-dasharray="4 4"/>
      <polyline points="${pts}" fill="none" stroke="#46a3ff" stroke-width="2.5" stroke-linejoin="round"/>
      ${dots}
      <text x="${padL + plotW / 2}" y="${H - 4}" text-anchor="middle" fill="#9aa8c4" font-size="9.5">Predicted Blue Win Probability</text>
      <text x="11" y="${padT + plotH / 2}" text-anchor="middle" fill="#9aa8c4" font-size="9.5" transform="rotate(-90 11 ${padT + plotH / 2})">Actual Pro Win %</text>
    </svg>`;
}

function renderMethodology() {
  const v = state.bootstrap.model_validation;
  const ablationRows = (v.ablation || [])
    .map((model) => {
      const isFullModel = model.name === "FearlessLens Full Macro + Draft (12 feats)";
      return `
        <tr class="${isFullModel ? "model-winner" : ""}">
          <td>${isFullModel ? `<strong>${escapeHtml(model.name)}</strong>` : escapeHtml(model.name)}</td>
          <td>${(model.accuracy * 100).toFixed(1)}%</td>
          <td>${model.brier.toFixed(4)}</td>
          <td>${model.logloss.toFixed(4)}</td>
          <td>${model.auc.toFixed(4)}</td>
        </tr>`;
    })
    .join("");
  const ci = v.bootstrap_ci_vs_elo || {};
  const fmtSigned = (num, digits) => `${Number(num) >= 0 ? "+" : ""}${Number(num).toFixed(digits)}`;
  const ciHtml = ci.resamples
    ? `<div class="bootstrap-ci-grid">
        <div class="ci-tile">
          <span class="ci-k">Accuracy Lift vs Elo</span>
          <strong class="ci-v pos">${fmtSigned(ci.acc_diff_pp, 1)} pp</strong>
          <span class="ci-sub">95% CI [${fmtSigned(ci.acc_ci_low_pp, 1)}, ${fmtSigned(ci.acc_ci_high_pp, 1)}] · beats Elo ${(Number(ci.p_beats_elo_acc) * 100).toFixed(1)}%</span>
        </div>
        <div class="ci-tile">
          <span class="ci-k">Brier Improvement ↓</span>
          <strong class="ci-v pos">${fmtSigned(ci.brier_gain, 4)}</strong>
          <span class="ci-sub">95% CI [${fmtSigned(ci.brier_ci_low, 4)}, ${fmtSigned(ci.brier_ci_high, 4)}] · beats Elo ${(Number(ci.p_beats_elo_brier) * 100).toFixed(1)}%</span>
        </div>
        <div class="ci-tile">
          <span class="ci-k">Expected Calib. Error</span>
          <strong class="ci-v">${(Number(v.model_ece || 0) * 100).toFixed(1)}%</strong>
          <span class="ci-sub">5 equal quintiles (n=77–78/bin) · ${escapeHtml(ci.resamples)} paired resamples</span>
        </div>
      </div>`
    : "";
  const splitRows = (v.series_game_splits || [])
    .map((s) => {
      const diffPp = (Number(s.model_accuracy) - Number(s.elo_accuracy)) * 100;
      const isDeep = String(s.label).includes("3–5");
      return `
        <tr class="${isDeep ? "model-winner" : ""}">
          <td>${isDeep ? `<strong>${escapeHtml(s.label)}</strong>` : escapeHtml(s.label)}</td>
          <td>${escapeHtml(s.n)}</td>
          <td>${(Number(s.model_accuracy) * 100).toFixed(1)}%</td>
          <td>${(Number(s.elo_accuracy) * 100).toFixed(1)}%</td>
          <td class="nowrap-cell"><strong>${diffPp >= 0 ? "+" : ""}${diffPp.toFixed(1)} pp</strong></td>
          <td>${Number(s.model_brier).toFixed(4)}</td>
        </tr>`;
    })
    .join("");
  document.getElementById("methodologyContent").innerHTML = `
    <div class="card">
      <h3>Walk-Forward ML Draft Model Validation (Zero Data Leakage)</h3>
      <p class="muted" style="margin:6px 0 10px;">
        Tested on completed drafts. Each game's team and champion statistics use earlier games only. Live partial drafts and retrospective replays use the final model and are estimates.
      </p>
      <table class="metric-table">
        <thead><tr><th>Model</th><th>Accuracy</th><th>Brier ↓</th><th>Log Loss ↓</th><th>ROC-AUC ↑</th></tr></thead>
        <tbody>${ablationRows}</tbody>
      </table>
      <p class="muted" style="margin-top:10px;font-family:var(--font-mono);font-size:11.5px;">
        Total Valid Games: ${escapeHtml(v.total_games)} · Train: ${escapeHtml(v.train_games)} · Out-of-Sample Test: ${escapeHtml(v.test_games)} (${escapeHtml(v.test_period)}) · Blue-side prior: ${(v.blue_prior_rate * 100).toFixed(1)}%
      </p>
    </div>

    <div class="card">
      <h3>Probability Calibration &amp; 95% Bootstrap CI vs Elo</h3>
      <p class="muted" style="margin:6px 0 10px;">
        Each point compares predicted Blue win chance with actual wins in one fifth of the test games. Gold shows perfect calibration. The intervals below resample the same games for both models.
      </p>
      ${renderCalibrationSvg(v.calibration_bins)}
      ${ciHtml}
    </div>

    <div class="card">
      <h3>Fearless Series-Depth Validation (Game 1 vs Deep Game 3–5)</h3>
      <p class="muted" style="margin:6px 0 10px;">
        Games 3–5 show the largest observed accuracy lift over Elo. These smaller groups describe performance by series stage and cannot establish which features caused the difference.
      </p>
      <table class="metric-table">
        <thead><tr><th>Series Stage</th><th>n</th><th>FearlessLens</th><th>Elo Only</th><th>Lift</th><th>Brier ↓</th></tr></thead>
        <tbody>${splitRows}</tbody>
      </table>
    </div>

    <div class="card">
      <h3>GRID Data Engineering &amp; License Governance</h3>
      <ul style="margin:10px 0 0 18px;display:flex;flex-direction:column;gap:8px;color:#c9d8f2;">
        <li><strong>Streaming zstd ETL:</strong> Parses all 745 official LoL series feeds (~1,697 valid finished games) directly from compressed <code>.jsonl.zst</code> streams without expanding raw files to disk.</li>
        <li><strong>Strict Data Hygiene:</strong> Filters out <code>session_valid=false</code> feeds, drops rolled-back games (<code>series-!started-game</code>), isolates multi-session feeds (e.g., 2885343), and unifies team aliases by GRID ID.</li>
        <li><strong>Coordinate Role &amp; Jungle Pathing Solver:</strong> Combines neutral monster CS, support items/vision, Season 16 lane quests, and 2:00–9:00 Summoner's Rift <code>(x, y)</code> lane geometry for deterministic 5-role assignment and 1:30–5:30 first-clear trajectories.</li>
        <li><strong>Hard Fearless Verification:</strong> 99.1% (551/556) of multi-game series in the corpus follow Hard Fearless Draft rules — our Pool-Pinch Radar directly models Game 3–5 champion pool exhaustion.</li>
        <li><strong>GRID Hackathon Data Terms Compliance:</strong> Built exclusively with the official Cloud9 × GRID Sky's The Limit Hackathon 2026 starter dataset for hackathon modeling under organizer-confirmed permissions. Raw GRID files remain strictly outside git (loaded via <code>STL_DATA_DIR</code> or ephemeral cloud build). Not endorsed by Riot Games.</li>
      </ul>
    </div>
  `;
}

/* ==================== POST-SERIES DRAFT AUDIT & REPLAY ==================== */

async function loadAndRenderAudit(seriesId = "", gameNumber = null) {
  const sid = seriesId || state.auditSeriesId || document.getElementById("auditSeriesSelect").value;
  if (!sid) return;
  const request = ++auditRequest;
  state.auditSeriesId = sid;
  document.getElementById("auditSeriesSelect").value = sid;
  const data = await apiGet(`/api/series/${encodeURIComponent(sid)}/audit`);
  if (request !== auditRequest || state.auditSeriesId !== sid) return;
  state.auditData = data;
  if (gameNumber !== null) {
    const targetIndex = data.games.findIndex((game) => Number(game.game_number) === Number(gameNumber));
    state.auditGameIdx = targetIndex >= 0 ? targetIndex : 0;
  } else {
    state.auditGameIdx = Math.min(state.auditGameIdx, Math.max(0, data.games.length - 1));
  }

  document.getElementById("auditSeriesMeta").textContent =
    `${data.date} · ${data.event} (${data.stage}) · ${data.games.length} Games`;

  renderAuditGamesStrip();
  renderAuditSelectedGame();
}

function activateTab(tabName) {
  hideChampHover();
  const wasDraft = isDraftView();
  const draft = tabName === "draft" || tabName === "stagewall";
  const changed = !document.getElementById(`tab-${tabName}`).classList.contains("active");
  if (!draft) {
    cancelDraftAutomation();
    demoLoadToken++;
    replayLoadToken++;
  }
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    const active = tab.dataset.tab === tabName;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });
  const activeTab = document.querySelector(`.nav-tab[data-tab="${tabName}"]`);
  document.querySelector(".app-shell").classList.toggle("stagewall-active", tabName === "stagewall");
  if (tabName === "stagewall" && state.lastEval) renderStageWall(state.lastEval);
  const sectionTitle = document.getElementById("activeSectionTitle");
  if (activeTab && sectionTitle) sectionTitle.textContent = activeTab.textContent.trim();
  if (changed) {
    activeTab?.scrollIntoView({ block: "nearest", inline: "nearest" });
    scrollToStage();
  }
  if (draft && !wasDraft && state.lastEval && Number(state.lastEval.step_index) === state.history.length) {
    scheduleDraftAutomation(state.lastEval);
  }
}

function scrollToStage() {
  // On tablets the sidebar stacks above the board. Land on the decision.
  const stage = document.querySelector(".app-stage");
  const top = window.matchMedia("(max-width: 1024px)").matches
    ? window.scrollY + stage.getBoundingClientRect().top : 0;
  window.scrollTo({ top, behavior: "instant" });
}

async function openDraftAuditForMatch(button) {
  const seriesId = button.dataset.auditSeries;
  const gameNumber = Number(button.dataset.auditGame);
  const select = document.getElementById("auditSeriesSelect");
  if (!Array.from(select.options).some((option) => option.value === seriesId)) {
    const option = document.createElement("option");
    option.value = seriesId;
    option.textContent = `${button.dataset.auditDate} · ${button.dataset.auditEvent} (${button.dataset.auditStage}) · Series ${seriesId}`;
    select.add(option);
  }
  state.auditSeriesId = seriesId;
  select.value = seriesId;

  activateTab("audit");

  await loadAndRenderAudit(seriesId, gameNumber);
}

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-audit-series]");
  if (button) await openDraftAuditForMatch(button);
});

function renderAuditGamesStrip() {
  const d = state.auditData;
  if (!d) return;
  const wrap = document.getElementById("auditGamesStrip");
  wrap.innerHTML = d.games
    .map((g, idx) => {
      const shiftSign = g.draft_shift_blue_pp >= 0 ? "+" : "";
      const shiftCol = g.draft_shift_blue_pp >= 0 ? "var(--blue)" : "var(--red)";
      return `
        <button class="audit-game-card ${idx === state.auditGameIdx ? "active" : ""}" data-gidx="${idx}">
          <div class="audit-game-top">
            <strong>GAME ${escapeHtml(g.game_number)}</strong>
            <span class="mono-chip">${escapeHtml(g.duration_min)}m · ${escapeHtml(g.blue_kills)}-${escapeHtml(g.red_kills)}</span>
          </div>
          <div style="font-size:12px;margin-bottom:4px;">
            <span style="color:var(--blue)">${escapeHtml(g.blue_team_name)}</span> vs <span style="color:var(--red)">${escapeHtml(g.red_team_name)}</span>
          </div>
          <div class="muted" style="font-size:11.5px;">
            Winner: <strong style="color:var(--green)">${escapeHtml(g.winner_team_name)}</strong> (${escapeHtml(g.winner_side).toUpperCase()})
          </div>
          <div style="font-family:var(--font-mono);font-size:11.5px;margin-top:4px;">
            Blue ${escapeHtml(g.pre_draft_blue_pct)}% → ${escapeHtml(g.post_draft_blue_pct)}%
            <span style="color:${shiftCol}">(${shiftSign}${escapeHtml(g.draft_shift_blue_pp)} pp)</span>
          </div>
        </button>`;
    })
    .join("");

  wrap.querySelectorAll(".audit-game-card").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.auditGameIdx = Number(btn.dataset.gidx);
      renderAuditGamesStrip();
      renderAuditSelectedGame();
    });
  });
}

// Draw in CSS pixels at the display's pixel density, including after a tab resize.
function canvasFrame(canvas) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const scale = window.devicePixelRatio || 1;
  const ctx = canvas.getContext("2d");
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  ctx.scale(scale, scale);
  return { ctx, width, height };
}

let auditStep = 0;

function drawAuditChart() {
  const game = state.auditData?.games[state.auditGameIdx];
  const canvas = document.getElementById("auditCanvas");
  if (!game || !canvas.clientWidth) return;
  const { ctx, width, height } = canvasFrame(canvas);
  const points = game.timeline;
  const last = points.length - 1;
  const selected = points[auditStep];
  const biggest = game.biggest_swing?.step;
  const left = 42, right = width - 19, top = 37, bottom = height - 30;
  const values = points.map(p => p.blue_win_pct);
  const low = Math.max(0, Math.floor((Math.min(...values) - 3) / 5) * 5);
  const high = Math.min(100, Math.ceil((Math.max(...values) + 3) / 5) * 5);
  const x = step => left + (right - left) * step / last;
  const y = pct => top + (bottom - top) * (high - pct) / (high - low);
  const line = (x1, y1, x2, y2, color, weight = 1) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = weight;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  };

  ctx.font = "600 11px 'JetBrains Mono', monospace";
  ctx.textAlign = "center";
  // Use recorded actions, including games with fewer than 20 recorded steps.
  for (let start = 1; start <= last;) {
    let end = start;
    const ban = points[start].type === "ban";
    while (end < last && points[end + 1].type === points[start].type) end++;
    const x1 = x(start - 0.5), x2 = x(Math.min(last, end + 0.5));
    ctx.fillStyle = ban ? "rgba(244,130,150,.055)" : "rgba(91,182,255,.065)";
    ctx.fillRect(x1, 5, x2 - x1, bottom - 5);
    ctx.fillStyle = ban ? "#ffadbb" : "#a5d8ff";
    ctx.fillText(ban ? "BAN" : "PICK", (x1 + x2) / 2, 21);
    start = end + 1;
  }
  ctx.textAlign = "right";
  const interval = high - low > 30 ? 10 : 5;
  for (let pct = Math.ceil(low / interval) * interval; pct <= high; pct += interval) {
    const baseline = pct === 50;
    ctx.setLineDash(baseline ? [5, 4] : []);
    line(left, y(pct), right, y(pct), baseline ? "#adb9cd88" : "#d1e5ff22");
    ctx.fillStyle = "#c3cfdf";
    ctx.fillText(`${pct}%`, left - 7, y(pct) + 4);
  }
  ctx.setLineDash([]);
  const fill = ctx.createLinearGradient(0, top, 0, bottom);
  fill.addColorStop(0, "rgba(91,191,255,.26)");
  fill.addColorStop(1, "rgba(91,191,255,.02)");
  ctx.beginPath();
  points.forEach(p => ctx.lineTo(x(p.step), y(p.blue_win_pct)));
  ctx.strokeStyle = "#70caff";
  ctx.lineWidth = 2.5;
  ctx.lineJoin = "round";
  ctx.stroke();
  ctx.lineTo(right, bottom);
  ctx.lineTo(left, bottom);
  ctx.fillStyle = fill;
  ctx.fill();

  ctx.textAlign = "center";
  for (const p of points) {
    const px = x(p.step), py = y(p.blue_win_pct);
    const key = p.step === biggest, active = p.step === auditStep;
    const color = key ? "#ffcf78" : active ? "#fff" : "#9adaff";
    if (active || key) line(px, top, px, bottom, color + "99", 1.5);
    ctx.beginPath();
    ctx.arc(px, py, active ? 6 : key ? 5 : p.type === "pick" ? 3.8 : 2.6, 0, Math.PI * 2);
    ctx.fillStyle = key || active || p.type === "pick" ? color : "#121a28";
    ctx.fill();
    ctx.strokeStyle = active ? "#fff" : key ? "#ffcf78" : "#5baae0";
    ctx.lineWidth = active ? 2 : 1;
    ctx.stroke();
    const stride = width < 460 ? 5 : width < 750 ? 2 : 1;
    if (p.step % stride === 0 || p.step === last && last % stride > stride / 2) {
      ctx.fillStyle = active || key ? color : "#bdc9db";
      ctx.fillText(String(p.step), px, height - 10);
    }
  }

  const label = selected.side === "red" ? game.red_team_name : game.blue_team_name;
  const turn = auditStep ? `${label} ${selected.type === "ban" ? "banned" : "picked"} ${selected.champion}` : "Before draft";
  const change = selected.delta_blue_pp;
  const detail = `Step ${auditStep} · ${turn} · Blue ${selected.blue_win_pct}% (${change > 0 ? "+" : ""}${change} pp)`;
  document.getElementById("auditReadout").textContent = detail;
  canvas.setAttribute("aria-valuemax", last);
  canvas.setAttribute("aria-valuenow", auditStep);
  canvas.setAttribute("aria-valuetext", detail);
  const fork = document.getElementById("auditForkBtn");
  fork.textContent = `Fork from Step ${Math.max(1, auditStep)} ↗`;
  fork.disabled = !canFork(game, Math.max(1, auditStep));
  canvas.onclick = event => {
    const ratio = (event.offsetX - left) / (right - left);
    auditStep = Math.max(0, Math.min(last, Math.round(ratio * last)));
    drawAuditChart();
  };
  canvas.onkeydown = event => {
    const steps = { ArrowLeft: auditStep - 1, ArrowDown: auditStep - 1, ArrowRight: auditStep + 1,
      ArrowUp: auditStep + 1, Home: 0, End: last };
    if (!Object.hasOwn(steps, event.key)) return;
    event.preventDefault();
    auditStep = Math.max(0, Math.min(last, steps[event.key]));
    drawAuditChart();
  };
}

function canFork(game, step) {
  const sequence = getActiveDraftSequence(game.timeline[1]?.side);
  return game.timeline.slice(1, step).every((p, i) =>
    p.type === sequence[i]?.action && p.side === sequence[i].side &&
    (p.type !== "pick" || !game.fearless_locked_before.includes(p.champion)));
}

function renderAuditSelectedGame() {
  const d = state.auditData;
  if (!d || !d.games.length) return;
  const g = d.games[state.auditGameIdx];

  document.getElementById("auditChartTitle").textContent =
    `Game ${g.game_number} Draft Audit: ${g.blue_team_name} (Blue) vs ${g.red_team_name} (Red)`;
  document.getElementById("auditChartSub").textContent =
    `Patch ${g.patch} · ${g.fearless_locked_before.length} locked · Winner: ${g.winner_team_name} · Current model applied to the recorded draft`;

  const shiftSign = g.draft_shift_blue_pp >= 0 ? "+" : "";
  document.getElementById("auditShiftBadges").innerHTML = `
    <span class="mono-chip">Pre-Draft Blue: ${escapeHtml(g.pre_draft_blue_pct)}%</span>
    <span class="mono-chip gold">Post-Draft Blue: ${escapeHtml(g.post_draft_blue_pct)}% (${shiftSign}${escapeHtml(g.draft_shift_blue_pp)} pp)</span>
  `;

  const tl = g.timeline;
  auditStep = g.biggest_swing?.step ?? 0;
  document.getElementById("auditAxisTitle").textContent = `${g.blue_team_name} · Blue win chance`;
  drawAuditChart();
  // Callout bar
  const big = g.biggest_swing;
  const callouts = [];
  if (big) {
    const sgn = big.delta_blue_pp >= 0 ? "+" : "";
    callouts.push(`<button type="button" class="callout-chip gold" id="auditBiggest">Biggest swing · #${escapeHtml(big.step)} ${escapeHtml(big.champion)} · Blue ${sgn}${escapeHtml(big.delta_blue_pp)} pp</button>`);
  }
  if (g.squeezed_roles && g.squeezed_roles.length) {
    callouts.push(`<div class="callout-chip">Fearless Pool Squeeze entering G${escapeHtml(g.game_number)}: ${g.squeezed_roles.slice(0, 3).map(escapeHtml).join(" · ")}</div>`);
  } else {
    callouts.push(`<div class="callout-chip">No pool warnings entering Game ${escapeHtml(g.game_number)}</div>`);
  }
  if (!canFork(g, tl.length)) {
    callouts.push('<div class="callout-chip">Only turns with a complete, legal Fearless history can be forked.</div>');
  }
  document.getElementById("auditCalloutBar").innerHTML = callouts.join("");
  document.getElementById("auditBiggest")?.addEventListener("click", () => {
    auditStep = big.step;
    drawAuditChart();
  });

  // Turn-by-turn breakdown table with Fork button
  const rowsHtml = tl
    .filter((pt) => pt.step > 0)
    .map((pt) => {
      const sgn = pt.delta_blue_pp > 0 ? "+" : "";
      const dCol = pt.delta_blue_pp > 0.2 ? "var(--blue)" : pt.delta_blue_pp < -0.2 ? "var(--red)" : "var(--muted)";
      const sideBadge = `<span class="side-badge ${escapeHtml(pt.side)}">${escapeHtml(pt.side).toUpperCase()}</span>`;
      return `
        <tr>
          <td style="font-family:var(--font-mono)">#${escapeHtml(pt.step)}</td>
          <td>${sideBadge}</td>
          <td style="text-transform:uppercase;font-size:11px;font-weight:700;color:${pt.type === "ban" ? "var(--red)" : "var(--green)"}">${escapeHtml(pt.type)}</td>
          <td><div style="display:flex;align-items:center;gap:8px;">${renderAvatarHtml(pt.champion, "champ-avatar")}<span style="font-weight:600">${escapeHtml(pt.champion)}</span></div></td>
          <td>${pt.role ? `<span class="role-tag">${escapeHtml(pt.role)}</span> ${escapeHtml(pt.player_name)}` : `<span class="muted">—</span>`}</td>
          <td style="font-family:var(--font-mono)">${escapeHtml(pt.blue_win_pct)}%</td>
          <td style="font-family:var(--font-mono);color:${dCol}">${pt.type === "pick" ? `${sgn}${escapeHtml(pt.delta_blue_pp)} pp` : "—"}</td>
          <td><button class="btn btn-secondary btn-sm fork-btn" data-step="${escapeHtml(pt.step)}" ${canFork(g, pt.step) ? "" : "disabled"}>Fork from Step ${escapeHtml(pt.step)} &#8599;</button></td>
        </tr>`;
    })
    .join("");

  document.getElementById("auditStepsTableWrap").innerHTML = `
    <table class="metric-table">
      <thead><tr><th>Step</th><th>Side</th><th>Action</th><th>Champion</th><th>Role / Player</th><th>Blue Win%</th><th>EV Swing</th><th>Counterfactual</th></tr></thead>
      <tbody>${rowsHtml}</tbody>
    </table>`;

  document.querySelectorAll(".fork-btn").forEach((btn) => {
    btn.addEventListener("click", () => forkAuditAtStep(Number(btn.dataset.step)));
  });
}

function buildAuditForkSnapshot(d, gameIndex, targetStep) {
  if (!d?.games?.[gameIndex]) return null;
  const game = d.games[gameIndex];
  if (!Array.isArray(game.timeline)) return null;
  const firstStep = game.timeline.find((step) => Number(step.step) === 1);
  const seriesLockedByGame = {};
  for (let index = 0; index < gameIndex; index++) {
    const previousGame = d.games[index];
    seriesLockedByGame[previousGame.game_number] = previousGame.timeline
      .filter((step) => step.type === "pick" && step.champion)
      .map((step) => step.champion);
  }
  const history = game.timeline
    .filter((step) => step.step >= 1 && step.step < targetStep)
    .map((step) => ({
      step: step.step,
      side: step.side,
      action: step.type,
      champion: step.champion,
      role: step.role || "",
    }));
  return {
    blueTeamId: game.blue_team_id,
    redTeamId: game.red_team_id,
    gameNumber: game.game_number,
    firstPickSide: firstStep?.side === "red" ? "red" : "blue",
    seriesLockedByGame,
    history,
  };
}

async function forkAuditAtStep(targetStep, d = state.auditData, gameIndex = state.auditGameIdx, mode = null) {
  if (!d) return;
  cancelDraftAutomation();
  aiTurnPaused = false;
  state.aiCoachLog = [];
  state.lastEval = null;
  const snapshot = buildAuditForkSnapshot(d, gameIndex, targetStep);
  if (!snapshot) return;
  state.sparMode = mode ?? "manual";
  // A replay or table/chart fork starts idle until the coach opts into the shot clock.
  pausedShot = null;
  if (mode === null || mode === "manual") state.stageClockEnabled = false;
  // Configure War Room with exact matchup, prior Fearless lockouts, and steps 1..(targetStep-1)
  state.blueTeamId = snapshot.blueTeamId;
  state.redTeamId = snapshot.redTeamId;
  state.firstPickSide = snapshot.firstPickSide;
  document.getElementById("blueTeamSelect").value = state.blueTeamId;
  document.getElementById("redTeamSelect").value = state.redTeamId;

  state.seriesLockedByGame = cloneDraftData(snapshot.seriesLockedByGame);
  state.gameNumber = snapshot.gameNumber;
  state.history = cloneDraftData(snapshot.history);
  const game = d.games?.[gameIndex];
  const lastStep = game?.timeline?.[game.timeline.length - 1];
  const forkStepRow = game?.timeline?.find((step) => Number(step.step) === Number(targetStep) - 1);
  state.proBenchmark = game && lastStep && Number.isFinite(Number(lastStep.blue_win_pct))
    ? {
        label: `G${game.game_number}${d.event ? ` (${d.event})` : ""}`,
        blueTeamId: snapshot.blueTeamId,
        redTeamId: snapshot.redTeamId,
        gameNumber: snapshot.gameNumber,
        forkStep: targetStep,
        startBluePct: Number(forkStepRow?.blue_win_pct ?? lastStep.blue_win_pct),
        actualFinalBluePct: Number(lastStep.blue_win_pct),
        winnerSide: game.winner_side || "",
      }
    : null;
  updateFirstPickControls();
  updateSparControls();
  resetDraftRenderBaseline();

  // Keep a demo in the draft view that launched it.
  if (!isDraftView()) activateTab("draft");
  await evaluateAndRenderDraft();
  if (isDraftView()) scrollToStage();
}

/* ==================== SERIES REPLAY LOADER ==================== */

async function loadC9Demo({ sparVsAi = false } = {}) {
  const demoBtn = document.getElementById("liveDemoBtn");
  const sparBtn = document.getElementById("sparDemoBtn");
  if (demoBtn.disabled || sparBtn.disabled) return;
  cancelDraftAutomation();
  aiTurnPaused = false;
  state.aiCoachLog = [];
  renderAiCoachLog();
  const loadToken = ++demoLoadToken;
  const previousDraftRequest = ++draftEvalRequest;
  const status = document.getElementById("liveDemoStatus");
  const activeBtn = sparVsAi ? sparBtn : demoBtn;
  const defaultDemoLabel = "▶ Pro G4 Replay (LYON vs C9)";
  const defaultSparLabel = "⚔️ Spar Pro G4 vs C9 AI";
  demoBtn.disabled = true;
  sparBtn.disabled = true;
  activeBtn.textContent = sparVsAi ? "Starting AI Spar…" : "Loading Demo…";
  status.className = "live-demo-status";
  status.textContent = sparVsAi ? "Loading Game 4 & warming up Cloud9 AI Coach…" : "Loading Game 4 audit…";
  document.getElementById("wallStatus").textContent = status.textContent;

  try {
    let seriesId = "3000378";
    let auditData = null;
    let gameIndex = -1;
    try {
      auditData = await apiGet(`/api/series/${seriesId}/audit`);
      gameIndex = auditData.games.findIndex((game) => Number(game.game_number) === 4);
    } catch (error) {
      auditData = null;
    }

    if (!auditData || gameIndex < 0) {
      const fallback = (state.bootstrap?.featured_series || []).find(
        (series) => String(series.series_id) !== seriesId && Number(series.games_count) >= 4
      );
      if (!fallback) throw new Error("No featured series with at least four games is available.");
      seriesId = String(fallback.series_id);
      auditData = await apiGet(`/api/series/${encodeURIComponent(seriesId)}/audit`);
      gameIndex = auditData.games.findIndex((game) => Number(game.game_number) === 4);
    }
    if (gameIndex < 0) throw new Error("The selected series has no Game 4 audit.");

    if (loadToken !== demoLoadToken || draftEvalRequest !== previousDraftRequest) {
      status.textContent = "Demo cancelled. Your current selection was kept.";
      return;
    }
    await forkAuditAtStep(13, auditData, gameIndex, sparVsAi ? "coach-blue" : "manual");
  } catch (error) {
    status.className = "live-demo-status error";
    status.textContent = `Demo unavailable: ${error.message || "audit could not be loaded"}`;
    document.getElementById("wallStatus").textContent = status.textContent;
  } finally {
    demoBtn.disabled = false;
    sparBtn.disabled = false;
    demoBtn.textContent = defaultDemoLabel;
    sparBtn.textContent = defaultSparLabel;
  }
}

async function loadSelectedReplay() {
  cancelDraftAutomation();
  const loadToken = ++replayLoadToken;
  const draftRequest = ++draftEvalRequest;
  const sid = document.getElementById("replaySelect").value;
  if (!sid) return;
  const rep = await apiGet(`/api/series/${sid}`);
  if (loadToken !== replayLoadToken || draftRequest !== draftEvalRequest || !rep.games.length) return;

  // Load into the final game of the series so coaches immediately see real Fearless lockouts!
  state.proBenchmark = null;
  state.sparMode = "manual";
  state.stageClockEnabled = false;
  pausedShot = null;
  state.aiCoachLog = [];
  state.lastEval = null;
  aiTurnPaused = false;
  const targetGame = rep.games[rep.games.length - 1];
  state.blueTeamId = targetGame.blue_team_id;
  state.redTeamId = targetGame.red_team_id;
  document.getElementById("blueTeamSelect").value = state.blueTeamId;
  document.getElementById("redTeamSelect").value = state.redTeamId;

  state.seriesLockedByGame = {};
  for (let i = 0; i < rep.games.length - 1; i++) {
    const g = rep.games[i];
    state.seriesLockedByGame[g.game_number] = [
      ...g.blue_picks.map((p) => p.champion),
      ...g.red_picks.map((p) => p.champion),
    ];
  }
  state.gameNumber = targetGame.game_number;
  state.firstPickSide = targetGame.draft_actions?.[0]?.side === "red" ? "red" : "blue";
  state.history = []; // Ready to simulate the decider game draft with all prior games Fearless-locked!
  resetDraftRenderBaseline();
  activateTab("draft");
  await evaluateAndRenderDraft();
  scrollToStage();
}

/* ==================== BOOTSTRAP & EVENTS ==================== */

function wireTabList(tabs, select) {
  tabs.forEach((btn, index) => {
    btn.addEventListener("click", () => select(btn));
    btn.addEventListener("keydown", (event) => {
      const next = event.key === "ArrowRight" ? (index + 1) % tabs.length
        : event.key === "ArrowLeft" ? (index + tabs.length - 1) % tabs.length
          : event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : -1;
      if (next < 0) return;
      event.preventDefault();
      tabs[next].focus();
      tabs[next].click();
    });
  });
}

async function init() {
  const data = await apiGet("/api/bootstrap");
  state.bootstrap = data;
  document.getElementById("auditForkBtn").addEventListener("click", () => forkAuditAtStep(Math.max(1, auditStep)));
  new ResizeObserver(drawAuditChart).observe(document.getElementById("auditCanvas"));
  new ResizeObserver(drawRiftMap).observe(document.getElementById("riftCanvas"));
  document.getElementById("fearlessChampDatalist").innerHTML = data.champions
    .map((champion) => `<option value="${escapeHtml(champion.name)}"></option>`)
    .join("");

  const v = data.model_validation;
  const accBadge = document.getElementById("modelAccBadge");
  accBadge.textContent = `${(v.model_accuracy * 100).toFixed(1)}% test accuracy · n=${v.test_games} games ↗`;
  accBadge.addEventListener("click", () => activateTab("methodology"));

  // Populate team selectors
  const teamOpts = data.teams
    .map((t) => `<option value="${escapeHtml(t.team_id)}">${escapeHtml(t.name)} (${escapeHtml(t.region)} · ${escapeHtml(t.wins)}-${escapeHtml(t.games - t.wins)})</option>`)
    .join("");
  const bSel = document.getElementById("blueTeamSelect");
  const rSel = document.getElementById("redTeamSelect");
  const sSel = document.getElementById("scoutTeamSelect");
  bSel.innerHTML = teamOpts;
  rSel.innerHTML = teamOpts;
  sSel.innerHTML = teamOpts;

  state.blueTeamId = data.teams[0].team_id; // Cloud9 Kia
  const lyon = data.teams.find((t) => t.name === "LYON") || data.teams[1];
  state.redTeamId = lyon.team_id;
  state.scoutTeamId = state.redTeamId;
  bSel.value = state.blueTeamId;
  rSel.value = state.redTeamId;
  sSel.value = state.scoutTeamId;

  // Populate featured BO3/BO5 series replay dropdowns (War Room + Draft Audit)
  const seriesOpts = data.featured_series
    .map((s) => `<option value="${escapeHtml(s.series_id)}">${escapeHtml(s.date)} · ${escapeHtml(s.team1_name)} vs ${escapeHtml(s.team2_name)} (${escapeHtml(s.score)}, ${escapeHtml(s.games_count)}G · ${escapeHtml(s.event)})</option>`)
    .join("");
  const repSel = document.getElementById("replaySelect");
  const auditSel = document.getElementById("auditSeriesSelect");
  repSel.innerHTML = seriesOpts;
  auditSel.innerHTML = seriesOpts;
  if (data.featured_series.length) {
    state.auditSeriesId = data.featured_series[0].series_id;
    auditSel.value = state.auditSeriesId;
  }
  auditSel.addEventListener("change", () => {
    state.auditGameIdx = 0;
    loadAndRenderAudit(auditSel.value);
  });

  // Tab navigation
  wireDraftGrids();
  const roleSwitch = document.getElementById("dialRoles");
  roleSwitch.innerHTML = ["ALL", ...data.roles].map((role) =>
    `<button type="button" aria-pressed="${role === "ALL"}" data-role="${role}" aria-controls="dialNodes">${role === "ALL" ? `ALL (${data.champions.length})` : role}</button>`
  ).join("");
  for (const group of [roleSwitch, document.getElementById("wallViews")]) {
    group.addEventListener("click", (event) => {
      const btn = event.target.closest("button");
      if (!btn || btn.getAttribute("aria-pressed") === "true") return;
      for (const item of group.children) item.setAttribute("aria-pressed", String(item === btn));
      if (btn.dataset.role) state.dialRole = btn.dataset.role;
      else document.getElementById("tab-stagewall").dataset.view = btn.dataset.view;
      if (state.lastEval) renderStageWall(state.lastEval);
    });
  }
  document.getElementById("wallClock").addEventListener("click", () => {
    if (stageClockTimer !== null) pausedShot = { ev: state.lastEval, ms: Math.max(1, stageClockEndAt - Date.now()) };
    document.getElementById("stageClockToggle").click();
  });
  document.getElementById("openStageWallBtn").addEventListener("click", () => activateTab("stagewall"));
  document.getElementById("wallWarRoomBtn").addEventListener("click", () => activateTab("draft"));
  for (const [wall, original] of Object.entries({
    wallDemoBtn: "liveDemoBtn", wallUndoBtn: "undoStepBtn", wallResetBtn: "resetDraftBtn", wallSwapBtn: "swapTeamsBtn",
  })) {
    document.getElementById(wall).addEventListener("click", () => document.getElementById(original).click());
  }
  const toggleCurrentMatchSpar = () => {
    cancelDraftAutomation();
    aiTurnPaused = false;
    const enabling = state.sparMode === "manual";
    pausedShot = null;
    state.sparMode = enabling ? "coach-blue" : "manual";
    if (enabling) state.stageClockEnabled = true;
    else state.stageClockEnabled = false;
    updateSparControls();
    if (state.lastEval) renderDraftUI(state.lastEval);
    else void evaluateAndRenderDraft();
  };
  document.getElementById("wallSparBtn").addEventListener("click", toggleCurrentMatchSpar);
  document.getElementById("sparCurrentBtn").addEventListener("click", toggleCurrentMatchSpar);

  // Synchronized team pickers inside Stage Wall header
  for (const wallSideId of ["wallBlue", "wallRed"]) {
    document.getElementById(wallSideId).addEventListener("change", (event) => {
      const sel = event.target.closest(".wall-team-select");
      if (!sel) return;
      const target = document.getElementById(sel.dataset.wallSide === "blue" ? "blueTeamSelect" : "redTeamSelect");
      target.value = sel.value;
      target.dispatchEvent(new Event("change"));
    });
  }

  // Top-3 clickable calls on Stage Wall + live portrait spotlight on hover
  const wallTopCalls = document.getElementById("wallTopCalls");
  wallTopCalls.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-call-champ]");
    if (!btn) return;
    applyDraftAction(btn.dataset.callChamp, btn.dataset.callRole || "");
  });
  const setSpotlight = (champ) => {
    document.querySelectorAll("#tab-stagewall .spotlight").forEach((el) => el.classList.remove("spotlight"));
    if (!champ) return;
    const container = document.getElementById("dialStage").hidden ? "#stageWallGrid" : "#dialNodes";
    const tile = document.querySelector(`${container} [data-champ="${CSS.escape(champ)}"]`);
    if (tile) tile.classList.add("spotlight");
  };
  for (const type of ["pointerover", "focusin", "pointerout", "focusout"]) {
    wallTopCalls.addEventListener(type, (event) => {
      const btn = event.target.closest("[data-call-champ]");
      if (btn && !btn.contains(event.relatedTarget)) setSpotlight(type.endsWith("out") ? "" : btn.dataset.callChamp);
    });
  }
  document.getElementById("wallGrade").addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.reportAction === "next-game") document.getElementById("lockGameBtn").click();
    if (button?.dataset.reportAction === "save-playbook") {
      const saved = saveCurrentScenario({ quick: true });
      button.textContent = saved ? "✓ Saved to Playbook" : "Save failed · Retry";
      button.disabled = Boolean(saved);
    }
  });
  document.getElementById("wallSort").addEventListener("click", () => {
    state.wallSortByModel = !state.wallSortByModel;
    if (state.lastEval) renderStageWall(state.lastEval);
  });
  wireTabList(document.querySelectorAll(".nav-tab"), async (btn) => {
    activateTab(btn.dataset.tab);
    if (btn.dataset.tab === "audit") await loadAndRenderAudit();
    if (btn.dataset.tab === "scouting") await loadAndRenderScouting();
    if (btn.dataset.tab === "brief") await loadAndRenderBrief();
  });
  const toolTabs = document.querySelectorAll(".warroom-tool-tab");
  wireTabList(toolTabs, (selected) => {
    toolTabs.forEach((tab) => {
      const active = tab === selected;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
    });
  });

  // Global matchup selectors
  bSel.addEventListener("change", async () => {
    if (bSel.value === state.redTeamId) {
      bSel.value = state.blueTeamId;
      return;
    }
    cancelDraftAutomation();
    aiTurnPaused = false;
    state.aiCoachLog = [];
    state.blueTeamId = bSel.value;
    await evaluateAndRenderDraft();
    if (document.getElementById("tab-brief").classList.contains("active")) await loadAndRenderBrief();
  });
  rSel.addEventListener("change", async () => {
    if (rSel.value === state.blueTeamId) {
      rSel.value = state.redTeamId;
      return;
    }
    cancelDraftAutomation();
    aiTurnPaused = false;
    state.aiCoachLog = [];
    state.redTeamId = rSel.value;
    state.scoutTeamId = rSel.value;
    state.scoutPatch = "all";
    sSel.value = rSel.value;
    await evaluateAndRenderDraft();
    if (document.getElementById("tab-scouting").classList.contains("active")) await loadAndRenderScouting();
    if (document.getElementById("tab-brief").classList.contains("active")) await loadAndRenderBrief();
  });
  document.getElementById("swapTeamsBtn").addEventListener("click", async () => {
    cancelDraftAutomation();
    aiTurnPaused = false;
    state.aiCoachLog = [];
    const tmp = state.blueTeamId;
    state.blueTeamId = state.redTeamId;
    state.redTeamId = tmp;
    bSel.value = state.blueTeamId;
    rSel.value = state.redTeamId;
    state.scoutTeamId = state.redTeamId;
    state.scoutPatch = "all";
    sSel.value = state.scoutTeamId;
    await evaluateAndRenderDraft();
    if (document.getElementById("tab-brief").classList.contains("active")) await loadAndRenderBrief();
    if (document.getElementById("tab-scouting").classList.contains("active")) await loadAndRenderScouting();
  });

  // Draft controls
  document.querySelectorAll("#firstPickPills .pill").forEach((button) => {
    button.addEventListener("click", async () => {
      const nextSide = button.dataset.firstpick;
      if (!["blue", "red"].includes(nextSide) || nextSide === state.firstPickSide) return;
      if (state.history.length && !window.confirm("Changing first pick order clears the current game's draft actions. Prior-game Fearless lockouts will be kept. Continue?")) return;
      cancelDraftAutomation();
      aiTurnPaused = false;
      state.aiCoachLog = [];
      if (state.history.length) state.history = [];
      state.firstPickSide = nextSide;
      updateFirstPickControls();
  updateSparControls();
      await evaluateAndRenderDraft();
    });
  });
  document.querySelectorAll("#gamePills .pill").forEach((p) => {
    p.addEventListener("click", async () => {
      cancelDraftAutomation();
      aiTurnPaused = false;
      state.aiCoachLog = [];
      state.gameNumber = Number(p.dataset.game);
      state.history = [];
      await evaluateAndRenderDraft();
    });
  });
  document.getElementById("lockGameBtn").addEventListener("click", async () => {
    if (state.gameNumber >= 5) return;
    cancelDraftAutomation();
    aiTurnPaused = false;
    state.aiCoachLog = [];
    const { bluePicks, redPicks } = getCurrentDraftCollections();
    const picked = [...bluePicks.map((p) => p.champion), ...redPicks.map((p) => p.champion)];
    if (picked.length > 0) {
      state.seriesLockedByGame[state.gameNumber] = picked;
    }
    if (state.gameNumber < 5) state.gameNumber += 1;
    state.history = [];
    await evaluateAndRenderDraft();
  });
  document.getElementById("liveDemoBtn").addEventListener("click", () => loadC9Demo({ sparVsAi: false }));
  document.getElementById("sparDemoBtn").addEventListener("click", () => loadC9Demo({ sparVsAi: true }));
  document.getElementById("loadReplayBtn").addEventListener("click", loadSelectedReplay);
  document.getElementById("undoStepBtn").addEventListener("click", async () => {
    cancelDraftAutomation({ pauseAi: true });
    const removed = state.history.pop();
    if (removed) state.aiCoachLog = state.aiCoachLog.filter((entry) => Number(entry.step) < removed.step);
    renderAiCoachLog();
    await evaluateAndRenderDraft();
  });
  document.getElementById("resetDraftBtn").addEventListener("click", async () => {
    cancelDraftAutomation();
    aiTurnPaused = false;
    pausedShot = null;
    state.aiCoachLog = [];
    state.history = [];
    resetDraftRenderBaseline();
    await evaluateAndRenderDraft();
  });
  document.getElementById("resetSeriesBtn").addEventListener("click", async () => {
    cancelDraftAutomation();
    aiTurnPaused = false;
    pausedShot = null;
    state.aiCoachLog = [];
    state.proBenchmark = null;
    state.gameNumber = 1;
    state.sparMode = "manual";
    state.stageClockEnabled = false;
    state.firstPickSide = "blue";
    state.seriesLockedByGame = {};
    state.history = [];
    resetDraftRenderBaseline();
    updateFirstPickControls();
  updateSparControls();
    await evaluateAndRenderDraft();
  });
  document.getElementById("clearLockoutsBtn").addEventListener("click", async () => {
    cancelDraftAutomation();
    state.seriesLockedByGame = {};
    await evaluateAndRenderDraft();
  });
  document.querySelectorAll("#sparModePills .pill").forEach((button) => {
    button.addEventListener("click", () => {
      const nextMode = button.dataset.sparmode;
      if (!["manual", "coach-blue", "coach-red"].includes(nextMode) || nextMode === state.sparMode) return;
      cancelDraftAutomation();
      aiTurnPaused = false;
      state.sparMode = nextMode;
      updateSparControls();
      if (state.lastEval) renderDraftUI(state.lastEval);
      else void evaluateAndRenderDraft();
    });
  });
  document.getElementById("stageClockToggle").addEventListener("click", () => {
    cancelDraftAutomation();
    state.stageClockEnabled = !state.stageClockEnabled;
    updateSparControls();
    if (state.lastEval) renderDraftUI(state.lastEval);
    else void evaluateAndRenderDraft();
  });
  document.getElementById("addManualLockBtn").addEventListener("click", addManualFearlessLock);
  document.getElementById("manualLockInput").addEventListener("keydown", async (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      await addManualFearlessLock();
    }
  });
  document.getElementById("manualLockInput").addEventListener("input", (event) => event.target.setCustomValidity(""));
  document.getElementById("fearlessTray").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-unlock-game]");
    if (!button) return;
    const locked = state.seriesLockedByGame[button.dataset.unlockGame];
    if (!locked) return;
    const remaining = locked.filter((champion) => champion !== button.dataset.unlockChamp);
    if (remaining.length) state.seriesLockedByGame[button.dataset.unlockGame] = remaining;
    else delete state.seriesLockedByGame[button.dataset.unlockGame];
    await evaluateAndRenderDraft();
  });
  document.getElementById("bluePicksList").addEventListener("change", handleFlexRoleChange);
  document.getElementById("redPicksList").addEventListener("change", handleFlexRoleChange);

  // Draft Playbook
  document.getElementById("saveScenarioBtn").addEventListener("click", saveCurrentScenario);
  document.getElementById("seedBranchesBtn").addEventListener("click", seedDemoBranches);
  document.getElementById("exportScenariosBtn").addEventListener("click", exportSavedScenarios);
  const importInput = document.getElementById("importScenariosInput");
  document.getElementById("importScenariosBtn").addEventListener("click", () => importInput.click());
  importInput.addEventListener("change", async (event) => {
    await importScenariosFile(event.target.files?.[0]);
    event.target.value = "";
  });
  document.getElementById("savedScenariosList").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-scenario-action]");
    if (!button) return;
    if (button.dataset.scenarioAction === "compare") toggleComparedScenario(button.dataset.scenarioId);
    if (button.dataset.scenarioAction === "load") await loadSavedScenario(button.dataset.scenarioId);
    if (button.dataset.scenarioAction === "delete") deleteSavedScenario(button.dataset.scenarioId);
  });
  document.getElementById("branchComparePanel").addEventListener("click", (event) => {
    if (!event.target.closest("[data-branch-compare-clear]")) return;
    state.comparedScenarioIds = [];
    renderSavedScenarios();
  });

  // Champion search & role filters
  document.getElementById("showAllRecsBtn").addEventListener("click", (event) => {
    const button = event.currentTarget;
    if (!button.hidden && state.lastEval) renderRecommendations(state.lastEval, button.getAttribute("aria-expanded") !== "true");
  });
  document.getElementById("recommendationsList").addEventListener("click", (event) => {
    const reportBtn = event.target.closest("[data-report-action]");
    if (reportBtn) {
      if (reportBtn.dataset.reportAction === "next-game") {
        document.getElementById("lockGameBtn").click();
      } else if (reportBtn.dataset.reportAction === "save-playbook") {
        const pbTab = document.getElementById("toolPlaybookTab");
        if (pbTab) pbTab.click();
        const nameInput = document.getElementById("scenarioNameInput");
        if (nameInput && !nameInput.value.trim()) {
          const bName = teamById(state.blueTeamId)?.name || "Blue";
          const rName = teamById(state.redTeamId)?.name || "Red";
          nameInput.value = `G${state.gameNumber} ${bName} vs ${rName} — Sparred Branch`;
        }
        nameInput?.scrollIntoView({ behavior: "smooth", block: "center" });
        nameInput?.focus();
      }
      return;
    }
    const button = event.target.closest(".rec-main-action");
    if (button) applyDraftAction(button.dataset.champ, button.dataset.role);
  });
  document.getElementById("hideLockedToggle").addEventListener("click", (event) => {
    state.availableOnly = !state.availableOnly;
    event.currentTarget.classList.toggle("active", state.availableOnly);
    event.currentTarget.setAttribute("aria-pressed", String(state.availableOnly));
    renderChampGrid();
  });
  const viewButtons = document.querySelectorAll("#pickerViewToggle [data-picker-view]");
  viewButtons.forEach((btn) => btn.addEventListener("click", () => {
    if (state.pickerView === btn.dataset.pickerView) return;
    state.pickerView = btn.dataset.pickerView;
    viewButtons.forEach((view) => {
      view.classList.toggle("active", view === btn);
      view.setAttribute("aria-pressed", String(view === btn));
    });
    renderChampGrid();
  }));
  document.getElementById("champSortSelect").addEventListener("change", (event) => {
    state.champSort = event.target.value;
    renderChampGrid();
  });
  document.getElementById("champSearchInput").addEventListener("input", (e) => {
    state.champSearch = e.target.value;
    renderChampGrid();
  });
  document.querySelectorAll("#champRoleFilters .role-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#champRoleFilters .role-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.champRoleFilter = b.dataset.role;
      renderChampGrid();
    });
  });

  // Scouting tab controls
  sSel.addEventListener("change", async () => {
    state.scoutTeamId = sSel.value;
    state.scoutPatch = "all";
    await loadAndRenderScouting();
  });
  document.querySelectorAll("#scoutSeasonPills .pill").forEach((b) => {
    b.addEventListener("click", async () => {
      document.querySelectorAll("#scoutSeasonPills .pill").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.scoutSeason = b.dataset.season;
      state.scoutPatch = "all";
      await loadAndRenderScouting();
    });
  });
  document.querySelectorAll("#scoutSidePills .pill").forEach((b) => {
    b.addEventListener("click", async () => {
      document.querySelectorAll("#scoutSidePills .pill").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.scoutSide = b.dataset.side;
      await loadAndRenderScouting();
    });
  });
  document.getElementById("scoutPatchSelect").addEventListener("change", async (event) => {
    state.scoutPatch = event.target.value;
    await loadAndRenderScouting();
  });
  document.querySelectorAll(".map-toggles .pill").forEach((b) => {
    b.addEventListener("click", () => {
      state.mapMode = b.dataset.mapmode;
      updateMapLayers();
    });
  });
  document.getElementById("mapLegend").addEventListener("click", event => {
    const button = event.target.closest("[data-layer]");
    if (!button) return;
    mapLayer = mapLayer === button.dataset.layer ? "both" : button.dataset.layer;
    for (const layer of button.parentElement.children) {
      layer.setAttribute("aria-pressed", String(mapLayer === "both" || mapLayer === layer.dataset.layer));
    }
    drawRiftMap();
  });

  document.getElementById("printBriefBtn").addEventListener("click", () => window.print());

  renderMethodology();
  renderSavedScenarios();
  await evaluateAndRenderDraft();
}

init().catch((err) => {
  console.error("FearlessLens init failed:", err);
  document.body.innerHTML = `<div role="alert" style="padding:40px;color:#ff4655;font-family:monospace;">Failed to initialize FearlessLens: ${escapeHtml(err.message)}</div>`;
});
