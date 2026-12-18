const state = {
  activeTab: "finderTab",
  searchMode: "company",
  currentJob: null,
  eventSource: null,
  pollTimer: null,
  filterStatus: "all",
  searchText: "",
  expandedIds: new Set(),
  selectedResultIds: new Set(),

  // Cold Mailer state
  mailerRecipients: [],
  campaignEventSource: null,
  campaignPollTimer: null,

  // Directory state
  dirView: "executives",
  dirSearch: "",
  dirSector: "ALL",
  dirPage: 1,
  dirTotalPages: 1,
  dirSectorsLoaded: false,
};

const TEMPLATE_PRESETS = {
  job: {
    subject: "Application for Software Engineer role at {{company}} — {{first_name}}",
    body: `Hi {{first_name}},

I hope you are doing well! I noticed your work as {{title}} at {{company}} and wanted to reach out directly.

I am a Software Engineer experienced in Python, backend APIs, and full-stack web applications, and I would love to be considered for open engineering opportunities at {{company}}.

I have attached my resume for quick reference. If there is a relevant role or team I should connect with, I would be grateful for a brief chat.

Best regards,
[Your Name]
[Your Phone / LinkedIn / GitHub]`,
  },
  referral: {
    subject: "Quick question regarding engineering hiring at {{company}}",
    body: `Hi {{first_name}},

Hope your week is going great. I saw that you lead {{title}} efforts at {{company}}.

I have strong experience building scalable backend services and automation pipelines, and I am actively exploring roles at {{company}}. Could you point me to the right hiring manager or open role I should apply for?

Thank you for your time,
[Your Name]`,
  },
};

const els = {
  themeLightBtn: document.getElementById("themeLightBtn"),
  themeDarkBtn: document.getElementById("themeDarkBtn"),
  sidebarHrCount: document.getElementById("sidebarHrCount"),
  providerBadge: document.getElementById("providerBadge"),
  statusBarPipeline: document.getElementById("statusBarPipeline"),
  statusBarDomain: document.getElementById("statusBarDomain"),
  statusBarMx: document.getElementById("statusBarMx"),
  statusBarQueue: document.getElementById("statusBarQueue"),
  ownerLinkedinLink: document.getElementById("ownerLinkedinLink"),
  toggleSettingsBtn: document.getElementById("toggleSettingsBtn"),
  toggleSingleVerifyBtn: document.getElementById("toggleSingleVerifyBtn"),
  settingsPanel: document.getElementById("settingsPanel"),
  singleVerifyPanel: document.getElementById("singleVerifyPanel"),
  navTabs: document.querySelectorAll(".nav-tab"),
  tabPanels: document.querySelectorAll(".tab-panel"),
  mailerQueueBadge: document.getElementById("mailerQueueBadge"),

  searchProvider: document.getElementById("searchProvider"),
  serperKey: document.getElementById("serperKey"),
  serpapiKey: document.getElementById("serpapiKey"),
  googleCseKey: document.getElementById("googleCseKey"),
  googleCseCx: document.getElementById("googleCseCx"),

  singleVerifyForm: document.getElementById("singleVerifyForm"),
  singleEmailInput: document.getElementById("singleEmailInput"),
  singleVerifySubmit: document.getElementById("singleVerifySubmit"),
  singleVerifyOutput: document.getElementById("singleVerifyOutput"),

  pipelineForm: document.getElementById("pipelineForm"),
  searchModeSwitch: document.getElementById("searchModeSwitch"),
  modeTabs: document.querySelectorAll(".mode-tab"),
  companyName: document.getElementById("companyName"),
  hrDirectHeroInput: document.getElementById("hrDirectHeroInput"),
  domainOverride: document.getElementById("domainOverride"),
  companyLinkedinUrl: document.getElementById("companyLinkedinUrl"),
  hrLinkedinUrl: document.getElementById("hrLinkedinUrl"),
  onlyDirectHr: document.getElementById("onlyDirectHr"),
  onlyDirectHrField: document.getElementById("onlyDirectHrField"),
  quickCompaniesBar: document.getElementById("quickCompaniesBar"),
  minHrCount: document.getElementById("minHrCount"),
  locationHint: document.getElementById("locationHint"),
  verifyCatchAllViaWeb: document.getElementById("verifyCatchAllViaWeb"),
  minimizeBounces: document.getElementById("minimizeBounces"),
  testAllPermutations: document.getElementById("testAllPermutations"),
  startBtn: document.getElementById("startBtn"),

  errorBanner: document.getElementById("errorBanner"),
  infoBanner: document.getElementById("infoBanner"),

  progressSection: document.getElementById("progressSection"),
  jobStatusBadge: document.getElementById("jobStatusBadge"),
  currentStepLabel: document.getElementById("currentStepLabel"),
  progressPercentLabel: document.getElementById("progressPercentLabel"),
  progressFill: document.getElementById("progressFill"),
  diagnosticBanner: document.getElementById("diagnosticBanner"),
  kpiDomain: document.getElementById("kpiDomain"),
  kpiCandidates: document.getElementById("kpiCandidates"),
  kpiHrCount: document.getElementById("kpiHrCount"),
  kpiQueriesCount: document.getElementById("kpiQueriesCount"),
  kpiVerifiedCount: document.getElementById("kpiVerifiedCount"),
  kpiPattern: document.getElementById("kpiPattern"),
  kpiMxProvider: document.getElementById("kpiMxProvider"),
  kpiCatchAll: document.getElementById("kpiCatchAll"),
  logCountBadge: document.getElementById("logCountBadge"),
  logConsole: document.getElementById("logConsole"),

  resultsSection: document.getElementById("resultsSection"),
  companyAvatar: document.getElementById("companyAvatar"),
  resultsCompanyHeading: document.getElementById("resultsCompanyHeading"),
  resultsDomainBadge: document.getElementById("resultsDomainBadge"),
  resultsCompanyTagline: document.getElementById("resultsCompanyTagline"),
  statusFilters: document.getElementById("statusFilters"),
  searchTableInput: document.getElementById("searchTableInput"),
  selectAllResultsCb: document.getElementById("selectAllResultsCb"),
  sendAllToMailerBtn: document.getElementById("sendAllToMailerBtn"),
  sendSelectedToMailerBtn: document.getElementById("sendSelectedToMailerBtn"),
  saveToDirBtn: document.getElementById("saveToDirBtn"),
  copyAllEmailsBtn: document.getElementById("copyAllEmailsBtn"),
  downloadCsvBtn: document.getElementById("downloadCsvBtn"),
  downloadJsonBtn: document.getElementById("downloadJsonBtn"),
  resultsFeedBody: document.getElementById("resultsFeedBody"),

  // Mailer elements
  smtpHost: document.getElementById("smtpHost"),
  smtpPort: document.getElementById("smtpPort"),
  smtpUseSsl: document.getElementById("smtpUseSsl"),
  smtpUsername: document.getElementById("smtpUsername"),
  smtpPassword: document.getElementById("smtpPassword"),
  senderFromName: document.getElementById("senderFromName"),
  senderFromEmail: document.getElementById("senderFromEmail"),
  senderReplyTo: document.getElementById("senderReplyTo"),
  testSmtpBtn: document.getElementById("testSmtpBtn"),
  smtpTestResult: document.getElementById("smtpTestResult"),
  mailSubject: document.getElementById("mailSubject"),
  mailBody: document.getElementById("mailBody"),
  mailAttachment: document.getElementById("mailAttachment"),
  mailDelaySeconds: document.getElementById("mailDelaySeconds"),
  mailBlockHighRisk: document.getElementById("mailBlockHighRisk"),
  mailDryRun: document.getElementById("mailDryRun"),
  mailPreviewSubject: document.getElementById("mailPreviewSubject"),
  mailPreviewBody: document.getElementById("mailPreviewBody"),
  sendCampaignBtn: document.getElementById("sendCampaignBtn"),
  clearRecipientsBtn: document.getElementById("clearRecipientsBtn"),
  manualRecipientForm: document.getElementById("manualRecipientForm"),
  manualName: document.getElementById("manualName"),
  manualEmail: document.getElementById("manualEmail"),
  manualCompany: document.getElementById("manualCompany"),
  manualTitle: document.getElementById("manualTitle"),
  recipientsList: document.getElementById("recipientsList"),
  campaignProgressSection: document.getElementById("campaignProgressSection"),
  campaignStatusBadge: document.getElementById("campaignStatusBadge"),
  campaignLogConsole: document.getElementById("campaignLogConsole"),
  campaignResultsTbody: document.getElementById("campaignResultsTbody"),

  // Directory elements
  dirViewExecsBtn: document.getElementById("dirViewExecsBtn"),
  dirViewCompaniesBtn: document.getElementById("dirViewCompaniesBtn"),
  dirSearchInput: document.getElementById("dirSearchInput"),
  dirSectorSelect: document.getElementById("dirSectorSelect"),
  dirMetaLine: document.getElementById("dirMetaLine"),
  dirThead: document.getElementById("dirThead"),
  dirTbody: document.getElementById("dirTbody"),
  dirPrevBtn: document.getElementById("dirPrevBtn"),
  dirNextBtn: document.getElementById("dirNextBtn"),
  dirPageInfo: document.getElementById("dirPageInfo"),

  // History & Google Sheets elements
  historyCountBadge: document.getElementById("historyCountBadge"),
  historyTotalBadge: document.getElementById("historyTotalBadge"),
  openGoogleSheetLink: document.getElementById("openGoogleSheetLink"),
  readGoogleSheetBtn: document.getElementById("readGoogleSheetBtn"),
  sheetsWebhookInput: document.getElementById("sheetsWebhookInput"),
  copyAppsScriptBtn: document.getElementById("copyAppsScriptBtn"),
  toggleAppsScriptGuideBtn: document.getElementById("toggleAppsScriptGuideBtn"),
  appsScriptGuideBox: document.getElementById("appsScriptGuideBox"),
  appsScriptCodePre: document.getElementById("appsScriptCodePre"),
  sheetPreviewBox: document.getElementById("sheetPreviewBox"),
  refreshHistoryBtn: document.getElementById("refreshHistoryBtn"),
  historyFeedBody: document.getElementById("historyFeedBody"),
};

