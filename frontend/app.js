const API_BASE = ""; // same origin as this page

const el = (id) => document.getElementById(id);

const queryInput = el("queryInput");
const searchBtn = el("searchBtn");
const filterBtn = el("filterBtn");
const filterPanel = el("filterPanel");
const applyFiltersBtn = el("applyFiltersBtn");
const clearFiltersBtn = el("clearFiltersBtn");
const statusLine = el("statusLine");
const resultsHeading = el("resultsHeading");
const resultsGrid = el("resultsGrid");
const emptyState = el("emptyState");
const priorityFilter = el("priorityFilter");
const groupFilter = el("groupFilter");
const stateFilter = el("stateFilter");
const dateField = el("dateField");
const dateFrom = el("dateFrom");
const dateTo = el("dateTo");
const matchThreshold = el("matchThreshold");
const thresholdValue = el("thresholdValue");

const modeDropdown = el("modeDropdown");
const modeTrigger = el("modeTrigger");
const modeTriggerLabel = el("modeTriggerLabel");
const modeMenu = el("modeMenu");
const modeHint = el("modeHint");
const llmInfo = el("llmInfo");

const overlay = el("detailOverlay");
const closeDetailBtn = el("closeDetailBtn");
const returnBtn = el("returnBtn");

const toast = el("toast");

const autoAssignBtn = el("autoAssignBtn");
const assignOverlay = el("assignOverlay");
const closeAssignBtn = el("closeAssignBtn");

let lastResults = [];
let lastLlmQuery = null;
let lastSearchedQuery = "";
let currentDetailNumber = null;
let currentMode = "hybrid"; // default to Smart Search
let currentSearchId = 0;  // incremented on each search to cancel stale card-rationale fetches
let _aiStatus = { azure: false, ollama: false, ollama_model: "llama3.2", azure_deployment: "gpt-4o" };

// ---------------------------------------------------------------------------
// Mode toggle — custom dropdown
// ---------------------------------------------------------------------------
const MODE_OPTIONS = [
  { value: "vector",     label: "Standard",    desc: "Pure semantic similarity — fast, no AI needed",              aiKey: null },
  { value: "hybrid",     label: "Smart Search", desc: "Keyword + semantic blend — best general-purpose option",    aiKey: null },
  { value: "llm",        label: "Azure AI",    desc: "Rewrites your query via Azure OpenAI for better results",    aiKey: "azure" },
  { value: "llm_ollama", label: "Ollama AI",   desc: "Rewrites your query using a local Ollama model",             aiKey: "ollama" },
];

function _buildHint(mode) {
  if (mode === "llm") {
    if (_aiStatus.azure) {
      return { text: `Azure OpenAI (${_aiStatus.azure_deployment}) · rewrites your query for better results`, state: "ok" };
    }
    return { text: "Azure credentials not configured — set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY to enable", state: "warning" };
  }
  if (mode === "llm_ollama") {
    if (_aiStatus.ollama) {
      return { text: `Ollama (${_aiStatus.ollama_model}) · rewrites your query for better results`, state: "ok" };
    }
    return { text: `Ollama not running or no model pulled — run: ollama pull ${_aiStatus.ollama_model}`, state: "warning" };
  }
  if (mode === "hybrid") return { text: "BM25 keywords + semantic · no AI required", state: "neutral" };
  return { text: "", state: "neutral" };
}

