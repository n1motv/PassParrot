function findFields() {
    const pwd = document.querySelector('input[type="password"]');
    // heuristiques user/email
    const user = document.querySelector('input[name*="user"],input[name*="email"],input[type="email"],input[type="text"]');
    return { user, pwd };
  }
  
  chrome.runtime.onMessage.addListener((msg, _sender, _sendResp) => {
    if (msg && msg.op === "fill" && msg.cred) {
      const { user, pwd } = findFields();
      if (user) { user.focus(); user.value = msg.cred.username || ""; user.dispatchEvent(new Event('input', {bubbles:true})); }
      if (pwd)  { pwd.focus();  pwd.value  = msg.cred.password || "";  pwd.dispatchEvent(new Event('input', {bubbles:true})); }
    }
  });
  