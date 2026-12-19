const BASE_URL = "http://127.0.0.1:8765";

function getToken() {
  return new Promise((resolve) => {
    chrome.storage.local.get({ agentToken: "my-local-token" }, (d) => {
      resolve(d.agentToken || "my-local-token");
    });
  });
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "CHECK_HEALTH") {
    (async () => {
      try {
        const agentToken = await getToken();
        const res = await fetch(`${BASE_URL}/health`, {
          headers: { "X-Agent-Token": agentToken }
        });
        const data = await res.json();
        sendResponse({ ok: res.ok, status: res.status, data });
      } catch (err) {
        sendResponse({ ok: false, error: String(err) });
      }
    })();
    return true;
  }

  if (msg?.type === "EXECUTE_ACTIONS") {
    (async () => {
      try {
        const agentToken = await getToken();
        const res = await fetch(`${BASE_URL}/execute`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Agent-Token": agentToken
          },
          body: JSON.stringify({
            actions: msg.actions,
            dry_run: Boolean(msg.dryRun)
          })
        });
        const data = await res.json();
        sendResponse({ ok: res.ok, status: res.status, data });
      } catch (err) {
        sendResponse({ ok: false, error: String(err) });
      }
    })();
    return true;
  }
});