function _renderModeMenu() {
  modeMenu.innerHTML = "";
  for (const opt of MODE_OPTIONS) {
    const item = document.createElement("div");
    item.className = "mode-option" + (opt.value === currentMode ? " selected" : "");
    item.setAttribute("role", "option");
    item.dataset.value = opt.value;

    let dotClass = "none";
    let descText = opt.desc;
    if (opt.aiKey === "azure") {
      dotClass = _aiStatus.azure ? "ok" : "warn";
      descText = _aiStatus.azure
        ? `${opt.desc} · ${_aiStatus.azure_deployment} configured`
        : `${opt.desc} · not configured`;
    } else if (opt.aiKey === "ollama") {
      dotClass = _aiStatus.ollama ? "ok" : "warn";
      descText = _aiStatus.ollama
        ? `${opt.desc} · ${_aiStatus.ollama_model} ready`
        : `${opt.desc} · not running`;
    }

    item.innerHTML = `
      <div class="mode-option-body">
        <div class="mode-option-label">${opt.label}</div>
        <div class="mode-option-desc">${descText}</div>
      </div>
      <span class="mode-status-dot ${dotClass}"></span>
    `;
    item.addEventListener("click", () => {
      setMode(opt.value);
      closeModeMenu();
    });
    modeMenu.appendChild(item);
  }
}

function openModeMenu() {
  _renderModeMenu();
  modeMenu.classList.remove("hidden");
  modeDropdown.classList.add("open");
  modeTrigger.setAttribute("aria-expanded", "true");
}

function closeModeMenu() {
  modeMenu.classList.add("hidden");
  modeDropdown.classList.remove("open");
  modeTrigger.setAttribute("aria-expanded", "false");
}

modeTrigger.addEventListener("click", (e) => {
  e.stopPropagation();
  modeMenu.classList.contains("hidden") ? openModeMenu() : closeModeMenu();
});

document.addEventListener("click", () => closeModeMenu());
modeMenu.addEventListener("click", (e) => e.stopPropagation());

function setMode(mode) {
  currentMode = mode;
  const opt = MODE_OPTIONS.find(o => o.value === mode);
  if (opt) modeTriggerLabel.textContent = opt.label;

  // Update selected state in menu if open
  modeMenu.querySelectorAll(".mode-option").forEach(el => {
    el.classList.toggle("selected", el.dataset.value === mode);
  });

  const { text, state } = _buildHint(mode);
  modeHint.textContent = text;
  modeHint.classList.toggle("mode-hint-warning", state === "warning");
  modeHint.classList.toggle("mode-hint-ok",      state === "ok");
}

setMode(currentMode);

matchThreshold.addEventListener("input", () => {
  thresholdValue.textContent = matchThreshold.value + "%";
  if (lastResults.length) renderResults(lastResults, lastLlmQuery);
});

// ---------------------------------------------------------------------------
// Init: load filter dropdown options
// ---------------------------------------------------------------------------
async function loadFilterOptions() {
  try {
    const res = await fetch(`${API_BASE}/api/filters`);
    const data = await res.json();
    fillSelect(priorityFilter, data.priorities);
    fillSelect(groupFilter, data.assignment_groups);
    fillSelect(stateFilter, data.states);
  } catch (e) {
    console.error("Failed to load filter options", e);
  }
}

async function loadAiStatus() {
  try {
    const res = await fetch(`${API_BASE}/api/ai-status`);
    if (res.ok) {
      _aiStatus = await res.json();
      setMode(currentMode); // refresh hint text now that we know status
    }
  } catch (e) {
    console.error("Failed to load AI status", e);
  }
}

function fillSelect(selectEl, values) {
  selectEl.innerHTML = "";
  values.forEach((v) => {
    const opt = document.createElement("option");
    opt.value = v;
    opt.textContent = v;
    selectEl.appendChild(opt);
  });
}

function selectedValues(selectEl) {
  return Array.from(selectEl.selectedOptions).map((o) => o.value);
}

// ---------------------------------------------------------------------------
// Filter panel toggle
// ---------------------------------------------------------------------------
filterBtn.addEventListener("click", () => {
  filterPanel.classList.toggle("hidden");
});

clearFiltersBtn.addEventListener("click", () => {
  priorityFilter.selectedIndex = -1;
  groupFilter.selectedIndex = -1;
  stateFilter.selectedIndex = -1;
  dateFrom.value = "";
  dateTo.value = "";
});

