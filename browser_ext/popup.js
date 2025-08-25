async function ask() {
    return await new Promise((resolve) => {
      chrome.runtime.sendMessage({ op: "ask_credentials" }, resolve);
    });
  }
  
  async function fill(cred) {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    chrome.tabs.sendMessage(tab.id, { op:"fill", cred });
    window.close();
  }
  
  (async () => {
    const state = document.getElementById("state");
    const list  = document.getElementById("list");
    const resp = await ask();
    if (!resp || !resp.ok) {
      state.textContent = (resp && resp.err === "locked")
        ? "Vault locked — unlock in app"
        : ("Error: " + (resp ? resp.err : "no response"));
      state.className = "err";
      return;
    }
    state.textContent = "";
    (resp.results || []).forEach(r => {
      const li = document.createElement("li");
      li.textContent = `${r.title || r.url || ""} — ${r.username || ""}`;
      li.onclick = () => fill(r);
      list.appendChild(li);
    });
    if (list.children.length === 0) state.textContent = "No match for this site.";
  })();
  