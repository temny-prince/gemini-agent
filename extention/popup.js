const input = document.getElementById("token");
const statusEl = document.getElementById("status");

function checkHealth() {
  statusEl.textContent = "Checking server...";
  chrome.runtime.sendMessage({ type: "CHECK_HEALTH" }, (resp) => {
    if (resp?.ok) {
      statusEl.textContent = `OK — root: ${resp.data.root}`;
    } else {
      statusEl.textContent = `Offline / Auth error: ${resp?.error || "check token"}`;
    }
  });
}

chrome.storage.local.get({ agentToken: "my-local-token" }, (d) => {
  input.value = d.agentToken;
  checkHealth();
});

document.getElementById("save").onclick = () => {
  chrome.storage.local.set({ agentToken: input.value.trim() }, checkHealth);
};