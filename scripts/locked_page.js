"use strict";
// Unlocks the dashboards in this file with the password, and shows them. Nothing is sent anywhere.
(() => {
  const page = selector => document.querySelector(selector), bytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
  const box = JSON.parse(page("#box").textContent), problem = page("#problem"), button = page("button");

  async function unlock(password) {
    const secret = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
    const key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: bytes(box.salt), iterations: box.rounds }, secret, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
    const packed = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(box.start) }, key, bytes(box.content));
    return JSON.parse(await new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"))).text());
  }

  const make = (tag, text = "", attributes = {}) => {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    element.textContent = text;
    return element;
  };
  const time = seconds => new Date(seconds * 1000).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

  function show({ company, logo, dashboards }) {
    document.body.className = "team";
    const header = make("header"), name = make("div", "", { class: "company" }), nav = make("nav", "", { "aria-label": "Dashboards" }), state = make("div", "", { class: "state", role: "status" });
    name.append(...(logo ? [make("img", "", { src: logo, alt: "" })] : []), company || "Dashboards");
    header.append(name, nav, state);
    document.body.replaceChildren(header);
    const open = dashboard => {
      page("iframe, main")?.remove();
      document.title = dashboard.title;
      state.textContent = `Numbers from ${time(dashboard.built)}`;
      nav.replaceChildren(...dashboards.map(d => { const one = make("button", d.title, { type: "button", ...(d === dashboard ? { "aria-current": "page" } : {}) }); one.onclick = () => open(d); return one; }));
      const frame = make("iframe", "", { title: dashboard.title, sandbox: "allow-scripts allow-modals allow-downloads" });
      frame.srcdoc = dashboard.page;
      document.body.append(frame);
    };
    if (dashboards.length) return open(dashboards[0]);
    const none = make("main", "", { class: "none" });
    none.append(make("h1", "Nothing is shared at the moment"));
    document.body.append(none);
  }

  // The dashboard borrows the colors of this page, so that both look like one.
  function greet() {
    const style = getComputedStyle(document.documentElement), color = name => style.getPropertyValue(`--${name}`).trim();
    page("iframe")?.contentWindow.postMessage({ pandexai: "host", theme: matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light", look: {
      page: color("desk"), surface: color("paper"), ink: color("ink"), "ink-2": color("ink-2"), grid: color("line"), axis: color("control"), border: color("line"), wash: color("press") } }, "*");
  }
  addEventListener("message", event => { if (event.source === page("iframe")?.contentWindow && event.data?.pandexai === "ready") greet(); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", greet);

  page("form").addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    problem.textContent = "";
    try {
      show(await unlock(page("#password").value));
    } catch (e) {
      problem.textContent = !globalThis.crypto?.subtle || !globalThis.DecompressionStream ? "This browser is too old, or the address doesn't begin with https." : e.name === "OperationError" ? "That isn't the password." : "This file is damaged. Load it again.";
      button.disabled = false;
    }
  });
})();
