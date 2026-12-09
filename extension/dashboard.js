function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function drawBarChart(canvasId, labels, values, color = "#38bdf8") {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  if (!labels.length) {
    ctx.fillStyle = "#8b949e";
    ctx.font = "13px sans-serif";
    ctx.fillText("No data recorded yet.", 20, h / 2);
    return;
  }

  const padLeft = 56;
  const padBottom = 34;
  const padTop = 16;
  const plotW = w - padLeft - 16;
  const plotH = h - padTop - padBottom;
  const maxVal = Math.max(...values, 1);

  ctx.strokeStyle = "#30363d";
  ctx.beginPath();
  ctx.moveTo(padLeft, padTop);
  ctx.lineTo(padLeft, padTop + plotH);
  ctx.lineTo(padLeft + plotW, padTop + plotH);
  ctx.stroke();

  const barW = Math.max(14, (plotW / labels.length) * 0.6);
  const gap = plotW / labels.length;

  labels.forEach((lbl, i) => {
    const val = values[i];
    const barH = (val / maxVal) * (plotH - 8);
    const x = padLeft + i * gap + (gap - barW) / 2;
    const y = padTop + plotH - barH;

    ctx.fillStyle = color;
    ctx.fillRect(x, y, barW, barH);

    ctx.fillStyle = "#8b949e";
    ctx.font = "11px sans-serif";
    const shortLbl = lbl.length > 12 ? lbl.slice(0, 11) + "…" : lbl;
    ctx.fillText(shortLbl, x, padTop + plotH + 16);
  });

  ctx.fillStyle = "#8b949e";
  ctx.font = "11px sans-serif";
  ctx.fillText(`${maxVal.toFixed(1)} MB`, 4, padTop + 10);
  ctx.fillText("0 MB", 16, padTop + plotH);
}

function explainDomain(domain, info) {
  const mb = (info.bytes / (1024 * 1024)).toFixed(2);
  const bgPct = info.bytes > 0 ? Math.round((info.backgroundBytes / info.bytes) * 100) : 0;
  const reasons = [];
  if ((info.mediaRequests || 0) > 0) reasons.push("streaming audio/video media requests");
  if (bgPct > 40) reasons.push(`${bgPct}% background tab activity while inactive`);
  if (info.requests > 80) reasons.push(`high request frequency (${info.requests} requests)`);
  if (!reasons.length) reasons.push("standard web page assets, scripts, and images");
  return `${domain} consumed an estimated ${mb} MB across ${info.requests} requests (current rate: ${info.lastRateKBps || 0} KB/s). Primary drivers: ${reasons.join("; ")}.`;
}

let currentState = null;
let settingsLoaded = false;

async function refresh() {
  const res = await chrome.runtime.sendMessage({ type: "GET_STATE" });
  if (!res?.ok) return;
  currentState = res.state;
  render(currentState);
}