// Theme & Sidebar Initialization
function setTheme(mode) {
  const clean = mode === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = clean;
  els.themeLightBtn.setAttribute("aria-pressed", String(clean === "light"));
  els.themeDarkBtn.setAttribute("aria-pressed", String(clean === "dark"));
  try {
    localStorage.setItem("hrfinder-theme", clean);
  } catch (_) {}
}

setTheme(document.documentElement.dataset.theme || "light");
els.themeLightBtn.addEventListener("click", () => setTheme("light"));
els.themeDarkBtn.addEventListener("click", () => setTheme("dark"));

function escapeHtml(raw) {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeHttpUrl(raw) {
  try {
    const parsed = new URL(raw);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.href;
    }
  } catch (_) {}
  return "";
}

function riskBadgeInfo(risk) {
  const map = {
    low: { label: "Low Risk", cls: "badge-success" },
    medium: { label: "Medium Risk", cls: "badge-warning" },
    high: { label: "High Risk", cls: "badge-danger" },
  };
  return map[risk] || { label: "High Risk", cls: "badge-danger" };
}

function statusBadgeInfo(status) {
  const map = {
    valid: { label: "Valid (SMTP)", cls: "badge-success" },
    probable: { label: "Probable (Web)", cls: "badge-info" },
    catch_all: { label: "Catch-All", cls: "badge-warning" },
    greylisted: { label: "Greylisted", cls: "badge-warning" },
    port_blocked: { label: "Port 25 Blocked", cls: "badge-orange" },
    smtp_error: { label: "SMTP Error", cls: "badge-orange" },
    invalid: { label: "Invalid", cls: "badge-danger" },
    skipped: { label: "Skipped", cls: "badge-neutral" },
    sent: { label: "Sent", cls: "badge-success" },
    dry_run: { label: "Dry-Run OK", cls: "badge-info" },
    failed: { label: "Failed", cls: "badge-danger" },
  };
  return map[status] || { label: status || "Unknown", cls: "badge-neutral" };
}

function showError(message) {
  if (!message) {
    els.errorBanner.classList.add("hidden");
    els.errorBanner.textContent = "";
    return;
  }
  els.errorBanner.textContent = message;
  els.errorBanner.classList.remove("hidden");
}

function showInfo(message) {
  if (!message) {
    els.infoBanner.classList.add("hidden");
    els.infoBanner.textContent = "";
    return;
  }
  els.infoBanner.textContent = message;
  els.infoBanner.classList.remove("hidden");
  setTimeout(() => els.infoBanner.classList.add("hidden"), 4500);
}

function switchTab(tabId) {
  state.activeTab = tabId;
  els.navTabs.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });
  els.tabPanels.forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== tabId);
  });
  if (tabId === "directoryTab" && els.dirTbody.children.length === 0) {
    loadDirectory();
  }
  if (tabId === "historyTab") {
    loadHistory();
  }
  if (tabId === "mailerTab") {
    renderMailPreview();
  }
}

els.navTabs.forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.querySelectorAll(".quick-co-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    els.companyName.value = btn.dataset.company || "";
    els.domainOverride.value = btn.dataset.domain || "";
    if (els.companyLinkedinUrl) {
      els.companyLinkedinUrl.value = btn.dataset.linkedin || "";
    }
    if (els.hrLinkedinUrl) {
      els.hrLinkedinUrl.value = "";
    }
    if (els.onlyDirectHr) {
      els.onlyDirectHr.checked = false;
    }
    els.companyName.focus();
  });
});

function setSearchMode(mode) {
  state.searchMode = mode === "hr_linkedin" ? "hr_linkedin" : "company";
  const isDirectMode = state.searchMode === "hr_linkedin";

  els.modeTabs.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === state.searchMode);
  });

  if (els.companyName) els.companyName.classList.toggle("hidden", isDirectMode);
  if (els.hrDirectHeroInput) els.hrDirectHeroInput.classList.toggle("hidden", !isDirectMode);
  if (els.minHrCount) els.minHrCount.classList.toggle("hidden", isDirectMode);
  if (els.quickCompaniesBar) els.quickCompaniesBar.classList.toggle("hidden", isDirectMode);
  if (els.companyLinkedinUrl) els.companyLinkedinUrl.classList.toggle("hidden", isDirectMode);
  if (els.hrLinkedinUrl) els.hrLinkedinUrl.classList.toggle("hidden", isDirectMode);
  if (els.onlyDirectHrField) els.onlyDirectHrField.classList.toggle("hidden", isDirectMode);
  if (els.locationHint) els.locationHint.classList.toggle("hidden", isDirectMode);

  if (isDirectMode) {
    if (els.testAllPermutations) els.testAllPermutations.checked = true;
    if (els.hrDirectHeroInput && !els.hrDirectHeroInput.value && els.hrLinkedinUrl && els.hrLinkedinUrl.value) {
      els.hrDirectHeroInput.value = els.hrLinkedinUrl.value;
    }
    if (els.startBtn && !els.startBtn.disabled) els.startBtn.textContent = "Find Email & Combos";
    if (els.hrDirectHeroInput) els.hrDirectHeroInput.focus();
  } else {
    if (els.testAllPermutations) els.testAllPermutations.checked = false;
    if (els.startBtn && !els.startBtn.disabled) els.startBtn.textContent = "Find & Verify";
    if (els.companyName) els.companyName.focus();
  }
}

if (els.searchModeSwitch) {
  els.modeTabs.forEach((btn) => {
    btn.addEventListener("click", () => setSearchMode(btn.dataset.mode));
  });
}

