"use strict";
// The page without a key. It can only ask the app to open a window of its own.
(() => {
  const button = document.querySelector("button"), words = document.querySelector(".after");
  button.onclick = async () => {
    button.disabled = true;
    try {
      const response = await fetch("/open", { method: "POST", headers: { "X-Pandexai": "app" }, body: "{}" });
      if (!response.ok) throw new Error();
      words.textContent = "PandexAI is open in your browser now. You can close this page.";
    } catch {
      words.textContent = "PandexAI is closed at the moment. Double-click “Start PandexAI” in your folder.";
    }
    setTimeout(() => { button.disabled = false; }, 3000);
  };
})();
