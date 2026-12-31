"use strict";
/* exported createWorksheets */
// The worksheets for SQL: the tables on the left, the question on top, the answer below it.

const SQL_WORDS = ("select from where group by order having limit offset join left right full inner outer cross on using as and or not in is null like ilike between case when then else end distinct union all "
  + "intersect except with recursive over partition rows range unbounded preceding following current row asc desc nulls first last exists any qualify values describe summarize show tables explain pivot unpivot "
  + "create replace table view date timestamp interval true false filter within exclude rename try_cast cast sample lateral").split(" ");
const SQL_FUNCTIONS = ("count sum avg min max median mode stddev round ceil floor abs coalesce nullif iff nvl concat upper lower trim substring replace length left right split_part regexp_matches regexp_replace contains starts_with "
  + "year quarter month week day dayname monthname date_trunc date_diff datediff dateadd current_date row_number rank dense_rank lag lead first_value last_value ntile percent_rank string_agg listagg try_to_number to_date greatest least").split(" ");

// The pieces of a query, so that they can get their colors: [kind, text]
function sqlPieces(text) {
  const words = new Set(SQL_WORDS), functions = new Set(SQL_FUNCTIONS), found = [];
  const pattern = /(--[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|('(?:[^']|'')*(?:'|$))|("(?:[^"]|"")*(?:"|$))|(\b\d+(?:\.\d+)?\b)|([\p{L}_][\p{L}\p{N}_]*)|(\s+|[^\s\p{L}\p{N}_'"]+|.)/gu;
  for (const [all, comment, string, name, digits, word] of text.matchAll(pattern)) {
    const lower = word?.toLowerCase();
    found.push([comment ? "comment" : string ? "string" : name ? "name" : digits ? "number" : word ? words.has(lower) ? "word" : functions.has(lower) ? "function" : "name" : "", all]);
  }
  return found;
}

// The question that the cursor is in, when a worksheet has several of them with ";" in between.
function questionAt(text, at) {
  let start = 0, position = 0, found = null;
  const take = end => { if (found === null && text.slice(start, end).trim() && (at <= end)) found = [start, end]; };
  for (const [kind, piece] of sqlPieces(text)) {
    if (kind === "" && piece.includes(";")) {
      for (const mark of piece) { if (mark === ";") { take(position); start = position + 1; } position += mark.length; }
    } else position += piece.length;
  }
  take(text.length);
  if (found === null) { const before = text.slice(0, start).replace(/[;\s]+$/, ""); return before && at > before.length ? questionAt(before, before.length) : [0, text.length]; }
  return found;
}

function createWorksheets({ h, icon, button, link, select, call, attempt, tell, trouble, choose, go, app, refresh, when, amount, number, toFrame, field, shown }) {
  const page = selector => document.querySelector(selector);
  const LINE = 22;
  let store = null, tables = null, about = null, sheet = null, view = "tables", search = "";
  const opened = new Set(), columns = new Map(), answers = new Map();
  let saving = 0;

  const isShown = () => shown()?.startsWith("sql|") && page(".bench");
  const answer = () => answers.get(sheet?.id) ?? null;
  const set = (changes, of = sheet) => answers.set(of.id, { ...answers.get(of.id), ...changes });

  // ---------------------------------------------------------------- the page

  async function draw(id) {
    if (!store) page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "SQL")))));
    store ??= await call("/api/sql");
    if (!store.worksheets.length) store.worksheets.push(await call("/api/sql/sheet", {}));
    sheet = store.worksheets.find(s => s.id === id) ?? store.worksheets.find(s => s.id === last()) ?? store.worksheets[store.worksheets.length - 1];
    if (!shown()?.startsWith("sql|")) return;
    if (about !== (sheet.on ?? "")) { about = sheet.on ?? ""; tables = null; search = ""; opened.clear(); columns.clear(); }
    try { localStorage.setItem("worksheet", sheet.id); } catch { /* then the newest one is opened next time */ }
    page("main").replaceChildren(h("div", { class: "bench" }, h("aside", { class: "shelf", "aria-label": "Tables and earlier queries" }), h("section", { class: "desk" }, tabs(), editor(), h("div", { class: "outcome" }))));
    drawShelf();
    drawOutcome();
    page(".code textarea").focus({ preventScroll: true });
    if (sheet.on) seeDatabase(sheet.on); else seeFiles();
  }
  const last = () => { try { return localStorage.getItem("worksheet"); } catch { return null; } };

  function tabs() {
    const box = h("div", { class: "sheets", role: "group", "aria-label": "Worksheets" }, store.worksheets.map(s => {
      const active = s.id === sheet.id;
      const name = h("button", { type: "button", class: "name", "aria-pressed": String(active), title: active ? "Click again to rename it" : null, onclick: () => active ? rename() : go("sql", s.id) }, s.name);
      return h("div", { class: active ? "tab on" : "tab" }, name, active ? h("button", { type: "button", class: "iconly", "aria-label": `Remove ${s.name}`, title: "Remove it", onclick: remove }, icon("close")) : null);
    }), h("button", { type: "button", class: "iconly", "aria-label": "New worksheet", title: "New worksheet", onclick: attempt(async () => { const made = await call("/api/sql/sheet", { on: sheet.on }); store.worksheets.push(made); go("sql", made.id); }) }, icon("plus")));
    return box;
  }

  function rename() {
    const box = h("input", { type: "text", maxlength: 60, "aria-label": "Name of the worksheet", value: sheet.name });
    const done = attempt(async () => { if (!box.isConnected) return; const name = box.value.trim(); box.onblur = null; if (name && name !== sheet.name) Object.assign(sheet, await call("/api/sql/sheet", { id: sheet.id, name })); page(".sheets").replaceWith(tabs()); });
    box.addEventListener("blur", done);
    box.addEventListener("keydown", event => { if (event.key === "Enter") box.blur(); if (event.key === "Escape") { box.value = sheet.name; box.blur(); } });
    page(".tab.on .name").replaceWith(box);
    box.focus();
    box.select();
  }

  const remove = attempt(async () => {
    const { removed } = await call("/api/sql/sheet/remove", { id: sheet.id });
    store = null;
    go("sql");
    tell(`${removed.name} is removed.`, "Undo", attempt(async () => { await call("/api/sql/sheet/back", removed); store = null; go("sql", removed.id); }));
  });

  // ---------------------------------------------------------------- the editor

  function editor() {
    const lines = h("pre", { class: "lines", "aria-hidden": "true" }), colors = h("pre", { class: "colors", "aria-hidden": "true" });
    const box = h("textarea", { spellcheck: "false", autocapitalize: "off", autocomplete: "off", wrap: "off", "aria-label": "Your question in SQL. Control and Enter runs it. After Escape, Tab leaves this field.", value: sheet.query, oninput: () => { wrote(); suggest(); }, onkeydown: pressed, onblur: () => setTimeout(close, 150), onclick: close });
    const wrote = () => { paint(); sheet.query = box.value; clearTimeout(saving); const { id, query } = sheet; saving = setTimeout(() => call("/api/sql/sheet", { id, query }).catch(() => {}), 700); };
    const paint = () => {
      const count = box.value.split("\n").length;
      lines.textContent = Array.from({ length: count }, (_, i) => i + 1).join("\n");
      colors.replaceChildren(...sqlPieces(box.value).map(([kind, text]) => kind && kind !== "name" ? h("span", { class: kind }, text) : text), "\n");
    };
    editor.wrote = wrote;
    paint();
    const places = [["", "The files in this folder"], ...app.connections.filter(c => !app.engines[c.engine].program).map(c => [c.id, `${c.name} (${app.engines[c.engine].name})`])];
    if (sheet.on && !app.connections.some(c => c.id === sheet.on)) places.push([sheet.on, "A database that isn't connected any more"]);
    return h("div", { class: "asker" }, h("div", { class: "code" }, lines, h("div", { class: "field-of-code" }, colors, box)),
      h("div", { class: "bar" }, button("Run", run, "main", "run"), h("kbd", {}, "Ctrl Enter"), h("span", { class: "gap" }),
        h("label", { class: "on" }, h("span", {}, "Ask"), select("", places, sheet.on ?? "", attempt(async on => { Object.assign(sheet, await call("/api/sql/sheet", { id: sheet.id, on: on || null })); await draw(sheet.id); })))));
  }

  const put = (text, from, to) => { const box = page(".code textarea"); box.focus(); box.setSelectionRange(from, to); if (!document.execCommand("insertText", false, text)) { box.setRangeText(text, from, to, "end"); editor.wrote(); } };

  // ---------------------------------------------------------------- suggestions while writing

  let offer = null, leaving = false;
  function close() { page(".offer")?.remove(); offer = null; }

  function suggest() {
    const box = page(".code textarea"), at = box.selectionStart, before = box.value.slice(0, at), [, owner, start] = /(?:([\p{L}_][\p{L}\p{N}_]*|"[^"]+")\.)?([\p{L}\p{N}_]*)$/u.exec(before);
    close();
    const kind = sqlPieces(before).at(-1)?.[0];
    if (kind === "comment" || kind === "string" && !/'$/.test(before) || !owner && start.length < 2 || /^\d/.test(start)) return;
    const wanted = start.toLowerCase(), names = mentioned(box.value);
    const alias = owner && new RegExp(`\\b(\\w+)(?:\\s+as)?\\s+${owner}\\b`, "i").exec(box.value)?.[1];
    const from = owner ? names.filter(name => [owner, alias].some(o => o?.toLowerCase() === name.toLowerCase())) : names;
    const found = from.flatMap(name => (columns.get(name)?.columns ?? []).map(c => ({ text: written(c.name), sign: c.kind, rank: 0 })));
    if (!owner) found.push(...(tables ?? []).map(t => ({ text: t.name, sign: "table", rank: 1 })), ...SQL_WORDS.map(text => ({ text, sign: "", rank: 3 })), ...SQL_FUNCTIONS.map(text => ({ text: `${text}(`, sign: "function", rank: 2 })));
    const once = new Set(), hits = found.filter(f => { const text = f.text.replace(/^"/, "").toLowerCase(); if (once.has(f.text) || !text.includes(wanted) || text === wanted) return false; once.add(f.text); f.early = text.startsWith(wanted) ? 0 : 1; return true; })
      .sort((a, b) => a.early - b.early || a.rank - b.rank || a.text.length - b.text.length).slice(0, 8);
    if (!hits.length || !owner && hits.every(f => f.early)) return;
    offer = { hits, chosen: 0, from: at - start.length, to: at };
    const above = before.split("\n"), across = above.at(-1).length - start.length, list = h("ul", { class: "offer", role: "listbox" }, hits.map((f, i) => h("li", { role: "option", "aria-selected": String(i === 0), onmousedown: event => { event.preventDefault(); take(i); } }, h("span", {}, f.text), h("small", {}, f.sign))));
    const { left, top } = box.getBoundingClientRect(), down = top + above.length * LINE + 4, high = hits.length * 30 + 12;
    list.style.setProperty("top", `${down + high > innerHeight ? down - LINE - high - 8 : down}px`);
    list.style.setProperty("left", `${Math.min(left + 4 + across * widthOf(box), innerWidth - 260)}px`);
    document.body.append(list);
  }

  function widthOf(box) {
    const ruler = widthOf.ruler ??= document.createElement("canvas").getContext("2d");
    ruler.font = getComputedStyle(box).font;
    return ruler.measureText("0").width;
  }

  function take(index) {
    const { hits, from, to } = offer;
    close();
    put(hits[index].text, from, to);
    close();
  }

  function pressed(event) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); close(); return run(); }
    if (offer) {
      const move = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (move) { event.preventDefault(); offer.chosen = (offer.chosen + move + offer.hits.length) % offer.hits.length; page(".offer").childNodes.forEach((item, i) => item.setAttribute("aria-selected", String(i === offer.chosen))); return; }
      if (event.key === "Tab" || event.key === "Enter") { event.preventDefault(); return take(offer.chosen); }
      if (event.key === "Escape") { event.preventDefault(); return close(); }
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) close();
    }
    const box = event.target, { selectionStart: from, selectionEnd: to, value } = box;
    if (event.key === "Escape") leaving = true;
    else if (event.key === "Tab" && !leaving && !event.shiftKey) { event.preventDefault(); put("  ", from, to); } else if (event.key !== "Tab") leaving = false;
    if (event.key === "Enter") { const indent = /^\s*/.exec(value.slice(value.lastIndexOf("\n", from - 1) + 1, from))[0]; if (indent) { event.preventDefault(); put(`\n${indent}`, from, to); } }
    if (event.key === "/" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      const start = value.lastIndexOf("\n", from - 1) + 1, next = value.indexOf("\n", to), end = next < 0 ? value.length : next, lines = value.slice(start, end).split("\n"), all = lines.every(line => /^\s*--/.test(line) || !line.trim());
      put(lines.map(line => all ? line.replace(/^(\s*)-- ?/, "$1") : line.trim() ? `-- ${line}` : line).join("\n"), start, end);
    }
  }

  // ---------------------------------------------------------------- the tables

  const written = name => /^[\p{L}_][\p{L}\p{N}_]*$/u.test(name) && !SQL_WORDS.includes(name.toLowerCase()) ? name : `"${name.replaceAll('"', '""')}"`;
  const mentioned = text => { const words = new Set(sqlPieces(text).filter(([kind]) => ["name", "word", "function"].includes(kind)).map(([, word]) => word.replace(/^"|"$/g, "").toLowerCase())); return (tables ?? []).filter(t => words.has(t.name.toLowerCase()) || words.has(t.short?.toLowerCase())).map(t => t.name); };

  async function seeFiles() {
    ({ tables } = await call("/api/sql/tables", {}));
    if (!isShown()) return;
    drawShelf();
    drawOutcome();
    for (const name of mentioned(sheet.query)) learn(name);
    if (tables.length && !sheet.query.trim()) { await learn(tables[0].name); if (isShown() && !answer()) drawOutcome(); }
  }

  async function seeDatabase(on) {
    drawShelf();
    try {
      const { tables: found } = await call("/api/source/look", { source: { kind: "database", connection: on } });
      if (sheet.on !== on) return;
      tables = found.map(t => ({ name: [t.schema, t.name].filter(Boolean).join(".").split(".").map(written).join("."), short: t.name, schema: t.schema, table: t.name, on, note: t.is_view ? "view" : "" }));
    } catch (e) { tables = []; if (e.message) tell(e.message); }
    if (isShown()) { drawShelf(); drawOutcome(); }
  }

  // The columns of a table. For a file this also reads it, so that the first question is quick.
  async function learn(name) {
    if (columns.has(name)) return;
    const table = tables.find(t => t.name === name);
    try {
      const found = table.on ? (await call("/api/source/look", { source: { kind: "database", connection: table.on, schema: table.schema, table: table.table } })).tables[0] : await call("/api/sql/columns", { table: name });
      columns.set(name, table.on ? { columns: found.columns.map(c => ({ name: c, kind: "" })) } : found);
    } catch (e) { columns.set(name, { columns: [], trouble: e.message }); }
    if (isShown() && opened.has(name)) drawShelf();
  }

  function drawShelf() {
    const box = page(".shelf");
    if (!box) return;
    const { scrollTop } = box, tab = (name, label) => h("button", { type: "button", "aria-pressed": String(view === name), onclick: () => { view = name; drawShelf(); } }, label);
    box.replaceChildren(h("div", { class: "switcher", role: "group", "aria-label": "What to show" }, tab("tables", "Tables"), tab("history", "History")), ...(view === "tables" ? tableShelf() : historyShelf()));
    box.scrollTop = scrollTop;
  }

  function tableShelf() {
    if (!tables) return [h("p", { class: "hint" }, "Looking at the tables")];
    const hits = tables.filter(t => t.name.toLowerCase().includes(search.toLowerCase())), most = 150;
    return [
      tables.length > 12 ? h("input", { type: "text", spellcheck: "false", "aria-label": "Find a table", placeholder: `Find one of ${amount(tables.length, "table")}`, value: search, oninput: event => { search = event.target.value; drawShelf(); const again = page(".shelf input"); again.focus(); again.setSelectionRange(search.length, search.length); } }) : null,
      tables.length ? null : h("p", { class: "hint" }, sheet.on ? "This user can't see any table there." : "Every file you add is a table here."),
      ...hits.slice(0, most).map(t => {
        const open = opened.has(t.name), known = columns.get(t.name);
        return h("div", { class: "table" }, h("button", { type: "button", class: "line", "aria-expanded": String(open), title: t.file ?? t.name, onclick: () => { if (open) opened.delete(t.name); else { opened.add(t.name); learn(t.name); } drawShelf(); } }, icon("next"), h("b", {}, t.name)),
          h("button", { type: "button", class: "iconly", "aria-label": `Look at ${t.name}`, title: "Look at it", onclick: () => ask(`select * from ${t.name} limit 100`) }, icon("look")),
          open ? h("ul", {}, known ? known.trouble ? h("li", { class: "hint" }, known.trouble) : known.columns.map(c => h("li", {}, h("button", { type: "button", title: "Put it into the question", onclick: () => insert(written(c.name)) }, h("span", {}, c.name), h("small", {}, c.kind)))) : h("li", { class: "hint" }, "Looking at its columns")) : null);
      }), hits.length > most ? h("p", { class: "hint" }, `${number(hits.length - most)} more. Type part of the name to find them.`) : null].filter(Boolean);
  }

  function historyShelf() {
    const list = store.history;
    if (!list.length) return [h("p", { class: "hint" }, "Every question you run is kept here.")];
    return list.map(entry => h("button", { type: "button", class: `past${entry.problem ? " failed" : ""}`, title: entry.query.slice(0, 600), onclick: () => ask(entry.query, false) }, h("code", {}, entry.query.replace(/\s+/g, " ").slice(0, 140)),
      h("small", {}, `${when(entry.when)}, ${entry.problem ? "didn't work" : amount(entry.rows, "row")}`)));
  }

  function insert(text) { const box = page(".code textarea"), { selectionStart: from, selectionEnd: to, value } = box; put((from && /[\p{L}\p{N}_"]$/u.test(value.slice(0, from)) ? ", " : "") + text, from, to); close(); }

  // Puts a question below what is there already, so that nothing gets lost, and runs it.
  function ask(query, andRun = true) {
    const box = page(".code textarea"), text = box.value.replace(/[;\s]+$/, ""), prefix = text ? `${text};\n\n` : "", known = text.indexOf(query);
    if (known >= 0) box.setSelectionRange(known + query.length, known + query.length);
    else { put(prefix + query, 0, box.value.length); const end = box.value.length; box.setSelectionRange(end, end); }
    close();
    box.focus();
    if (andRun) run();
  }

  // ---------------------------------------------------------------- running it

  async function run() {
    const box = page(".code textarea"), mine = sheet, id = crypto.randomUUID();
    if (answer()?.busy) return;
    const [from, to] = box.selectionStart !== box.selectionEnd ? [box.selectionStart, box.selectionEnd] : questionAt(box.value, box.selectionStart), query = box.value.slice(from, to).trim();
    answers.set(mine.id, { busy: { id, started: Date.now() }, query, line: box.value.slice(0, from + (box.value.slice(from, to).length - box.value.slice(from, to).trimStart().length)).split("\n").length });
    drawOutcome();
    let result;
    try { result = await call("/api/sql/run", { sheet: mine.id, on: mine.on, query, run: id }); } catch (e) { if (!e.message) throw e; result = e.message === "Stopped." ? null : { trouble: e.message }; }
    const { line } = answers.get(mine.id) ?? {};
    if (result) answers.set(mine.id, { ...result, query, line }); else answers.delete(mine.id);
    store.history = (await call("/api/sql")).history;
    if (result?.saved) { await refresh(); tell(`The answer is a file now: ${result.saved}`, "Show", () => go("file", result.saved)); if (!mine.on) ({ tables } = await call("/api/sql/tables", {})); }
    if (sheet === mine && isShown()) { drawOutcome(); drawShelf(); } else if (result && !result.trouble) tell(`${mine.name} has an answer.`, "Show", () => go("sql", mine.id));
  }

  // ---------------------------------------------------------------- the answer

  function drawOutcome() {
    const box = page(".outcome"), now = answer();
    if (!box) return;
    if (!now) return box.replaceChildren(examples());
    if (now.busy) {
      const clock = h("span", {}, "Just started"), timer = setInterval(() => { if (!clock.isConnected) return clearInterval(timer); clock.textContent = amount(Math.round((Date.now() - now.busy.started) / 1000), "second"); }, 1000);
      return box.replaceChildren(h("div", { class: "panel busy", role: "status" }, h("h2", {}, "Working on it"), h("div", { class: "track" }), h("div", {}, clock, link("Stop", attempt(() => call("/api/stop", { run: now.busy.id }))))));
    }
    if (now.trouble) {
      const inside = /^Line (\d+): /.exec(now.trouble), text = inside && now.line > 1 ? now.trouble.replace(inside[0], `Line ${Number(inside[1]) + now.line - 1}: `) : now.trouble;
      return box.replaceChildren(trouble(text));
    }
    const tab = (name, text, sign) => h("button", { type: "button", "aria-pressed": String((now.view ?? "table") === name), onclick: () => { set({ view: name }); drawOutcome(); } }, icon(sign), text);
    const top = h("div", { class: "views" }, h("div", { class: "switcher", role: "group", "aria-label": "Show the answer as" }, tab("table", "Table", "sheet"), tab("chart", "Chart", "analyze")), h("span", { class: "gap" }));
    if (now.view === "chart") return box.replaceChildren(top, ...chartOf(now, top));
    box.replaceChildren(top, h("div", { class: `results${now.facts ? " with-facts" : ""}` }, h("section", { class: "sheet", "aria-label": "The answer" }, ...paper(now)), now.facts ? factsPanel(now) : null));
  }

  // ---------------------------------------------------------------- the answer as a chart

  function chartOf(now, top) {
    if (!now.row_count) return [h("p", { class: "hint" }, "There is nothing to draw, because the answer has no rows.")];
    const mine = sheet;
    if (!now.chart) {
      call("/api/sql/chart", { sheet: mine.id, on: mine.on }).then(chart => { set({ chart }, mine); if (sheet === mine && isShown()) drawOutcome(); }, e => { set({ view: "table" }, mine); if (sheet === mine && isShown()) drawOutcome(); if (e.message) tell(e.message); });
      return [h("p", { class: "hint", role: "status" }, "Drawing the answer")];
    }
    top.append(button("Change the chart", () => toFrame({ pandexai: "edit" }), "quiet", "edit"), button("Put it on a dashboard", () => pin(now), "", "dashboard"));
    return [now.pinning ? pinForm(now) : null, h("iframe", { class: "drawn", title: "The answer as a chart", sandbox: "allow-scripts allow-modals allow-downloads", src: `/chart/${now.chart.id}` })].filter(Boolean);
  }

  const pin = () => { set({ pinning: true }); drawOutcome(); page(".pinning select")?.focus(); };

  function pinForm(now) {
    const which = select("", [["", "A new dashboard"], ...app.dashboards.map(d => [d.id, d.title])], "", () => {}), name = h("input", { type: "text", maxlength: 80, value: /^Worksheet \d+$/.test(sheet.name) ? "Answer" : sheet.name });
    const add = attempt(async event => {
      event.preventDefault();
      const send = replace => call("/api/sql/dashboard", { sheet: sheet.id, on: sheet.on, query: now.query, chart: now.chart.chart, name: name.value, dashboard: which.value || null, replace });
      const adding = page(".pinning .main");
      adding.disabled = true;
      try {
        let result = await send(false);
        if (result.exists) {
          if (!await choose(`${result.id} is already here`, "It holds the answer to another question. If you replace it, everything that uses it shows the new one.", [[true, "Replace it", "main"], [null, "Cancel", "quiet"]])) return;
          result = await send(true);
        }
        set({ pinning: false });
        await refresh();
        go("dashboard", result.dashboard);
      } finally { adding.disabled = false; }
    });
    return h("form", { class: "panel pinning", onsubmit: add }, field("Which dashboard", which), field("Name for these numbers", name, "The answer is kept as a file with this name. It is made again when your files change."),
      h("div", { class: "ways" }, h("button", { class: "button main" }, "Add the chart"), button("Cancel", () => { set({ pinning: false }); drawOutcome(); })));
  }

  // The page of the chart says when it was changed there.
  function message(data) { if (data.pandexai === "chart" && answer()?.chart) set({ chart: { ...answer().chart, chart: data.text } }); }

  function paper({ columns: heads, rows, row_count: count, seconds, notes, limited_to: limit, sorted, facts, query }) {
    const right = heads.map(c => c.kind === "number");
    const head = (c, i) => h("th", { scope: "col", class: right[i] ? "right" : null, "aria-sort": sorted?.name === c.name ? sorted.down ? "descending" : "ascending" : null },
      h("button", { type: "button", "aria-pressed": String(facts?.name === c.name), title: "Look at this column", onclick: () => facts?.name === c.name ? (set({ facts: null }), drawOutcome()) : inspect(c.name) }, h("span", {}, c.name), h("small", {}, c.kind)));
    const body = h("tbody", {}, rows.map((row, r) => line(row, r, right)));
    const box = h("div", { class: "scroll data", tabindex: 0, role: "region", "aria-label": "Rows of the answer", onscroll: () => { if (box.scrollTop + box.clientHeight > box.scrollHeight - 400) more(body, right); } }, h("table", {}, h("thead", {}, h("tr", {}, h("th", { class: "row", scope: "col" }, h("span", { hidden: true }, "Row")), heads.map(head))), body));
    const time = seconds < 0.005 ? "less than 0.01 seconds" : `${seconds.toLocaleString(undefined, { maximumFractionDigits: 2 })} seconds`;
    return [
      notes?.length ? h("div", { class: "notes" }, notes.map(text => h("div", { class: "note warn" }, icon("warn"), h("div", {}, h("p", {}, text))))) : null,
      box,
      h("div", { class: "under" }, h("span", {}, `${limit ? `The first ${number(limit)} rows` : amount(count, "row")}, ${amount(heads.length, "column")}, in ${time}`), saver(query)),
    ].filter(Boolean);
  }

  const line = (row, r, right) => h("tr", {}, h("th", { class: "row", scope: "row" }, number(r + 1)), row.map((value, i) => value === null ? h("td", { class: right[i] ? "right blank" : "blank" }, "blank")
    : h("td", { class: right[i] ? "right" : null, title: String(value).length > 40 ? String(value) : null }, value === true ? "yes" : value === false ? "no" : String(value))));

  let loading = false;
  async function more(body, right) {
    const now = answer();
    if (loading || !now?.rows || now.rows.length >= Math.min(now.row_count, 5000)) return;
    loading = true;
    try {
      const { rows } = await call("/api/sql/rows", { sheet: sheet.id, on: sheet.on, first: now.rows.length });
      body.append(...rows.map((row, i) => line(row, now.rows.length + i, right)));
      now.rows.push(...rows);
    } catch (e) { if (!e.message) throw e; } finally { loading = false; }
  }

  function saver(query) {
    const box = h("span", { class: "saver" });
    const closed = () => box.replaceChildren(button("Save as a file", open, "", "sheet"));
    const open = () => {
      const name = h("input", { type: "text", maxlength: 80, "aria-label": "Name of the file", value: /^Worksheet \d+$/.test(sheet.name) ? "Answer" : sheet.name });
      const every = sheet.on ? select("Fetch it again", [[0, "Only when I ask"], [15, "Every 15 minutes"], [60, "Every hour"], [1440, "Every day"]], 0, () => {}) : null;
      const save = attempt(async event => {
        event.preventDefault();
        const send = replace => call("/api/sql/save", { query, on: sheet.on, name: name.value, replace, every: every ? Number(every.value) : 0 });
        let result = await send(false);
        if (result.exists) {
          if (!await choose(`${result.id} is already here`, "It holds the answer to another question. If you replace it, everything that uses it shows the new one.", [[true, "Replace it", "main"], [null, "Cancel", "quiet"]])) return;
          result = await send(true);
        }
        await refresh();
        go("file", result.id);
      });
      box.replaceChildren(h("form", { onsubmit: save }, name, every, h("button", { class: "button main" }, "Save"), h("button", { type: "button", class: "iconly", "aria-label": "Don't save it", onclick: closed }, icon("close"))));
      name.select();
    };
    closed();
    return box;
  }

  // ---------------------------------------------------------------- one column of the answer

  const inspect = attempt(async name => {
    const mine = sheet, facts = await call("/api/sql/column", { sheet: mine.id, on: mine.on, column: name });
    if (sheet !== mine || !answer()?.rows) return;
    set({ facts: { ...facts, name } });
    keepPlace(drawOutcome);
  });
  function keepPlace(action) { const { scrollLeft = 0, scrollTop = 0 } = page(".results .data") ?? {}; action(); Object.assign(page(".results .data") ?? {}, { scrollLeft, scrollTop }); }

  const sort = attempt(async (name, down) => {
    const { rows } = await call("/api/sql/rows", { sheet: sheet.id, on: sheet.on, sort: name, descending: down });
    set({ rows, sorted: { name, down } });
    drawOutcome();
  });

  function factsPanel({ facts, sorted, row_count: count }) {
    const exact = value => typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: Math.abs(value) < 1 ? 4 : 2 }) : value, top = Math.max(...(facts.spread ?? facts.common ?? []).map(b => b.count), 1);
    const way = (label, down) => h("button", { type: "button", class: "button", "aria-pressed": String(sorted?.name === facts.name && sorted.down === down), onclick: () => sort(facts.name, down) }, label);
    const bar = (part, title = null) => { const box = h("i", { title }); box.style.setProperty("--part", part); return box; };
    const entries = [["Filled in", `${number(facts.filled)} of ${number(count)}`], ["Different", number(facts.different)], ...(facts.kind === "number" ? [["Total", facts.total], ["Average", facts.average], ["Middle", facts.middle]] : []), [facts.kind === "number" ? "Lowest" : "First", facts.lowest], [facts.kind === "number" ? "Highest" : "Last", facts.highest]].filter(([, value]) => value !== undefined && value !== null);
    const words = facts.kind === "text" || facts.kind === "yes or no" ? ["A to Z", "Z to A"] : facts.kind === "number" ? ["Lowest first", "Highest first"] : ["Oldest first", "Newest first"];
    return h("aside", { class: "facts", "aria-label": `About ${facts.name}` }, h("header", {}, h("h2", {}, facts.name), h("button", { type: "button", class: "iconly", "aria-label": "Close", onclick: () => { set({ facts: null }); keepPlace(drawOutcome); } }, icon("close"))),
      facts.spread ? h("figure", {}, h("div", { class: "spread", role: "img", "aria-label": "How the values are spread" }, facts.spread.map(b => bar(b.count / top, `${exact(b.from)} to ${exact(b.to)}: ${amount(b.count, "row")}`))), h("figcaption", {}, h("span", {}, exact(facts.lowest)), h("span", {}, exact(facts.highest)))) : null,
      facts.common && facts.different === facts.filled && facts.filled > 1 ? h("p", { class: "hint" }, "Every value appears only once.") : facts.common ? h("ol", { class: "common" }, facts.common.map(c => h("li", {}, h("span", {}, c.value === "True" ? "yes" : c.value === "False" ? "no" : c.value || "(empty)"), h("small", {}, number(c.count)), bar(c.count / top)))) : null,
      h("dl", {}, entries.map(([name, value]) => [h("dt", {}, name), h("dd", {}, exact(value))])), h("div", { class: "ways" }, way(words[0], false), way(words[1], true)));
  }

  // Before the first question: a few that fit the files, for people who don't know SQL by heart.
  function examples() {
    if (!tables) return h("div", { class: "hello" }, h("p", { class: "hint" }, "Getting ready. The first time, a small addition is downloaded for this."));
    if (!tables.length) return h("div", { class: "hello" }, h("h2", {}, "There is nothing to ask yet"), h("p", {}, "Every file in your folder is a table here."), button("Add data", () => go("add"), "main", "plus"));
    const t = tables[0], known = columns.get(t.name)?.columns ?? [], text = known.find(c => c.kind === "text" && !/id$/i.test(c.name)), figure = known.find(c => c.kind === "number" && !/id$/i.test(c.name)), date = known.find(c => c.kind === "date");
    const limit = sheet.on && app.connections.find(c => c.id === sheet.on)?.engine === "sqlserver" ? [`select top 100 * from ${t.name}`] : [`select * from ${t.name} limit 100`];
    const list = [["Look at a table", limit[0]]];
    if (text && figure) list.push([`Total ${figure.name} for each ${text.name}`, `select ${written(text.name)}, sum(${written(figure.name)}) as total\nfrom ${t.name}\ngroup by ${written(text.name)}\norder by total desc`]);
    if (date) list.push(["Rows per month", `select date_trunc('month', ${written(date.name)}) as month, count(*) as number_of_rows\nfrom ${t.name}\ngroup by month\norder by month`]);
    return h("div", { class: "hello" }, h("h2", {}, "Try one of these"), h("div", { class: "tries" }, list.map(([title, query]) => h("button", { type: "button", onclick: () => ask(query) }, h("b", {}, title), h("code", {}, query)))));
  }

  return { draw, message, open: attempt(async (query, on = null) => { const made = await call("/api/sql/sheet", { query, on }); if (store) store.worksheets.push(made); go("sql", made.id); }) };
}
