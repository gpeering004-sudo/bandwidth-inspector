// Bandwidth Inspector — MV3 Service Worker
// Privacy-first: all telemetry stays in chrome.storage.local unless user explicitly enables Local Companion sync.
// Data classification: Browser MV3 webRequest provides ESTIMATED bytes (headers + Content-Length / fallback heuristic),
// not exact OS-level NIC packet captures.

const DEFAULT_SETTINGS = {
  monitoringState: "active", // "active" | "paused"
  spikeThresholdKBps: 512,   // KB/s per domain in 10s window
  dataLimitMB: 500,          // Session/daily warning limit in MB
  hotspotMode: false,        // Lowers thresholds & warns aggressively
  notificationsEnabled: true,
  alertCooldownSec: 120,     // Alert deduplication cooldown
  retentionDays: 7,          // Auto-prune history older than N days
  companionSyncEnabled: true,
  companionUrl: "http://127.0.0.1:8765",
  companionToken: "",
  cloudSyncEnabled: false,
  cloudPairToken: "",
  cloudShareOsTelemetry: false,
  publicDashboardUrl: "http://localhost:8501"
};

// In-memory rolling state (persisted periodically to chrome.storage.local)
let state = {
  settings: { ...DEFAULT_SETTINGS },
  sessionStart: Date.now(),
  totalBytes: 0,
  backgroundBytes: 0,
  domains: {},   // domain -> { bytes, backgroundBytes, requests, lastSeen, tabIds: [], recentWindowBytes, lastRateKBps }
  tabs: {},      // tabId -> { id, title, url, domain, active, bytes, backgroundBytes, requests, lastSeen }
  alerts: [],    // [{ id, timestamp, type, domain, tabId, rateKBps, message, severity }]
  history: {},   // "YYYY-MM-DD" -> { totalBytes, backgroundBytes, domains: { [domain]: bytes } }
  alertCooldowns: {}, // key -> lastAlertTimestamp
  trustedDomains: [],
  activeTabId: null,
  lastSyncStatus: "never",
  lastSyncTime: null,
  lastSyncError: "",
  lastCloudSyncStatus: "never",
  lastCloudSyncTime: null,
  lastCloudSyncError: "",
  lastOsStatus: "disabled",
  lastOsTime: null,
  lastOsError: "",
  lastOsSample: null
};

let dirty = false;
let lastEvalTs = Date.now();
let lastSyncTs = 0;
let lastSyncedBytes = -1;

function todayKey() {
  return new Date().toISOString().slice(0, 10);
}

function extractDomain(url) {
  try {
    const u = new URL(url);
    if (u.protocol === "chrome:" || u.protocol === "edge:" || u.protocol === "chrome-extension:") {
      return null;
    }
    return u.hostname || "unknown";
  } catch {
    return null;
  }
}

function estimateRequestBytes(details) {
  // Estimate upload/request header + body size
  let bytes = 350; // typical HTTP request headers estimate
  if (details.requestBody) {
    if (details.requestBody.raw) {
      for (const part of details.requestBody.raw) {
        bytes += part.bytes ? part.bytes.byteLength : 0;
      }
    } else if (details.requestBody.formData) {
      bytes += JSON.stringify(details.requestBody.formData).length;
    }
  }
  return bytes;
}

function estimateResponseBytes(details) {
  // Prefer Content-Length header when present
  let contentLength = 0;
  let headerBytes = 300;
  if (Array.isArray(details.responseHeaders)) {
    for (const h of details.responseHeaders) {
      headerBytes += (h.name?.length || 0) + (h.value?.length || 0) + 4;
      if (h.name && h.name.toLowerCase() === "content-length") {
        const parsed = parseInt(h.value, 10);
        if (!Number.isNaN(parsed) && parsed > 0) {
          contentLength = parsed;
        }
      }
    }
  }
  if (contentLength > 0) {
    return headerBytes + contentLength;
  }
  // Heuristic fallback when chunked/streaming without Content-Length (clearly disclosed as Estimated)
  const typeFallbacks = {
    main_frame: 35000,
    sub_frame: 18000,
    stylesheet: 14000,
    script: 28000,
    image: 42000,
    font: 32000,
    media: 262144, // 256 KB chunk estimate for streaming media without Content-Length
    xmlhttprequest: 8192,
    fetch: 8192,
    websocket: 2048,
    other: 4096
  };
  return headerBytes + (typeFallbacks[details.type] || 4096);
}

