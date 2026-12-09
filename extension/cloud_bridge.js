// Bandwidth Inspector — Cloud Browser Bridge (Streamlit Community Cloud)
// Runs only on https://*.streamlit.app/* and relays snapshots directly inside
// the user's own browser when Cloud Sync is explicitly enabled & paired.

(function () {
  async function pushSnapshot() {
    try {
      const res = await chrome.runtime.sendMessage({ type: "GET_CLOUD_SNAPSHOT" });
      if (res && res.ok && res.enabled && res.token && res.snapshot) {
        window.postMessage(
          {
            type: "BI_CLOUD_SNAPSHOT",
            token: res.token,
            payload: res.snapshot
          },
          window.location.origin
        );
      }
    } catch {
      // Extension context may be reloaded; ignore silently
    }
  }

  pushSnapshot();
  setInterval(pushSnapshot, 5000);
})();