async function loadConfigStatus() {
  try {
    const res = await fetch("/api/config");
    const data = await res.json();
    if (data.active_provider) {
      els.providerBadge.innerHTML = `<span class="livedot"></span> Search API: ${escapeHtml(data.active_provider.toUpperCase())}`;
    } else {
      els.providerBadge.textContent = "Search API key required";
      els.settingsPanel.classList.remove("hidden");
    }
    const sd = data.sender_defaults || {};
    if (sd.smtp_host && !els.smtpHost.value) els.smtpHost.value = sd.smtp_host;
    if (sd.smtp_port) els.smtpPort.value = sd.smtp_port;
    if (sd.username && !els.smtpUsername.value) els.smtpUsername.value = sd.username;
    if (sd.from_name && !els.senderFromName.value) els.senderFromName.value = sd.from_name;
    if (sd.from_email && !els.senderFromEmail.value) els.senderFromEmail.value = sd.from_email;
    if (sd.password_configured) {
      els.smtpPassword.placeholder = "Configured in .env (leave blank to reuse)";
    }
    if (data.google_sheets && data.google_sheets.sheet_url) {
      els.openGoogleSheetLink.href = data.google_sheets.sheet_url;
    }
    const safeOwnerLi = safeHttpUrl(data.owner_linkedin_url || "");
    if (safeOwnerLi && els.ownerLinkedinLink) {
      els.ownerLinkedinLink.href = safeOwnerLi;
    }
  } catch (_) {
    els.providerBadge.textContent = "Server check failed";
  }
}