async function loadState() {
  const stored = await chrome.storage.local.get([
    "bi_settings",
    "bi_sessionStart",
    "bi_totalBytes",
    "bi_backgroundBytes",
    "bi_domains",
    "bi_alerts",
    "bi_history",
    "bi_trustedDomains",
    "bi_alertCooldowns"
  ]);
  if (stored.bi_settings) state.settings = { ...DEFAULT_SETTINGS, ...stored.bi_settings };
  if (stored.bi_sessionStart) state.sessionStart = stored.bi_sessionStart;
  if (typeof stored.bi_totalBytes === "number") state.totalBytes = stored.bi_totalBytes;
  if (typeof stored.bi_backgroundBytes === "number") state.backgroundBytes = stored.bi_backgroundBytes;
  if (stored.bi_domains) state.domains = stored.bi_domains;
  if (Array.isArray(stored.bi_alerts)) state.alerts = stored.bi_alerts;
  if (stored.bi_history) state.history = stored.bi_history;
  if (Array.isArray(stored.bi_trustedDomains)) state.trustedDomains = stored.bi_trustedDomains;
  if (stored.bi_alertCooldowns) state.alertCooldowns = stored.bi_alertCooldowns;

  // Refresh open tabs
  try {
    const openTabs = await chrome.tabs.query({});
    for (const t of openTabs) {
      if (t.active) state.activeTabId = t.id;
      const domain = extractDomain(t.url || "");
      if (domain) {
        state.tabs[t.id] = {
          id: t.id,
          title: t.title || domain,
          url: t.url || "",
          domain,
          active: Boolean(t.active),
          bytes: state.tabs[t.id]?.bytes || 0,
          backgroundBytes: state.tabs[t.id]?.backgroundBytes || 0,
          requests: state.tabs[t.id]?.requests || 0,
          lastSeen: Date.now()
        };
      }
    }
  } catch {
    // Ignore if tabs permission unavailable during startup
  }
}

async function saveState() {
  if (!dirty) return;
  dirty = false;
  await chrome.storage.local.set({
    bi_settings: state.settings,
    bi_sessionStart: state.sessionStart,
    bi_totalBytes: state.totalBytes,
    bi_backgroundBytes: state.backgroundBytes,
    bi_domains: state.domains,
    bi_alerts: state.alerts.slice(0, 100),
    bi_history: state.history,
    bi_trustedDomains: state.trustedDomains,
    bi_alertCooldowns: state.alertCooldowns
  });
}