applyFiltersBtn.addEventListener("click", () => {
  filterPanel.classList.add("hidden");
  if (queryInput.value.trim()) runSearch();
});

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------
searchBtn.addEventListener("click", runSearch);
queryInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") runSearch();
});

function buildFilters() {
  const priority = selectedValues(priorityFilter);
  const assignment_group = selectedValues(groupFilter);
  const state = selectedValues(stateFilter);
  const filters = {};
  if (priority.length) filters.priority = priority;
  if (assignment_group.length) filters.assignment_group = assignment_group;
  if (state.length) filters.state = state;
  if (dateFrom.value || dateTo.value) {
    filters.date_field = dateField.value;
    if (dateFrom.value) filters.date_from = dateFrom.value;
    if (dateTo.value) filters.date_to = dateTo.value;
  }
  return Object.keys(filters).length ? filters : null;
}

async function runSearch() {
  const query = queryInput.value.trim();
  if (!query) return;

  // Reset state immediately so stale values can't leak into this search
  lastResults = [];
  lastLlmQuery = null;
  currentSearchId++;

  // If AI mode is selected but not configured, show message in results area and stop
  if (currentMode === "llm" && !_aiStatus.azure) {
    statusLine.classList.add("hidden");
    resultsHeading.classList.add("hidden");
    autoAssignBtn.classList.add("hidden");
    llmInfo.classList.add("hidden");
    resultsGrid.innerHTML = "";
    emptyState.textContent = "Azure credentials not configured — set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY to use this mode.";
    emptyState.classList.remove("hidden");
    return;
  }
  if (currentMode === "llm_ollama" && !_aiStatus.ollama) {
    statusLine.classList.add("hidden");
    resultsHeading.classList.add("hidden");
    autoAssignBtn.classList.add("hidden");
    llmInfo.classList.add("hidden");
    resultsGrid.innerHTML = "";
    emptyState.textContent = "Ollama model not configured — install Ollama and pull a model (e.g. ollama pull llama3.2) to use this mode.";
    emptyState.classList.remove("hidden");
    return;
  }

  statusLine.classList.remove("hidden");
  statusLine.textContent = (currentMode === "llm" || currentMode === "llm_ollama")
    ? "AI is interpreting your query..."
    : "Searching among previously resolved tickets...";
  resultsHeading.classList.add("hidden");
  autoAssignBtn.classList.add("hidden");
  llmInfo.classList.add("hidden");
  emptyState.classList.add("hidden");
  resultsGrid.innerHTML = "";
  searchBtn.disabled = true;

  try {
    const res = await fetch(`${API_BASE}/api/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, top_k: 50, filters: buildFilters(), search_mode: currentMode }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(errBody.detail || "Search failed");
    }
    const data = await res.json();
    lastResults = data.results || [];
    lastLlmQuery = data.llm_query || null;
    lastSearchedQuery = query;
    renderResults(lastResults, lastLlmQuery);
    if ((currentMode === "llm" || currentMode === "llm_ollama") && lastSearchedQuery && lastResults.length) {
      const threshold = parseInt(matchThreshold.value, 10);
      const visibleResults = lastResults.filter(r => r.match_pct != null && r.match_pct >= threshold);
      fetchCardRationales(visibleResults, lastSearchedQuery, currentSearchId);
    }
  } catch (e) {
    statusLine.textContent = `Something went wrong: ${e.message}`;
  } finally {
    searchBtn.disabled = false;
  }
}

function renderResults(allResults, rewrittenQuery) {
  const threshold = parseInt(matchThreshold.value, 10);
  const results = allResults.filter(r => r.match_pct != null && r.match_pct >= threshold);
  statusLine.classList.add("hidden");

  if (results.length === 0) {
    resultsHeading.classList.add("hidden");
    autoAssignBtn.classList.add("hidden");
    llmInfo.classList.add("hidden");
    emptyState.textContent = allResults.length > 0
      ? `No tickets above ${threshold}% match — try lowering the threshold or rephrasing your query.`
      : "No matching tickets yet — try describing the issue in a different way, or search a ticket number directly.";
    emptyState.classList.remove("hidden");
    resultsGrid.innerHTML = "";
    return;
  }

  emptyState.classList.add("hidden");
  const label = results.length === 1 ? "result" : "results";
  resultsHeading.textContent = `Showing ${results.length} ${label} with ≥${threshold}% match`;
  resultsHeading.classList.remove("hidden");
  autoAssignBtn.classList.remove("hidden");

  if (rewrittenQuery) {
    llmInfo.innerHTML = `AI searched for: <strong>${escapeHtml(rewrittenQuery)}</strong>`;
    llmInfo.classList.remove("hidden");
  } else {
    llmInfo.classList.add("hidden");
  }

  resultsGrid.innerHTML = "";
  results.forEach((ticket) => {
    resultsGrid.appendChild(buildCard(ticket, lastSearchedQuery));
  });
}

function buildCard(ticket, searchedQuery) {
  const card = document.createElement("div");
  card.className = "ticket-card";
  card.dataset.number = ticket.number || "";

  const matchChip = ticket.match_pct != null
    ? `<span class="match-chip">${ticket.match_pct}% match</span>`
    : "";

  card.innerHTML = `
    <div class="card-number">${escapeHtml(ticket.number || "")}</div>
    <div class="card-title">${escapeHtml(ticket.short_description || "Untitled ticket")}</div>
    <div class="chevron">&#9660;</div>
    <div class="card-label">Resolution</div>
    <div class="card-snippet">${escapeHtml(ticket.resolution_snippet || "No resolution notes on file.")}</div>
    <div class="card-footer">
      ${matchChip}
      <button class="btn btn-primary btn-small more-info-btn">More Info</button>
    </div>
    <div class="card-rationale hidden">
      <span class="card-rationale-text"></span>
    </div>
    <div class="card-feedback">
      <button class="btn-feedback btn-helpful">Helpful</button>
      <button class="btn-feedback btn-not-relevant">Not Relevant</button>
      <button class="btn-feedback btn-undo hidden">Undo</button>
    </div>
  `;

  card.querySelector(".more-info-btn").addEventListener("click", () => openDetail(ticket.number));

  const helpfulBtn = card.querySelector(".btn-helpful");
  const notRelevantBtn = card.querySelector(".btn-not-relevant");
  const undoBtn = card.querySelector(".btn-undo");
  helpfulBtn.addEventListener("click", () =>
    submitFeedback(ticket.number, searchedQuery, true, helpfulBtn, notRelevantBtn, undoBtn));
  notRelevantBtn.addEventListener("click", () =>
    submitFeedback(ticket.number, searchedQuery, false, helpfulBtn, notRelevantBtn, undoBtn));
  undoBtn.addEventListener("click", () =>
    undoFeedback(ticket.number, searchedQuery, helpfulBtn, notRelevantBtn, undoBtn));

  return card;
}

function escapeHtml(str) {
  const d = document.createElement("div");
  d.textContent = str ?? "";
  return d.innerHTML;
}

// ---------------------------------------------------------------------------
// Detail overlay
// ---------------------------------------------------------------------------
async function openDetail(number) {
  if (!number) { showToast("No ticket number available."); return; }
  currentDetailNumber = number;

  try {
    const res = await fetch(`${API_BASE}/api/ticket/${encodeURIComponent(number)}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Ticket not found" }));
      throw new Error(err.detail || "Ticket not found");
    }
    const t = await res.json();

    el("detailShortDesc").textContent = t.short_description || t.number;
    el("detailDate").textContent = formatDate(t.created);
    const matchBadge = el("detailMatch");
    if (t.match_pct != null) {
      matchBadge.textContent = `${t.match_pct}% match`;
      matchBadge.classList.remove("hidden");
    } else {
      matchBadge.classList.add("hidden");
    }
    el("detailDescription").textContent = t.description || "No description on file.";
    el("detailResolution").textContent = t.resolution || "No resolution notes on file.";
    const workNotesContainer = el("detailWorkNotes");
    const hasWorkNotes = renderWorkNotes(t.comments_and_work_notes, workNotesContainer);
    el("workNotesHr").classList.toggle("hidden", !hasWorkNotes);
    el("workNotesHeading").classList.toggle("hidden", !hasWorkNotes);
    el("detailPriority").textContent = t.priority ? `Priority: ${t.priority}` : "";
    el("detailGroup").textContent = t.assignment_group ? `Group: ${t.assignment_group}` : "";
    el("detailState").textContent = t.state ? `State: ${t.state}` : "";
    el("detailAssigned").textContent = `Assigned: ${t.assigned || "Unassigned"}`;

    // Clear any previous rationale while the panel opens
    el("rationaleBox").classList.add("hidden");
    el("rationaleText").textContent = "";

    overlay.classList.remove("hidden");

    // Use already-fetched card rationale if available, otherwise fetch fresh
    if ((currentMode === "llm" || currentMode === "llm_ollama") && lastSearchedQuery) {
      const srcCard = resultsGrid.querySelector(`[data-number="${CSS.escape(number || "")}"]`);
      const srcText = srcCard?.querySelector(".card-rationale-text");
      const cardRationaleReady = srcText &&
        !srcText.classList.contains("card-rationale-loading") &&
        srcText.textContent.trim();

      if (cardRationaleReady) {
        el("rationaleText").textContent = srcText.textContent;
        el("rationaleBox").classList.remove("hidden");
      } else {
        fetchRationale(number, lastSearchedQuery, currentMode === "llm_ollama" ? "ollama" : "azure").then((rationale) => {
          if (currentDetailNumber !== number) return;
          if (rationale && !overlay.classList.contains("hidden")) {
            el("rationaleText").textContent = rationale;
            el("rationaleBox").classList.remove("hidden");
          }
        });
      }
    }
  } catch (e) {
    showToast(e.message);
  }
}