function closeStreams() {
  if (state.eventSource) {
    state.eventSource.close();
    state.eventSource = null;
  }
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function renderJob(job) {
  const prevLen = state.currentJob ? (state.currentJob.results || []).length : 0;
  state.currentJob = job;
  els.progressSection.classList.remove("hidden");

  const statusMap = {
    queued: { label: "Queued", cls: "badge-neutral" },
    running: { label: "Running", cls: "badge-info" },
    completed: { label: "Completed", cls: "badge-success" },
    failed: { label: "Failed", cls: "badge-danger" },
  };
  const st = statusMap[job.status] || statusMap.running;
  els.jobStatusBadge.textContent = st.label;
  els.jobStatusBadge.className = `badge ${st.cls}`;
  els.currentStepLabel.textContent = job.current_step || "Running";
  els.progressPercentLabel.textContent = `${job.progress_percent || 0}%`;
  els.progressFill.style.width = `${job.progress_percent || 0}%`;

  if (job.error) {
    showError(job.error);
  }

  const dd = job.domain_discovery;
  if (dd && dd.primary_domain) {
    els.kpiDomain.textContent = `@${dd.primary_domain}`;
    els.statusBarDomain.textContent = `Domain: @${dd.primary_domain}`;
    const extra = dd.candidate_domains.filter((d) => d !== dd.primary_domain).slice(0, 2);
    els.kpiCandidates.textContent = extra.length ? `Also seen: ${extra.join(", ")}` : "Primary domain suffix";
  } else {
    els.kpiDomain.textContent = "—";
    els.statusBarDomain.textContent = "Domain: —";
    els.kpiCandidates.textContent = "Discovering...";
  }

  els.kpiHrCount.textContent = String(job.hr_contacts_found || 0);
  els.sidebarHrCount.textContent = String(job.hr_contacts_found || 0);
  els.kpiQueriesCount.textContent = `${(job.queries_executed || []).length} Google queries`;
  els.statusBarPipeline.textContent = `Pipeline: ${job.current_step || job.status} (${job.progress_percent || 0}%)`;

  els.kpiVerifiedCount.textContent = String(job.verified_count || 0);
  els.kpiPattern.textContent = `Pattern: ${job.detected_company_pattern || "—"}`;

  const dv = job.domain_verification;
  if (dv) {
    els.kpiMxProvider.textContent = dv.provider_hint || (dv.mx_valid ? dv.mx_hosts[0] : "No MX");
    const catchText =
      dv.is_catch_all === true ? "Catch-All: Yes" : dv.is_catch_all === false ? "Catch-All: No" : "Catch-All: Unknown";
    const portText =
      dv.port_25_reachable === true ? "Port 25: Open" : dv.port_25_reachable === false ? "Port 25: Blocked" : "Port 25: —";
    els.kpiCatchAll.textContent = `${portText} • ${catchText}`;
    els.statusBarMx.textContent = `${dv.provider_hint || "MX"} • ${catchText}`;

    els.diagnosticBanner.textContent = dv.diagnostic_note;
    els.diagnosticBanner.classList.remove("hidden", "warn");
    if (!dv.mx_valid || dv.port_25_reachable === false || dv.is_catch_all === true) {
      els.diagnosticBanner.classList.add("warn");
    }
  } else {
    els.kpiMxProvider.textContent = "—";
    els.kpiCatchAll.textContent = "Port 25 / Catch-all: —";
    els.diagnosticBanner.classList.add("hidden");
  }

  const logs = job.logs || [];
  els.logCountBadge.textContent = `${logs.length} events`;
  els.logConsole.innerHTML = logs
    .map(
      (entry) =>
        `<div class="log-line">` +
        `<span class="log-step">[${escapeHtml(entry.step)}]</span>` +
        `<span class="log-level-${escapeHtml(entry.level)}">${escapeHtml(entry.message)}</span>` +
        `</div>`
    )
    .join("");
  els.logConsole.scrollTop = els.logConsole.scrollHeight;

  if (job.results && job.results.length > 0) {
    if (job.results.length > prevLen) {
      job.results.slice(prevLen).forEach((row) => {
        if (row.best_email && row.bounce_risk === "low") {
          state.selectedResultIds.add(row.contact.id);
        }
      });
    }
    els.resultsSection.classList.remove("hidden");
    els.companyAvatar.textContent = (job.company_name || "H").slice(0, 1).toUpperCase();
    els.resultsCompanyHeading.textContent = job.company_name || "Company HR Contacts";
    els.resultsDomainBadge.textContent = dd && dd.primary_domain ? `@${dd.primary_domain}` : "@domain";
    const lowCount = job.results.filter((r) => r.bounce_risk === "low").length;
    els.resultsCompanyTagline.textContent = `${job.results.length} HR contacts found • ${lowCount} low-bounce-risk • ${job.verified_count} confirmed`;
    els.downloadCsvBtn.href = `/api/jobs/${encodeURIComponent(job.job_id)}/export?format=csv`;
    els.downloadJsonBtn.href = `/api/jobs/${encodeURIComponent(job.job_id)}/export?format=json`;
    renderResultsTable();
  }

  if (job.status === "completed" || job.status === "failed") {
    els.startBtn.disabled = false;
    els.startBtn.textContent = state.searchMode === "hr_linkedin" ? "Find Email & Combos" : "Find & Verify";
    closeStreams();
    if (job.status === "completed") {
      loadHistory();
    }
  }
}

function matchesFilter(row) {
  if (state.filterStatus !== "all") {
    if (state.filterStatus === "low_risk") {
      if (row.bounce_risk !== "low") return false;
    } else if (state.filterStatus === "other") {
      if (["valid", "probable", "catch_all"].includes(row.status)) return false;
    } else if (row.status !== state.filterStatus) {
      return false;
    }
  }
  const q = state.searchText.trim().toLowerCase();
  if (!q) return true;
  const hay = [
    row.contact.full_name,
    row.contact.title,
    row.best_email || "",
    row.best_pattern || "",
    row.contact.linkedin_url || "",
    row.status,
  ]
    .join(" ")
    .toLowerCase();
  return hay.includes(q);
}

function renderResultsTable() {
  const job = state.currentJob;
  if (!job || !job.results) return;

  const filtered = job.results.filter(matchesFilter);
  if (filtered.length === 0) {
    els.resultsFeedBody.innerHTML =
      `<div style="padding:28px;text-align:center;" class="hint">No HR contacts match the current filter.</div>`;
    return;
  }

  const rowsHtml = [];
  filtered.forEach((row) => {
    const badge = statusBadgeInfo(row.status);
    const riskBadge = riskBadgeInfo(row.bounce_risk);
    const safeUrl = safeHttpUrl(row.contact.source_url);
    const safeLinkedin = safeHttpUrl(row.contact.linkedin_url);
    const isExactLinkedin = Boolean(safeLinkedin && /linkedin\.com\/in\//i.test(safeLinkedin));
    const isDirectUrl = String(row.contact.search_query || "").startsWith("Direct LinkedIn URL");
    const isExpanded = state.expandedIds.has(row.contact.id);
    const isSelected = state.selectedResultIds.has(row.contact.id);

    const emailHtml = row.best_email
      ? `<div class="job-email-line">` +
        `<span class="email-chip">${escapeHtml(row.best_email)}</span>` +
        `<span class="badge badge-neutral mono">${escapeHtml(row.best_pattern || "")}</span>` +
        `<button type="button" class="btn btn-secondary btn-xs copy-email-btn" data-email="${escapeHtml(row.best_email)}">Copy</button>` +
        `<button type="button" class="btn btn-secondary btn-xs suppress-email-btn" data-email="${escapeHtml(row.best_email)}" title="Suppress / mark bounced">Suppress</button>` +
        `</div>`
      : `<div class="job-email-line"><span class="hint">No valid email found</span></div>`;

    rowsHtml.push(
      `<div class="job-row">` +
        `<input type="checkbox" class="row-select-cb" data-id="${escapeHtml(row.contact.id)}" ${isSelected ? "checked" : ""} />` +
        `<div class="job-main">` +
        `<div class="job-top">` +
        `<span class="job-name">${escapeHtml(row.contact.full_name)}</span>` +
        `<span class="job-role">• ${escapeHtml(row.contact.title || "HR / Recruiting")}</span>` +
        (isDirectUrl ? `<span class="badge badge-info">Direct URL</span>` : "") +
        (safeLinkedin
          ? `<a class="linkedin-link" href="${escapeHtml(safeLinkedin)}" target="_blank" rel="noopener noreferrer">${isExactLinkedin ? "LinkedIn ↗" : "Find on LinkedIn ↗"}</a>`
          : "") +
        (safeUrl && safeUrl !== safeLinkedin
          ? `<a class="source-link" href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`
          : "") +
        `</div>` +
        emailHtml +
        `<div class="job-meta">${escapeHtml(row.summary_reason || "")}</div>` +
        `</div>` +
        `<div class="job-actions">` +
        `<span class="badge ${badge.cls}">${escapeHtml(badge.label)}</span>` +
        `<span class="badge ${riskBadge.cls}">${escapeHtml(riskBadge.label)}</span>` +
        `<span class="ch mono" title="Confidence score">${Number(row.confidence || 0)}%</span>` +
        `<button type="button" class="btn btn-secondary btn-xs toggle-detail-btn" data-id="${escapeHtml(row.contact.id)}">` +
        `${isExpanded ? "Hide" : `Combos (${row.candidates_tested.length})`}` +
        `</button>` +
        `</div>` +
        `</div>`
    );

    if (isExpanded) {
      const permsHtml = row.candidates_tested
        .map((c) => {
          const cb = statusBadgeInfo(c.status);
          return (
            `<div class="perm-item">` +
            `<div style="min-width:0;">` +
            `<div class="mono" style="word-break:break-all;">${escapeHtml(c.email)}</div>` +
            `<div class="perm-meta">${escapeHtml(c.pattern)} • ${escapeHtml(c.smtp_message || "")}</div>` +
            `</div>` +
            `<span class="badge ${cb.cls}">${escapeHtml(cb.label)} (${Number(c.confidence || 0)}%)</span>` +
            `</div>`
          );
        })
        .join("");
      rowsHtml.push(`<div class="detail-drawer"><div class="perm-grid">${permsHtml}</div></div>`);
    }
  });

  els.resultsFeedBody.innerHTML = rowsHtml.join("");
  const selCount = job.results.filter((r) => state.selectedResultIds.has(r.contact.id) && r.best_email).length;
  els.sendSelectedToMailerBtn.textContent = `Send Selected (${selCount}) →`;
  const visibleEmailCount = filtered.filter((r) => r.best_email).length;
  els.sendAllToMailerBtn.textContent = `Move All (${visibleEmailCount}) to Cold Mailer →`;
}

function attachJobStream(jobId) {
  closeStreams();
  if (typeof EventSource !== "undefined") {
    const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`);
    state.eventSource = es;
    es.onmessage = (evt) => {
      try {
        renderJob(JSON.parse(evt.data));
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      state.eventSource = null;
      startPolling(jobId);
    };
  } else {
    startPolling(jobId);
  }
}

function startPolling(jobId) {
  if (state.pollTimer) return;
  state.pollTimer = setInterval(async () => {
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
      if (res.ok) renderJob(await res.json());
    } catch (_) {}
  }, 1500);
}

// ---------------------------------------------------------------------------
// Cold Mailer Queue & Composer
// ---------------------------------------------------------------------------

function addMailerRecipients(items) {
  const existingEmails = new Set(state.mailerRecipients.map((r) => r.email.toLowerCase()));
  let added = 0;
  items.forEach((item) => {
    const addr = (item.email || "").trim().toLowerCase();
    if (!addr || existingEmails.has(addr)) return;
    existingEmails.add(addr);
    state.mailerRecipients.push({
      name: item.name || "",
      first_name: item.first_name || (item.name || "").split(" ")[0] || "",
      email: addr,
      title: item.title || "HR / Talent Acquisition",
      company: item.company || "",
      verification_status: item.verification_status || "",
      bounce_risk: item.bounce_risk || "medium",
    });
    added++;
  });
  renderMailerQueue();
  return added;
}

function renderTemplateClient(tpl, r) {
  const fullName = (r.name || r.first_name || "").trim();
  const parts = fullName.split(/\s+/).filter(Boolean);
  const firstName = (r.first_name || parts[0] || "there").trim();
  const lastName = parts.length > 1 ? parts[parts.length - 1] : "";
  const map = {
    first_name: firstName,
    last_name: lastName,
    full_name: fullName || firstName,
    name: fullName || firstName,
    company: r.company || "your team",
    title: r.title || "HR / Talent Team",
    email: r.email || "",
  };
  return tpl.replace(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g, (m, key) => {
    const k = key.toLowerCase();
    return Object.prototype.hasOwnProperty.call(map, k) ? map[k] : m;
  });
}

function renderMailPreview() {
  if (state.mailerRecipients.length === 0) {
    els.mailPreviewSubject.textContent = "Add a recipient to preview subject";
    els.mailPreviewBody.textContent = "";
    return;
  }
  const first = state.mailerRecipients[0];
  els.mailPreviewSubject.textContent = renderTemplateClient(els.mailSubject.value, first);
  els.mailPreviewBody.textContent = renderTemplateClient(els.mailBody.value, first);
}

function renderMailerQueue() {
  els.mailerQueueBadge.textContent = String(state.mailerRecipients.length);
  els.statusBarQueue.textContent = `Mailer Queue: ${state.mailerRecipients.length}`;
  if (state.mailerRecipients.length === 0) {
    els.recipientsList.innerHTML =
      `<p class="hint">No recipients queued yet. Find HR emails in HR Finder or add from Directory.</p>`;
    renderMailPreview();
    return;
  }

  els.recipientsList.innerHTML = state.mailerRecipients
    .map((r, idx) => {
      const subj = encodeURIComponent(renderTemplateClient(els.mailSubject.value, r));
      const body = encodeURIComponent(renderTemplateClient(els.mailBody.value, r));
      const mailto = `mailto:${encodeURIComponent(r.email)}?subject=${subj}&body=${body}`;
      const rb = riskBadgeInfo(r.bounce_risk);
      return (
        `<div class="recipient-card">` +
        `<div style="min-width:0;">` +
        `<div class="job-name" style="font-size:13px;">${escapeHtml(r.name || r.email)} <span class="badge ${rb.cls}" style="height:18px;font-size:10px;padding:0 6px;">${escapeHtml(rb.label)}</span></div>` +
        `<div class="mono" style="font-size:11.5px;word-break:break-all;">${escapeHtml(r.email)}</div>` +
        `<div class="perm-meta">${escapeHtml(r.company)} • ${escapeHtml(r.title)}</div>` +
        `</div>` +
        `<div class="recipient-actions">` +
        `<a class="btn btn-secondary btn-xs" href="${mailto}" title="Open draft in default mail app">Mailto</a>` +
        `<button type="button" class="btn btn-secondary btn-xs remove-recipient-btn" data-idx="${idx}" title="Remove">×</button>` +
        `</div>` +
        `</div>`
      );
    })
    .join("");
  renderMailPreview();
}

function closeCampaignStreams() {
  if (state.campaignEventSource) {
    state.campaignEventSource.close();
    state.campaignEventSource = null;
  }
  if (state.campaignPollTimer) {
    clearInterval(state.campaignPollTimer);
    state.campaignPollTimer = null;
  }
}

function renderCampaignState(campaign) {
  els.campaignProgressSection.classList.remove("hidden");
  const statusMap = {
    queued: { label: "Queued", cls: "badge-neutral" },
    running: { label: "Sending...", cls: "badge-info" },
    completed: { label: `Done (${campaign.sent_count} ok, ${campaign.failed_count} failed)`, cls: "badge-success" },
    failed: { label: "Failed", cls: "badge-danger" },
  };
  const st = statusMap[campaign.status] || statusMap.running;
  els.campaignStatusBadge.textContent = st.label;
  els.campaignStatusBadge.className = `badge ${st.cls}`;

  if (campaign.error) showError(campaign.error);

  els.campaignLogConsole.innerHTML = (campaign.logs || [])
    .map((line) => `<div class="log-line">${escapeHtml(line)}</div>`)
    .join("");
  els.campaignLogConsole.scrollTop = els.campaignLogConsole.scrollHeight;

  els.campaignResultsTbody.innerHTML = (campaign.results || [])
    .map((r) => {
      const sb = statusBadgeInfo(r.status);
      return (
        `<tr>` +
        `<td><div>${escapeHtml(r.name)}</div><div class="mono perm-meta">${escapeHtml(r.email)}</div></td>` +
        `<td>${escapeHtml(r.company)}</td>` +
        `<td>${escapeHtml(r.rendered_subject)}</td>` +
        `<td><span class="badge ${sb.cls}">${escapeHtml(sb.label)}</span></td>` +
        `<td class="perm-meta">${escapeHtml(r.detail)}</td>` +
        `</tr>`
      );
    })
    .join("");

  if (campaign.status === "completed" || campaign.status === "failed") {
    els.sendCampaignBtn.disabled = false;
    els.sendCampaignBtn.textContent = "Send Cold Emails";
    closeCampaignStreams();
  }
}

// ---------------------------------------------------------------------------
// Merged Enterprise Directory (from Apply)
// ---------------------------------------------------------------------------

async function loadDirectory() {
  const params = new URLSearchParams({
    search: state.dirSearch,
    page: String(state.dirPage),
    page_size: "50",
  });
  if (state.dirView === "companies") {
    params.set("sector", state.dirSector);
  }
  const url =
    state.dirView === "executives"
      ? `/api/directory/executives?${params.toString()}`
      : `/api/directory/companies?${params.toString()}`;

  try {
    const res = await fetch(url);
    const data = await res.json();
    state.dirTotalPages = data.total_pages || 1;
    els.dirPageInfo.textContent = `Page ${data.page} of ${state.dirTotalPages}`;
    els.dirPrevBtn.disabled = data.page <= 1;
    els.dirNextBtn.disabled = data.page >= state.dirTotalPages;
    els.dirMetaLine.textContent = `Showing ${data.items.length} of ${data.total} matching records (${data.total_all} total)`;

    if (state.dirView === "companies" && !state.dirSectorsLoaded && data.sectors) {
      state.dirSectorsLoaded = true;
      data.sectors.forEach((sec) => {
        const opt = document.createElement("option");
        opt.value = sec;
        opt.textContent = sec;
        els.dirSectorSelect.appendChild(opt);
      });
    }

    if (state.dirView === "executives") {
      els.dirSectorSelect.classList.add("hidden");
      els.dirThead.innerHTML =
        `<tr><th>ID</th><th>Company</th><th>Executive / HR Name</th><th>Role</th><th>Verified Work Email</th><th>Status</th><th>Actions</th></tr>`;
      els.dirTbody.innerHTML = data.items
        .map((row) => {
          const email = row["Verified Work Email"] || "";
          const name = row["Executive Name"] || "";
          const company = row["Company Name"] || "";
          const role = row["Official Designation"] || row["Target Role Category"] || "";
          return (
            `<tr>` +
            `<td class="mono">${escapeHtml(row["ID"])}</td>` +
            `<td><strong>${escapeHtml(company)}</strong></td>` +
            `<td>${escapeHtml(name)}</td>` +
            `<td class="perm-meta">${escapeHtml(role)}</td>` +
            `<td class="mono">${escapeHtml(email)}</td>` +
            `<td><span class="badge badge-success">${escapeHtml(row["Deliverability Status"] || "VERIFIED")}</span></td>` +
            `<td>` +
            `<button type="button" class="btn btn-primary btn-xs dir-add-mailer-btn" ` +
            `data-name="${escapeHtml(name)}" data-email="${escapeHtml(email)}" data-company="${escapeHtml(company)}" data-title="${escapeHtml(role)}">Add to Mailer</button> ` +
            `<button type="button" class="btn btn-secondary btn-xs copy-email-btn" data-email="${escapeHtml(email)}">Copy</button>` +
            `</td>` +
            `</tr>`
          );
        })
        .join("");
    } else {
      els.dirSectorSelect.classList.remove("hidden");
      els.dirThead.innerHTML =
        `<tr><th>ID</th><th>Company</th><th>Sector</th><th>Domain</th><th>Syntax Pattern</th><th>Mail Provider</th><th>Actions</th></tr>`;
      els.dirTbody.innerHTML = data.items
        .map((row) => {
          const company = row["Company Name"] || "";
          const domain = row["Primary Domain"] || "";
          const pattern = row["Verified Corporate Email Syntax Format"] || "";
          return (
            `<tr>` +
            `<td class="mono">${escapeHtml(row["ID"])}</td>` +
            `<td><strong>${escapeHtml(company)}</strong><div class="perm-meta">${escapeHtml(row["Verified Executive / HR Contact (Direct Deliverable)"] || "")}</div></td>` +
            `<td class="perm-meta">${escapeHtml(row["Category / Sector"] || "")}</td>` +
            `<td class="mono">${escapeHtml(domain)}</td>` +
            `<td class="mono">${escapeHtml(pattern)}</td>` +
            `<td class="perm-meta">${escapeHtml(row["Hosting / Mail Gateway Provider"] || "")}</td>` +
            `<td>` +
            `<button type="button" class="btn btn-primary btn-xs dir-find-hrs-btn" data-company="${escapeHtml(company)}" data-domain="${escapeHtml(domain)}">Find 10+ HRs</button> ` +
            `<button type="button" class="btn btn-secondary btn-xs copy-email-btn" data-email="${escapeHtml(pattern)}">Copy Pattern</button>` +
            `</td>` +
            `</tr>`
          );
        })
        .join("");
    }
  } catch (err) {
    els.dirMetaLine.textContent = `Failed to load directory: ${err.message}`;
  }
}

// ---------------------------------------------------------------------------
// Event Listeners
// ---------------------------------------------------------------------------

els.toggleSettingsBtn.addEventListener("click", () => {
  els.settingsPanel.classList.toggle("hidden");
  if (!els.settingsPanel.classList.contains("hidden")) {
    els.settingsPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
});

els.toggleSingleVerifyBtn.addEventListener("click", () => {
  els.singleVerifyPanel.classList.toggle("hidden");
  if (!els.singleVerifyPanel.classList.contains("hidden")) {
    els.singleVerifyPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
});

els.singleVerifyForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = els.singleEmailInput.value.trim();
  if (!email) return;

  els.singleVerifySubmit.disabled = true;
  els.singleVerifySubmit.textContent = "Verifying...";
  els.singleVerifyOutput.classList.remove("hidden");
  els.singleVerifyOutput.textContent = "Resolving MX records and running local SMTP probe...";

  try {
    const res = await fetch("/api/verify-single", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
    });
    const data = await res.json();
    const r = data.result;
    const di = data.domain_info;
    const badge = statusBadgeInfo(r.status);
    els.singleVerifyOutput.innerHTML =
      `<div><strong class="mono">${escapeHtml(r.email)}</strong> ` +
      `<span class="badge ${badge.cls}">${escapeHtml(badge.label)} (${r.confidence}%)</span></div>` +
      `<div class="hint" style="margin-top:6px;">${escapeHtml(r.smtp_message || "")}</div>` +
      (di ? `<div class="hint" style="margin-top:4px;">${escapeHtml(di.diagnostic_note || "")}</div>` : "");
  } catch (err) {
    els.singleVerifyOutput.textContent = `Verification failed: ${err.message}`;
  } finally {
    els.singleVerifySubmit.disabled = false;
    els.singleVerifySubmit.textContent = "Verify Locally";
  }
});

els.pipelineForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");

  const isDirectMode = state.searchMode === "hr_linkedin";
  const directHeroUrl = els.hrDirectHeroInput ? els.hrDirectHeroInput.value.trim() : "";
  const companyName = isDirectMode ? "" : els.companyName.value.trim();
  const companyLinkedinUrl = isDirectMode || !els.companyLinkedinUrl ? "" : els.companyLinkedinUrl.value.trim();
  const hrLinkedinUrl = isDirectMode ? directHeroUrl : (els.hrLinkedinUrl ? els.hrLinkedinUrl.value.trim() : "");

  if (isDirectMode && !hrLinkedinUrl) {
    showError("Paste an HR LinkedIn profile URL (e.g. https://www.linkedin.com/in/jane-doe).");
    if (els.hrDirectHeroInput) els.hrDirectHeroInput.focus();
    return;
  }
  if (!isDirectMode && !companyName && !companyLinkedinUrl && !hrLinkedinUrl) {
    showError("Enter a company name, company LinkedIn URL, or direct HR LinkedIn URL.");
    return;
  }

  state.expandedIds.clear();
  state.selectedResultIds.clear();
  els.resultsSection.classList.add("hidden");
  els.resultsFeedBody.innerHTML = "";
  els.startBtn.disabled = true;
  els.startBtn.textContent = "Running...";

  const payload = {
    company_name: companyName,
    domain_override: els.domainOverride.value.trim() || null,
    company_linkedin_url: companyLinkedinUrl || null,
    hr_linkedin_url: hrLinkedinUrl || null,
    only_direct_hr: isDirectMode ? true : Boolean(els.onlyDirectHr && els.onlyDirectHr.checked),
    min_hr_count: isDirectMode ? 1 : (Number(els.minHrCount.value) || 10),
    location_hint: isDirectMode ? null : (els.locationHint.value.trim() || null),
    verify_catch_all_via_web: els.verifyCatchAllViaWeb.checked,
    minimize_bounces: els.minimizeBounces.checked,
    test_all_permutations: isDirectMode ? true : els.testAllPermutations.checked,
    search_provider: els.searchProvider.value || "auto",
    serper_api_key: els.serperKey.value.trim() || null,
    serpapi_api_key: els.serpapiKey.value.trim() || null,
    google_cse_api_key: els.googleCseKey.value.trim() || null,
    google_cse_cx: els.googleCseCx.value.trim() || null,
    sheets_webhook_url: els.sheetsWebhookInput.value.trim() || null,
  };

  try {
    const res = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to start pipeline job");
    renderJob(data.state);
    attachJobStream(data.job_id);
  } catch (err) {
    showError(err.message);
    els.startBtn.disabled = false;
    els.startBtn.textContent = isDirectMode ? "Find Email & Combos" : "Find & Verify";
  }
});

els.statusFilters.addEventListener("click", (e) => {
  const btn = e.target.closest(".filter-btn");
  if (!btn) return;
  els.statusFilters.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  state.filterStatus = btn.dataset.filter || "all";
  renderResultsTable();
});

els.searchTableInput.addEventListener("input", () => {
  state.searchText = els.searchTableInput.value;
  renderResultsTable();
});

els.selectAllResultsCb.addEventListener("change", () => {
  if (!state.currentJob || !state.currentJob.results) return;
  const visible = state.currentJob.results.filter(matchesFilter);
  if (els.selectAllResultsCb.checked) {
    visible.forEach((r) => state.selectedResultIds.add(r.contact.id));
  } else {
    visible.forEach((r) => state.selectedResultIds.delete(r.contact.id));
  }
  renderResultsTable();
});

els.resultsFeedBody.addEventListener("change", (e) => {
  const cb = e.target.closest(".row-select-cb");
  if (!cb) return;
  const id = cb.dataset.id;
  if (cb.checked) state.selectedResultIds.add(id);
  else state.selectedResultIds.delete(id);
  if (state.currentJob && state.currentJob.results) {
    const selCount = state.currentJob.results.filter(
      (r) => state.selectedResultIds.has(r.contact.id) && r.best_email
    ).length;
    els.sendSelectedToMailerBtn.textContent = `Send Selected (${selCount}) →`;
  }
});

els.resultsFeedBody.addEventListener("click", async (e) => {
  const toggleBtn = e.target.closest(".toggle-detail-btn");
  if (toggleBtn) {
    const id = toggleBtn.dataset.id;
    if (state.expandedIds.has(id)) state.expandedIds.delete(id);
    else state.expandedIds.add(id);
    renderResultsTable();
    return;
  }

  const copyBtn = e.target.closest(".copy-email-btn");
  if (copyBtn) {
    const email = copyBtn.dataset.email;
    if (email && navigator.clipboard) {
      await navigator.clipboard.writeText(email);
      const old = copyBtn.textContent;
      copyBtn.textContent = "Copied!";
      setTimeout(() => (copyBtn.textContent = old), 1200);
    }
    return;
  }

  const suppressBtn = e.target.closest(".suppress-email-btn");
  if (suppressBtn) {
    const email = suppressBtn.dataset.email;
    if (!email) return;
    await fetch("/api/mail/suppressed", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, reason: "Marked bounced / suppressed by user" }),
    });
    suppressBtn.textContent = "Suppressed";
    suppressBtn.disabled = true;
    showInfo(`Suppressed ${email} — it will never be sent to in future campaigns.`);
  }
});

els.copyAllEmailsBtn.addEventListener("click", async () => {
  if (!state.currentJob || !state.currentJob.results) return;
  const emails = state.currentJob.results
    .filter(matchesFilter)
    .map((r) => r.best_email)
    .filter(Boolean);
  if (emails.length && navigator.clipboard) {
    await navigator.clipboard.writeText(emails.join("\n"));
    const old = els.copyAllEmailsBtn.textContent;
    els.copyAllEmailsBtn.textContent = `Copied ${emails.length}!`;
    setTimeout(() => (els.copyAllEmailsBtn.textContent = old), 1400);
  }
});

function moveResultsToColdMailer(rows, emptyMessage) {
  if (!state.currentJob || rows.length === 0) {
    showError(emptyMessage);
    return;
  }
  const added = addMailerRecipients(
    rows.map((r) => ({
      name: r.contact.full_name,
      first_name: r.contact.first_name,
      email: r.best_email,
      title: r.contact.title,
      company: state.currentJob.company_name,
      verification_status: r.status,
      bounce_risk: r.bounce_risk,
    }))
  );
  showInfo(`Moved ${added} new recipient(s) into Cold Mail Sender (${rows.length} total matched).`);
  switchTab("mailerTab");
}

els.sendAllToMailerBtn.addEventListener("click", () => {
  if (!state.currentJob || !state.currentJob.results) return;
  const rows = state.currentJob.results.filter((r) => matchesFilter(r) && r.best_email);
  moveResultsToColdMailer(rows, "No HR contacts with email addresses found to move.");
});

els.sendSelectedToMailerBtn.addEventListener("click", () => {
  if (!state.currentJob || !state.currentJob.results) return;
  const chosen = state.currentJob.results.filter(
    (r) => state.selectedResultIds.has(r.contact.id) && r.best_email
  );
  moveResultsToColdMailer(chosen, "Select at least one HR contact with an email address first.");
});

els.saveToDirBtn.addEventListener("click", async () => {
  if (!state.currentJob || !state.currentJob.results) return;
  const chosen = state.currentJob.results.filter(
    (r) => state.selectedResultIds.has(r.contact.id) && r.best_email
  );
  if (chosen.length === 0) {
    showError("Select at least one HR contact with an email address first.");
    return;
  }
  const domain =
    (state.currentJob.domain_discovery && state.currentJob.domain_discovery.primary_domain) || "";
  const leads = chosen.map((r) => ({
    name: r.contact.full_name,
    email: r.best_email,
    alt_email: (r.candidates_tested[1] && r.candidates_tested[1].email) || "",
    title: r.contact.title || "HR / Recruiting",
    status: r.status,
    source_url: r.contact.linkedin_url || r.contact.source_url || "",
  }));
  const res = await fetch("/api/directory/save-leads", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      company_name: state.currentJob.company_name,
      domain,
      leads,
    }),
  });
  const data = await res.json();
  showInfo(`Saved ${data.added} new lead(s) to Executives Directory (${data.skipped} duplicates skipped).`);
  if (els.dirTbody.children.length > 0) loadDirectory();
});

// Mailer controls
document.querySelectorAll(".smtp-preset-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    els.smtpHost.value = btn.dataset.host;
    els.smtpPort.value = btn.dataset.port;
    els.smtpUseSsl.checked = btn.dataset.ssl === "true";
  });
});

document.querySelectorAll(".template-preset-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const preset = TEMPLATE_PRESETS[btn.dataset.preset];
    if (preset) {
      els.mailSubject.value = preset.subject;
      els.mailBody.value = preset.body;
      renderMailerQueue();
    }
  });
});

[els.mailSubject, els.mailBody].forEach((el) => {
  el.addEventListener("input", renderMailPreview);
});

els.testSmtpBtn.addEventListener("click", async () => {
  showError("");
  els.smtpTestResult.classList.remove("hidden");
  els.smtpTestResult.textContent = "Testing SMTP connection...";
  try {
    const res = await fetch("/api/mail/test-connection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        smtp_host: els.smtpHost.value.trim(),
        smtp_port: Number(els.smtpPort.value) || 587,
        use_ssl: els.smtpUseSsl.checked,
        username: els.smtpUsername.value.trim(),
        password: els.smtpPassword.value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "SMTP test failed");
    els.smtpTestResult.textContent = data.message;
  } catch (err) {
    els.smtpTestResult.textContent = `Error: ${err.message}`;
  }
});

els.manualRecipientForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const email = els.manualEmail.value.trim();
  if (!email) return;
  addMailerRecipients([
    {
      name: els.manualName.value.trim(),
      email,
      company: els.manualCompany.value.trim(),
      title: els.manualTitle.value.trim(),
    },
  ]);
  els.manualRecipientForm.reset();
});

els.clearRecipientsBtn.addEventListener("click", () => {
  state.mailerRecipients = [];
  renderMailerQueue();
});

els.recipientsList.addEventListener("click", (e) => {
  const rmBtn = e.target.closest(".remove-recipient-btn");
  if (!rmBtn) return;
  const idx = Number(rmBtn.dataset.idx);
  state.mailerRecipients.splice(idx, 1);
  renderMailerQueue();
});

els.sendCampaignBtn.addEventListener("click", async () => {
  showError("");
  if (state.mailerRecipients.length === 0) {
    showError("Queue at least one recipient before sending.");
    return;
  }

  els.sendCampaignBtn.disabled = true;
  els.sendCampaignBtn.textContent = els.mailDryRun.checked ? "Generating Preview..." : "Sending...";

  const payload = {
    smtp_host: els.smtpHost.value.trim(),
    smtp_port: Number(els.smtpPort.value) || 587,
    use_ssl: els.smtpUseSsl.checked,
    username: els.smtpUsername.value.trim(),
    password: els.smtpPassword.value,
    from_name: els.senderFromName.value.trim(),
    from_email: els.senderFromEmail.value.trim(),
    reply_to: els.senderReplyTo.value.trim() || null,
    subject_template: els.mailSubject.value,
    body_template: els.mailBody.value,
    delay_seconds: Number(els.mailDelaySeconds.value) || 0,
    dry_run: els.mailDryRun.checked,
    block_high_risk: els.mailBlockHighRisk.checked,
    recipients: state.mailerRecipients,
  };

  const formData = new FormData();
  formData.append("payload_json", JSON.stringify(payload));
  if (els.mailAttachment.files && els.mailAttachment.files[0]) {
    formData.append("attachment", els.mailAttachment.files[0]);
  }

  try {
    const res = await fetch("/api/mail/campaigns", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to start campaign");
    renderCampaignState(data.state);
    closeCampaignStreams();

    const cid = data.campaign_id;
    const es = new EventSource(`/api/mail/campaigns/${encodeURIComponent(cid)}/events`);
    state.campaignEventSource = es;
    es.onmessage = (evt) => {
      try {
        renderCampaignState(JSON.parse(evt.data));
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      state.campaignEventSource = null;
      state.campaignPollTimer = setInterval(async () => {
        const pollRes = await fetch(`/api/mail/campaigns/${encodeURIComponent(cid)}`);
        if (pollRes.ok) renderCampaignState(await pollRes.json());
      }, 1500);
    };
  } catch (err) {
    showError(err.message);
    els.sendCampaignBtn.disabled = false;
    els.sendCampaignBtn.textContent = "Send Cold Emails";
  }
});

// Directory controls
els.dirViewExecsBtn.addEventListener("click", () => {
  state.dirView = "executives";
  state.dirPage = 1;
  els.dirViewExecsBtn.classList.add("active");
  els.dirViewCompaniesBtn.classList.remove("active");
  loadDirectory();
});

els.dirViewCompaniesBtn.addEventListener("click", () => {
  state.dirView = "companies";
  state.dirPage = 1;
  els.dirViewCompaniesBtn.classList.add("active");
  els.dirViewExecsBtn.classList.remove("active");
  loadDirectory();
});

els.dirSearchInput.addEventListener("input", () => {
  state.dirSearch = els.dirSearchInput.value;
  state.dirPage = 1;
  loadDirectory();
});

els.dirSectorSelect.addEventListener("change", () => {
  state.dirSector = els.dirSectorSelect.value;
  state.dirPage = 1;
  loadDirectory();
});

els.dirPrevBtn.addEventListener("click", () => {
  if (state.dirPage > 1) {
    state.dirPage--;
    loadDirectory();
  }
});

els.dirNextBtn.addEventListener("click", () => {
  if (state.dirPage < state.dirTotalPages) {
    state.dirPage++;
    loadDirectory();
  }
});

els.dirTbody.addEventListener("click", async (e) => {
  const addBtn = e.target.closest(".dir-add-mailer-btn");
  if (addBtn) {
    addMailerRecipients([
      {
        name: addBtn.dataset.name,
        email: addBtn.dataset.email,
        company: addBtn.dataset.company,
        title: addBtn.dataset.title,
        bounce_risk: "low",
      },
    ]);
    showInfo(`Added ${addBtn.dataset.name} (${addBtn.dataset.email}) to Cold Mail Sender.`);
    return;
  }

  const findBtn = e.target.closest(".dir-find-hrs-btn");
  if (findBtn) {
    els.companyName.value = findBtn.dataset.company || "";
    els.domainOverride.value = findBtn.dataset.domain || "";
    switchTab("finderTab");
    return;
  }

  const copyBtn = e.target.closest(".copy-email-btn");
  if (copyBtn) {
    const val = copyBtn.dataset.email;
    if (val && navigator.clipboard) {
      await navigator.clipboard.writeText(val);
      const old = copyBtn.textContent;
      copyBtn.textContent = "Copied!";
      setTimeout(() => (copyBtn.textContent = old), 1200);
    }
  }
});

loadConfigStatus();
renderMailerQueue();

// ---------------------------------------------------------------------------
// Search History & Google Sheets Sync
// ---------------------------------------------------------------------------

try {
  const savedWebhook = localStorage.getItem("hrfinder-sheets-webhook");
  if (savedWebhook) els.sheetsWebhookInput.value = savedWebhook;
} catch (_) {}

els.sheetsWebhookInput.addEventListener("input", () => {
  try {
    localStorage.setItem("hrfinder-sheets-webhook", els.sheetsWebhookInput.value.trim());
  } catch (_) {}
});

async function loadHistory() {
  try {
    const res = await fetch("/api/history");
    const data = await res.json();
    if (data.sheet_url) els.openGoogleSheetLink.href = data.sheet_url;
    if (data.apps_script) els.appsScriptCodePre.textContent = data.apps_script;
    const items = data.items || [];
    els.historyCountBadge.textContent = String(items.length);
    els.historyTotalBadge.textContent = `${items.length} search${items.length === 1 ? "" : "es"}`;

    if (items.length === 0) {
      els.historyFeedBody.innerHTML =
        `<div style="padding:28px;text-align:center;" class="hint">No saved searches yet. Run a company search in HR Finder to record history automatically.</div>`;
      return;
    }

    els.historyFeedBody.innerHTML = items
      .map((item) => {
        const dt = item.timestamp ? new Date(item.timestamp).toLocaleString() : "";
        const syncBadge = item.sheet_synced
          ? `<span class="badge badge-success">Synced to Sheet</span>`
          : `<span class="badge badge-neutral">Local Only</span>`;
        return (
          `<div class="job-row" style="grid-template-columns:minmax(0,1fr) auto;">` +
          `<div class="job-main">` +
          `<div class="job-top">` +
          `<span class="job-name">${escapeHtml(item.company_name)}</span>` +
          (item.domain ? `<span class="ch mono">@${escapeHtml(item.domain)}</span>` : "") +
          (item.pattern ? `<span class="badge badge-neutral mono">${escapeHtml(item.pattern)}</span>` : "") +
          `<span class="job-role">${escapeHtml(dt)}</span>` +
          `</div>` +
          `<div class="job-meta">` +
          `${Number(item.hr_contacts_found || 0)} HRs found • ` +
          `${Number(item.low_risk_count || 0)} low-risk • ` +
          `${Number(item.verified_count || 0)} confirmed` +
          (item.top_emails ? ` • Top: <span class="mono">${escapeHtml(item.top_emails.slice(0, 120))}</span>` : "") +
          `</div>` +
          `</div>` +
          `<div class="job-actions">` +
          syncBadge +
          `<button type="button" class="btn btn-primary btn-xs hist-load-btn" data-id="${escapeHtml(item.job_id)}">Load Results</button>` +
          `<button type="button" class="btn btn-primary btn-xs btn-acc hist-mailer-btn" data-id="${escapeHtml(item.job_id)}">Move All to Mailer →</button>` +
          `<button type="button" class="btn btn-secondary btn-xs hist-tsv-btn" data-id="${escapeHtml(item.job_id)}" title="Copy tab-separated rows for pasting straight into Google Sheets">Copy for Sheet</button>` +
          `<button type="button" class="btn btn-secondary btn-xs hist-sync-btn" data-id="${escapeHtml(item.job_id)}">Sync Sheet</button>` +
          `<button type="button" class="btn btn-secondary btn-xs hist-del-btn" data-id="${escapeHtml(item.job_id)}">Delete</button>` +
          `</div>` +
          `</div>`
        );
      })
      .join("");
  } catch (err) {
    els.historyFeedBody.innerHTML = `<div style="padding:20px;" class="hint">Failed to load history: ${escapeHtml(err.message)}</div>`;
  }
}

els.refreshHistoryBtn.addEventListener("click", loadHistory);

els.toggleAppsScriptGuideBtn.addEventListener("click", () => {
  els.appsScriptGuideBox.classList.toggle("hidden");
});

els.copyAppsScriptBtn.addEventListener("click", async () => {
  const code = els.appsScriptCodePre.textContent || "";
  if (code && navigator.clipboard) {
    await navigator.clipboard.writeText(code);
    showInfo("Copied Google Apps Script code to clipboard.");
  }
});

els.readGoogleSheetBtn.addEventListener("click", async () => {
  els.sheetPreviewBox.classList.remove("hidden");
  els.sheetPreviewBox.textContent = "Reading linked Google Sheet...";
  try {
    const res = await fetch("/api/sheets/read");
    const data = await res.json();
    if (!data.ok) {
      els.sheetPreviewBox.textContent = `Could not read sheet: ${data.error || "Unknown error"}`;
      return;
    }
    const rows = data.rows || [];
    const headers = data.headers || [];
    if (headers.length === 0 && rows.length === 0) {
      els.sheetPreviewBox.textContent = "Connected to Google Sheet (sheet is currently empty).";
      return;
    }
    els.sheetPreviewBox.innerHTML =
      `<div style="margin-bottom:6px;"><strong>Google Sheet Connected</strong> (${Number(data.total_rows || rows.length)} row(s))</div>` +
      `<div class="mono perm-meta">${escapeHtml(headers.join(" | "))}</div>` +
      rows
        .slice(0, 5)
        .map((r) => `<div class="mono perm-meta">${escapeHtml(r.join(" | "))}</div>`)
        .join("");
  } catch (err) {
    els.sheetPreviewBox.textContent = `Error reading sheet: ${err.message}`;
  }
});

els.historyFeedBody.addEventListener("click", async (e) => {
  const loadBtn = e.target.closest(".hist-load-btn");
  if (loadBtn) {
    const res = await fetch(`/api/history/${encodeURIComponent(loadBtn.dataset.id)}`);
    if (!res.ok) return showError("Could not load saved search.");
    const job = await res.json();
    state.expandedIds.clear();
    state.selectedResultIds.clear();
    renderJob(job);
    switchTab("finderTab");
    showInfo(`Loaded saved search for ${job.company_name}.`);
    return;
  }

  const mailerBtn = e.target.closest(".hist-mailer-btn");
  if (mailerBtn) {
    const res = await fetch(`/api/history/${encodeURIComponent(mailerBtn.dataset.id)}`);
    if (!res.ok) return showError("Could not load saved search.");
    const job = await res.json();
    const withEmails = (job.results || []).filter((r) => r.best_email);
    if (withEmails.length === 0) return showError("No email addresses saved in this history run.");
    const added = addMailerRecipients(
      withEmails.map((r) => ({
        name: r.contact.full_name,
        first_name: r.contact.first_name,
        email: r.best_email,
        title: r.contact.title,
        company: job.company_name,
        verification_status: r.status,
        bounce_risk: r.bounce_risk,
      }))
    );
    showInfo(`Moved ${added} recipient(s) from ${job.company_name} into Cold Mail Sender.`);
    switchTab("mailerTab");
    return;
  }

  const tsvBtn = e.target.closest(".hist-tsv-btn");
  if (tsvBtn) {
    const res = await fetch(`/api/history/${encodeURIComponent(tsvBtn.dataset.id)}`);
    if (!res.ok) return;
    const job = await res.json();
    const header = ["Timestamp", "Company", "Name", "Title", "Email", "Pattern", "Status", "Bounce Risk", "Confidence", "Source URL", "LinkedIn URL"].join("\t");
    const ts = job.finished_at || job.created_at || "";
    const lines = (job.results || []).map((r) =>
      [
        ts,
        job.company_name,
        r.contact.full_name,
        r.contact.title,
        r.best_email || "",
        r.best_pattern || "",
        r.status,
        r.bounce_risk,
        r.confidence,
        r.contact.source_url,
        r.contact.linkedin_url || "",
      ]
        .map((v) => String(v ?? "").replace(/[\t\r\n]+/g, " "))
        .join("\t")
    );
    if (navigator.clipboard) {
      await navigator.clipboard.writeText([header, ...lines].join("\n"));
      showInfo("Copied tab-separated rows! Press Ctrl+V in your Google Sheet.");
    }
    return;
  }

  const syncBtn = e.target.closest(".hist-sync-btn");
  if (syncBtn) {
    showError("");
    const res = await fetch("/api/sheets/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        job_id: syncBtn.dataset.id,
        webhook_url: els.sheetsWebhookInput.value.trim() || null,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      showError(data.detail || "Failed to sync to Google Sheet.");
      els.appsScriptGuideBox.classList.remove("hidden");
      return;
    }
    showInfo(data.message);
    loadHistory();
    return;
  }

  const delBtn = e.target.closest(".hist-del-btn");
  if (delBtn) {
    await fetch(`/api/history/${encodeURIComponent(delBtn.dataset.id)}`, { method: "DELETE" });
    loadHistory();
  }
});

loadHistory();
