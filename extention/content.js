(() => {
  const PANEL_ID = "gemini-agent-panel";
  const AUTO_SEND_LIMIT = 5;

  let lastFingerprint = "";
  let executedFingerprints = new Set();
  let autoSendCount = 0;
  let debounceTimer = null;

  function fingerprintActions(actions) {
    return JSON.stringify(actions);
  }

  function tryParseActionsJson(raw) {
    const cleaned = (raw || "").trim();
    if (!cleaned.includes('"actions"')) return null;
    try {
      const parsed = JSON.parse(cleaned);
      if (Array.isArray(parsed.actions) && parsed.actions.length > 0) {
        return parsed.actions;
      }
    } catch (_) {
      // Неполный или не-JSON блок
    }
    return null;
  }

  function extractLatestAgentActions() {
    const candidates = [
      ...document.querySelectorAll("pre, code, article, .markdown, message-content, div")
    ];

    for (let i = candidates.length - 1; i >= 0; i--) {
      const el = candidates[i];
      if (el.id === PANEL_ID || el.closest?.(`#${PANEL_ID}`)) continue;
      if (el.children.length > 8) continue;

      const text = el.innerText || "";
      if (!text.includes('"actions"')) continue;

      const direct = tryParseActionsJson(text);
      if (direct) return direct;

      const match = text.match(/\{[\s\S]*"actions"\s*:\s*\[[\s\S]*\]\s*\}/);
      if (match) {
        const nested = tryParseActionsJson(match[0]);
        if (nested) return nested;
      }
    }
    return null;
  }

  function formatReport(resp) {
    if (!resp?.ok || !resp?.data?.results) {
      return `[BRIDGE ERROR]\n${JSON.stringify(resp, null, 2)}`;
    }
    const lines = resp.data.results.map((r, idx) => {
      const status = r.ok ? "OK" : "FAIL";
      const header = `#${idx + 1} [${status}] ${r.summary}`;
      return r.output ? `${header}\n\`\`\`\n${r.output}\n\`\`\`` : header;
    });
    return `Agent Bridge Report:\n${lines.join("\n\n")}`;
  }

  function findPromptEditor() {
    const selectors = [
      'div.ql-editor[contenteditable="true"]',
      'rich-textarea div[contenteditable="true"]',
      'div[contenteditable="true"][role="textbox"]',
      "textarea"
    ];
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.offsetParent !== null) return el;
    }
    return null;
  }

  function findSendButton() {
    const selectors = [
      'button[aria-label*="Send" i]',
      'button[aria-label*="Отправ" i]',
      "button.send-button",
      'button[data-testid*="send" i]'
    ];
    for (const sel of selectors) {
      const btn = document.querySelector(sel);
      if (btn && !btn.disabled && btn.offsetParent !== null) return btn;
    }
    return null;
  }

  function insertIntoGemini(text, autoSend) {
    const editor = findPromptEditor();
    if (!editor) {
      return { inserted: false, sent: false, reason: "Editor not found" };
    }

    editor.focus();

    if (editor.tagName === "TEXTAREA") {
      editor.value = text;
      editor.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      document.execCommand("selectAll", false, null);
      const ok = document.execCommand("insertText", false, text);
      if (!ok) {
        editor.textContent = text;
      }
      editor.dispatchEvent(new Event("input", { bubbles: true }));
    }

    if (!autoSend) {
      return { inserted: true, sent: false };
    }

    if (autoSendCount >= AUTO_SEND_LIMIT) {
      return {
        inserted: true,
        sent: false,
        reason: `Auto-send limit (${AUTO_SEND_LIMIT}) reached`
      };
    }

    setTimeout(() => {
      const sendBtn = findSendButton();
      autoSendCount += 1;
      if (sendBtn) {
        sendBtn.click();
      } else {
        editor.dispatchEvent(
          new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true })
        );
      }
    }, 300);

    return { inserted: true, sent: true };
  }

  function renderPanel(actions) {
    const fp = fingerprintActions(actions);
    const existing = document.getElementById(PANEL_ID);
    if (existing && lastFingerprint === fp) return;
    lastFingerprint = fp;

    existing?.remove();

    const panel = document.createElement("div");
    panel.id = PANEL_ID;
    panel.style.cssText = [
      "position:fixed",
      "right:16px",
      "bottom:16px",
      "z-index:99999",
      "width:340px",
      "max-width:calc(100vw - 32px)",
      "max-height:420px",
      "overflow:auto",
      "box-sizing:border-box",
      "background:#16181d",
      "color:#e6e8ef",
      "border:1px solid #2e3340",
      "border-radius:12px",
      "padding:12px",
      "font-family:system-ui,sans-serif",
      "font-size:12px",
      "box-shadow:0 10px 30px rgba(0,0,0,.45)"
    ].join(";");

    const listHtml = actions
      .map((a) => {
        const target = a.path || a.command || "";
        return `<div style="padding:4px 0;border-bottom:1px solid #252934;word-break:break-word;"><b>${a.type}</b>: <code>${String(target).slice(0, 90)}</code></div>`;
      })
      .join("");

    const alreadyRan = executedFingerprints.has(fp);

    panel.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <strong>Agent Actions (${actions.length})</strong>
        <button id="ga-close" style="background:none;border:none;color:#9aa2b1;cursor:pointer;font-size:14px;">✕</button>
      </div>
      <div style="margin-bottom:8px;">${listHtml}</div>
      <label style="display:flex;align-items:center;gap:6px;margin-bottom:6px;cursor:pointer;">
        <input id="ga-dry" type="checkbox" /> Dry-run (без записи и запуска)
      </label>
      <label style="display:flex;align-items:center;gap:6px;margin-bottom:8px;cursor:pointer;">
        <input id="ga-autosend" type="checkbox" /> Auto-send (вставить и отправить, лимит ${AUTO_SEND_LIMIT})
      </label>
      <div style="display:flex;gap:8px;">
        <button id="ga-run" style="flex:1;padding:7px 10px;border-radius:8px;border:none;background:#1a73e8;color:#fff;cursor:pointer;">
          ${alreadyRan ? "Run again" : "Run"}
        </button>
        <button id="ga-copy" style="padding:7px 10px;border-radius:8px;border:1px solid #3a4152;background:#222632;color:#e6e8ef;cursor:pointer;" disabled>Copy</button>
      </div>
      <pre id="ga-out" style="margin-top:8px;white-space:pre-wrap;word-break:break-word;color:#9be79d;max-height:160px;overflow:auto;"></pre>
    `;

    document.body.appendChild(panel);

    let lastReport = "";
    panel.querySelector("#ga-close").onclick = () => panel.remove();

    const copyBtn = panel.querySelector("#ga-copy");
    copyBtn.onclick = async () => {
      if (!lastReport) return;
      await navigator.clipboard?.writeText(lastReport);
      copyBtn.textContent = "Copied!";
      setTimeout(() => (copyBtn.textContent = "Copy"), 1200);
    };

    const runBtn = panel.querySelector("#ga-run");
    const dryInput = panel.querySelector("#ga-dry");
    const autoSendInput = panel.querySelector("#ga-autosend");
    const outEl = panel.querySelector("#ga-out");

    runBtn.onclick = () => {
      runBtn.disabled = true;
      runBtn.textContent = "Running...";
      const dryRun = Boolean(dryInput.checked);
      const autoSend = Boolean(autoSendInput.checked);

      chrome.runtime.sendMessage(
        { type: "EXECUTE_ACTIONS", actions, dryRun },
        (resp) => {
          runBtn.disabled = false;
          runBtn.textContent = "Run again";
          if (!dryRun && resp?.ok) {
            executedFingerprints.add(fp);
          }

          lastReport = formatReport(resp);
          outEl.style.color = resp?.ok ? "#9be79d" : "#ff8b8b";
          outEl.textContent = lastReport;
          copyBtn.disabled = false;

          const uiStatus = insertIntoGemini(lastReport, autoSend);
          if (uiStatus.reason) {
            outEl.textContent += `\n\n[UI] ${uiStatus.reason}`;
          }
        }
      );
    };
  }

  function scheduleScan() {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      const actions = extractLatestAgentActions();
      if (actions) renderPanel(actions);
    }, 350);
  }

  const observer = new MutationObserver(scheduleScan);
  observer.observe(document.body, { childList: true, subtree: true });
  scheduleScan();
})();