function formatDate(raw) {
  if (!raw) return "MM/DD/YYYY";
  const d = new Date(raw);
  if (isNaN(d)) return String(raw);
  return d.toLocaleDateString("en-US");
}

closeDetailBtn.addEventListener("click", () => overlay.classList.add("hidden"));
returnBtn.addEventListener("click", () => overlay.classList.add("hidden"));
overlay.addEventListener("click", (e) => {
  if (e.target === overlay) overlay.classList.add("hidden");
});


function showToast(msg) {
  toast.textContent = msg;
  toast.classList.remove("hidden");
  setTimeout(() => toast.classList.add("hidden"), 2800);
}

// ---------------------------------------------------------------------------
// Feedback
// ---------------------------------------------------------------------------
async function submitFeedback(ticketNumber, query, isPositive, helpfulBtn, notRelevantBtn, undoBtn) {
  helpfulBtn.disabled = true;
  notRelevantBtn.disabled = true;
  const clickedBtn = isPositive ? helpfulBtn : notRelevantBtn;
  clickedBtn.classList.add("feedback-chosen");

  try {
    await fetch(`${API_BASE}/api/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticket_number: ticketNumber, query, is_positive: isPositive }),
    });
    undoBtn.disabled = false;
    undoBtn.classList.remove("hidden");
    showToast(isPositive
      ? "Marked as helpful — similar results will rank higher next time."
      : "Got it — this ticket will rank lower for similar searches.");
  } catch (e) {
    showToast("Could not save feedback.");
    helpfulBtn.disabled = false;
    notRelevantBtn.disabled = false;
    clickedBtn.classList.remove("feedback-chosen");
  }
}

async function undoFeedback(ticketNumber, query, helpfulBtn, notRelevantBtn, undoBtn) {
  undoBtn.disabled = true;
  try {
    await fetch(`${API_BASE}/api/feedback/undo`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticket_number: ticketNumber, query }),
    });
    helpfulBtn.disabled = false;
    notRelevantBtn.disabled = false;
    helpfulBtn.classList.remove("feedback-chosen");
    notRelevantBtn.classList.remove("feedback-chosen");
    undoBtn.classList.add("hidden");
    showToast("Feedback removed.");
  } catch (e) {
    showToast("Could not undo feedback.");
    undoBtn.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Card rationale — sequential fetch, highest match first
// ---------------------------------------------------------------------------
async function fetchCardRationales(results, query, searchId) {
  const provider = currentMode === "llm_ollama" ? "ollama" : "azure";
  for (const ticket of results) {
    if (currentSearchId !== searchId) break;

    const card = resultsGrid.querySelector(`[data-number="${CSS.escape(ticket.number || "")}"]`);
    if (!card) continue;

    const rationaleEl = card.querySelector(".card-rationale");
    const rationaleText = card.querySelector(".card-rationale-text");
    rationaleText.textContent = "· · ·";
    rationaleText.classList.add("card-rationale-loading");
    rationaleEl.classList.remove("hidden");

    const rationale = await fetchRationale(ticket.number, query, provider);

    if (currentSearchId !== searchId) break;

    // Re-query in case the card was re-rendered (e.g. threshold slider moved)
    const cardNow = resultsGrid.querySelector(`[data-number="${CSS.escape(ticket.number || "")}"]`);
    if (!cardNow) continue;
    const rationaleElNow = cardNow.querySelector(".card-rationale");
    const rationaleTextNow = cardNow.querySelector(".card-rationale-text");

    if (rationale) {
      rationaleTextNow.textContent = rationale;
      rationaleTextNow.classList.remove("card-rationale-loading");
    } else {
      rationaleElNow.classList.add("hidden");
    }
  }
}

// ---------------------------------------------------------------------------
// Work notes parser — returns true if any entries were rendered
// ---------------------------------------------------------------------------
function renderWorkNotes(text, container) {
  container.innerHTML = "";
  if (!text || !text.trim()) return false;

  const headerRe = /^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) - (.+?) \((Work notes|Additional comments|Comments)\)(.*)/;
  const lines = text.split("\n");

  const entries = [];
  let current = null;

  for (const line of lines) {
    const m = line.match(headerRe);
    if (m) {
      if (current) entries.push(current);
      current = { datetime: m[1], author: m[2].trim(), type: m[3].trim(), body: m[4].trim() };
    } else if (current) {
      current.body += (current.body ? "\n" : "") + line;
    }
  }
  if (current) entries.push(current);

  const filled = entries.filter(e => e.body.trim().length > 0);
  if (filled.length === 0) return false;

  for (const entry of filled) {
    const details = document.createElement("details");
    details.className = "work-note-entry";
    details.open = true;

    const summary = document.createElement("summary");
    summary.className = "work-note-header";

    const dateEl = document.createElement("span");
    dateEl.className = "work-note-datetime";
    dateEl.textContent = entry.datetime;

    const authorEl = document.createElement("span");
    authorEl.className = "work-note-author";
    authorEl.textContent = entry.author;

    const typeEl = document.createElement("span");
    typeEl.className = "work-note-type";
    typeEl.textContent = entry.type;

    summary.appendChild(dateEl);
    summary.appendChild(authorEl);
    summary.appendChild(typeEl);

    const bodyEl = document.createElement("div");
    bodyEl.className = "work-note-content";
    bodyEl.textContent = entry.body.trim();

    details.appendChild(summary);
    details.appendChild(bodyEl);
    container.appendChild(details);
  }
  return true;
}

// ---------------------------------------------------------------------------
// Rationale
// ---------------------------------------------------------------------------
async function fetchRationale(ticketNumber, query, provider = "azure") {
  try {
    const res = await fetch(`${API_BASE}/api/ticket/${encodeURIComponent(ticketNumber)}/rationale`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, provider }),
    });
    if (!res.ok) return "";
    const data = await res.json();
    return data.rationale || "";
  } catch (e) {
    return "";
  }
}

// ---------------------------------------------------------------------------
// Auto-Assign
// ---------------------------------------------------------------------------
autoAssignBtn.addEventListener("click", runAutoAssign);
closeAssignBtn.addEventListener("click", () => assignOverlay.classList.add("hidden"));
assignOverlay.addEventListener("click", (e) => {
  if (e.target === assignOverlay) assignOverlay.classList.add("hidden");
});

async function runAutoAssign() {
  const threshold = parseInt(matchThreshold.value, 10);
  const visibleTickets = lastResults.filter(r => r.match_pct != null && r.match_pct >= threshold);
  if (!visibleTickets.length) { showToast("No results to analyze."); return; }

  el("assignSuggestions").innerHTML = "";
  el("assignStatus").textContent = "Analyzing past resolutions...";
  el("assignStatus").classList.remove("hidden");
  assignOverlay.classList.remove("hidden");

  try {
    const res = await fetch(`${API_BASE}/api/auto-assign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: lastSearchedQuery,
        tickets: visibleTickets.map(t => ({ number: t.number, match_pct: t.match_pct })),
      }),
    });
    if (!res.ok) throw new Error("Request failed");
    const data = await res.json();
    el("assignStatus").classList.add("hidden");
    renderAssignSuggestions(data.suggestions || []);
  } catch (e) {
    el("assignStatus").textContent = "Failed to load suggestions.";
  }
}

