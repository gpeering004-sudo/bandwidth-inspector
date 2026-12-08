function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function explainDomainOffline(domain, info) {
  const mb = (info.bytes / (1024 * 1024)).toFixed(2);
  const bgPct = info.bytes > 0 ? Math.round((info.backgroundBytes / info.bytes) * 100) : 0;
  const reasons = [];
  if ((info.mediaRequests || 0) > 0) {
    reasons.push("video/audio media streaming requests");
  }
  if (bgPct > 40) {
    reasons.push(`${bgPct}% of traffic occurred while its tab was in the background`);
  }
  if (info.requests > 80) {
    reasons.push(`high request volume (${info.requests} requests, likely polling or dynamic assets)`);
  }
  if (reasons.length === 0) {
    reasons.push("normal page assets, scripts, and images");
  }
  return `${domain} has an estimated ${mb} MB across ${info.requests} requests. Primary drivers: ${reasons.join("; ")}.`;
}

let currentState = null;

async function refresh() {
  const res = await chrome.runtime.sendMessage({ type: "GET_STATE" });
  if (!res?.ok) return;
  currentState = res.state;
  render(currentState);
}

function render(s) {
  const isPaused = s.settings.monitoringState === "paused";
  const badge = document.getElementById("statusBadge");
  badge.textContent = isPaused ? "Paused" : "Active";
  badge.className = `badge ${isPaused ? "badge-paused" : "badge-active"}`;

  document.getElementById("toggleMonitorBtn").textContent = isPaused ? "Resume" : "Pause";
  document.getElementById("hotspotToggle").checked = Boolean(s.settings.hotspotMode);
  document.getElementById("totalData").textContent = formatBytes(s.totalBytes);
  document.getElementById("bgData").textContent = formatBytes(s.backgroundBytes);
  document.getElementById("alertCount").textContent = String(s.alerts.length);

  const list = document.getElementById("domainList");
  const sorted = Object.entries(s.domains)
    .sort((a, b) => b[1].bytes - a[1].bytes)
    .slice(0, 6);

  if (sorted.length === 0) {
    list.innerHTML = `<div class="empty">Browse any site to see live estimates.</div>`;
    return;
  }

  list.innerHTML = "";
  for (const [domain, info] of sorted) {
    const trusted = s.trustedDomains.includes(domain);
    const matchingTab = Object.values(s.tabs).find((t) => t.domain === domain);
    const row = document.createElement("div");
    row.className = "item-row";
    row.innerHTML = `
      <div class="item-info">
        <div class="item-domain">${domain} ${trusted ? "✓" : ""}</div>
        <div class="item-meta">~${formatBytes(info.bytes)} • ${info.requests} req • ${info.lastRateKBps || 0} KB/s</div>
      </div>
      <div class="item-actions">
        <button class="mini-btn" data-action="explain">Explain</button>
        <button class="mini-btn" data-action="trust">${trusted ? "Untrust" : "Trust"}</button>
        ${matchingTab ? `<button class="mini-btn mini-btn-danger" data-action="close">Close</button>` : ""}
      </div>
    `;

    row.querySelector('[data-action="explain"]').addEventListener("click", () => {
      document.getElementById("explainTitle").textContent = `Explain: ${domain}`;
      document.getElementById("explainBody").textContent = explainDomainOffline(domain, info);
      document.getElementById("explainBox").classList.remove("hidden");
    });

    row.querySelector('[data-action="trust"]').addEventListener("click", async () => {
      await chrome.runtime.sendMessage({
        type: trusted ? "UNTRUST_DOMAIN" : "TRUST_DOMAIN",
        domain
      });
      await refresh();
    });

    const closeBtn = row.querySelector('[data-action="close"]');
    if (closeBtn && matchingTab) {
      closeBtn.addEventListener("click", async () => {
        if (confirm(`Close tab "${matchingTab.title}" (${domain})?`)) {
          await chrome.runtime.sendMessage({ type: "CLOSE_TAB", tabId: matchingTab.id });
          await refresh();
        }
      });
    }

    list.appendChild(row);
  }
}

document.getElementById("toggleMonitorBtn").addEventListener("click", async () => {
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

document.getElementById("hotspotToggle").addEventListener("change", async (e) => {
  await chrome.runtime.sendMessage({
    type: "UPDATE_SETTINGS",
    settings: { hotspotMode: e.target.checked }
  });
  await refresh();
});

document.getElementById("closeExplainBtn").addEventListener("click", () => {
  document.getElementById("explainBox").classList.add("hidden");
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
  a.download = `bandwidth-inspector-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
});

document.getElementById("openDashboardBtn").addEventListener("click", () => {
  chrome.tabs.create({ url: chrome.runtime.getURL("dashboard.html") });
});

refresh();
setInterval(refresh, 2500);