function render(s) {
  const isPaused = s.settings.monitoringState === "paused";
  const pill = document.getElementById("statusPill");
  pill.textContent = isPaused ? "Monitoring Paused" : "Monitoring Active";
  pill.className = `pill ${isPaused ? "pill-paused" : "pill-active"}`;
  document.getElementById("toggleBtn").textContent = isPaused ? "Resume" : "Pause";

  const totalReqs = Object.values(s.domains).reduce((acc, d) => acc + (d.requests || 0), 0);
  const bgPct = s.totalBytes > 0 ? Math.round((s.backgroundBytes / s.totalBytes) * 100) : 0;

  document.getElementById("kpiTotal").textContent = formatBytes(s.totalBytes);
  document.getElementById("kpiRequests").textContent = `${totalReqs} requests`;
  document.getElementById("kpiBg").textContent = formatBytes(s.backgroundBytes);
  document.getElementById("kpiBgPct").textContent = `${bgPct}% of total`;
  document.getElementById("kpiDomains").textContent = String(Object.keys(s.domains).length);
  document.getElementById("kpiTrusted").textContent = `${s.trustedDomains.length} trusted`;
  document.getElementById("kpiAlerts").textContent = String(s.alerts.length);
  document.getElementById("kpiMode").textContent = s.settings.hotspotMode ? "Hotspot Data-Saving Mode" : "Standard Mode";

  const sortedDomains = Object.entries(s.domains).sort((a, b) => b[1].bytes - a[1].bytes);
  const top6 = sortedDomains.slice(0, 6);
  drawBarChart(
    "domainChart",
    top6.map(([d]) => d),
    top6.map(([, info]) => info.bytes / (1024 * 1024)),
    "#38bdf8"
  );

  const histEntries = Object.entries(s.history).sort((a, b) => a[0].localeCompare(b[0])).slice(-7);
  drawBarChart(
    "historyChart",
    histEntries.map(([day]) => day.slice(5)),
    histEntries.map(([, h]) => h.totalBytes / (1024 * 1024)),
    "#10b981"
  );

  const dBody = document.getElementById("domainTableBody");
  dBody.innerHTML = "";
  for (const [domain, info] of sortedDomains.slice(0, 25)) {
    const trusted = s.trustedDomains.includes(domain);
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${domain} ${trusted ? "✓" : ""}</td>
      <td>${formatBytes(info.bytes)}</td>
      <td>${info.lastRateKBps || 0}</td>
      <td>${formatBytes(info.backgroundBytes)}</td>
      <td>
        <button class="mini-btn" data-act="explain">Explain</button>
        <button class="mini-btn" data-act="trust">${trusted ? "Untrust" : "Trust"}</button>
      </td>
    `;
    tr.querySelector('[data-act="explain"]').addEventListener("click", () => {
      document.getElementById("modalTitle").textContent = `Explain: ${domain}`;
      document.getElementById("modalBody").textContent = explainDomain(domain, info);
      document.getElementById("explainModal").classList.remove("hidden");
    });
    tr.querySelector('[data-act="trust"]').addEventListener("click", async () => {
      await chrome.runtime.sendMessage({ type: trusted ? "UNTRUST_DOMAIN" : "TRUST_DOMAIN", domain });
      await refresh();
    });
    dBody.appendChild(tr);
  }

  const tBody = document.getElementById("tabTableBody");
  tBody.innerHTML = "";
  const sortedTabs = Object.values(s.tabs).sort((a, b) => b.bytes - a.bytes);
  for (const tab of sortedTabs.slice(0, 25)) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td title="${tab.url}">${(tab.title || tab.domain).slice(0, 36)}</td>
      <td>${tab.active ? "Active" : "Background"}</td>
      <td>${formatBytes(tab.bytes)}</td>
      <td><button class="mini-btn mini-btn-danger" data-act="close">Close Tab</button></td>
    `;
    tr.querySelector('[data-act="close"]').addEventListener("click", async () => {
      if (confirm(`Close tab "${tab.title}" (${tab.domain})?`)) {
        await chrome.runtime.sendMessage({ type: "CLOSE_TAB", tabId: tab.id });
        await refresh();
      }
    });
    tBody.appendChild(tr);
  }

  const alertsEl = document.getElementById("alertsList");
  if (!s.alerts.length) {
    alertsEl.innerHTML = `<div class="empty">No alerts yet.</div>`;
  } else {
    alertsEl.innerHTML = s.alerts
      .slice(0, 20)
      .map(
        (a) => `
      <div class="alert-item ${a.severity}">
        <div><strong>${a.type}</strong> — ${a.message}</div>
        <div class="alert-time">${new Date(a.timestamp).toLocaleTimeString()}</div>
      </div>`
      )
      .join("");
  }

  if (!settingsLoaded) {
    settingsLoaded = true;
    document.getElementById("spikeThreshold").value = s.settings.spikeThresholdKBps;
    document.getElementById("dataLimit").value = s.settings.dataLimitMB;
    document.getElementById("alertCooldown").value = s.settings.alertCooldownSec;
    document.getElementById("retentionDays").value = s.settings.retentionDays;
    document.getElementById("hotspotMode").checked = Boolean(s.settings.hotspotMode);
    document.getElementById("notificationsEnabled").checked = Boolean(s.settings.notificationsEnabled);
    document.getElementById("companionSyncEnabled").checked = Boolean(s.settings.companionSyncEnabled);
    document.getElementById("companionToken").value = s.settings.companionToken || "";
    document.getElementById("cloudSyncEnabled").checked = Boolean(s.settings.cloudSyncEnabled);
    document.getElementById("cloudPairToken").value = s.settings.cloudPairToken || "";
    document.getElementById("cloudShareOsTelemetry").checked = Boolean(s.settings.cloudShareOsTelemetry);
  }

  const syncEl = document.getElementById("companionSyncStatus");
  if (syncEl) {
    if (!s.settings.companionSyncEnabled) {
      syncEl.textContent = "Companion Sync: Disabled";
    } else if (s.lastSyncStatus === "synced") {
      syncEl.textContent = `Companion Sync: Connected (Last sync ${new Date(s.lastSyncTime).toLocaleTimeString()})`;
      syncEl.style.color = "#34d399";
    } else if (s.lastSyncError) {
      syncEl.textContent = `Companion Sync: ${s.lastSyncError}`;
      syncEl.style.color = "#fb7185";
    } else {
      syncEl.textContent = "Companion Sync: Waiting for next 5s tick...";
      syncEl.style.color = "#94a3b8";
    }
  }

  const cloudEl = document.getElementById("cloudSyncStatus");
  if (cloudEl) {
    if (!s.settings.cloudSyncEnabled) {
      cloudEl.textContent = "Cloud Sync: Disabled";
      cloudEl.style.color = "#94a3b8";
    } else if (!s.settings.cloudPairToken) {
      cloudEl.textContent = "Cloud Sync: Enabled — paste your Streamlit Cloud pairing token above.";
      cloudEl.style.color = "#fbbf24";
    } else if (s.lastCloudSyncStatus === "synced" && s.lastCloudSyncTime) {
      cloudEl.textContent = `Cloud Sync: Connected (Last sync ${new Date(s.lastCloudSyncTime).toLocaleTimeString()})`;
      cloudEl.style.color = "#34d399";
    } else if (s.lastCloudSyncError) {
      cloudEl.textContent = `Cloud Sync: ${s.lastCloudSyncError}`;
      cloudEl.style.color = "#fb7185";
    } else {
      cloudEl.textContent = "Cloud Sync: Waiting for open Streamlit Cloud tab...";
      cloudEl.style.color = "#94a3b8";
    }
  }

  const cloudOsEl = document.getElementById("cloudOsSyncStatus");
  if (cloudOsEl) {
    if (!s.settings.cloudSyncEnabled || !s.settings.cloudShareOsTelemetry) {
      cloudOsEl.textContent = "Cloud OS Telemetry: Disabled (opt-in consent required)";
      cloudOsEl.style.color = "#94a3b8";
    } else if (s.lastOsStatus === "connected" && s.lastOsTime) {
      cloudOsEl.textContent = `Cloud OS Telemetry: Connected (Last OS sample ${new Date(s.lastOsTime).toLocaleTimeString()})`;
      cloudOsEl.style.color = "#34d399";
    } else if (s.lastOsError) {
      cloudOsEl.textContent = `Cloud OS Telemetry: ${s.lastOsError}`;
      cloudOsEl.style.color = "#fb7185";
    } else {
      cloudOsEl.textContent = "Cloud OS Telemetry: Waiting for next 5s sync...";
      cloudOsEl.style.color = "#94a3b8";
    }
  }
}