function renderAssignSuggestions(suggestions) {
  const container = el("assignSuggestions");
  container.innerHTML = "";

  if (!suggestions.length) {
    container.innerHTML = '<p class="assign-empty">No resolver information found for these tickets.</p>';
    return;
  }

  for (const person of suggestions) {
    const card = document.createElement("div");
    card.className = "person-card";

    const header = document.createElement("div");
    header.className = "person-header";
    const nameEl = document.createElement("span");
    nameEl.className = "person-name";
    nameEl.textContent = person.name;
    const badgeEl = document.createElement("span");
    badgeEl.className = "person-badge";
    badgeEl.textContent = `${person.ticket_count} ticket${person.ticket_count !== 1 ? "s" : ""} · ${person.avg_match_pct}% avg match`;
    header.appendChild(nameEl);
    header.appendChild(badgeEl);

    const details = document.createElement("details");
    details.className = "person-tickets";
    details.open = true;

    const summary = document.createElement("summary");
    summary.textContent = `Matched tickets (${person.ticket_count})`;

    const list = document.createElement("div");
    list.className = "person-ticket-list";
    for (const t of person.tickets) {
      const item = document.createElement("div");
      item.className = "person-ticket-item";

      const numEl = document.createElement("span");
      numEl.className = "person-ticket-num";
      numEl.textContent = t.number;

      const descEl = document.createElement("span");
      descEl.className = "person-ticket-desc";
      descEl.textContent = t.short_description || "Untitled ticket";

      const pctEl = document.createElement("span");
      pctEl.className = "person-ticket-pct";
      pctEl.textContent = `${t.match_pct}%`;

      item.appendChild(numEl);
      item.appendChild(descEl);
      item.appendChild(pctEl);
      item.addEventListener("click", () => {
        assignOverlay.classList.add("hidden");
        openDetail(t.number);
      });
      list.appendChild(item);
    }

    details.appendChild(summary);
    details.appendChild(list);
    card.appendChild(header);
    card.appendChild(details);
    container.appendChild(card);
  }
}

// ---------------------------------------------------------------------------
loadFilterOptions();
loadAiStatus();
