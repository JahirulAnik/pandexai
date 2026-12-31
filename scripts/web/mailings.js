"use strict";
/* exported createMailings */
// Mails that go out by themselves: which dashboards, as which files, when, and to whom. Next to the form stands
// the mail, with the numbers of now.

function createMailings({ h, icon, button, link, field, select, call, attempt, tell, trouble, go, app, refresh, when, shown }) {
  const page = selector => document.querySelector(selector);
  const KINDS = [["pdf", "PDF"], ["pptx", "PowerPoint"], ["docx", "Word"], ["xlsx", "Excel"]];
  const EVERY = [["day", "Every day"], ["workday", "Monday to Friday"], ["week", "Every week"], ["month", "Every month"]];
  const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  let store = null, draft = null, asked = 0, timer = 0;

  const isShown = () => shown()?.startsWith("mailings|");
  const titleOf = id => app.dashboards.find(d => d.id === id)?.title ?? "A dashboard that isn't there any more";
  const allOf = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0] ?? "";
  const nameOf = m => m.name || allOf(m.dashboards.map(titleOf));
  const nextIn = seconds => { const then = new Date(seconds * 1000), days = Math.round((new Date(then.toDateString()) - new Date(new Date().toDateString())) / 864e5), clock = then.toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit" }); return days === 0 ? `today at ${clock}` : days === 1 ? `tomorrow at ${clock}` : `on ${then.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}`; };

  async function draw(value) {
    store = await call("/api/mailings", {});
    if (!isShown()) return;
    if (value) return drawForm(value);
    draft = null;
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Scheduled mails"), h("p", {}, "A dashboard as PowerPoint, Word, PDF or Excel, sent by itself at the time you choose.")), app.dashboards.length ? button("New mail", () => go("mailings", "new"), store.mailings.length ? "main" : "", "plus") : null),
      h("div", { class: "column wide" }, store.mailings.length ? [h("ul", { class: "watched figures" }, store.mailings.map(entry)), running()]
        : h("div", { class: "nothing" }, h("p", {}, app.dashboards.length ? "None yet. A good one to start with is the most important dashboard, every Monday morning." : "A mail sends a dashboard. Make one first: pick a file and choose “Dashboard”."), app.dashboards.length ? button("Make the first one", () => go("mailings", "new"), "main", "mail") : button("Go to your files", () => go("home"), "main")))));
  }

  // Nothing goes out while PandexAI is closed, so that has to be said where it matters.
  function running() {
    if (app.keeps_running) return h("p", { class: "hint" }, "Mails go out as long as this computer is awake. One that was missed goes out as soon as it is awake again.");
    return h("div", { class: "note warn" }, icon("warn"), h("div", {}, h("p", {}, "Mails only go out while PandexAI is running, and it closes some time after you close this page."), button("Keep it running", attempt(async () => { app.keeps_running = (await call("/api/running", { on: true })).on; tell("PandexAI stays on, also after the computer was started again."); draw(""); }))));
  }

  function entry(m) {
    const kinds = allOf(KINDS.filter(([id]) => m.kinds.includes(id)).map(([, name]) => name)) || "The key figures as text";
    return h("li", { class: m.problem ? "lost" : null }, icon(m.problem ? "warn" : "mail"), h("div", {}, h("h2", {}, nameOf(m)), h("p", { class: "words" }, `${m.words}, to ${allOf(m.to)}`), h("small", {}, m.problem ? `It didn't go out. ${m.problem}` : [kinds, m.last ? `Last sent ${when(m.last)}` : null, m.on && m.next ? `Next ${nextIn(m.next)}` : m.on ? null : "Turned off"].filter(Boolean).join(". "))), h("span", {}),
      h("div", { class: "doing" }, h("label", { class: "switch" }, h("input", { type: "checkbox", role: "switch", checked: m.on, "aria-label": `Send ${nameOf(m)}`, onchange: attempt(async event => { store = await call("/api/mailings/switch", { id: m.id, on: event.target.checked }); draw(""); }) })),
        h("button", { type: "button", class: "iconly", title: "Send it now", "aria-label": `Send ${nameOf(m)} now`, onclick: attempt(async event => { const at = event.currentTarget; at.disabled = true; tell("Making the files and sending the mail"); try { const { sent } = await call("/api/mailings/send", { id: m.id }); tell(`Sent to ${allOf(sent.to)}.`); } finally { at.disabled = false; } }) }, icon("send")),
        h("button", { type: "button", class: "iconly", title: "Change it", "aria-label": `Change ${nameOf(m)}`, onclick: () => go("mailings", m.id) }, icon("edit")),
        h("button", { type: "button", class: "iconly", title: "Remove it", "aria-label": `Remove ${nameOf(m)}`, onclick: attempt(async () => { const { removed } = await call("/api/mailings/remove", { id: m.id }); await refresh(); draw(""); tell(`${nameOf(m)} is removed.`, "Undo", attempt(async () => { await call("/api/mailings/back", { mailing: removed }); if (shown() === "mailings|") draw(""); })); }) }, icon("bin"))));
  }

  // ---------------------------------------------------------------- one mail

  function drawForm(value) {
    if (!app.dashboards.length) return go("mailings");
    const known = store.mailings.find(m => m.id === value), [, dashboard] = value.split("|");
    if (!known && !value.startsWith("new")) return go("mailings");
    draft = known ? { ...known } : { dashboards: [dashboard || app.dashboards[0].id], kinds: ["pdf"], every: "week", weekday: 0, day: 1, time: "07:00", to: store.mail.to ?? [], name: "", note: "", on: true };
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, known ? nameOf(known) : "New scheduled mail"), h("p", {}, "This is what arrives, with the numbers of now.")), h("div", { class: "actions" }, button("Back to the mails", () => go("mailings"), "quiet", "back"))),
      h("div", { class: "work" }, h("section", { class: "sheet letter", "aria-label": "The mail" }), h("aside", { class: "tools" }))));
    drawFields();
    look(0);
  }

  function drawFields() {
    const d = draft, box = page(".tools"), change = (changes, again = true) => { Object.assign(d, changes); d.trouble = null; redraw(); if (again) look(); };
    const pick = (list, id) => list.includes(id) ? list.filter(other => other !== id) : [...list, id];
    const box_ = (id, text, key) => h("label", { class: "pick" }, h("input", { type: "checkbox", checked: d[key].includes(id), onchange: () => change({ [key]: pick(d[key], id) }) }), h("span", {}, text));
    box.replaceChildren(h("form", { class: "panel", onsubmit: event => { event.preventDefault(); keep(); } },
      store.mail.host ? null : h("div", { class: "note warn" }, icon("warn"), h("div", {}, h("p", {}, "PandexAI can't send mails yet. It needs to know your mail account once."), button("Set up the mail", () => go("alerts")))),
      h("fieldset", {}, h("legend", {}, "What to send"), app.dashboards.map(b => box_(b.id, b.title, "dashboards"))),
      h("fieldset", {}, h("legend", {}, "As"), h("div", { class: "file-kinds" }, KINDS.map(([id, name]) => box_(id, name, "kinds"))), d.kinds.length ? null : h("p", { class: "hint" }, "Without a file, the mail only has the key figures as text.")),
      h("div", { class: "pair two-up" }, field("How often", select("", EVERY, d.every, every => change({ every }))), field("At", h("input", { type: "time", required: true, value: d.time, onchange: event => { d.time = event.target.value; } }))),
      d.every === "week" ? field("On", select("", WEEKDAYS.map((name, i) => [i, name]), d.weekday, weekday => change({ weekday: Number(weekday) }))) : d.every === "month" ? field("On the day", select("", [...Array.from({ length: 28 }, (_, i) => [i + 1, String(i + 1)]), [31, "The last day of the month"]], d.day, day => change({ day: Number(day) }))) : null,
      field("To", h("input", { type: "text", value: Array.isArray(d.to) ? d.to.join(", ") : d.to, placeholder: "anna@example.com, ben@example.com", autocomplete: "off", spellcheck: "false", oninput: event => { d.to = event.target.value; showHead(); } })),
      field("Subject", h("input", { type: "text", maxlength: 100, value: d.name, placeholder: allOf(d.dashboards.map(titleOf)), oninput: event => { d.name = event.target.value; look(500); } }), "The date is added."),
      field("A few words at the top", (() => { const area = h("textarea", { rows: 3, maxlength: 2000, oninput: event => { d.note = event.target.value; look(500); } }); area.value = d.note; return area; })()),
      d.trouble ? trouble(d.trouble) : null,
      h("button", { class: "button main", disabled: d.saving || !d.dashboards.length }, d.id ? "Save it" : "Send it regularly"),
      h("button", { type: "button", class: "button", disabled: d.saving || !d.dashboards.length || !store.mail.host, onclick: attempt(sendOnce) }, icon("send"), d.saving === "sending" ? "Sending it" : "Send it once now")));
  }
  function redraw() { const box = page(".tools"), at = [...box.querySelectorAll("button, select, input, textarea")].indexOf(document.activeElement); drawFields(); if (at >= 0) box.querySelectorAll("button, select, input, textarea")[at]?.focus({ preventScroll: true }); }

  const receivers = () => (Array.isArray(draft.to) ? draft.to.join(", ") : draft.to) || "Nobody yet";
  function showHead() { const to = page(".letter .to"); if (to) to.textContent = receivers(); }

  function look(delay = 200) {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const d = draft, turn = ++asked;
      if (!d) return;
      let seen;
      try { seen = await call("/api/mailings/look", { dashboards: d.dashboards, kinds: d.kinds, name: d.name, note: d.note }); } catch (e) { if (!e.message) throw e; tell(e.message); return; }
      const box = page(".letter");
      if (turn !== asked || !box) return;
      const line = (name, value, kind) => h("div", {}, h("dt", {}, name), h("dd", { class: kind }, value));
      box.replaceChildren(h("div", { class: "report" }, h("dl", {}, line("From", store.mail.from || "Your mail account"), line("To", receivers(), "to"), line("Subject", h("b", {}, seen.subject))), h("div", { class: "words" }, seen.text.split("\n").map(text => text ? h("p", { class: text.startsWith("- ") ? "point" : d.dashboards.some(id => titleOf(id) === text) ? "strong" : null }, text.replace(/^- /, "")) : h("br", {}))),
        seen.files.length ? h("ul", { class: "attached" }, seen.files.map(name => h("li", {}, icon("file"), name))) : null));
    }, delay);
  }

  const asked_ = () => ({ id: draft.id, dashboards: draft.dashboards, kinds: draft.kinds, every: draft.every, weekday: draft.weekday, day: draft.day, time: draft.time, to: draft.to, name: draft.name, note: draft.note, on: draft.on });
  async function sendOnce() {
    const d = draft;
    d.saving = "sending"; d.trouble = null; redraw();
    try { const { sent } = await call("/api/mailings/send", asked_()); tell(`Sent to ${allOf(sent.to)}. Look whether it has arrived.`); } catch (e) { if (!e.message) throw e; d.trouble = e.message; }
    d.saving = null;
    if (draft === d && isShown()) redraw();
  }
  async function keep() {
    const d = draft;
    d.saving = true; d.trouble = null; redraw();
    try { store = await call("/api/mailings/keep", asked_()); await refresh(); go("mailings"); } catch (e) { if (!e.message) throw e; d.saving = null; d.trouble = e.message; redraw(); }
  }

  return { draw };
}
