// Bandwidth Inspector — Cloud Browser Bridge Content Script
// Runs only on https://bandwidth-inspector-agent.streamlit.app/* (including Streamlit's inner app iframe).
// Relays snapshots only when user explicitly enables Cloud Browser Sync and pastes a session token.

(() => {
  const TARGET_ORIGIN = window.location.origin;

  function sendHello() {
    window.postMessage({ type: "BI_EXTENSION_HELLO" }, TARGET_ORIGIN);
  }

  async function pushSnapshot() {
    try {
      const res = await chrome.runtime.sendMessage({ type: "GET_CLOUD_SNAPSHOT" });
      if (!res || !res.ok || !res.enabled || !res.token || !res.snapshot) {
        return;
      }
      window.postMessage(
        {
          type: "BI_CLOUD_SNAPSHOT",
          token: res.token,
          payload: res.snapshot
        },
        TARGET_ORIGIN
      );
    } catch {
      // Extension context invalidated or page unloading; ignore silently.
    }
  }

  window.addEventListener("message", async (event) => {
    if (event.source !== window || event.origin !== TARGET_ORIGIN || !event.data) {
      return;
    }
    if (event.data.type === "BI_BRIDGE_READY") {
      sendHello();
      pushSnapshot();
    } else if (event.data.type === "BI_CLOUD_ACK") {
      try {
        await chrome.runtime.sendMessage({
          type: "CLOUD_SYNC_STATUS",
          status: event.data.status || "unknown",
          error: event.data.error || "",
          timestamp: Date.now()
        });
      } catch {
        // Ignore if extension background is unavailable.
      }
    }
  });

  sendHello();
  setTimeout(pushSnapshot, 1200);
  setInterval(pushSnapshot, 5000);
})();
