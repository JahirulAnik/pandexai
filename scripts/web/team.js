"use strict";
/* global createTalk */
// What colleagues see: the shared dashboards, always with the newest numbers.
(() => {
  const page = selector => document.querySelector(selector);
  const make = (tag, text = "", attributes = {}) => {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    element.textContent = text;
    return element;
  };
  const wanted = location.pathname.slice(1);
  let shown = null, talk = null;

  const time = seconds => {
    const then = new Date(seconds * 1000), clock = then.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    return then.toDateString() === new Date().toDateString() ? `today, ${clock}` : `${then.toLocaleDateString("en-GB", { day: "numeric", month: "long" })}, ${clock}`;
  };

  function say(title, text) {
    const main = make("main", "", { class: "none" });
    main.append(make("h1", title), make("p", text));
    (page("main") || page(".beside")).replaceWith(main);
    page(".comments").hidden = true;
  }

  function show(dashboard) {
    shown = dashboard;
    document.title = dashboard.title;
    page(".news").hidden = true;
    page(".state").textContent = dashboard.problem ? "These numbers could not be updated" : `Numbers from ${time(dashboard.built)}`;
    const frame = make("iframe", "", { title: dashboard.title, sandbox: "allow-scripts allow-modals allow-downloads", src: `/${dashboard.id}/page?${dashboard.built}` });
    if (page(".beside")) return page("iframe").replaceWith(frame);
    const beside = make("div", "", { class: "beside" });
    beside.append(frame, talk.panel);
    page("main").replaceWith(beside);
  }

  async function update() {
    let list;
    try {
      const response = await fetch("/list");
      if (response.redirected || !response.headers.get("Content-Type").includes("json")) return location.reload();
      list = await response.json();
    } catch {
      page(".state").textContent = "No connection to PandexAI at the moment";
      return;
    }
    // Whoever has signed in by name doesn't have to type it.
    talk ??= createTalk({ send: say_, name: list.name || null, changed: some => count(some.filter(c => !c.done).length) });
    const company = page(".company");
    company.replaceChildren(...(list.logo ? [make("img", "", { src: list.logo, alt: "" })] : []), list.company || "Dashboards");
    const now = list.dashboards.find(d => d.id === wanted) || (wanted ? null : list.dashboards[0]);
    page("nav").replaceChildren(...list.dashboards.map(d => make("a", d.title, { href: `/${d.id}`, ...(d === now ? { "aria-current": "page" } : {}) })));
    if (!now) {
      shown = null;
      page(".state").textContent = "";
      return list.dashboards.length ? say("This dashboard isn't shared any more", "Choose another one at the top.") : say("Nothing is shared at the moment", "As soon as somebody shares a dashboard, it appears here.");
    }
    count(now.comments);
    if (!shown || document.hidden && now.built !== shown.built) return show(now);
    if (now.built === shown.built) { page(".state").textContent = now.problem ? "These numbers could not be updated" : `Numbers from ${time(now.built)}`; return; }
    // Somebody may be in the middle of something, so the page isn't changed without asking.
    const button = make("button", "Show them", { type: "button", class: "button" });
    button.onclick = () => show(now);
    page(".news").replaceChildren(make("span", "There are newer numbers."), button);
    page(".news").hidden = false;
  }

  async function say_(dashboard, message) {
    const response = await fetch(`/${dashboard}/comments`, message ? { method: "POST", headers: { "X-Pandexai": "team", "Content-Type": "application/json" }, body: JSON.stringify(message) } : {});
    const answer = await response.json().catch(() => ({ error: "Load this page again." }));
    if (!response.ok) throw new Error(answer.error);
    return answer.comments;
  }
  function count(open) {
    const button = page(".comments");
    button.hidden = false;
    button.textContent = open ? `Comments (${open})` : "Comments";
  }
  page(".comments").onclick = () => talk.isOpen() ? talk.hide() : talk.show(shown.id);

  // The dashboard borrows the colors of this page, so that both look like one.
  function greet() {
    const style = getComputedStyle(document.documentElement), color = name => style.getPropertyValue(`--${name}`).trim();
    page("iframe")?.contentWindow.postMessage({ pandexai: "host", theme: matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light", look: {
      page: color("desk"), surface: color("paper"), ink: color("ink"), "ink-2": color("ink-2"), grid: color("line"), axis: color("control"), border: color("line"), wash: color("press") } }, "*");
  }
  addEventListener("message", event => { if (event.source === page("iframe")?.contentWindow && event.data?.pandexai === "ready") greet(); if (event.source === page("iframe")?.contentWindow && event.data?.pandexai === "titles") talk.about(event.data.titles.map(String)); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", greet);

  update();
  setInterval(update, 60000);
  addEventListener("focus", update);
})();
