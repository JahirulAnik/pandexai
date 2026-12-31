"use strict";
/* exported createVersions */
// Older versions of a file: what it looked like, what has changed since, and the way back. And next to that,
// what the columns of a file mean, written down for everybody who works with it.

function createVersions({ h, icon, button, link, call, attempt, tell, choose, go, app, refresh, when, amount, label, paper, reports, openFile, shown }) {
  const page = selector => document.querySelector(selector);
  const size = bytes => bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3)).toLocaleString()} KB` : `${(bytes / 1e6).toLocaleString(undefined, { maximumFractionDigits: 1 })} MB`;
  const bones = () => h("p", { class: "getting" }, "Getting the table");
  let chosen = null, store = null;

  const isShown = file => shown() === `versions|${file}`;

  async function draw(file) {
    if (!file) return drawLost();
    store = await call("/api/versions", { file });
    if (!isShown(file)) return;
    const { versions } = store, older = versions.filter(v => !v.is_now);
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, store.exists ? label(file) : file), h("p", {}, store.exists ? "How this file was before. PandexAI keeps a copy whenever it changes, also if you change it in Excel." : "This file isn't in your folder any more, but there are copies of it.")),
      h("div", { class: "actions" }, store.exists ? button("Back to the file", () => go("file", file), "quiet", "back") : null, link("Removed files", () => go("versions")))),
    store.too_big ? h("div", { class: "note warn" }, icon("warn"), h("p", {}, "This file is bigger than 300 MB. PandexAI doesn't keep copies of it, because they would soon fill your disk.")) : null,
    !versions.length || store.exists && !older.length ? h("div", { class: "nothing column wide" }, h("p", {}, "There is only the version of now. As soon as the file changes, you find the one before here."))
      : h("div", { class: "work" }, h("section", { class: "sheet then", "aria-label": "The first rows of this version" }, bones()), h("aside", { class: "tools" }))));
    if (!page(".then")) return;
    chosen = older.find(v => v.id === chosen)?.id ?? older[0]?.id;
    drawList(file);
    look(file);
  }

  const WHYS = { "brought back": "brought back" };
  function drawList(file) {
    const box = page(".tools"), version = store.versions.find(v => v.id === chosen);
    if (!box) return;
    box.replaceChildren(h("div", { class: "panel" }, h("h2", {}, "Versions"), h("ul", { class: "times" }, store.versions.map(v => h("li", {}, h("button", { type: "button", "aria-pressed": String(v.id === chosen), disabled: v.is_now, onclick: () => { chosen = v.id; drawList(file); look(file); } }, h("b", {}, when(v.when).replace(/^./, c => c.toUpperCase())), h("small", {}, [size(v.size), v.is_now ? "this is the one of now" : null, WHYS[v.why]].filter(Boolean).join(", ")))))),
      version && !version.is_now ? h("div", { class: "steps" }, store.exists ? button("See what has changed since", compare(file), "main", "compare") : null, button(store.exists ? "Bring this one back" : "Bring it back", back(file), store.exists ? "" : "main", "refresh"), store.exists ? button("Save it as a file of its own", saveAs(file), "", "copy") : null) : null,
      store.exists ? h("p", { class: "hint" }, "If you bring one back, the version of now is kept too. So nothing gets lost.") : null));
  }

  async function look(file) {
    const box = page(".then"), id = chosen;
    if (!box || !id) return;
    box.classList.add("later");
    try {
      const data = await call("/api/versions/look", { file, id });
      if (chosen !== id || !isShown(file)) return;
      box.replaceChildren(...paper({ ...data, sheets: [] }, file));
    } catch (e) { if (!e.message) throw e; if (chosen === id) box.replaceChildren(h("div", { class: "report" }, h("h1", {}, "This version can't be shown"), h("p", { class: "detail" }, e.message))); }
    box.classList.remove("later");
  }

  const compare = file => attempt(async event => {
    const at = event.currentTarget;
    at.disabled = true;
    at.lastChild.textContent = "Comparing";
    try {
      const entry = await call("/api/versions/compare", { file, id: chosen });
      reports.set(entry.id, entry);
      go("report", entry.id);
    } finally { if (at.isConnected) { at.disabled = false; at.lastChild.textContent = "See what has changed since"; } }
  });
  const back = file => attempt(async () => {
    const { undo } = await call("/api/versions/back", { file, id: chosen });
    await refresh();
    if (store.exists) draw(file); else go("file", file);
    tell(`${file} is the older version again. Everything made from it follows.`, undo ? "Undo" : null, attempt(async () => { await call("/api/versions/back", { file, id: undo }); await refresh(); if (isShown(file)) draw(file); }));
  });
  const saveAs = file => attempt(async () => { const { id } = await call("/api/versions/save", { file, id: chosen }); await refresh(); tell("It is a file of its own now.", "Look at it", () => go("file", id)); });

  async function drawLost() {
    const { lost } = await call("/api/versions/lost", {});
    if (shown() !== "versions|") return;
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Removed files"), h("p", {}, "Files that were in your folder, and of which PandexAI still has a copy."))),
      lost.length ? h("div", { class: "rows column" }, lost.sort((a, b) => b.when - a.when).map(l => h("button", { type: "button", onclick: () => go("versions", l.file) }, h("div", {}, h("b", {}, l.file)), h("small", {}, `Last changed ${when(l.when)}`)))) : h("div", { class: "nothing column" }, h("p", {}, "No file is missing."))));
  }

  // ---------------------------------------------------------------- what the columns mean

  async function drawColumns(file) {
    const { columns } = await call("/api/columns", { file });
    if (shown() !== `columns|${file}`) return;
    const inputs = [], keep = (column, box) => attempt(async () => {
      if (box.value.trim() === column.meaning) return;
      const next = await call("/api/columns/keep", { file, column: column.name, meaning: box.value.trim() });
      column.meaning = next.columns.find(c => c.name === column.name).meaning;
      box.closest("tr").classList.toggle("told", Boolean(column.meaning));
    });
    const money = columns.find(c => c.kind === "number" && /amount|total|sales|revenue|price|cost|profit|value/i.test(c.name));
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, `Columns of ${label(file)}`), h("p", {}, "Write down what each one means. Your colleagues see it on the dashboards, and the AI understands your questions better.")), h("div", { class: "actions" }, button("Back to the file", () => go("file", file), "quiet", "back"))),
      h("section", { class: "sheet explaining" }, h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Column"), h("th", { scope: "col" }, "For example"), h("th", { scope: "col" }, "What it means"))),
        h("tbody", {}, columns.map(c => {
          const box = h("input", { type: "text", maxlength: 400, value: c.meaning, "aria-label": `What ${c.name} means`, placeholder: c.name === money?.name ? "In euros, with tax" : "", onkeydown: event => { if (event.key === "Enter") { event.preventDefault(); inputs[inputs.indexOf(box) + 1]?.focus(); } } });
          box.addEventListener("change", keep(c, box));
          inputs.push(box);
          return h("tr", { class: c.meaning ? "told" : null }, h("th", { scope: "row" }, c.name, h("small", {}, c.kind)), h("td", { class: "examples" }, c.examples.join(", ") || "blank"), h("td", {}, box));
        }))))),
      h("p", { class: "hint under-sheet" }, "It is kept in pandex-columns.txt in your folder, and counts for every file with a column of this name. If a column means something else in another file, write it down there.")));
  }

  return { draw, drawColumns };
}