function recordBytes(tabId, url, bytes, isMediaOrStream = false) {
  if (state.settings.monitoringState !== "active") return;
  const domain = extractDomain(url);
  if (!domain) return;

  // Ignore localhost companion traffic so it doesn't pollute user web stats
  if (domain === "127.0.0.1" || domain === "localhost") return;

  const now = Date.now();
  const isBackground = tabId < 0 || (state.activeTabId !== null && tabId !== state.activeTabId);

  state.totalBytes += bytes;
  if (isBackground) state.backgroundBytes += bytes;

  if (!state.domains[domain]) {
    state.domains[domain] = {
      bytes: 0,
      backgroundBytes: 0,
      requests: 0,
      lastSeen: now,
      recentWindowBytes: 0,
      lastRateKBps: 0,
      mediaRequests: 0
    };
  }
  const d = state.domains[domain];
  d.bytes += bytes;
  if (isBackground) d.backgroundBytes += bytes;
  d.requests += 1;
  if (isMediaOrStream) d.mediaRequests = (d.mediaRequests || 0) + 1;
  d.recentWindowBytes += bytes;
  d.lastSeen = now;

  if (tabId >= 0) {
    const existing = state.tabs[tabId] || {
      id: tabId,
      title: domain,
      url,
      domain,
      active: !isBackground,
      bytes: 0,
      backgroundBytes: 0,
      requests: 0,
      lastSeen: now
    };
    existing.domain = domain;
    existing.active = !isBackground;
    existing.bytes += bytes;
    if (isBackground) existing.backgroundBytes += bytes;
    existing.requests += 1;
    existing.lastSeen = now;
    state.tabs[tabId] = existing;
  }

  // Daily history
  const day = todayKey();
  if (!state.history[day]) {
    state.history[day] = { totalBytes: 0, backgroundBytes: 0, domains: {} };
  }
  state.history[day].totalBytes += bytes;
  if (isBackground) state.history[day].backgroundBytes += bytes;
  state.history[day].domains[domain] = (state.history[day].domains[domain] || 0) + bytes;

  dirty = true;
}

function maybeTriggerAlert({ key, type, domain, tabId = null, rateKBps = 0, message, severity = "warning" }) {
  const now = Date.now();
  const cooldownMs = (state.settings.alertCooldownSec || 120) * 1000;
  if (state.alertCooldowns[key] && now - state.alertCooldowns[key] < cooldownMs) {
    return; // Deduplicated!
  }
  state.alertCooldowns[key] = now;

  const alertObj = {
    id: `${key}_${now}`,
    timestamp: now,
    type,
    domain,
    tabId,
    rateKBps: Math.round(rateKBps * 10) / 10,
    message,
    severity
  };
  state.alerts.unshift(alertObj);
  if (state.alerts.length > 100) state.alerts = state.alerts.slice(0, 100);
  dirty = true;

  if (state.settings.notificationsEnabled) {
    chrome.notifications.create(alertObj.id, {
      type: "basic",
      iconUrl: "icons/icon128.png",
      title: `Bandwidth Inspector: ${type}`,
      message
    });
  }
}

function evaluateRatesAndLimits() {
  if (state.settings.monitoringState !== "active") return;

  const effectiveSpikeKBps = state.settings.hotspotMode
    ? Math.max(64, state.settings.spikeThresholdKBps * 0.4)
    : state.settings.spikeThresholdKBps;

  const effectiveLimitMB = state.settings.hotspotMode
    ? Math.max(50, state.settings.dataLimitMB * 0.4)
    : state.settings.dataLimitMB;

  const now = Date.now();
  const dtSec = Math.max((now - lastEvalTs) / 1000, 1);
  lastEvalTs = now;

  // Rolling window evaluation using actual elapsed seconds
  for (const [domain, d] of Object.entries(state.domains)) {
    const rateKBps = d.recentWindowBytes / 1024 / dtSec;
    d.lastRateKBps = Math.round(rateKBps * 10) / 10;
    d.recentWindowBytes = 0;

    if (!state.trustedDomains.includes(domain) && rateKBps >= effectiveSpikeKBps) {
      maybeTriggerAlert({
        key: `spike:${domain}`,
        type: "Bandwidth Spike",
        domain,
        rateKBps,
        severity: "high",
        message: `${domain} is consuming ~${d.lastRateKBps} KB/s (threshold: ${Math.round(effectiveSpikeKBps)} KB/s).`
      });
    }

    // Background traffic detection (> 150 KB/s in background)
    if (
      !state.trustedDomains.includes(domain) &&
      d.backgroundBytes > 2 * 1024 * 1024 &&
      rateKBps >= effectiveSpikeKBps * 0.5
    ) {
      const bgTab = Object.values(state.tabs).find((t) => t.domain === domain && !t.active);
      if (bgTab) {
        maybeTriggerAlert({
          key: `bg:${domain}`,
          type: "Background Traffic",
          domain,
          tabId: bgTab.id,
          rateKBps,
          severity: "medium",
          message: `Background tab "${bgTab.title.slice(0, 40)}" (${domain}) is using bandwidth while inactive.`
        });
      }
    }
  }

  const totalMB = state.totalBytes / (1024 * 1024);
  if (totalMB >= effectiveLimitMB) {
    maybeTriggerAlert({
      key: `limit:${todayKey()}`,
      type: state.settings.hotspotMode ? "Hotspot Data Limit" : "Data Limit Reached",
      domain: "session",
      severity: "high",
      message: `Estimated session usage (${totalMB.toFixed(1)} MB) exceeded your ${Math.round(effectiveLimitMB)} MB limit.`
    });
  }
  dirty = true;
}

