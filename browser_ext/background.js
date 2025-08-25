let nativePort = null;

function ensurePort() {
  if (nativePort && nativePort.name) return nativePort;
  nativePort = chrome.runtime.connectNative("com.passparrot.host");
  nativePort.onDisconnect.addListener(() => { nativePort = null; });
  return nativePort;
}

async function queryLoginsFor(tab) {
  try {
    const url = new URL(tab.url);
    const origin = `${url.protocol}//${url.hostname}`;
    const port = ensurePort();
    return await new Promise((resolve) => {
      const onMsg = (msg) => { port.onMessage.removeListener(onMsg); resolve(msg); };
      port.onMessage.addListener(onMsg);
      port.postMessage({ op: "get_logins", origin });
      setTimeout(() => resolve({ ok:false, err: "timeout" }), 2000);
    });
  } catch (e) {
    return { ok: false, err: String(e) };
  }
}

chrome.runtime.onMessage.addListener(async (req, sender, sendResponse) => {
  if (req && req.op === "ask_credentials") {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const resp = await queryLoginsFor(tab);
    sendResponse(resp);
    return true;
  }
});
