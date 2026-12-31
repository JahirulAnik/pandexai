"use strict";
/* exported createTalk */
// What people say about a dashboard, next to it. The app and the page for colleagues use the same panel. What
// somebody has written is only ever added as text.

function createTalk({ send, isOwner = false, name = null, changed = () => {}, closed = () => {} }) {
  const make = (tag, attributes = {}, ...children) => {
    const element = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) {
      if (value === null || value === undefined || value === false) continue;
      if (key.startsWith("on")) element.addEventListener(key.slice(2), value); else if (key === "value") element.value = value; else element.setAttribute(key, value === true ? "" : value);
    }
    element.append(...children.flat(3).filter(child => child !== null && child !== undefined && child !== false));
    return element;
  };
  const remembered = () => { try { return localStorage.getItem("name") ?? ""; } catch { return ""; } };
  const panel = make("aside", { class: "remarks", "aria-label": "Comments", hidden: true });
  let dashboard = null, comments = [], titles = [], draft = "", about = "", problem = "", showDone = false, called = name ?? remembered();

  const when = seconds => {
    const then = new Date(seconds * 1000), days = Math.round((new Date(new Date().toDateString()) - new Date(then.toDateString())) / 864e5), clock = then.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    return days === 0 ? `today, ${clock}` : days === 1 ? `yesterday, ${clock}` : then.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: then.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
  };

  async function act(message) {
    try {
      const next = await send(dashboard, message);
      problem = "";
      comments = next;
      changed(comments);
      return true;
    } catch (e) { problem = e.message; return false; } finally { draw(); }
  }

  function entry(c) {
    const small = (text, action) => make("button", { type: "button", onclick: action }, text);
    return make("li", { class: c.done ? "done" : null }, make("header", {}, make("b", {}, c.name), make("time", {}, when(c.when))), c.about ? make("p", { class: "about" }, c.about) : null, make("p", {}, c.text),
      c.mine || isOwner ? make("div", {}, small(c.done ? "Open it again" : "Done", () => act({ do: "done", id: c.id, done: !c.done })), small("Remove", () => act({ do: "remove", id: c.id }))) : null);
  }

  function draw() {
    const open = comments.filter(c => !c.done), done = comments.filter(c => c.done), at = [...panel.querySelectorAll("button, select, input, textarea")].indexOf(document.activeElement);
    const box = make("textarea", { rows: 3, maxlength: 2000, "aria-label": "Your comment", placeholder: "What do you want to say?", oninput: event => { draft = event.target.value; } });
    box.value = draft;
    const say = async event => {
      event.preventDefault();
      if (!draft.trim()) return box.focus();
      try { if (name === null) localStorage.setItem("name", called); } catch { /* then it is asked for again */ }
      const text = draft;
      draft = "";
      if (!await act({ do: "add", text, about, name: called })) { draft = text; draw(); }
      panel.querySelector("ul")?.lastElementChild?.scrollIntoView({ block: "nearest" });
    };
    panel.replaceChildren(make("header", {}, make("h2", {}, "Comments"), make("button", { type: "button", class: "close", "aria-label": "Close the comments", onclick: () => { hide(); closed(); } }, "×")),
      make("div", { class: "said" }, open.length ? make("ul", {}, open.map(entry)) : make("p", { class: "hint" }, done.length ? "Everything is done." : "Nobody has said anything yet. Everybody who can open this dashboard can read what is written here."),
        done.length ? make("button", { type: "button", class: "more", "aria-expanded": String(showDone), onclick: () => { showDone = !showDone; draw(); } }, showDone ? "Hide what is done" : `${done.length} done`) : null, showDone ? make("ul", {}, done.map(entry)) : null),
      make("form", { onsubmit: say }, name === null ? make("input", { type: "text", maxlength: 60, "aria-label": "Your name", placeholder: "Your name", value: called, oninput: event => { called = event.target.value; } }) : null,
        titles.length ? make("select", { "aria-label": "What it is about", onchange: event => { about = event.target.value; } }, make("option", { value: "" }, "About the whole dashboard"), titles.map(title => make("option", { value: title, selected: title === about }, title))) : null, box,
        problem ? make("p", { class: "problem", role: "alert" }, problem) : null, make("button", { class: "button main" }, "Say it")));
    if (at >= 0) panel.querySelectorAll("button, select, input, textarea")[at]?.focus({ preventScroll: true });
  }

  function hide() { panel.hidden = true; }
  async function show(id) {
    if (id !== dashboard) { dashboard = id; comments = []; draft = about = problem = ""; }
    panel.hidden = false;
    draw();
    await act(null);
  }

  return { panel, show, hide, isOpen: () => !panel.hidden, about: list => { titles = [...new Set(list)].slice(0, 60); if (!panel.hidden) draw(); } };
}