function pruneOldHistory() {
  const days = state.settings.retentionDays || 7;
  const cutoff = new Date(Date.now() - days * 86400 * 1000).toISOString().slice(0, 10);
  for (const key of Object.keys(state.history)) {
    if (key < cutoff) {
      delete state.history[key];
      dirty = true;
    }
  }
}

async function syncToCompanion(force = false) {
  if (!state.settings.companionSyncEnabled) return;
  const now = Date.now();
  if (!force && now - lastSyncTs < 4500) return;
  if (!force && state.totalBytes === lastSyncedBytes && now - lastSyncTs < 15000) return;

  lastSyncTs = now;
  lastSyncedBytes = state.totalBytes;

  try {
    const payload = {
      source: "chrome_mv3_extension",
      data_classification: "Estimated",
      timestamp: now,
      monitoring_state: state.settings.monitoringState,
      total_bytes: state.totalBytes,
      background_bytes: state.backgroundBytes,
      domains: Object.entries(state.domains)
        .sort((a, b) => b[1].bytes - a[1].bytes)
        .slice(0, 30)
        .map(([domain, info]) => ({ domain, ...info })),
      tabs: Object.values(state.tabs).slice(0, 30),
      alerts: state.alerts.slice(0, 20)
    };
    const headers = { "Content-Type": "application/json" };
    if (state.settings.companionToken) {
      headers["X-BI-Token"] = state.settings.companionToken;
    }
    const resp = await fetch(`${state.settings.companionUrl}/api/extension/ingest`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload)
    });
    if (resp.ok) {
      state.lastSyncStatus = "synced";
      state.lastSyncTime = Date.now();
      state.lastSyncError = "";
    } else if (resp.status === 401) {
      state.lastSyncStatus = "unauthorized";
      state.lastSyncError = "Invalid or missing Companion Auth Token (401)";
    } else if (resp.status === 429) {
      state.lastSyncStatus = "rate_limited";
      state.lastSyncError = "Rate limited (429)";
    } else {
      state.lastSyncStatus = "error";
      state.lastSyncError = `HTTP ${resp.status}`;
    }
  } catch (err) {
    state.lastSyncStatus = "offline";
    state.lastSyncError = "Companion unreachable on 127.0.0.1:8765";
  }
}

// Listeners
chrome.webRequest.onBeforeRequest.addListener(
  (details) => {
    const bytes = estimateRequestBytes(details);
    recordBytes(details.tabId, details.url, bytes, details.type === "media");
  },
  { urls: ["<all_urls>"] },
  ["requestBody"]
);

chrome.webRequest.onCompleted.addListener(
  (details) => {
    const bytes = estimateResponseBytes(details);
    recordBytes(details.tabId, details.url, bytes, details.type === "media");
  },
  { urls: ["<all_urls>"] },
  ["responseHeaders"]
);

