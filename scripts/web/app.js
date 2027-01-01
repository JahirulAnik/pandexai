"use strict";
/* global explain, createChat, createSources, createWorksheets, createPrepare, createLinks, createAlerts, createSharing, createFigures, createPivots, createMailings, createVersions, createTalk, createPython, BOOK, READABLE */
// The app's window. It shows what the server on this computer knows and asks it to do things.
// Everything from files is added as text, never as HTML.
(() => {
  const page = selector => document.querySelector(selector);
  const app = { files: [], dashboards: [], settings: {}, team: { links: [], people: [] }, rules: [], stored: {}, figures: [], comments: {}, ai: { kind: null, claude_models: [] }, sources: {}, connections: [], engines: {}, linked: {}, alerts: { ringing: 0, unread: 0 }, stamp: 0, folder: "", version: "" };
  const previews = new Map(), reports = new Map();
  let work = { file: null, tool: null, draft: null, trouble: null };
  let busy = null, shown = null;

  // ---------------------------------------------------------------- building blocks

  const ICONS = {
    file: "M5 2.750h6.500L15.250 6.500v10.750H5zM11.250 2.750V6.500h4", sheet: "M3.250 4.250h13.500v11.500H3.250zM3.250 8h13.500M3.250 11.850h13.500M8 4.250v11.500",
    plus: "M10 4v12M4 10h12", clean: "M14.250 3 9.750 9.250M6.300 8.400l5.600 3.900-2.900 4.900c-2.400.2-5-1.400-6.200-3.500zM6 15.300l1.300-2M9 16.900l1.100-1.700",
    combine: "M4 3.500V6c0 2.750 6 2.750 6 6.250v4M16 3.500V6c0 2.750-6 2.750-6 6.250M7.250 13.500 10 16.250l2.750-2.750",
    look: "M9 3.250a5.750 5.750 0 1 0 0 11.500 5.750 5.750 0 0 0 0-11.500zM13.200 13.200l3.800 3.800", analyze: "M3.250 3.250v13.500h13.500M6.250 12.500l3.250-3.750 2.750 2.250 4-5.250",
    check: "M3.250 5.500 4.500 6.750 6.750 4.250M3.250 13 4.500 14.250l2.250-2.500M10 5.500h6.750M10 13h6.750", compare: "M10 3v14M3.500 6h4M3.500 10h4M3.500 14H6M12.500 6h4M12.500 10H15M12.500 14h4",
    calculate: "M4.750 2.750h10.500v14.500H4.750zM7.250 5.500h5.500v2.750h-5.500zM7.500 11.250v.1M10 11.250v.1M12.500 11.250v.1M7.500 14.250v.1M10 14.250v.1M12.500 14.250v.1",
    history: "M3.750 4.500v3.750H7.500M4.050 8.250a6.250 6.250 0 1 1-.300 3M10 6.750V10l2.500 1.500",
    pdf: "M5 2.750h6.500L15.250 6.500v10.750H5zM11.250 2.750V6.500h4M7.500 10h5M7.500 12.500h5M9.250 10v5", cart: "M2.750 4h2.250l2 8.500h8l1.750-6H5.750M8 16v.1M14 16v.1", visits: "M3.250 16.750h13.500M5 14v-3M8.500 14V8M12 14V5M15.500 14v-4.500",
    people: "M7.250 9.250a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2.250 16.500c.3-3 2.300-4.500 5-4.500s4.700 1.500 5 4.500M12.500 6h5M12.500 9h5M14.500 12h3", card: "M2.750 5h14.500v10.500H2.750zM2.750 8.500h14.500M5.500 12.250h3.500", plug: "M7 3v4M13 3v4M5 7h10v3.250a5 5 0 0 1-10 0zM10 15.250v2.250",
    download: "M10 3.250v9.250M6.250 9 10 12.750 13.750 9M3.750 13.250v3.500h12.500v-3.500",
    difference: "M10 3v13.500M6.500 16.500h7M4 5.500h12M4 5.500 2 11h4zM16 5.500 14 11h4z", influences: "M3 4.750h3.500L10.500 10M3 15.250h3.500L10.500 10h5.750M13.750 7.250 16.500 10l-2.750 2.750",
    customers: "M10 16.250C5.500 13.500 3.250 11 3.250 8.250a3.400 3.400 0 0 1 6.750-1 3.400 3.400 0 0 1 6.750 1c0 2.750-2.250 5.250-6.750 8z",
    pivot: "M3.250 3.250h13.500v13.500H3.250zM3.250 7.500h13.500M7.750 3.250v13.500M10.500 13.250h3.250V10M12.250 11.500l1.500-1.500 1.500 1.500",
    columns: "M3.250 4.250h13.500v11.500H3.250zM7.750 4.250v11.500M12.250 4.250v11.500", tag: "M3.500 3.500h6.250l7 7-6.250 6.250-7-7zM6.750 6.750v.1", calendar: "M3.250 4.750h13.500v12H3.250zM3.250 8.500h13.500M6.750 3v3M13.250 3v3", more: "M6.250 8.250 10 12l3.750-3.750",
    forecast: "M3.250 3.250v13.500h13.500M6 12.500l3-3.500 2.250 1.500M13 8.750l1-1.250M15.500 5.750l1-1.250",
    problems: "M5 17.250V3.250M5 4h9.750l-2 3.500 2 3.500H5", dashboard: "M3.250 3.250h5.500v7.500h-5.500zM11.250 3.250h5.500v4h-5.500zM11.250 9.750h5.500v7h-5.500zM3.250 13.250h5.500v3.500h-5.500z",
    team: "M7.500 9.250a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2.500 16.500c.3-3 2.300-4.500 5-4.500s4.700 1.500 5 4.500M13 3.600a3 3 0 0 1 0 5.400M14.500 12.300c1.800.6 2.900 2 3 4.200",
    reports: "M4.250 2.750h11.500v14.500l-2.300-1.400-1.150 1.400L10 15.850l-2.300 1.400-1.150-1.400-2.300 1.400zM7 6.500h6M7 9.500h6M7 12.500h3.500",
    settings: "M3 6h8M15 6h2M3 14h2M9 14h8M13 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 16a2 2 0 1 0 0-4 2 2 0 0 0 0 4z", folder: "M2.750 5.250h5l1.500 2h8v8.500H2.750z",
    copy: "M7 7h9.250v9.250H7zM13 7V3.750H3.750V13H7", refresh: "M16.250 10a6.250 6.250 0 1 1-1.900-4.500M16.500 2.750v3.500H13", back: "M11.750 4.500 6.250 10l5.500 5.500", next: "M8 5l5 5-5 5",
    close: "M5 5l10 10M15 5 5 15", bin: "M3.750 5.500h12.500M8 5.500V3.250h4V5.500M5.250 5.500 6 16.750h8l.750-11.250M8.500 8.500v5.250M11.500 8.500v5.250",
    warn: "M10 3.250 17.500 16.250h-15zM10 8v4M10 14.200v.1", bad: "M10 3.250 17.500 16.250h-15zM10 8v4M10 14.200v.1", info: "M10 2.750a7.250 7.250 0 1 0 0 14.500 7.250 7.250 0 0 0 0-14.500zM10 9v4.500M10 6.500v.1",
    good: "M4 10.500l4 4 8-9", lock: "M5 9h10v7.500H5zM7 9V6.500a3 3 0 0 1 6 0V9", window: "M8 4.500H4.250v11.250H15.500V12M11 3.750h5.250V9M16 4l-7 7", print: "M6 7V3.250h8V7M6 14H3.250V7h13.500v7H14M6 11.500h8v5.250H6z",
    ask: "M3.250 4.250h13.500v9.250H9.750L6.250 16.750V13.500h-3zM6.750 7.500h6.500M6.750 10.250h4", send: "M10 16V4.500M5.250 9.250 10 4.500l4.750 4.750", stop: "M6 6h8v8H6z",
    fold: "M3.250 4.250h13.500v11.500H3.250zM7.750 4.250v11.500M13.250 8l-2 2 2 2", unfold: "M3.250 4.250h13.500v11.500H3.250zM7.750 4.250v11.500M11.250 8l2 2-2 2",
    python: "M7 6 3 10l4 4M13 6l4 4-4 4M11.250 4.500l-2.500 11", up: "M10 16V4.500M5.250 9.250 10 4.500l4.750 4.750", down: "M10 4v11.500M5.250 10.750 10 15.500l4.750-4.750",
    edit: "M12.500 4.250l3.250 3.250L7 16.250H3.750V13zM10.750 6 14 9.250",
    menu: "M3.500 6h13M3.500 10h13M3.500 14h13",
    prepare: "M4 5.500h1M8 5.500h8.250M4 10h1M8 10h8.250M4 14.500h1M8 14.500h4.500M14.750 12.250v4.500M12.500 14.500h4.500",
    sql: "M3.250 4.250h13.500v11.500H3.250zM6 7.750 8.250 10 6 12.250M10 12.250h4", run: "M6.500 4.500v11l9-5.500z",
    alerts: "M5.250 13.500V9a4.750 4.750 0 0 1 9.500 0v4.500M3.750 13.500h12.500M8.250 16.250c.4.700 1 1 1.750 1s1.350-.300 1.750-1M10 4.250v-1.500",
    ringing: "M5.750 13.750V9.500a4.250 4.250 0 0 1 8.500 0v4.250M4.250 13.750h11.500M8.250 16.250c.4.700 1 1 1.750 1s1.350-.300 1.750-1M10 5.250V3.500M2.750 7.500c.3-1.700 1.100-3 2.250-4M17.250 7.500c-.3-1.700-1.100-3-2.250-4",
    mail: "M3 5h14v10.500H3zM3.500 5.500 10 11l6.500-5.500",
    links: "M3 4.500h5.500v4H3zM11.500 11.500H17v4h-5.500zM3 6.500h5.500M11.500 13.500H17M8.500 7.500c3.500 0 -.5 5 3 5",
    figures: "M14.500 5.250V3.500H5.500L10.250 10 5.500 16.500h9v-1.750",
    web: "M10 2.750a7.250 7.250 0 1 0 0 14.500 7.250 7.250 0 0 0 0-14.500zM2.750 10h14.500M10 2.750c2.250 2 3.250 4.500 3.250 7.250S12.250 15.250 10 17.250C7.750 15.250 6.750 12.750 6.750 10S7.750 4.750 10 2.750z",
    cloud: "M6 15.250a3.500 3.500 0 0 1-.450-6.970 4.750 4.750 0 0 1 9.200-.750A3.880 3.880 0 0 1 14 15.250z", paste: "M7.250 4.250H4.750v13h10.500v-13h-2.500M7.250 2.750h5.500v3h-5.500zM7.500 9.250h5M7.500 12.250h5",
    database: "M3.750 5.250c0-1.400 2.800-2.500 6.250-2.500s6.250 1.100 6.250 2.500S13.450 7.750 10 7.750s-6.250-1.100-6.250-2.500zM3.750 5.250v9.500c0 1.400 2.800 2.500 6.250 2.500s6.250-1.100 6.250-2.500v-9.500M3.750 10c0 1.400 2.800 2.500 6.250 2.500s6.250-1.100 6.250-2.500",
    snow: "M10 2.500v15M3.500 6.250l13 7.500M16.500 6.250l-13 7.500M7.750 3.750 10 6l2.250-2.250M7.750 16.250 10 14l2.250 2.250M3.600 9.100l3.050-.850-.800-3.050M16.400 10.900l-3.050.850.800 3.050M14.150 5.200l-.800 3.050 3.050.850M5.850 14.800l.800-3.050-3.050-.850",
  };

  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    svg.setAttribute("viewBox", "0 0 20 20");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", ICONS[name]);
    svg.append(path);
    return svg;
  }

  function h(tag, attributes, ...children) {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
      else if (["value", "checked", "selected"].includes(name)) element[name] = value;
      else element.setAttribute(name, value === true ? "" : value);
    }
    element.append(...children.flat(9).filter(child => child !== null && child !== undefined && child !== false));
    return element;
  }

  const button = (label, action, kind = "", sign = null) => h("button", { type: "button", class: `button ${kind}`, onclick: action }, sign && icon(sign), label);
  const link = (label, action) => h("button", { type: "button", class: "link", onclick: action }, label);
  const options = (entries, chosen) => entries.map(([value, label]) => h("option", { value, selected: String(value) === String(chosen) }, label));
  const select = (label, entries, chosen, change) => h("select", { "aria-label": label || null, onchange: event => change(event.target.value) }, options(entries, chosen));
  let fields = 0;
  function field(label, control, hint = null) {
    const id = `field-${++fields}`;
    control.id = id;
    if (hint) control.setAttribute("aria-describedby", `${id}-hint`);
    return h("div", { class: "field" }, h("label", { for: id }, label), control, hint && h("p", { class: "hint", id: `${id}-hint` }, hint));
  }
  const number = n => n.toLocaleString();
  const amount = (n, one, many = `${one}s`) => `${number(n)} ${n === 1 ? one : many}`;
  const size = bytes => bytes < 1e6 ? `${number(Math.max(1, Math.round(bytes / 1e3)))} KB` : `${(bytes / 1e6).toLocaleString(undefined, { maximumFractionDigits: 1 })} MB`;
  function when(seconds) {
    const then = new Date(seconds * 1000), today = new Date(), clock = then.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    const days = Math.round((new Date(today.toDateString()) - new Date(then.toDateString())) / 864e5);
    return days === 0 ? `today, ${clock}` : days === 1 ? `yesterday, ${clock}` : then.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: then.getFullYear() === today.getFullYear() ? undefined : "numeric" });
  }

  // ---------------------------------------------------------------- talking to the server

  class Refused extends Error {}

  async function call(path, message) {
    let response;
    try {
      response = await fetch(path, message === undefined ? {} : { method: "POST", headers: { "X-Pandexai": "app", "Content-Type": "application/json" }, body: JSON.stringify(message) });
    } catch {
      closed();
      throw new Refused("PandexAI was closed.");
    }
    if (response.status === 403) { closed(); throw new Refused("PandexAI was closed."); }
    const result = await response.json();
    if (!response.ok) throw new Refused(result.error);
    return result;
  }

  async function refresh() {
    Object.assign(app, await call("/api/state"));
    drawSide();
  }

  // An action whose failure only needs to be told, not handled.
  const attempt = action => async (...given) => {
    try { return await action(...given); } catch (e) { if (!(e instanceof Refused)) throw e; tell(e.message); }
  };

  function closed() {
    if (page(".gone")) return;
    document.body.append(h("div", { class: "gone", role: "alert" }, h("img", { src: "/icon.svg", alt: "", width: 64, height: 64 }), h("h1", {}, "PandexAI is closed"),
      h("p", {}, "Your files and dashboards are safe in your folder. Open it again with “Start PandexAI” there, and close this page.")));
  }

  let toastTimer = 0;
  function tell(text, label = null, action = null) {
    const toast = page(".toast");
    clearTimeout(toastTimer);
    toast.replaceChildren(h("span", {}, text), label ? h("button", { type: "button", onclick: () => { toast.hidden = true; action(); } }, label) : "");
    toast.hidden = false;
    toastTimer = setTimeout(() => { toast.hidden = true; }, label ? 10000 : 6000);
  }

  function ask(title, text, choices) {
    const dialog = page("dialog");
    return new Promise(resolve => {
      const answer = value => { dialog.close(); resolve(value); };
      dialog.replaceChildren(h("h2", {}, title), h("p", {}, text), h("div", { class: "ways" }, choices.map(([value, label, kind]) => button(label, () => answer(value), kind))));
      dialog.oncancel = () => resolve(null);
      dialog.showModal();
    });
  }

  // ---------------------------------------------------------------- files

  const split = id => { const at = id.lastIndexOf("::"); return at > 0 && !app.files.some(f => f.id === id) ? [id.slice(0, at), id.slice(at + 2)] : [id, null]; };
  const fileOf = id => app.files.find(f => f.id === split(id)[0]);
  const STEP_NAMES = { cleaned: "clean version", gathered: "combined", prepared: "prepared" };
  const AGAIN = { cleaned: "cleaned again", gathered: "combined again", prepared: "prepared again" };
  const steps = file => file.steps.map((step, i) => (file.steps[i - 1] === step ? AGAIN : STEP_NAMES)[step]).join(", ");
  function label(id) {
    const file = fileOf(id), sheet = split(id)[1];
    if (!file) return split(id)[0].replace(/^(.+)_(cleaned|gathered|prepared)_results\/.*$/, (_all, name, step) => `${name}, ${STEP_NAMES[step]}`);
    return (file.steps.length ? `${file.name}, ${steps(file)}` : file.name) + (sheet && sheet !== "*" ? `, ${sheet}` : "");
  }
  const allOf = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0] ?? "";
  const capital = text => text.charAt(0).toUpperCase() + text.slice(1);
  const stem = name => name.replace(/\.[^.]+$/, "");
  // The file that is most likely meant: the one of the newest dashboard, or else the biggest, which the others
  // most often belong to. If it has a clean version, then that one.
  function usualFile() {
    if (fileOf(app.dashboards[0]?.file ?? "")) return app.dashboards[0].file;
    const [first] = app.files.filter(f => !f.steps.length).sort((a, b) => b.size - a.size);
    return (first && app.files.findLast(f => f.steps.length && f.name === stem(first.name)) || first || app.files[0])?.id;
  }
  const nice = id => capital((fileOf(id)?.steps.length ? fileOf(id).name : stem(label(id))).replace(/[_-]+/g, " ").trim());

  async function preview(id) {
    const file = fileOf(id), key = `${id}|${file?.changed}`;
    if (!previews.has(key)) previews.set(key, call(`/api/preview?file=${encodeURIComponent(id)}`).catch(e => { previews.delete(key); throw e; }));
    return previews.get(key);
  }

  async function addFiles(list) {
    let last = null, undo = null;
    const pdf = list.find(file => /\.pdf$/i.test(file.name));
    if (pdf) sources.takePdf(pdf); // its tables have to be chosen first
    for (const file of list.filter(file => !/\.pdf$/i.test(file.name))) {
      const send = async choice => {
        let response;
        try {
          response = await fetch(`/api/file?name=${encodeURIComponent(file.name)}&if_exists=${choice}`, { method: "PUT", headers: { "X-Pandexai": "app" }, body: file });
        } catch { throw new Refused(`${file.name} could not be read. If it is open in another program, close it there and add it again.`); }
        const result = await response.json();
        if (!response.ok) throw new Refused(result.error);
        return result;
      };
      try {
        let result = await send("ask");
        if (result.exists) {
          const choice = await ask(`${file.name} is already here`, "If you replace it, everything made from it follows: the clean version and its dashboards show the new numbers. You can undo this.",
            [["replace", "Replace it", "main"], ["keep", "Keep both", ""], [null, "Cancel", "quiet"]]);
          if (!choice) continue;
          result = await send(choice);
          undo = result.undo;
        }
        last = result.id;
      } catch (e) { if (!(e instanceof Refused)) throw e; tell(e.message); }
    }
    if (!last) return;
    await refresh();
    go("file", last);
    if (undo) tell(`${last} is replaced.`, "Undo", attempt(async () => { await call("/api/undo", { undo }); await refresh(); draw(); }));
  }

  const chooser = h("input", { type: "file", multiple: true, accept: READABLE, onchange: event => { addFiles([...event.target.files]); event.target.value = ""; } });
  const chooseFiles = () => chooser.click();
  const openFile = (file, folder = false) => attempt(() => call("/api/open", { file, folder }))();

  const removeFile = attempt(async id => {
    const name = label(id), { undo } = await call("/api/remove", { file: id });
    await refresh();
    go("home");
    tell(`${name} is removed.`, "Undo", attempt(async () => { await call("/api/undo", { undo }); await refresh(); go("file", id); }));
  });

  // ---------------------------------------------------------------- the side

  function go(name, value = null) {
    const hash = `#${name}${value === null ? "" : `=${encodeURIComponent(value)}`}`;
    page(".side").classList.remove("open");
    if (location.hash === hash) draw(); else location.hash = hash;
  }

  function where() {
    const [name, value] = [location.hash.slice(1).split("=")[0] || "home", decodeURIComponent(location.hash.split("=").slice(1).join("="))];
    return { name, value };
  }

  // Whoever has not chosen gets the folded bar in a small window, where it would take a third of the room.
  const roomy = matchMedia("(min-width: 1000px)");
  let folded = null;
  try { folded = localStorage.getItem("folded"); } catch { /* then it goes by the window */ }
  const isFolded = () => folded ? folded === "yes" : !roomy.matches;
  function foldKnob() {
    const name = isFolded() ? "Keep this bar open" : "Fold this bar";
    return h("button", { type: "button", class: "add fold", "aria-label": name, title: `${name} (Ctrl B)`, onclick: () => fold() }, icon(isFolded() ? "unfold" : "fold"));
  }
  function showFold() { document.body.classList.toggle("folded", isFolded()); page(".side .fold")?.replaceWith(foldKnob()); }
  function fold(on = !isFolded()) {
    folded = on ? "yes" : "no";
    try { localStorage.setItem("folded", folded); } catch { /* it lasts until the page is closed */ }
    page(".side").classList.toggle("away", on); // the mouse is still above it, but it was just sent away
    showFold();
  }

  function drawSide() {
    const { name, value } = where(), current = (kind, id) => (name === kind || name === "prepare" && kind === "file") && (id === undefined || split(value)[0] === id) ? "page" : null;
    const originals = app.files.filter(f => !f.steps.length), placed = new Set();
    const entry = (kind, id, sign, text, meta, extra = "") => h("button", { type: "button", class: `entry ${extra}`, "aria-current": current(kind, id), title: text, onclick: () => go(kind, id ?? null) },
      sign && icon(sign), h("span", { class: "name" }, text), meta);
    const files = originals.flatMap(file => {
      const base = stem(file.name), children = app.files.filter(f => f.steps.length && !placed.has(f.id) && (f.name === base || f.name.startsWith(`${base}_`) && !originals.some(o => o !== file && f.name.startsWith(stem(o.name)) && stem(o.name).length > base.length)));
      children.forEach(f => placed.add(f.id));
      return [entry("file", file.id, sources.signOf(file.id) ?? (BOOK.test(file.id) ? "sheet" : "file"), file.name), ...children.map(f => entry("file", f.id, null, capital(f.name === base ? steps(f) : `${f.name.slice(base.length + 1)}, ${steps(f)}`), null, "child"))];
    });
    const alone = app.files.filter(f => f.steps.length && !placed.has(f.id)); // their original isn't here any more
    for (const name of new Set(alone.map(f => f.name)))
      alone.filter(f => f.name === name).forEach((f, i) => files.push(i ? entry("file", f.id, null, capital(steps(f)), null, "child") : entry("file", f.id, "sheet", label(f.id))));
    const { scrollTop } = page(".side");
    page(".side").replaceChildren(
      h("div", { class: "nameplate" },
        // Without a mouse nothing can slide it out, so there the sign itself opens it.
        h("button", { type: "button", class: "brand", title: "PandexAI", onclick: () => isFolded() && matchMedia("(min-width: 761px) and (hover: none)").matches ? fold(false) : go("home") }, h("img", { src: "/icon.svg", alt: "" }), h("span", { class: "name" }, "PandexAI")),
        foldKnob(), h("button", { type: "button", class: "add menu", "aria-label": "Menu", onclick: () => page(".side").classList.toggle("open") }, icon("menu"))),
      h("section", {}, h("button", { type: "button", class: "entry ask", "aria-expanded": String(chat.isOpen()), title: "Ask or say what you want (Ctrl K)", onclick: () => { page(".side").classList.remove("open"); chat.toggle(); } }, icon("ask"), h("span", { class: "name" }, "Ask"))),
      h("section", {}, h("h2", {}, "Files", h("button", { type: "button", class: "add", "aria-label": "Add data", "aria-current": current("add"), title: "Add data", onclick: () => go("add") }, icon("plus"))),
        files.length ? files : h("p", { class: "empty" }, "Your lists and tables appear here.")),
      h("section", {}, h("h2", {}, "Dashboards"), app.dashboards.length ? app.dashboards.map(d => entry("dashboard", d.id, "dashboard", d.title, app.comments[d.id]?.new ? h("span", { class: "meta count", title: "New comments" }, String(app.comments[d.id].new)) : d.shared && app.team.on ? h("span", { class: "meta live", title: "Your team can open it" }, "Shared") : null)) : h("p", { class: "empty" }, "Pick a file and choose “Dashboard”.")),
      h("section", { class: "kit" }, h("h2", {}, "Tools"), entry("pivot", undefined, "pivot", "Pivot tables"), entry("figures", undefined, "figures", "Key figures"), entry("links", undefined, "links", "Linked tables"), entry("sql", undefined, "sql", "SQL"), entry("python", undefined, "python", "Python")),
      h("section", { class: "rest" }, entry("alerts", undefined, "alerts", "Alerts", app.alerts.ringing ? h("span", { class: "meta count", title: "So many are ringing" }, String(app.alerts.ringing)) : null), entry("mailings", undefined, "mail", "Scheduled mails"), entry("reports", undefined, "reports", "Reports"), entry("team", undefined, "team", "Team", app.team.on ? h("span", { class: "meta live" }, "On") : null), entry("settings", undefined, "settings", "Settings")));
    page(".side").scrollTop = scrollTop;
  }

  // ---------------------------------------------------------------- one file

  const TOOLS = {
    clean: { sign: "clean", name: "Clean", what: "Remove copies, fill blanks, fix dates and spelling", doing: "Cleaning", form: cleanForm },
    gather: { sign: "combine", name: "Combine", what: "Put several files together into one table", doing: "Combining", form: gatherForm },
    prepare: { sign: "prepare", name: "Prepare", what: "Rename, split, calculate and reshape columns, step by step", open: () => go("prepare", work.file) },
    profile: { sign: "look", name: "Quick look", what: "See what each column holds and what is missing", doing: "Looking at", group: true },
    pivot: { sign: "pivot", name: "Pivot table", what: "Drag columns around and see all totals at once", open: () => go("pivot", `new|${work.file}`) },
    analyze: { sign: "analyze", name: "Analyze", what: "Find trends, connections and unusual values", doing: "Analyzing" },
    calculate: { sign: "calculate", name: "Calculate", what: "Get one number or a ranking, like your ten best customers", doing: "Calculating", form: calculateForm },
    forecast: { sign: "forecast", name: "Forecast", what: "See how a number will probably go on", doing: "Looking ahead for", form: forecastForm },
    difference: { sign: "difference", name: "Real or chance", what: "Test whether groups really differ, such as two regions", doing: "Testing", form: differenceForm },
    influences: { sign: "influences", name: "What influences it", what: "Find out what makes a number go up or down", doing: "Searching", form: influencesForm },
    customers: { sign: "customers", name: "Customers", what: "Who comes back, who the best are, and who has gone silent", doing: "Looking at the customers of", form: customersForm },
    compare: { sign: "compare", name: "Compare", what: "See what changed between two files or two months", doing: "Comparing", form: compareForm },
    validate: { sign: "check", name: "Check", what: "Test the data against your own rules", doing: "Checking", group: true, form: checkForm },
    anomalies: { sign: "problems", name: "Find problems", what: "Find what doesn't fit, like unknown customers", doing: "Searching", form: problemForm },
    dashboard: { sign: "dashboard", name: "Dashboard", what: "Make charts your team can click through", doing: "Drawing", group: true, form: dashboardForm },
    store: { sign: "database", name: "Put it in a database", what: "Keep this table in Snowflake or another database, for other programs too", doing: "Writing", form: storeForm },
  };

  async function drawFile(id) {
    const file = fileOf(id);
    if (!file) return go("home");
    if (work.file !== id) work = { file: id, tool: null, draft: null, trouble: null };
    const meta = h("p", {}, `${size(file.size)}, changed ${when(file.changed)}`), from = [sources.origin(split(id)[0]), sources.stored(split(id)[0])], sheet = h("section", { class: "sheet", "aria-label": "The first rows" }, skeleton());
    page("main").replaceChildren(h("div", { class: "view" },
      h("header", { class: "head" }, h("div", {}, h("h1", {}, label(split(id)[0])), meta),
        h("div", { class: "actions" }, button("Open", () => openFile(file.id), "quiet", "window"), button("Show in folder", () => openFile(file.id, true), "quiet", "folder"), button("Columns", () => go("columns", id), "quiet", "tag"), button("Versions", () => go("versions", split(id)[0]), "quiet", "history"), file.steps.length ? null : button("Remove", () => removeFile(file.id), "quiet", "bin"))),
      from, h("div", { class: "work" }, sheet, h("aside", { class: "tools" }))));
    drawTools();
    try {
      const data = await preview(id);
      if (shown !== `file|${id}`) return;
      meta.textContent = `${amount(data.row_count, "row")}, ${amount(data.column_count, "column")}, ${size(file.size)}, changed ${when(file.changed)}`;
      columnsOf.known.set(`${id}|${file.changed}`, data.columns);
      sheet.replaceChildren(...paper(data, id));
      chat.moved();
      if (work.tool && !busy) drawTools();
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      sheet.replaceChildren(h("div", { class: "report" }, h("h1", {}, "This file can't be read"), h("p", { class: "detail" }, e.message)));
      page(".tools").replaceChildren();
    }
  }

  const skeleton = () => h("div", { class: "scroll data", "aria-busy": "true" }, h("table", {}, h("tbody", {}, Array.from({ length: 15 }, (_, i) => h("tr", {}, Array.from({ length: 6 }, (_, j) => {
    const bone = h("span", { class: "bone" });
    bone.style.width = `${44 + (i * 37 + j * 53) % 70}px`;
    return h("td", {}, bone);
  }))))));

  function paper(data, id) {
    const notes = Object.keys(data.notes).length ? explain({ command: "profile", files: [id], report: { warning: "", ...data.notes, columns: {}, row_count: 0, column_count: 0 } }).notes.filter(n => n.tone !== "info") : [];
    const isNumber = data.columns.map(c => c.kind === "number");
    const table = h("table", {},
      h("thead", {}, h("tr", {}, h("th", { class: "row", scope: "col", title: "The row numbers Excel shows" }, h("span", { hidden: true }, "Row")), data.columns.map((c, i) => h("th", { scope: "col", class: isNumber[i] ? "right" : null, title: c.meaning ?? null }, c.meaning ? h("span", { class: "explained" }, c.name) : c.name,
        h("small", {}, c.kind, c.missing ? h("span", { class: "gaps" }, `, ${number(c.missing)} missing`) : ""))))),
      h("tbody", {}, data.rows.map((row, i) => h("tr", {}, h("th", { class: "row", scope: "row" }, String(data.row_numbers[i])), row.map((value, j) => value === null || value === "" ? h("td", { class: isNumber[j] ? "right blank" : "blank" }, "blank")
        : h("td", { class: isNumber[j] ? "right" : null, title: String(value).length > 40 ? String(value) : null }, String(value)))))));
    return [
      notes.length ? h("div", { class: "notes" }, notes.map(noteBox)) : null,
      h("div", { class: "scroll data", tabindex: 0, role: "region", "aria-label": `The first rows of ${label(id)}` }, table),
      data.sheets.length > 1 ? h("div", { class: "tabs", role: "group", "aria-label": "Sheets" }, data.sheets.map(name => h("button", { type: "button", "aria-pressed": String(name === data.sheet), onclick: () => go("file", `${split(id)[0]}::${name}`) }, name))) : null,
      h("div", { class: "under" }, h("span", {}, data.row_count > data.rows.length ? `The first ${data.rows.length} of ${amount(data.row_count, "row")}` : `All ${amount(data.row_count, "row")}`),
        data.column_count > data.columns.length ? h("span", {}, `${number(data.column_count - data.columns.length)} more columns aren't shown here`) : null),
    ].filter(Boolean);
  }

  function noteBox(note, again = null) {
    return h("div", { class: `note ${note.tone}` }, icon(note.tone), h("div", {}, h("p", {}, note.text), note.action && again ? button(note.action.label, () => again(note.action)) : null));
  }

  function drawTools() {
    const box = page(".tools"), controls = () => [...box.querySelectorAll("button, select, input")];
    if (!box || shown !== `file|${work.file}`) return;
    // Every choice draws the form again. Whoever uses the keyboard stays where they were.
    const at = controls().indexOf(document.activeElement);
    if (at >= 0) queueMicrotask(() => controls()[at]?.focus({ preventScroll: true }));
    box.classList.toggle("choice", !busy && !work.tool);
    if (busy) return box.replaceChildren(waiting());
    if (!work.tool) return box.replaceChildren(h("h2", {}, "What do you want to do?"), chat.isOpen() ? "" : askLine(), ...Object.entries(TOOLS).map(([id, tool]) =>
      h("button", { type: "button", class: `tool${tool.group ? " group" : ""}`, onclick: () => pick(id) }, icon(tool.sign), h("b", {}, tool.name), h("span", {}, tool.what), icon("next"))),
      ...(work.trouble ? [trouble(work.trouble)] : []));
    const tool = TOOLS[work.tool], form = tool.form();
    box.replaceChildren(h("form", { class: "panel", onsubmit: event => { event.preventDefault(); if (form.ready !== false) start(work.tool, form.files(), form.read()); } },
      h("header", {}, h("h2", {}, h("button", { type: "button", class: "back", "aria-label": "Back to all tools", onclick: () => pick(null) }, icon("back")), tool.name), h("p", {}, form.about)),
      form.fields, work.trouble && trouble(work.trouble), h("button", { class: "button main", disabled: form.ready === false }, form.button)));
  }

  // The short way into the chat, right where people look for what they can do.
  function askLine() {
    const box = h("input", { type: "text", maxlength: 6000, "aria-label": "Say what you want", placeholder: "Say it in your own words" });
    return h("form", { class: "askline", onsubmit: event => { event.preventDefault(); if (box.value.trim()) chat.say(box.value); else chat.open(); } }, icon("ask"), box, h("button", { class: "iconly", "aria-label": "Ask" }, icon("send")));
  }

  const trouble = text => h("div", { class: "trouble", role: "alert" }, icon("bad"), h("p", {}, text));

  function pick(tool, file = work.file) {
    if (TOOLS[tool]?.open) return TOOLS[tool].open();
    work = { file, tool, draft: {}, trouble: null };
    if (tool && !TOOLS[tool].form) { work.tool = null; return start(tool, [file], {}); }
    drawTools();
    (page(".panel select, .panel input, .panel .main") || page(".tool"))?.focus({ preventScroll: true });
  }
  const change = changes => { Object.assign(work.draft, changes); work.trouble = null; drawTools(); };

  function waiting() {
    const clock = h("span", {}, "Just started");
    const timer = setInterval(() => {
      if (!busy || !clock.isConnected) return clearInterval(timer);
      const seconds = Math.round((Date.now() - busy.started) / 1000);
      clock.textContent = seconds < 60 ? amount(seconds, "second") : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
    }, 1000);
    const run = busy.run;
    return h("div", { class: "panel busy", role: "status" }, h("h2", {}, `${TOOLS[busy.tool].doing} ${busy.files.length > 1 ? `${busy.files.length} files` : label(busy.files[0])}`), h("div", { class: "track" }),
      h("div", {}, clock, link("Stop", attempt(() => call("/api/stop", { run })))));
  }

  async function start(tool, files, given) {
    if (busy) return tell("Another file is being worked on. Wait until it is done, or stop it there.");
    if (given.how === "replace" && !await ask(`Replace ${given.table} in ${given.place}?`, "If there is a table with this name, everything in it is deleted there. This can't be undone.", [[true, "Replace it", "main"], [null, "Cancel", "quiet"]])) return;
    const from = shown, run = crypto.randomUUID();
    busy = { tool, files, run, started: Date.now() };
    work.trouble = null;
    if (shown.startsWith("report|")) { page(".report").classList.add("waiting"); page(".tools").replaceChildren(waiting()); }
    drawTools();
    try {
      if (tool === "validate") { app.rules = (await call("/api/rules", { rules: given.rules })).rules; }
      if (tool === "store") {
        const { stored, report } = await call("/api/store", { file: files[0], ...given, run });
        busy = null;
        app.stored = stored;
        if (shown === from) { work.tool = null; draw(); }
        return tell(`${report.table} is in ${given.place} now, ${given.how === "add" ? `with ${amount(report.rows, "row")} more` : amount(report.rows, "row")}.${report.rights_are_lost ? " Its columns are different now, so whoever may read it has to be allowed there again." : ""}`);
      }
      const result = tool === "dashboard" ? await call("/api/dashboard", { file: files[0], title: given.title, run }) : await call("/api/run", { command: tool, files, options: given, run });
      busy = null;
      const target = tool === "dashboard" ? ["dashboard", result.id] : ["report", result.id];
      if (tool !== "dashboard") reports.set(result.id, result);
      await refresh();
      if (shown === from) { work.tool = null; go(...target); } else { drawTools(); tell(`${label(files[0])} is done.`, "Show", () => go(...target)); }
    } catch (e) {
      busy = null;
      if (!(e instanceof Refused)) throw e;
      if (shown === from && shown.startsWith("report|")) draw();
      if (shown === from && shown.startsWith("file|")) { work.trouble = e.message; drawTools(); } else { drawTools(); tell(e.message); }
    }
  }

  // ---------------------------------------------------------------- the forms of the tools

  // What is known about the file's columns. Empty until the preview is there; the form is drawn again then.
  function columnsOf(id) {
    const key = `${id}|${fileOf(id)?.changed}`, found = columnsOf.known.get(key);
    if (!found && fileOf(id)) preview(id).then(data => { columnsOf.known.set(key, data.columns); drawTools(); }, () => columnsOf.known.set(key, []));
    return found || [];
  }
  columnsOf.known = new Map();

  function cleanForm() {
    const draft = work.draft, columns = columnsOf(work.file), gaps = columns.filter(c => c.missing), numbers = gaps.filter(c => c.kind === "number"), texts = gaps.filter(c => c.kind === "text" || c.kind === "date" || c.kind === "yes or no");
    draft.own ??= [];
    const ways = kind => kind === "number" ? [["median", "The median, the middle value"], ["mean", "The average"], ["mode", "The most common value"], ["zero", "Zero"], ["leave", "Leave them empty"]] : [["unknown", "The word “Unknown”"], ["mode", "The most common value"], ["leave", "Leave them empty"]];
    const missing = list => amount(list.reduce((n, c) => n + c.missing, 0), "blank");
    const rest = gaps.filter(c => c.kind !== "ID" && !draft.own.some(o => o.column === c.name));
    return {
      about: "You get a new, clean Excel file. The original stays as it is.", button: "Clean this file", files: () => [work.file],
      fields: [
        numbers.length ? field(`Fill ${missing(numbers)} in number columns with`, select("", ways("number"), draft.numbers || "median", numbers => change({ numbers }))) : null,
        texts.length ? field(`Fill ${missing(texts)} in text columns with`, select("", ways("text"), draft.texts || "unknown", texts => change({ texts }))) : null,
        columns.length && !gaps.length ? h("p", { class: "hint" }, "No column has blanks to fill.") : null,
        draft.own.map((own, i) => h("div", { class: "pair" }, select("Column", gaps.filter(c => c.kind !== "ID").map(c => [c.name, c.name]), own.column, column => { draft.own[i] = { column, how: null }; change({}); }),
          select("Fill with", ways(columns.find(c => c.name === own.column)?.kind), own.how, how => { own.how = how; change({}); }), h("button", { type: "button", class: "iconly", "aria-label": `Forget the choice for ${own.column}`, onclick: () => { draft.own.splice(i, 1); change({}); } }, icon("close")))),
        rest.length > 1 || draft.own.length && rest.length ? button("Choose for one column", () => { draft.own.push({ column: rest[0].name, how: null }); change({}); }, "quiet", "plus") : null,
        columns.some(c => c.kind === "date") ? h("label", { class: "pick" }, h("input", { type: "checkbox", checked: Boolean(draft.day_first), onchange: event => change({ day_first: event.target.checked }) }), h("span", {}, "The day comes first in dates", h("small", {}, "05/06/2024 is the 5th of June. Usually this is found out from the other dates."))) : null,
      ],
      read: () => ({
        day_first: Boolean(draft.day_first),
        fill: [...(draft.numbers && draft.numbers !== "median" ? numbers.map(c => ({ column: c.name, how: draft.numbers })) : []), ...(draft.texts && draft.texts !== "unknown" ? texts.map(c => ({ column: c.name, how: draft.texts })) : [])]
          .filter(rule => !draft.own.some(o => o.column === rule.column)).concat(draft.own.map(o => ({ column: o.column, how: o.how || ways(columns.find(c => c.name === o.column)?.kind)[0][0] }))),
      }),
    };
  }

  const others = () => app.files.filter(f => f.id !== split(work.file)[0]);
  function filePicks(draft) {
    draft.with ??= others().filter(f => !f.steps.length).length === 1 && !fileOf(work.file).steps.length ? others().filter(f => !f.steps.length).map(f => f.id) : [];
    return others().map(f => h("label", { class: "pick" }, h("input", { type: "checkbox", checked: draft.with.includes(f.id), onchange: event => change({ with: event.target.checked ? [...draft.with, f.id] : draft.with.filter(id => id !== f.id) }) }), h("span", {}, label(f.id))));
  }

  function gatherForm() {
    const draft = work.draft, picks = filePicks(draft), mine = columnsOf(work.file), one = draft.with.length === 1 ? draft.with[0] : null, theirs = one && draft.choose ? columnsOf(one) : [];
    const isBook = BOOK.test(split(work.file)[0]), whole = isBook && !split(work.file)[1];
    if (draft.choose) { draft.left ??= mine[0]?.name; if (one !== draft.for) Object.assign(draft, { for: one, right: null }); draft.right ??= (theirs.find(c => c.name === draft.left) || theirs[0])?.name; }
    return {
      about: "Files that belong together are matched by a column, such as the customer. Files with the same columns are put under each other.", ready: draft.with.length > 0 || whole,
      button: draft.with.length ? `Combine ${draft.with.length + 1} files` : whole ? "Combine its sheets" : "Choose a file above", files: () => draft.with.length ? [work.file, ...draft.with] : [`${work.file}::*`],
      fields: [
        picks.length ? h("fieldset", {}, h("legend", {}, `Combine ${label(work.file)} with`), picks) : h("p", { class: "hint" }, whole ? "There is no other file here. The sheets of this workbook can be combined." : "There is no other file here yet. Add the second one first."),
        picks.length ? null : button("Add data", () => go("add"), "", "plus"),
        one ? field("Match them by", select("", [["", "The column PandexAI finds"], ["choose", "Columns I choose"]], draft.choose ? "choose" : "", value => change({ choose: value === "choose" }))) : null,
        one && draft.choose ? h("div", { class: "form" }, field(`In ${label(work.file)}`, select("", mine.map(c => [c.name, c.name]), draft.left, left => change({ left, right: theirs.find(c => c.name === left)?.name ?? draft.right }))), field(`In ${label(one)}`, select("", theirs.map(c => [c.name, c.name]), draft.right, right => change({ right })))) : null,
      ],
      read: () => ({ on: one && draft.choose && draft.left && draft.right ? [draft.left === draft.right ? draft.left : `${draft.left}=${draft.right}`] : [] }),
    };
  }

  // The only place where something is written to a database, so what happens there is said beforehand.
  function storeForm() {
    const draft = work.draft, places = app.connections.filter(c => c.engine !== "odbc" && !app.engines[c.engine].program), file = fileOf(work.file), sheet = split(work.file)[1];
    if (!places.length) return { about: "Other programs find the table there, and colleagues can work with it.", ready: false, button: "Connect a database first", files: () => [], read: () => ({}), fields: button("Connect a database", () => go("add"), "", "plus") };
    draft.connection ??= places[0].id;
    draft.table ??= [stem(file.name), sheet].filter(Boolean).join(" ").replace(/[^\p{L}\p{N}]+/gu, "_").replace(/^_+|_+$/g, "").toLowerCase();
    const chosen = places.find(c => c.id === draft.connection), { engine } = chosen, own = draft.schema ?? (engine === "snowflake" && chosen.database ? `${chosen.database}.PUBLIC` : "");
    const typed = (key, value, more) => h("input", { type: "text", spellcheck: "false", autocomplete: "off", maxlength: 200, value, oninput: event => { draft[key] = event.target.value; page(".panel .main").disabled = !draft.table.trim(); }, ...more });
    return {
      about: "Other programs find the table there, and colleagues can work with it.", ready: Boolean(draft.table.trim()), button: `Write it to ${chosen.name}`, files: () => [work.file],
      fields: [
        field("Which database", select("", places.map(c => [c.id, `${c.name}, ${app.engines[c.engine].name}`]), draft.connection, connection => change({ connection, schema: null }))),
        field("Name of the table", typed("table", draft.table), engine === "snowflake" ? "Snowflake writes names in capitals." : null),
        engine === "mysql" ? null : field(engine === "snowflake" ? "Database and schema" : "Schema", typed("schema", own, { placeholder: { snowflake: "SALES.PUBLIC", sqlserver: "dbo" }[engine] ?? "public" })),
        field("If there is one already", select("", [["new", "Leave it alone and tell me"], ["replace", "Put this one in its place"], ["add", "Add these rows to it"]], draft.how ?? "new", how => change({ how })),
          { replace: "Everything that is in it now is deleted.", add: "The columns need the same names there." }[draft.how]),
        draft.how === "add" ? null : h("label", { class: "pick" }, h("input", { type: "checkbox", checked: Boolean(draft.follow), onchange: event => change({ follow: event.target.checked }) }), h("span", {}, "Write it again when this file changes", h("small", {}, "The table there is then always replaced by the newest version."))),
      ],
      read: () => ({ connection: chosen.id, place: chosen.name, table: draft.table.trim(), schema: own.trim(), how: draft.how ?? "new", follow: Boolean(draft.follow) && draft.how !== "add" }),
    };
  }

  const PERIODS = [["", "Whatever suits the data"], ["day", "Days"], ["week", "Weeks"], ["month", "Months"], ["quarter", "Quarters"], ["year", "Years"]];

  function compareForm() {
    const draft = work.draft, list = others(), hasDates = columnsOf(work.file).some(c => c.kind === "date");
    draft.mode ??= hasDates || !list.length ? "time" : "file";
    draft.other ??= list[0]?.id;
    const mode = (value, text, hint) => h("label", { class: "pick" }, h("input", { type: "radio", name: "mode", value, checked: draft.mode === value, onchange: () => change({ mode: value }) }), h("span", {}, text, h("small", {}, hint)));
    const twoOwn = draft.mode === "time" && draft.own;
    return {
      about: "Shows what is new, what is gone and what is different.", files: () => draft.mode === "time" ? [work.file] : draft.older === "this" ? [work.file, draft.other] : [draft.other, work.file],
      ready: draft.mode === "time" ? !twoOwn || Boolean(draft.first && draft.second) : Boolean(draft.other), button: "Compare",
      fields: [
        h("fieldset", {}, h("legend", {}, "Compare"), mode("time", "Two points in time", "The newest month with the one before, for example"), list.length ? mode("file", "Two files", "An old and a new version, or January and February") : null),
        draft.mode === "time" ? [
          field("Which ones", select("", [["", "The two newest"], ["own", "Two I choose"]], draft.own ? "own" : "", value => change({ own: value === "own" }))),
          draft.own ? h("div", { class: "pair two" }, h("input", { type: "text", "aria-label": "First period", placeholder: "2025-03", value: draft.first || "", onchange: event => change({ first: event.target.value.trim() }) }), h("input", { type: "text", "aria-label": "Second period", placeholder: "2025-04", value: draft.second || "", onchange: event => change({ second: event.target.value.trim() }) }), "")
            : field("Compare by", select("", PERIODS, draft.period || "", period => change({ period }))),
          draft.own ? h("p", { class: "hint" }, "Write a year as 2025, a quarter as 2025Q1 and a month as 2025-03.") : null,
        ] : [
          field("The other file", select("", list.map(f => [f.id, label(f.id)]), draft.other, other => change({ other }))),
          field("Which one is older", select("", [["other", label(draft.other || "")], ["this", label(work.file)]], draft.older || "other", older => change({ older }))),
        ],
      ],
      read: () => draft.mode === "file" ? {} : draft.own ? { between: [draft.first, draft.second] } : { period: draft.period || null },
    };
  }

  const TESTS = {
    required: ["is filled in", 0, c => `${c} is required`], unique: ["appears only once", 0, c => `${c} is unique`], least: ["is at least", 1, (c, a) => `${c} >= ${a}`], most: ["is at most", 1, (c, a) => `${c} <= ${a}`],
    between: ["is between", 2, (c, a, b) => `${c} between ${a} and ${b}`], among: ["is one of", 1, (c, a) => `${c} in ${a}`], after: ["isn't before", "column", (c, a) => `${c} >= ${a}`],
    date: ["is a date", 0, c => `${c} is a date`], number: ["is a number", 0, c => `${c} is a number`], email: ["is an email address", 0, c => `${c} is an email`],
  };
  const written = name => /^[\w]+$/.test(name) ? name : `"${name}"`;
  const asValue = text => /^[\w.-]+$/.test(text) ? text : `"${text.replaceAll('"', "")}"`;
  const CONDITIONS = {
    is: ["is", 1, (c, a) => `${c} = ${asValue(a)}`], isnt: ["is not", 1, (c, a) => `${c} != ${asValue(a)}`], among: ["is one of", 1, (c, a) => `${c} in ${a}`], contains: ["contains", 1, (c, a) => `${c} contains ${a}`],
    least: ["is at least", 1, (c, a) => `${c} >= ${a}`], most: ["is at most", 1, (c, a) => `${c} <= ${a}`], between: ["is between", 2, (c, a, b) => `${c} between ${a} and ${b}`],
    blank: ["is blank", 0, c => `${c} is blank`], filled: ["is filled in", 0, c => `${c} is not blank`],
  };

  // Rules and conditions are put together the same way: a column, what has to be true, and a value.
  const listed = (noun, texts, without) => texts.map((text, i) => h("div", { class: "pair rule" }, h("span", {}, text), h("button", { type: "button", class: "iconly", "aria-label": `Remove the ${noun} ${text}`, onclick: () => change(without(texts.filter((_, j) => j !== i))) }, icon("close"))));
  function adder(tests, columns, noun, usual, include) {
    const { add } = work.draft, names = columns.map(c => [c.name, c.name]), test = add && tests[add.test], set = changes => change({ add: { ...add, ...changes } });
    if (!add) return names.length ? button(`Add a ${noun}`, () => change({ add: { column: names[0][0], test: usual } }), "quiet", "plus") : null;
    const complete = test[1] === 0 || test[1] === "column" && add.other || add.a && (test[1] === 1 || add.b);
    const hint = columns.find(c => c.name === add.column)?.kind === "date" ? "2025-03" : "0";
    const input = (key, text, example) => h("input", { type: "text", "aria-label": text, placeholder: example, value: add[key] || "", onchange: event => set({ [key]: event.target.value.trim() }) });
    const save = () => change({ ...include(test[2](written(add.column), test[1] === "column" ? written(add.other) : add.a, add.b)), add: null });
    return h("div", { class: "pair rule" }, h("div", {}, select("Column", names, add.column, column => set({ column })), select("Has to be", Object.entries(tests).map(([id, [text]]) => [id, text]), add.test, id => set({ test: id })),
      test[1] === 1 ? input("a", "Value", add.test === "among" ? "open, shipped, closed" : ["is", "isnt", "contains"].includes(add.test) ? "" : hint) : test[1] === 2 ? h("div", { class: "two" }, input("a", "From", hint), input("b", "To", hint === "0" ? "100" : "2025-06")) : test[1] === "column" ? select("Other column", [["", "Choose a column"], ...names.filter(([n]) => n !== add.column)], add.other || "", other => set({ other })) : null,
      h("button", { type: "button", class: "button", disabled: !complete, onclick: save }, `Add this ${noun}`)), h("button", { type: "button", class: "iconly", "aria-label": `Don't add a ${noun}`, onclick: () => change({ add: null }) }, icon("close")));
  }

  function calculateForm() {
    const draft = work.draft, columns = columnsOf(work.file), numbers = columns.filter(c => c.kind === "number"), kind = draft.kind ?? (numbers.length ? "total" : "rows"), isList = kind === "list";
    draft.only ??= [];
    const own = app.figures.find(f => kind === `=${f.name}`), usable = kind === "different" ? columns : numbers, name = usable.find(c => c.name === draft.column)?.name ?? usable[0]?.name, dated = columns.some(c => c.kind === "date");
    const what = own ? own.name : kind === "rows" ? "number of rows" : `${kind === "different" ? "number of different" : kind} ${written(name || "")}`;
    const kinds = [...app.figures.map(f => [`=${f.name}`, `${f.name}, your key figure`]), ["rows", "The number of rows"], ...(numbers.length ? [["total", "The total"], ["average", "The average"], ["highest", "The highest value"], ["lowest", "The lowest value"]] : []), ["different", "How many different ones"], ["list", "The rows themselves"]];
    return {
      about: "Exactly calculated from every row that you want to include.", button: "Calculate", files: () => [work.file], ready: columns.length > 0 && !draft.add,
      fields: [
        field("What do you want to know", select("", kinds, kind, chosen => change({ kind: chosen }))),
        isList || own || kind === "rows" ? null : field("Of which column", select("", usable.map(c => [c.name, c.name]), name, column => change({ column }))),
        isList ? field("Order them by", select("", [["", "As in the file"], ...columns.map(c => [c.name, `${c.name}, highest first`])], draft.sort || "", sort => change({ sort })))
          : field("For each", select("", [["", "Everything together"], ...(dated ? PERIODS.slice(1).reverse().map(([id, text]) => [`time:${id}`, text.slice(0, -1)]) : []), ...columns.map(c => [`column:${c.name}`, c.name])], draft.by || "", by => change({ by }))),
        !isList && draft.by?.startsWith("column:") ? field("Show", select("", [["", "All of them"], ["top", "The 10 highest"], ["bottom", "The 10 lowest"]], draft.show || "", show => change({ show }))) : null,
        h("fieldset", {}, h("legend", {}, "Only rows where"), draft.only.length ? listed("condition", draft.only, only => ({ only })) : null, draft.only.length || draft.add ? null : h("p", { class: "hint" }, "All rows are used."), adder(CONDITIONS, columns, "condition", "is", text => ({ only: [...draft.only, text] }))),
        h("label", { class: "pick" }, h("input", { type: "checkbox", checked: Boolean(draft.save), onchange: event => change({ save: event.target.checked }) }), h("span", {}, "Also save it as an Excel file")),
      ],
      read: () => {
        const by = draft.by ? draft.by.startsWith("time:") ? draft.by.slice(5) : written(draft.by.slice(7)) : null;
        const title = isList ? "Rows" : by ? `${what} by ${by}` : what;
        return {
          ...(isList ? { rows: true, sort: draft.sort ? written(draft.sort) : null } : { what: [what], by: by ? [by] : [], ...(draft.show && draft.by?.startsWith("column:") ? { [draft.show]: 10 } : {}) }),
          only: draft.only, save: draft.save ? capital(title.replaceAll('"', "")) : null,
        };
      },
    };
  }

  // The number a tool is about: a key figure, or something of a column.
  const NUMBERS = [["total", "The total"], ["average", "The average"], ["highest", "The highest value"], ["lowest", "The lowest value"]];
  function numberChoice(draft, columns, ask = "Which number") {
    const numbers = columns.filter(c => c.kind === "number"), first = numbers.find(c => /amount|sales|revenue|total|umsatz|profit/i.test(c.name)) ?? numbers[0];
    draft.kind ??= first ? /price|rate|rating|age|score/i.test(first.name) ? "average" : "total" : "rows";
    const own = app.figures.find(f => draft.kind === `=${f.name}`), usable = draft.kind === "different" ? columns : numbers, name = usable.find(c => c.name === draft.column)?.name ?? (draft.kind === "different" ? usable[0] : first)?.name;
    return {
      text: own ? own.name : draft.kind === "rows" ? "number of rows" : `${draft.kind === "different" ? "number of different" : draft.kind} ${written(name ?? "")}`,
      fields: [field(ask, select("", [...app.figures.map(f => [`=${f.name}`, `${f.name}, your key figure`]), ...(numbers.length ? NUMBERS : []), ["rows", "The number of rows"], ["different", "How many different ones"]], draft.kind, kind => change({ kind }))),
        own || draft.kind === "rows" ? null : field("Of which column", select("", usable.map(c => [c.name, c.name]), name, column => change({ column })))],
    };
  }
  const onlyRows = (draft, columns) => h("fieldset", {}, h("legend", {}, "Only rows where"), draft.only.length ? listed("condition", draft.only, only => ({ only })) : null, draft.only.length || draft.add ? null : h("p", { class: "hint" }, "All rows are used."), adder(CONDITIONS, columns, "condition", "is", text => ({ only: [...draft.only, text] })));

  const AHEAD = { "": [3, 6, 12], day: [7, 14, 30], week: [4, 8, 13, 26], month: [3, 6, 12], quarter: [2, 4, 8], year: [1, 2, 3] };
  function forecastForm() {
    const draft = work.draft, columns = columnsOf(work.file), dated = columns.some(c => c.kind === "date"), { text, fields } = numberChoice(draft, columns);
    draft.only ??= [];
    draft.per ??= "month";
    draft.steps = AHEAD[draft.per].includes(Number(draft.steps)) ? Number(draft.steps) : AHEAD[draft.per][draft.per === "month" ? 0 : 1];
    return {
      about: "Goes on with the direction and the usual course of the year. You also see how far off it would have been until now.", button: "Look ahead", files: () => [work.file], ready: dated && !draft.add,
      fields: columns.length && !dated ? h("p", { class: "hint" }, "This file has no dates, so there is nothing that could go on.") : [...fields,
        field("For each", select("", PERIODS.slice(1).map(([id, name]) => [id, name.slice(0, -1)]), draft.per, per => change({ per }))),
        field("How far", select("", AHEAD[draft.per].map(n => [n, `The next ${amount(n, draft.per)}`.replace("next 1 ", "next ")]), draft.steps, steps => change({ steps }))), onlyRows(draft, columns)],
      read: () => ({ what: text, per: draft.per, steps: draft.steps, only: draft.only }),
    };
  }

  // What is compared or explained: a column with numbers, or one with a few values such as yes and no.
  const fewValues = columns => columns.filter(c => c.kind === "text" || c.kind === "yes or no" || c.kind === "number");
  function shareField(draft, columns, name) {
    const chosen = columns.find(c => c.name === name);
    return !chosen || chosen.kind === "number" ? null : field("The share of which value", h("input", { type: "text", maxlength: 100, value: draft.value ?? "", placeholder: "yes, returned, paid", onchange: event => change({ value: event.target.value.trim() }) }), "You can leave it empty if there are only two.");
  }

  function differenceForm() {
    const draft = work.draft, columns = columnsOf(work.file), usable = fewValues(columns), first = columns.find(c => c.kind === "number" && /amount|sales|revenue|total|umsatz|profit|price/i.test(c.name)) ?? columns.find(c => c.kind === "number") ?? usable[0];
    draft.only ??= [];
    const what = draft.what ?? first?.name, groups = columns.filter(c => c.name !== what && c.different > 1 && (c.kind === "text" || c.kind === "yes or no" || c.kind === "ID" && c.different <= 30)), between = (groups.find(c => c.name === draft.between) ?? groups.find(c => c.different <= 12) ?? groups[0])?.name;
    return {
      about: "Two averages are never the same. This says whether the difference is more than chance, and how big it really is.", button: "Test it", files: () => [work.file], ready: Boolean(what && between) && !draft.add,
      fields: columns.length && !groups.length ? h("p", { class: "hint" }, "This file has no column with groups, such as a region.") : [field("What to compare", select("", usable.map(c => [c.name, c.kind === "number" ? `Average ${c.name}` : c.name]), what, column => change({ what: column, value: "" }))), shareField(draft, columns, what),
        field("Between which groups", select("", groups.map(c => [c.name, c.name]), between, column => change({ between: column }))), onlyRows(draft, columns)],
      read: () => ({ what, between, value: draft.value || null, only: draft.only }),
    };
  }

  function influencesForm() {
    const draft = work.draft, columns = columnsOf(work.file), usable = fewValues(columns), first = columns.find(c => c.kind === "number" && /amount|sales|revenue|total|umsatz|profit|price/i.test(c.name)) ?? columns.find(c => c.kind === "number") ?? usable[0];
    draft.only ??= [];
    const what = draft.what ?? first?.name;
    return {
      about: "Every other column gets the part of the differences that it explains, together with all the others.", button: "Find out", files: () => [work.file], ready: Boolean(what) && !draft.add,
      fields: [field("What do you want to understand", select("", usable.map(c => [c.name, c.name]), what, column => change({ what: column, value: "" }))), shareField(draft, columns, what), onlyRows(draft, columns)],
      read: () => ({ what, value: draft.value || null, only: draft.only }),
    };
  }

  function customersForm() {
    const draft = work.draft, columns = columnsOf(work.file), dated = columns.filter(c => c.kind === "date"), like = (words, kinds) => columns.find(c => (!kinds || kinds.includes(c.kind)) && words.test(c.name)) ?? null, numbers = columns.filter(c => c.kind === "number");
    draft.only ??= [];
    const customer = draft.customer ?? like(/customer|client|kunde|member|user|account|buyer|patient|guest|email|company/i)?.name ?? "", amount_ = draft.amount ?? like(/amount|sales|revenue|total|umsatz|betrag|price/i, ["number"])?.name ?? "", product = draft.product ?? like(/product|item|article|sku|produkt|artikel|service|category/i)?.name ?? "";
    return {
      about: "Looks at every customer's purchases: how often, how much, and when the last one was.", button: "Look at the customers", files: () => [work.file], ready: Boolean(customer && dated.length) && !draft.add,
      fields: columns.length && !dated.length ? h("p", { class: "hint" }, "This file has no dates, so nobody can tell who came back.") : [field("Who the customer is", select("", [...(customer ? [] : [["", "Choose a column"]]), ...columns.filter(c => c.kind !== "date").map(c => [c.name, c.name])], customer, column => change({ customer: column }))),
        dated.length > 1 ? field("When they bought", select("", dated.map(c => [c.name, c.name]), draft.date ?? dated[0].name, date => change({ date }))) : null, field("What they paid", select("", [["", "Only count the purchases"], ...numbers.map(c => [c.name, c.name])], amount_, amount => change({ amount }))),
        field("What they bought", select("", [["", "Leave it out"], ...columns.filter(c => c.kind !== "date").map(c => [c.name, c.name])], product, column => change({ product: column }))), onlyRows(draft, columns)],
      read: () => ({ customer: written(customer), date: draft.date ? written(draft.date) : null, amount: amount_ ? written(amount_) : null, product: product ? written(product) : null, only: draft.only }),
    };
  }

  function checkForm() {
    const draft = work.draft, columns = columnsOf(work.file);
    draft.rules ??= [...app.rules];
    return {
      about: draft.rules.length ? "Every row that breaks a rule ends up in a list, with the reason." : "Without rules of your own, PandexAI checks what is usual for columns with these names.", files: () => [work.file], ready: !draft.add,
      button: draft.rules.length ? `Check ${amount(draft.rules.length, "rule")}` : "Check the usual things",
      fields: [
        draft.rules.length ? h("fieldset", {}, h("legend", {}, "Your rules"), listed("rule", draft.rules, rules => ({ rules })),
          h("p", { class: "hint" }, "They are kept for the next time, for every file in this folder.")) : null,
        adder(TESTS, columns, "rule", "required", rule => ({ rules: [...draft.rules, rule] })),
      ],
      read: () => ({ rules: draft.rules }),
    };
  }

  function problemForm() {
    const draft = work.draft, picks = filePicks(draft);
    return {
      about: "Finds sudden jumps, gaps in time and values far from the rest. With a second file, also entries that lead nowhere, such as an order from an unknown customer.", button: "Find problems", files: () => [work.file, ...draft.with],
      fields: [picks.length ? h("fieldset", {}, h("legend", {}, "Also check the links to"), picks) : null, columnsOf(work.file).some(c => c.kind === "date") ? field("Look at time by", select("", PERIODS, draft.period || "", period => change({ period }))) : null],
      read: () => ({ period: draft.period || null }),
    };
  }

  function dashboardForm() {
    const draft = work.draft, { company, color, logo } = app.settings, look = [color && "color", logo && "logo"].filter(Boolean).join(" and ");
    draft.title ??= nice(work.file);
    const others = app.linked[work.file] ?? app.linked[`${split(work.file)[0]}`] ?? [];
    return {
      about: "PandexAI picks charts that suit your data. Afterwards you can change every one of them with “Edit dashboard”.", button: "Make the dashboard", files: () => [work.file], ready: Boolean(draft.title.trim()),
      fields: [field("Title", h("input", { type: "text", maxlength: 80, value: draft.title, oninput: event => { draft.title = event.target.value; page(".panel .main").disabled = !draft.title.trim(); } })),
        others.length ? h("p", { class: "hint" }, `It can use ${allOf(others)} too, because they are linked. `, link("Look at the links", () => go("links"))) : null,
        h("p", { class: "hint" }, look ? `It gets the ${look} of ${company || "your company"}. ` : "Set your company's color and logo once, and every new dashboard uses them. ", link(look ? "Change" : "Open settings", () => go("settings")))],
      read: () => ({ title: draft.title }),
    };
  }

  // ---------------------------------------------------------------- reports

  async function loadReports() {
    if (!loadReports.done) { for (const entry of await call("/api/reports")) reports.set(entry.id, entry); loadReports.done = true; }
    return [...reports.values()].filter(entry => !entry.aside).sort((a, b) => b.made - a.made);
  }

  function cell(value) {
    if (value === null || typeof value !== "object") return [value ?? ""];
    const parts = [value.tone === "good" ? icon("good") : value.tone === "bad" ? icon("close") : null, value.text];
    if (value.range) { const line = h("span", { class: "reach" }); ["--from", "--at", "--to"].forEach((name, i) => line.style.setProperty(name, value.range[i])); parts.push(line); }
    if (value.bar !== undefined) { const bar = h("span", { class: "bar" }); bar.style.setProperty("--part", value.bar); parts.push(bar); }
    return parts;
  }

  const heated = (cell_, heat) => { if (heat !== undefined) cell_.style.setProperty("--heat", heat); return cell_; };
  function tableOf({ head, rows }) {
    const sides = head.map(column => column.right ? "right" : "");
    return h("div", { class: "scroll", tabindex: 0, role: "region", "aria-label": "Table" }, h("table", { class: rows.length > 8 ? "long" : null },
      h("thead", {}, h("tr", {}, head.map((column, i) => h("th", { scope: "col", class: sides[i] || null }, column.label)))),
      h("tbody", {}, rows.map(row => h("tr", {}, row.map((value, i) => heated(h("td", { class: [sides[i], value?.tone, value?.strong && "strong", value?.heat !== undefined && "heated"].filter(Boolean).join(" ") || null }, cell(value)), value?.heat)))))));
  }

  async function drawReport(id) {
    if (!reports.has(id)) { const old = await call(`/api/report?id=${encodeURIComponent(id)}`); if (old) reports.set(id, old); }
    const entry = reports.get(id);
    if (shown !== `report|${id}`) return;
    if (!entry) return go("reports");
    const report = explain(entry, navigator.language), about = entry.files.map(f => label(f)).join(", ");
    const again = action => start(entry.command, entry.files, { ...entry.options, ...action.options });
    const step = ({ tool, file, label: text }, i) => button(text, () => { work = { file, tool: null, draft: null, trouble: null }; if (TOOLS[tool].form) { work.tool = tool; work.draft = {}; go("file", file); } else start(tool, [file], {}); }, i ? "" : "main", TOOLS[tool].sign);
    page("main").replaceChildren(h("div", { class: "view" }, h("div", { class: "work" },
      h("article", { class: "sheet report" },
        h("div", { class: "kind" }, h("span", {}, `${report.step}: ${about}`), h("span", {}, capital(when(entry.made)))),
        h("h1", {}, report.headline), report.detail ? h("p", { class: "detail" }, report.detail) : null,
        report.notes.length ? h("div", { class: "notes" }, report.notes.map(note => noteBox(note, again))) : null,
        report.sections.map(part => h("section", { class: "part" }, h("h2", {}, part.title), part.text ? h("p", {}, part.text) : null, part.page ? h("iframe", { class: "made-page", title: part.title, sandbox: "allow-scripts allow-downloads", src: `/made?file=${encodeURIComponent(part.page)}&${entry.id}` }) : null, part.table ? tableOf(part.table) : null))),
      h("aside", { class: "tools" }, h("div", { class: "panel" },
        report.files.length ? h("div", {}, h("h2", {}, report.files.length === 1 ? "The new file" : "New files"), h("ul", { class: "made" }, report.files.map(f => h("li", {}, icon("sheet"), h("b", {}, f.name), h("p", {}, f.what), h("div", { class: "links" }, fileOf(f.id) ? link("Look at it here", () => go("file", f.id)) : null, link("Open", () => openFile(f.id)), link("Show in folder", () => openFile(f.id, true))))))) : null,
        report.next.length ? h("div", {}, h("h2", {}, "What next"), h("div", { class: "steps" }, report.next.map(step))) : null,
        h("div", { class: "steps" }, fileOf(entry.files[0]) ? button(`Back to ${label(entry.files[0])}`, () => go("file", entry.files[0]), "", "back") : null, button("Print or save as PDF", () => print(), "", "print")))))));
  }

  async function drawReports() {
    const list = await loadReports();
    if (shown !== "reports|") return;
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Reports"), h("p", {}, "What was done with your files, newest first."))),
      list.length ? h("div", { class: "rows column" }, list.map(entry => {
        const report = explain(entry, navigator.language);
        return h("button", { type: "button", onclick: () => go("report", entry.id) }, h("div", {}, h("b", {}, report.headline), h("p", {}, `${report.step}: ${entry.files.map(label).join(", ")}`)), h("small", {}, capital(when(entry.made))));
      })) : h("div", { class: "nothing column" }, h("p", {}, "Nothing yet. When you clean, combine, check or analyze a file, the report is kept here."), button("Go to your files", () => go("home")))));
  }

  // ---------------------------------------------------------------- dashboards

  // The switch for one dashboard. Turning it on builds the version for colleagues, which takes a moment.
  function sharing(info, done = () => {}) {
    const words = h("span", {}, info.shared ? "Shared with the team" : "Share with the team");
    const box = h("input", { type: "checkbox", role: "switch", checked: info.shared, "aria-label": `Share ${info.title} with the team`, onchange: attempt(async () => {
      box.disabled = true;
      words.textContent = box.checked ? "Getting it ready" : "Taking it back";
      try { Object.assign(info, await call("/api/dashboard/share", { id: info.id, shared: box.checked })); await refresh(); }
      finally { box.disabled = false; box.checked = info.shared; words.textContent = info.shared ? "Shared with the team" : "Share with the team"; if (shown === "team|" && !words.isConnected) team.draw(); }
      done();
    }) });
    return h("label", { class: "switch" }, box, words);
  }

  // The colors of the app, so that a dashboard looks at home in it.
  function look() {
    const style = getComputedStyle(document.documentElement), color = name => style.getPropertyValue(`--${name}`).trim();
    return { page: color("desk"), surface: color("paper"), ink: color("ink"), "ink-2": color("ink-2"), grid: color("line"), axis: color("control"), border: color("line"), wash: color("press") };
  }
  const isDark = () => (document.documentElement.dataset.theme ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
  const toFrame = message => page("iframe")?.contentWindow.postMessage(message, "*");
  const greet = () => toFrame({ pandexai: "host", bar: true, theme: isDark() ? "dark" : "light", look: look(), color: app.settings.color || "#0c7a74" });

  function talkButton(id) {
    const { open: waiting = 0, new: fresh = 0 } = app.comments[id] ?? {};
    return button(waiting ? `Comments (${waiting})` : "Comments", () => talk.isOpen() ? talk.hide() : talk.show(id), `quiet talking${fresh ? " fresh" : ""}`, "ask");
  }

  // A dashboard for a meeting: as slides, as a document, as a PDF, or its numbers.
  const saveAs = attempt(async info => {
    const kind = await ask(`Save “${info.title}” as`, "PowerPoint and Word get real charts, which can be changed there.", [["pptx", "PowerPoint", ""], ["docx", "Word", ""], ["pdf", "PDF", ""], ["xlsx", "Excel, only the numbers", ""], ["mail", "Send it by mail at a fixed time", ""], ["print", "Print it", ""], ["tab", "Open it in a tab of its own", ""], [null, "Cancel", "quiet"]]);
    if (!kind) return;
    if (kind === "print") return toFrame({ pandexai: "print" });
    if (kind === "tab") return void open(`/dashboard/${info.id}`, "_blank", "noopener");
    if (kind === "mail") return go("mailings", `new|${info.id}`);
    tell("Making the file. The first time takes longer, because something small has to be downloaded.");
    const { files: [made] } = await call("/api/dashboard/files", { id: info.id, kinds: [kind] });
    tell(`The ${made.kind} file is ready.`, "Open it", () => openFile(made.file));
  });

  async function drawDashboard(id) {
    let info = app.dashboards.find(d => d.id === id);
    if (!info) return go("home");
    const frame = h("iframe", { title: info.title, sandbox: "allow-scripts allow-modals allow-downloads", allow: "clipboard-write" }), meta = h("p", { role: "status" }, "Getting the newest numbers"), notes = h("div", {});
    const share = sharing(info, () => { if (info.shared && !app.team.on) tell("Your team can open it as soon as sharing is on.", "Turn it on", () => go("team")); });
    const actions = h("div", { class: "actions" }), edit = on => actions.replaceChildren(...(on ? [button("Cancel", () => { edit(false); show(info); }, "quiet"), button("Save changes", () => toFrame({ pandexai: "save" }), "main")] : [
        share, button("Edit", () => { edit(true); toFrame({ pandexai: "edit" }); }, "quiet", "edit"), button("Alert", () => go("alerts", `new|${id}`), "quiet", "alerts"), talkButton(id), button("Save as", () => saveAs(info), "quiet", "download"), button("Remove", attempt(async () => { const { undo } = await call("/api/dashboard/remove", { id }); await refresh(); go("home"); tell(`${info.title} is removed.`, "Undo", attempt(async () => { await call("/api/undo", { undo }); await refresh(); go("dashboard", id); })); }), "quiet", "bin")]));
    edit(false);
    talk.about([]);
    page("main").replaceChildren(h("div", { class: "board" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, info.title), meta), actions), notes, h("div", { class: "beside" }, frame, talk.panel)));
    if (talk.isOpen()) talk.show(id);
    const show = fresh => {
      info = Object.assign(info, { problem: undefined }, fresh);
      page(".board h1").textContent = info.title;
      document.title = `${info.title}, PandexAI`;
      meta.textContent = `Numbers from ${when(info.built)}, ${label(info.file)}${info.model ? ` with ${allOf(info.model.tables.map(t => t.name))}` : ""}`;
      notes.replaceChildren(...[
        info.problem ? noteBox({ tone: "warn", text: `The numbers could not be updated. ${info.problem}` }) : null,
        info.left_out?.length ? noteBox({ tone: "warn", text: `${amount(info.left_out.length, "chart")} can't be shown, because the file has no such column any more: ${info.left_out.join("; ")}` }) : null].filter(Boolean));
      frame.src = `/dashboard/${id}?${info.built}`;
    };
    drawDashboard.message = attempt(async data => {
      if (data.pandexai !== "save") return;
      meta.textContent = "Saving your changes";
      try { show(await call("/api/dashboard/save", { id, layout: data.text, logo: data.logo })); } catch (e) { meta.textContent = "Not saved yet"; throw e; }
      edit(false);
      await refresh();
      tell("Your changes are saved.");
    });
    const fresh = await call("/api/dashboard/refresh", { id });
    if (shown === `dashboard|${id}`) show(fresh);
  }
  addEventListener("message", event => {
    if (event.source !== page("iframe")?.contentWindow || !event.data?.pandexai) return;
    if (event.data.pandexai === "ready") greet();
    if (event.data.pandexai === "titles" && shown.startsWith("dashboard|")) return talk.about(event.data.titles.map(String));
    if (shown.startsWith("dashboard|")) drawDashboard.message(event.data);
    if (shown.startsWith("sql|")) worksheets.message(event.data);
    if (shown.startsWith("pivot|")) pivots.message(event.data);
  });

  // ---------------------------------------------------------------- settings

  function drawSettings() {
    const { settings } = app, save = attempt(async changes => { app.settings = await call("/api/settings", changes); tell("Saved. New dashboards use it."); drawSettings(); });
    const picture = h("input", { type: "file", accept: "image/png,image/jpeg,image/svg+xml,image/gif,image/webp", onchange: event => { const file = event.target.files[0]; if (!file) return; const reader = new FileReader(); reader.onload = () => save({ logo: reader.result }); reader.readAsDataURL(file); } });
    const theme = document.documentElement.dataset.theme || "";
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Settings"))), h("div", { class: "column" },
      h("section", {}, h("h2", {}, "Your company"), h("p", { class: "hint" }, "New dashboards and the page for your team use this."), h("div", { class: "form" },
        field("Name", h("input", { type: "text", maxlength: 80, value: settings.company, onchange: event => save({ company: event.target.value }) })),
        h("div", { class: "field" }, h("span", {}, "Color"), h("div", { class: "color" }, h("input", { type: "color", "aria-label": "Company color", value: settings.color || "#0c7a74", onchange: event => save({ color: event.target.value }) }), settings.color ? [h("span", {}, settings.color), link("Use the usual one", () => save({ color: null }))] : h("span", { class: "hint" }, "Not chosen yet"))),
        h("div", { class: "field" }, h("span", {}, "Logo"), h("div", { class: "logo" }, settings.logo ? h("img", { src: settings.logo, alt: "Your logo" }) : null, button(settings.logo ? "Change" : "Choose a picture", () => picture.click()), settings.logo ? link("Remove", () => save({ logo: null })) : null)))),
      h("section", { class: "group" }, h("h2", {}, "The AI in the chat"), h("p", { class: "hint" }, app.ai.kind === "claude" ? `${app.ai.name}, with your own key that ends in ${app.ai.key_end}.` : app.ai.kind ? `${app.ai.name}, on this computer. Nothing is sent anywhere.` : "Not chosen yet. Everything else works without an AI."),
        h("div", { class: "form" }, h("div", {}, button(app.ai.kind ? "Change" : "Choose an AI", chat.setUp, "", "ask")))),
      h("section", { class: "group" }, h("h2", {}, "This app"), h("div", { class: "form" },
        field("Light or dark", select("", [["", "Like the computer"], ["light", "Light"], ["dark", "Dark"]], theme, value => { setTheme(value); })),
        h("div", { class: "setting" }, h("div", {}, h("b", {}, "Keep PandexAI running"), h("p", { class: "hint" }, "It goes on fetching data, watching your alerts and sharing after you close this page, as long as the computer is awake, and starts by itself together with it.")),
          h("label", { class: "switch" }, h("input", { type: "checkbox", role: "switch", checked: app.keeps_running, "aria-label": "Keep PandexAI running", onchange: attempt(async event => {
            const box = event.target;
            box.disabled = true;
            try { app.keeps_running = (await call("/api/running", { on: box.checked })).on; tell(app.keeps_running ? "PandexAI stays on, also after the computer was started again." : "PandexAI closes again some time after its last page."); } finally { drawSettings(); }
          }) }))),
        h("div", { class: "field" }, h("span", {}, "Your folder"), h("p", { class: "hint" }, app.folder), h("div", {}, button("Open the folder", () => openFile(""), "", "folder"))),
        h("div", { class: "field" }, h("span", {}, `PandexAI ${app.version}`), h("p", { class: "hint" }, app.team.on ? "Closing it also stops sharing until you open it again." : app.keeps_running ? "Closing it also stops fetching and your alerts until you open it again." : "It closes by itself some time after you close this page."), h("div", {}, button("Close PandexAI", async () => { await call("/api/close", {}); closed(); }))))))));
  }

  function setTheme(value) {
    if (value) document.documentElement.dataset.theme = value; else delete document.documentElement.dataset.theme;
    try { value ? localStorage.setItem("theme", value) : localStorage.removeItem("theme"); } catch { /* then it lasts until the page is closed */ }
    greet();
  }

  // ---------------------------------------------------------------- the first visit

  // A messy list turns into a tidy one, watched by a panda.
  function scene() {
    const box = (x, y, w, hgt, kind, r = 2) => `<rect class="${kind}" x="${x}" y="${y}" width="${w}" height="${hgt}" rx="${r}"/>`;
    const holes = (x, y, n) => Array.from({ length: n }, (_, i) => `<circle class="hole" cx="${x}" cy="${y + i * 21}" r="3.200"/>`).join("");
    const messy = [[34, 60, 46], [40, 38, 0], [34, 72, 40], [34, 72, 40], [46, 50, 58], [34, 0, 44], [38, 64, 30], [34, 44, 52], [34, 58, 0], [44, 70, 36]]
      .map(([x, a, b], i) => (i === 3 ? box(26, 38 + i * 21, 168, 17, "shade", 4) : "") + box(x, 43 + i * 21, 24, 7, "word") + (a ? box(x + 38, 43 + i * 21, a, 7, i === 3 ? "mark" : "word") : box(x + 38, 39 + i * 21, 40, 14, "shade", 4)) + (b ? box(x + 116, 43 + i * 21, b * 0.6, 7, "word") : "")).join("");
    const tidy = Array.from({ length: 9 }, (_, i) => (i % 6 < 3 ? box(26, 148 + i * 20, 220, 20, "band", 0) : "") + box(38, 154 + i * 20, 28, 7, "word") + box(82, 154 + i * 20, 54 + (i * 29) % 34, 7, "word") + box(232 - (26 + (i * 17) % 22), 154 + i * 20, 26 + (i * 17) % 22, 7, "word")).join("");
    const picture = `<svg class="scene" viewBox="0 0 560 480" role="img" aria-label="A messy list becomes a tidy one with a chart">
      <rect class="deep" x="24" y="92" width="512" height="330" rx="34"/>
      <g transform="translate(52 128) rotate(-5 110 130)"><rect class="paper" width="220" height="262" rx="5"/><path class="edge" stroke-dasharray="3 4" d="M22 0V262M198 0V262"/>${holes(11, 14, 12)}${holes(209, 14, 12)}${box(34, 20, 60, 8, "head")}${messy}</g>
      <g transform="translate(262 100) rotate(3 136 170)">
        <g transform="translate(74 -74)"><g class="limb"><circle cx="20" cy="26" r="19"/><circle cx="104" cy="26" r="19"/></g><rect class="face" y="8" width="124" height="112" rx="50"/>
          <g class="dark"><rect x="20" y="38" width="29" height="39" rx="14.500" transform="rotate(26 34 57)"/><rect x="75" y="38" width="29" height="39" rx="14.500" transform="rotate(-26 90 57)"/></g><g class="face"><circle cx="36" cy="57" r="5"/><circle cx="85" cy="57" r="5"/></g></g>
        <rect class="paper" width="272" height="346" rx="5"/><path class="edge" stroke-dasharray="3 4" d="M22 0V346M250 0V346"/>${holes(11, 14, 16)}${holes(261, 14, 16)}
        <g class="limb"><rect x="62" y="-13" width="36" height="29" rx="14"/><rect x="174" y="-13" width="36" height="29" rx="14"/></g>
        ${box(38, 32, 84, 9, "head")}<path class="edge" d="M38 122H234"/><path class="line" d="M41 108 75 96l34 7 34-26 34 8 34-29"/><circle class="mark" cx="211" cy="56" r="6.500"/>${tidy}</g></svg>`;
    return new DOMParser().parseFromString(picture.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" '), "image/svg+xml").documentElement;
  }

  function drawStart() {
    page("main").replaceChildren(h("div", { class: "view" }, h("div", { class: "start" }, h("div", {}, h("h1", {}, "Add a list. Get clean numbers and a dashboard."), h("p", {}, "Drop an Excel, CSV or other file anywhere on this page, or get the data from the web or a database. PandexAI shows you what is in it, puts it in order, and makes charts your whole team can use."),
      h("div", { class: "ways" }, button("Choose files", chooseFiles, "main", "plus"), button("Web, database and more", () => go("add"), "", "database"), button("Try it with an example", attempt(async () => { const { id } = await call("/api/example", {}); await refresh(); go("file", id); }))),
      h("div", { class: "safe" }, icon("lock"), h("span", {}, app.ai.kind === "claude" ? "Your files stay on this computer. Claude only sees what you ask about." : "Your files stay on this computer. Nothing is sent anywhere."))), scene())));
  }

  // ---------------------------------------------------------------- which view

  function draw() {
    const { name, value } = where();
    if (name === "home") {
      const first = app.files.find(f => !f.steps.length) || app.files[0];
      if (first) return location.replace(`#file=${encodeURIComponent(first.id)}`);
    }
    const views = { home: drawStart, add: sources.draw, sql: worksheets.draw, python: python.draw, prepare: prepare.draw, links: links.draw, figures: figures.draw, pivot: pivots.draw, mailings: mailings.draw, versions: versions.draw, columns: versions.drawColumns, alerts: alerts.draw, file: drawFile, report: drawReport, reports: drawReports, dashboard: drawDashboard, team: team.draw, settings: drawSettings };
    const isNew = shown !== `${name}|${value}`;
    prepare.close();
    shown = `${name}|${value}`;
    if (name !== "team") team.leave();
    drawSide();
    const titles = { add: () => "Add data", sql: () => "SQL", python: () => "Python", links: () => "Linked tables", figures: () => "Key figures", pivot: () => "Pivot table", mailings: () => "Scheduled mails", versions: () => value ? `Older versions of ${label(value)}` : "Older versions", columns: () => `Columns of ${label(value)}`, alerts: () => "Alerts", prepare: () => `Prepare ${label(value)}`, file: () => label(value), report: () => "Report", reports: () => "Reports", team: () => "Team", settings: () => "Settings", dashboard: () => app.dashboards.find(d => d.id === value)?.title };
    document.title = [titles[name]?.(), "PandexAI"].filter(Boolean).join(", ");
    attempt(async () => (views[name] || drawStart)(value))();
    chat.moved();
    if (isNew) { page("main").scrollTop = 0; if (document.activeElement === document.body) page("main").focus({ preventScroll: true }); }
  }

  const sources = createSources({
    h, icon, button, link, field, select, call, attempt, tell, trouble, go, app, refresh, chooseFiles, when, amount, number, label, shown: () => shown,
    redraw: () => { if (shown?.startsWith("file|")) draw(); }, openQuestion: (query, on) => worksheets.open(query, on), madeByPython: source => python.origin(source),
  });
  const python = createPython({ h, icon, button, link, call, attempt, tell, choose: ask, go, app, refresh, when, amount, number, preview, usualFile, shown: () => shown });
  const worksheets = createWorksheets({ h, icon, button, link, select, call, attempt, tell, trouble, choose: ask, go, app, refresh, when, amount, number, toFrame, field, shown: () => shown });
  const prepare = createPrepare({ h, icon, button, link, field, select, call, attempt, tell, trouble, choose: ask, go, app, refresh, amount, number, label, preview, conditions: CONDITIONS, shown: () => shown });
  const links = createLinks({ h, icon, button, link, select, call, attempt, tell, trouble, go, refresh, amount, number, label, shown: () => shown });
  const alerts = createAlerts({ h, icon, button, link, field, select, call, attempt, tell, trouble, go, app, refresh, when, amount, label, preview, usualFile, conditions: CONDITIONS, shown: () => shown });
  const figures = createFigures({ h, icon, button, link, field, select, call, attempt, tell, trouble, choose: ask, go, app, refresh, amount, label, preview, usualFile, shown: () => shown });
  const pivots = createPivots({ h, icon, button, link, field, select, call, attempt, tell, choose: ask, go, app, refresh, amount, number, label, openFile, toFrame, usualFile, shown: () => shown });
  const mailings = createMailings({ h, icon, button, link, field, select, call, attempt, tell, trouble, go, app, refresh, when, shown: () => shown });
  const versions = createVersions({ h, icon, button, link, call, attempt, tell, choose: ask, go, app, refresh, when, amount, label, paper, reports, openFile, shown: () => shown });
  const talk = createTalk({ isOwner: true, changed: some => { const { id } = { id: where().value }; app.comments[id] = { open: some.filter(c => !c.done).length, new: 0 }; drawSide(); page(".talking")?.replaceWith(talkButton(id)); },
    send: async (dashboard, message) => (await call(!message ? "/api/comments" : `/api/comments/${message.do}`, { dashboard, ...message })).comments });
  const team = createSharing({ h, icon, button, link, field, select, call, attempt, tell, trouble, choose: ask, go, app, refresh, when, amount, label, sharing, shown: () => shown });
  const chat = createChat({
    h, icon, button, link, field, call, attempt, tell, trouble, go, where, label, app, refresh, columnsOf, known: reports, openQuestion: query => worksheets.open(query),
    tools: { ...TOOLS, prepare: { ...TOOLS.prepare, doing: "Preparing" }, sql: { sign: "sql", name: "SQL", doing: "Asking" }, fetch: { sign: "refresh", name: "Fetched again", doing: "Fetching" }, alerts: { sign: "alerts", name: "Alert", doing: "Setting the alert" }, figures: { sign: "figures", name: "Key figure", doing: "Trying the key figure" } },
    describe: entry => explain(entry, navigator.language), changed: () => { drawSide(); drawTools(); },
  });

  try { const saved = localStorage.getItem("theme"); if (saved) document.documentElement.dataset.theme = saved; } catch { /* the system's setting is used */ }
  addEventListener("hashchange", draw);
  addEventListener("keydown", event => { if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "b") { event.preventDefault(); fold(); } });
  page(".side").addEventListener("mouseleave", () => page(".side").classList.remove("away"));
  roomy.addEventListener("change", showFold);
  showFold();
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", greet);
  // Something may have been fetched by itself in the meantime.
  setInterval(attempt(async () => {
    const { stamp } = await call("/api/ping", {});
    if (stamp === app.stamp) return;
    const { unread } = app.alerts;
    await refresh();
    if (app.alerts.unread > unread) alerts.ring();
    if (where().name === "file" && !work.tool && !busy) draw();
  }), 60000);

  // Files can change outside the app, for example in Excel. Coming back to it shows the new state.
  addEventListener("focus", attempt(async () => {
    if (busy || page("dialog").open) return;
    const before = JSON.stringify(app.files);
    await refresh();
    if (JSON.stringify(app.files) !== before && where().name === "file" && !work.tool) draw();
  }));

  let dragged = 0;
  const hasFiles = event => event.dataTransfer?.types.includes("Files");
  addEventListener("dragenter", event => { if (hasFiles(event)) { dragged += 1; page(".drop").hidden = false; } });
  addEventListener("dragleave", event => { if (hasFiles(event)) { dragged -= 1; page(".drop").hidden = dragged <= 0; } });
  addEventListener("dragover", event => { if (hasFiles(event)) event.preventDefault(); });
  addEventListener("drop", event => { if (!hasFiles(event)) return; event.preventDefault(); dragged = 0; page(".drop").hidden = true; addFiles([...event.dataTransfer.files]); });

  refresh().then(() => { draw(); chat.start(); }, () => {});
})();