document.getElementById("toggleBtn").addEventListener("click", async () => {
  const next = currentState?.settings?.monitoringState === "paused" ? "active" : "paused";
  await chrome.runtime.sendMessage({ type: "SET_MONITORING", value: next });
  await refresh();
});

document.getElementById("resetBtn").addEventListener("click", async () => {
  if (confirm("Reset current session counters?")) {
    await chrome.runtime.sendMessage({ type: "RESET_SESSION" });
    await refresh();
  }
});

document.getElementById("exportCsvBtn").addEventListener("click", () => {
  if (!currentState) return;
  const rows = [["domain", "estimated_bytes", "background_bytes", "requests", "last_rate_kbps", "trusted", "data_classification"]];
  for (const [domain, info] of Object.entries(currentState.domains)) {
    rows.push([
      domain,
      info.bytes,
      info.backgroundBytes,
      info.requests,
      info.lastRateKBps || 0,
      currentState.trustedDomains.includes(domain),
      "Estimated (Browser MV3)"
    ]);
  }
  const csv = rows.map((r) => r.join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `bandwidth-inspector-report-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
});

document.getElementById("copySnapshotBtn").addEventListener("click", async () => {
  if (!currentState) return;
  const snapshot = {
    source: "chrome_mv3_extension",
    data_classification: "Estimated",
    timestamp: Date.now(),
    total_bytes: currentState.totalBytes,
    background_bytes: currentState.backgroundBytes,
    domains: Object.entries(currentState.domains)
      .sort((a, b) => b[1].bytes - a[1].bytes)
      .slice(0, 25)
      .map(([domain, info]) => ({ domain, ...info })),
    alerts: currentState.alerts.slice(0, 20),
    trusted_domains: currentState.trustedDomains
  };
  await navigator.clipboard.writeText(JSON.stringify(snapshot, null, 2));
  alert("Copied live browser snapshot JSON! Paste it into the Public Streamlit Dashboard's 'Import Extension Snapshot' box.");
});

document.getElementById("settingsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await chrome.runtime.sendMessage({
    type: "UPDATE_SETTINGS",
    settings: {
      spikeThresholdKBps: Number(document.getElementById("spikeThreshold").value) || 512,
      dataLimitMB: Number(document.getElementById("dataLimit").value) || 500,
      alertCooldownSec: Number(document.getElementById("alertCooldown").value) || 120,
      retentionDays: Number(document.getElementById("retentionDays").value) || 7,
      hotspotMode: document.getElementById("hotspotMode").checked,
      notificationsEnabled: document.getElementById("notificationsEnabled").checked,
      companionSyncEnabled: document.getElementById("companionSyncEnabled").checked,
      companionToken: document.getElementById("companionToken").value.trim(),
      cloudSyncEnabled: document.getElementById("cloudSyncEnabled").checked,
      cloudPairToken: document.getElementById("cloudPairToken").value.trim(),
      cloudShareOsTelemetry: document.getElementById("cloudShareOsTelemetry").checked
    }
  });
  if (res?.lastSyncStatus === "synced") {
    alert("Settings saved and synced to Local Companion!");
  } else if (res?.lastSyncError) {
    alert(`Settings saved, but Companion sync reported: ${res.lastSyncError}`);
  } else {
    alert("Settings saved locally.");
  }
  await refresh();
});

document.getElementById("deleteHistoryBtn").addEventListener("click", async () => {
  if (confirm("Permanently delete all local historical bandwidth data?")) {
    await chrome.runtime.sendMessage({ type: "DELETE_HISTORY" });
    await refresh();
  }
});

document.getElementById("modalCloseBtn").addEventListener("click", () => {
  document.getElementById("explainModal").classList.add("hidden");
});

function wireTokenControls(inputId, toggleBtnId, copyBtnId) {
  const inputEl = document.getElementById(inputId);
  const toggleBtn = document.getElementById(toggleBtnId);
  const copyBtn = document.getElementById(copyBtnId);
  if (toggleBtn && inputEl) {
    toggleBtn.addEventListener("click", () => {
      const hidden = inputEl.type === "password";
      inputEl.type = hidden ? "text" : "password";
      toggleBtn.textContent = hidden ? "Hide" : "Show";
    });
  }
  if (copyBtn && inputEl) {
    copyBtn.addEventListener("click", async () => {
      if (!inputEl.value.trim()) return;
      await navigator.clipboard.writeText(inputEl.value.trim());
      copyBtn.textContent = "Copied";
      setTimeout(() => {
        copyBtn.textContent = "Copy";
      }, 1500);
    });
  }
}

wireTokenControls("companionToken", "toggleCompanionTokenBtn", "copyCompanionTokenBtn");
wireTokenControls("cloudPairToken", "toggleCloudTokenBtn", "copyCloudTokenBtn");

refresh();
setInterval(refresh, 3000);