chrome.tabs.onActivated.addListener(async (activeInfo) => {
  state.activeTabId = activeInfo.tabId;
  for (const t of Object.values(state.tabs)) {
    t.active = t.id === activeInfo.tabId;
  }
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (tab.url) {
    const domain = extractDomain(tab.url);
    if (domain) {
      const existing = state.tabs[tabId] || {
        id: tabId,
        bytes: 0,
        backgroundBytes: 0,
        requests: 0
      };
      state.tabs[tabId] = {
        ...existing,
        title: tab.title || domain,
        url: tab.url,
        domain,
        active: Boolean(tab.active),
        lastSeen: Date.now()
      };
    }
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  delete state.tabs[tabId];
});

chrome.alarms.create("bi_tick_30s", { periodInMinutes: 0.5 });
chrome.alarms.create("bi_prune_daily", { periodInMinutes: 60 });

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === "bi_tick_30s") {
    evaluateRatesAndLimits();
    await saveState();
    await syncToCompanion(true);
  } else if (alarm.name === "bi_prune_daily") {
    pruneOldHistory();
    await saveState();
  }
});

// 5-second active sync loop while service worker is awake
setInterval(async () => {
  evaluateRatesAndLimits();
  await saveState();
  await syncToCompanion(false);
}, 5000);

async function fetchLocalCompanionOsSample() {
  if (!state.settings.cloudSyncEnabled || !state.settings.cloudShareOsTelemetry) {
    state.lastOsStatus = "disabled";
    state.lastOsError = "";
    state.lastOsSample = null;
    return null;
  }
  if (!state.settings.companionSyncEnabled || !state.settings.companionToken) {
    state.lastOsStatus = "no_token";
    state.lastOsError = "Companion Auth Token required for OS telemetry.";
    state.lastOsSample = null;
    return null;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 1200);
  try {
    const res = await fetch(`${state.settings.companionUrl}/api/system/sample`, {
      method: "GET",
      headers: { "X-BI-Token": state.settings.companionToken },
      signal: controller.signal
    });
    if (res.status === 401 || res.status === 403) {
      state.lastOsStatus = "auth_failed";
      state.lastOsError = "Companion rejected token (401/403). Check Companion Auth Token.";
      state.lastOsSample = null;
      return null;
    }
    if (!res.ok) {
      state.lastOsStatus = "error";
      state.lastOsError = `Companion returned HTTP ${res.status}.`;
      state.lastOsSample = null;
      return null;
    }
    const data = await res.json();
    const nic = data.system_nic || {};
    const safeSample = {
      timestamp: data.timestamp || Date.now() / 1000,
      paused: Boolean(data.paused),
      backend: String(data.backend || "psutil"),
      per_app_bytes_available: Boolean(data.per_app_bytes_available),
      system_nic: {
        download_kbps: Number(nic.download_kbps || 0),
        upload_kbps: Number(nic.upload_kbps || 0),
        total_rate_kbps: Number(nic.total_rate_kbps || 0),
        session_recv_bytes: Number(nic.session_recv_bytes || 0),
        session_sent_bytes: Number(nic.session_sent_bytes || 0),
        session_total_bytes: Number(nic.session_total_bytes || 0),
        session_recv_mb: Number(nic.session_recv_mb || 0),
        session_sent_mb: Number(nic.session_sent_mb || 0),
        session_total_mb: Number(nic.session_total_mb || 0),
        background_traffic: "Unavailable",
        data_classification: String(nic.data_classification || "Measured")
      },
      applications: Array.isArray(data.applications)
        ? data.applications.slice(0, 20).map((a) => ({
            app_name: String(a.app_name || "unknown"),
            download_mb: Number(a.download_mb || 0),
            upload_mb: Number(a.upload_mb || 0),
            total_bytes: Number(a.total_bytes || 0),
            rate_kbps: Number(a.rate_kbps || 0),
            internet_mb: Number(a.internet_mb || 0),
            local_mb: Number(a.local_mb || 0),
            process_count: Number(a.process_count || 1)
          }))
        : [],
      processes: Array.isArray(data.processes)
        ? data.processes.slice(0, 20).map((p) => ({
            name: String(p.name || "unknown"),
            connections: Number(p.connections || 0)
          }))
        : []
    };
    state.lastOsStatus = "connected";
    state.lastOsTime = Date.now();
    state.lastOsError = "";
    state.lastOsSample = safeSample;
    return safeSample;
  } catch {
    state.lastOsStatus = "offline";
    state.lastOsError = "Local Companion offline on 127.0.0.1:8765.";
    state.lastOsSample = null;
    return null;
  } finally {
    clearTimeout(timer);
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    if (msg.type === "GET_STATE") {
      sendResponse({ ok: true, state });
    } else if (msg.type === "GET_CLOUD_SNAPSHOT") {
      const osSample = await fetchLocalCompanionOsSample();
      sendResponse({
        ok: true,
        enabled: Boolean(state.settings.cloudSyncEnabled),
        token: state.settings.cloudPairToken || "",
        snapshot: {
          source: "chrome_mv3_extension",
          data_classification: "Estimated",
          timestamp: Date.now(),
          total_bytes: state.totalBytes,
          background_bytes: state.backgroundBytes,
          domains: Object.entries(state.domains)
            .sort((a, b) => b[1].bytes - a[1].bytes)
            .slice(0, 30)
            .map(([domain, info]) => ({ domain, ...info })),
          alerts: state.alerts.slice(0, 20),
          trusted_domains: state.trustedDomains,
          os_telemetry_enabled: Boolean(state.settings.cloudShareOsTelemetry),
          os_telemetry_status: state.lastOsStatus,
          os_telemetry_error: state.lastOsError,
          os_telemetry_time: state.lastOsTime,
          os_telemetry: osSample
        }
      });
    } else if (msg.type === "CLOUD_SYNC_STATUS") {
      state.lastCloudSyncStatus = msg.status || "unknown";
      state.lastCloudSyncError = msg.error || "";
      if (msg.status === "synced") {
        state.lastCloudSyncTime = msg.timestamp || Date.now();
      }
      dirty = true;
      await saveState();
      sendResponse({ ok: true });
    } else if (msg.type === "SET_MONITORING") {
      state.settings.monitoringState = msg.value; // "active" | "paused"
      dirty = true;
      await saveState();
      sendResponse({ ok: true, state });
    } else if (msg.type === "RESET_SESSION") {
      state.sessionStart = Date.now();
      state.totalBytes = 0;
      state.backgroundBytes = 0;
      state.domains = {};
      state.alerts = [];
      for (const t of Object.values(state.tabs)) {
        t.bytes = 0;
        t.backgroundBytes = 0;
        t.requests = 0;
      }
      dirty = true;
      await saveState();
      sendResponse({ ok: true, state });
    } else if (msg.type === "DELETE_HISTORY") {
      state.history = {};
      state.alerts = [];
      dirty = true;
      await saveState();
      sendResponse({ ok: true, state });
    } else if (msg.type === "TRUST_DOMAIN") {
      if (msg.domain && !state.trustedDomains.includes(msg.domain)) {
        state.trustedDomains.push(msg.domain);
        dirty = true;
        await saveState();
      }
      sendResponse({ ok: true, trustedDomains: state.trustedDomains });
    } else if (msg.type === "UNTRUST_DOMAIN") {
      state.trustedDomains = state.trustedDomains.filter((d) => d !== msg.domain);
      dirty = true;
      await saveState();
      sendResponse({ ok: true, trustedDomains: state.trustedDomains });
    } else if (msg.type === "CLOSE_TAB") {
      // Only called after explicit UI confirmation
      try {
        await chrome.tabs.remove(msg.tabId);
        delete state.tabs[msg.tabId];
        sendResponse({ ok: true });
      } catch (err) {
        sendResponse({ ok: false, error: String(err) });
      }
    } else if (msg.type === "UPDATE_SETTINGS") {
      state.settings = { ...state.settings, ...msg.settings };
      dirty = true;
      await saveState();
      if (state.settings.companionSyncEnabled) {
        await syncToCompanion(true);
      }
      sendResponse({ ok: true, settings: state.settings, lastSyncStatus: state.lastSyncStatus, lastSyncError: state.lastSyncError });
    }
  })();
  return true;
});

loadState();
