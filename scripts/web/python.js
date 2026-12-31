"use strict";
/* exported createPython */
// The Python pages: cells with code, each with what it puts out below it. The files and the variables are on the left.

const PY_WORDS = "False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield".split(" ");
const PY_FUNCTIONS = "load save show sql abs all any bool dict enumerate filter float format int isinstance len list map max min open print range repr reversed round set sorted str sum tuple type zip".split(" ");
const PY_AFTER = { // what is suggested after a point
  table: ("agg astype columns copy corr count describe drop drop_duplicates dropna dtypes fillna groupby head iloc info isna join loc max mean median melt merge min nlargest nsmallest nunique pivot_table plot query rename "
    + "reset_index resample round sample set_index shape sort_index sort_values std sum tail to_csv to_excel unique value_counts").split(" "),
  pd: "concat cut date_range DataFrame isna merge pivot_table qcut read_csv read_excel Series Timedelta Timestamp to_datetime to_numeric".split(" "),
  np: "abs arange array average exp log max mean median min nan percentile round sqrt std sum where".split(" "),
  plt: "axhline axvline bar barh figure hist legend pie plot scatter show subplots title xlabel xticks ylabel ylim yticks".split(" "),
  dt: "date day day_name hour month month_name quarter strftime to_period year".split(" "),
  str: "contains endswith extract len lower replace slice split startswith strip title upper".split(" "),
};

// The pieces of the code, so that they can get their colors: [kind, text]
function pythonPieces(text) {
  const words = new Set(PY_WORDS), functions = new Set(PY_FUNCTIONS), found = [];
  const pattern = /(#[^\n]*)|((?:[rbfu]{1,2})?(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\[\s\S]|[^"\\\n])*(?:"|$|(?=\n))|'(?:\\[\s\S]|[^'\\\n])*(?:'|$|(?=\n))))|(\b\d[\d_]*(?:\.\d+)?(?:e[+-]?\d+)?\b)|([\p{L}_][\p{L}\p{N}_]*)|(\s+|[^\s\p{L}\p{N}_'"#]+|.)/giu;
  for (const [all, comment, string, digits, word] of text.matchAll(pattern)) {
    const after = found.at(-1)?.[1].endsWith(".");
    found.push([comment ? "comment" : string ? "string" : digits ? "number" : word ? after ? "name" : words.has(word) ? "word" : functions.has(word) ? "function" : "name" : "", all]);
  }
  return found;
}

function createPython({ h, icon, button, link, call, attempt, tell, choose, go, app, refresh, when, amount, number, preview, usualFile, shown }) {
  const page = selector => document.querySelector(selector);
  const LINE = 22;
  let store = null, sheet = null, view = "files", saving = 0, running = null, queue = [], at = null;
  const opened = new Set(), columns = new Map();

  const isShown = () => shown()?.startsWith("python|") && page(".cells");
  const seen = cell => store.seen[sheet.id]?.[cell.id];
  const boxOf = id => page(`.cell[data-id="${id}"] textarea`);
  const fresh = (code = "") => ({ id: crypto.randomUUID(), code });
  const last = () => { try { return localStorage.getItem("python"); } catch { return null; } };

  // ---------------------------------------------------------------- the page

  async function draw(id) {
    if (!store) page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Python")))));
    store ??= await call("/api/python", {});
    if (!store.pages.length) store.pages.push(await call("/api/python/keep", {}));
    sheet = store.pages.find(p => p.id === id) ?? store.pages.find(p => p.id === last()) ?? store.pages.at(-1);
    if (!sheet.cells.length) sheet.cells.push(fresh());
    if (!shown()?.startsWith("python|")) return;
    try { localStorage.setItem("python", sheet.id); } catch { /* then the newest one is opened next time */ }
    page("main").replaceChildren(h("div", { class: "bench" }, h("aside", { class: "shelf", "aria-label": "Files and variables" }), h("section", { class: "desk pages" }, tabs(), h("div", { class: "cells" }))));
    drawShelf();
    drawCells();
    focus(sheet.cells[0].id);
  }

  function tabs() {
    return h("div", { class: "topline" }, h("div", { class: "sheets", role: "group", "aria-label": "Python pages" }, store.pages.map(p => {
      const active = p.id === sheet.id;
      return h("div", { class: active ? "tab on" : "tab" }, h("button", { type: "button", class: "name", "aria-pressed": String(active), title: active ? "Click again to rename it" : null, onclick: () => active ? rename() : go("python", p.id) }, p.name),
        active ? h("button", { type: "button", class: "iconly", "aria-label": `Remove ${p.name}`, title: "Remove it", onclick: remove }, icon("close")) : null);
    }), h("button", { type: "button", class: "iconly", "aria-label": "New page", title: "New page", onclick: attempt(async () => { const made = await call("/api/python/keep", {}); store.pages.push(made); go("python", made.id); }) }, icon("plus"))),
    h("div", { class: "ways" }, button("Run all", runAll, "", "run"), h("button", { type: "button", class: "iconly", "aria-label": "More for this page", title: "More", onclick: more }, icon("settings"))));
  }

  function rename() {
    const box = h("input", { type: "text", maxlength: 60, "aria-label": "Name of the page", value: sheet.name });
    const done = attempt(async () => { if (!box.isConnected) return; const name = box.value.trim(); box.onblur = null; if (name && name !== sheet.name) sheet.name = (await call("/api/python/keep", { id: sheet.id, name })).name; page(".topline").replaceWith(tabs()); });
    box.addEventListener("blur", done);
    box.addEventListener("keydown", event => { if (event.key === "Enter") box.blur(); if (event.key === "Escape") { box.value = sheet.name; box.blur(); } });
    page(".tab.on .name").replaceWith(box);
    box.focus();
    box.select();
  }

  const remove = attempt(async () => {
    const { removed } = await call("/api/python/remove", { id: sheet.id });
    store = null;
    go("python");
    tell(`${removed.name} is removed.`, "Undo", attempt(async () => { await call("/api/python/back", removed); store = null; go("python", removed.id); }));
  });

  const more = attempt(async () => {
    const what = await choose(sheet.name, "The variables stay in memory until you close PandexAI, or start anew.", [["anew", "Start anew and forget the variables", ""], ["save", "Save it for Jupyter", ""], ["open", "Open a Jupyter notebook", ""], [null, "Cancel", "quiet"]]);
    if (what === "anew") {
      if (running) await stop();
      await call("/api/python/anew", { id: sheet.id });
      delete store.seen[sheet.id];
      delete store.names[sheet.id];
      drawCells();
      drawShelf();
      tell("Everything in memory is forgotten. Your code is still here.");
    }
    if (what === "save") { await keepNow(); const { file } = await call("/api/python/jupyter", { id: sheet.id }); tell(`${file} is in the folder now.`); }
    if (what === "open") fromJupyter.click();
  });

  const fromJupyter = h("input", { type: "file", accept: ".ipynb,.py", onchange: attempt(async event => {
    const [file] = event.target.files, text = await file?.text();
    event.target.value = "";
    if (!text) return;
    let cells = [text];
    if (/\.ipynb$/i.test(file.name)) {
      const words = c => Array.isArray(c.source) ? c.source.join("") : String(c.source ?? "");
      try { cells = JSON.parse(text).cells.map(c => c.cell_type === "code" ? words(c) : words(c).replace(/^/gm, "# ")).filter(code => code.trim()); } catch { return tell("This is no Jupyter notebook."); }
    }
    const made = await call("/api/python/keep", { name: file.name.replace(/\.\w+$/, ""), cells: cells.map(fresh) });
    store.pages.push(made);
    go("python", made.id);
  }) });

  const keepNow = () => { clearTimeout(saving); return call("/api/python/keep", { id: sheet.id, cells: sheet.cells }); };
  const keep = () => { clearTimeout(saving); const { id, cells } = sheet; saving = setTimeout(() => call("/api/python/keep", { id, cells }).catch(() => {}), 700); };

  // ---------------------------------------------------------------- the cells

  function drawCells() {
    const box = page(".cells"), isEmpty = sheet.cells.length === 1 && !sheet.cells[0].code.trim() && !seen(sheet.cells[0]);
    box.replaceChildren(...sheet.cells.map(cellOf), h("div", { class: "another" }, button("Add a cell", () => add(sheet.cells.length), "quiet", "plus")), ...(isEmpty ? [h("div", { class: "hello" })] : []));
    if (isEmpty) hello();
  }

  function cellOf(cell) {
    const place = () => sheet.cells.indexOf(cell), move = by => () => { const from = place(), to = from + by; if (to < 0 || to >= sheet.cells.length) return; sheet.cells.splice(to, 0, ...sheet.cells.splice(from, 1)); keep(); drawCells(); focus(cell.id); };
    const tool = (name, sign, act) => h("button", { type: "button", class: "iconly", "aria-label": name, title: name, onclick: act }, icon(sign));
    return h("section", { class: "cell", "data-id": cell.id, "aria-label": `Cell ${place() + 1}` },
      h("div", { class: "asker" }, editor(cell), h("div", { class: "bar" }, h("span", { class: "run" }), h("span", { class: "state", role: "status" }), h("span", { class: "gap" }),
        tool("Move it up", "up", move(-1)), tool("Move it down", "down", move(1)), tool("New cell below", "plus", () => add(place() + 1)), tool("Remove this cell", "bin", () => drop(cell)))),
      h("div", { class: "putout" }));
  }

  // Fills in what changes while a cell runs, without touching the code that somebody may be writing.
  function show(cell) {
    const box = page(`.cell[data-id="${cell.id}"]`);
    if (!box) return;
    const now = seen(cell), mine = running?.cell === cell, waits = queue.includes(cell);
    box.querySelector(".run").replaceChildren(mine || waits ? button("Stop", stop, "", "stop") : button("Run", () => run(cell), sheet.cells.length === 1 || at === cell.id ? "main" : "", "run"));
    const time = s => s < 0.095 ? "less than 0.1 seconds" : `${s.toLocaleString(undefined, { maximumFractionDigits: s < 10 ? 1 : 0 })} seconds`;
    box.querySelector(".state").textContent = mine ? "Running" : waits ? "Comes next" : !now ? "" : now.gone ? "Stopped, and the variables are gone" : now.stopped ? "Stopped" : now.is_old ? "From before the last start" : `Took ${time(now.seconds)}`;
    box.classList.toggle("is-old", Boolean(now?.is_old));
    box.querySelector(".putout").replaceChildren(...(mine ? [h("div", { class: "track" }), h("pre", { class: "printed", hidden: true })] : (now?.parts ?? []).map(part => partOf(part, cell))));
  }

  function add(index, code = "") {
    const cell = fresh(code);
    sheet.cells.splice(index, 0, cell);
    keep();
    drawCells();
    focus(cell.id);
    return cell;
  }

  function drop(cell) {
    const index = sheet.cells.indexOf(cell);
    if (running?.cell === cell) return tell("Stop this cell first.");
    sheet.cells.splice(index, 1);
    if (!sheet.cells.length) sheet.cells.push(fresh());
    keep();
    drawCells();
    focus((sheet.cells[index] ?? sheet.cells.at(-1)).id);
    if (cell.code.trim()) tell("The cell is removed.", "Undo", () => { sheet.cells.splice(index, 0, cell); keep(); drawCells(); focus(cell.id); });
  }

  function focus(id) { const box = boxOf(id); box?.focus({ preventScroll: true }); box?.closest(".cell").scrollIntoView({ block: "nearest" }); }

  // ---------------------------------------------------------------- one editor

  function editor(cell) {
    const lines = h("pre", { class: "lines", "aria-hidden": "true" }), colors = h("pre", { class: "colors", "aria-hidden": "true" });
    const box = h("textarea", { rows: 1, spellcheck: "false", autocapitalize: "off", autocomplete: "off", wrap: "off", "aria-label": `Code of cell ${sheet.cells.indexOf(cell) + 1}. Control and Enter runs it. After Escape, Tab leaves this field.`, value: cell.code,
      oninput: () => { wrote(); suggest(box); }, onkeydown: event => pressed(event, cell), onblur: () => setTimeout(close, 150), onclick: close, onfocus: () => { const before = at; at = cell.id; for (const c of sheet.cells) if ([before, at].includes(c.id) && running?.cell !== c) show(c); } });
    const paint = () => { const count = box.value.split("\n").length; lines.textContent = Array.from({ length: count }, (_, i) => i + 1).join("\n"); colors.replaceChildren(...pythonPieces(box.value).map(([kind, text]) => kind && kind !== "name" ? h("span", { class: kind }, text) : text), "\n"); };
    const wrote = () => { paint(); cell.code = box.value; keep(); };
    box.wrote = wrote;
    paint();
    queueMicrotask(() => show(cell));
    return h("div", { class: "code" }, lines, h("div", { class: "field-of-code" }, colors, box));
  }

  const put = (box, text, from, to) => { box.focus({ preventScroll: true }); box.setSelectionRange(from, to); if (!document.execCommand(text ? "insertText" : "delete", false, text)) { box.setRangeText(text, from, to, "end"); box.wrote(); } };

  let leaving = false;
  function pressed(event, cell) {
    const box = event.target, { selectionStart: from, selectionEnd: to, value } = box, control = event.ctrlKey || event.metaKey;
    if (event.key === "Enter" && (control || event.shiftKey)) {
      event.preventDefault();
      close();
      run(cell);
      if (event.shiftKey) { const next = sheet.cells[sheet.cells.indexOf(cell) + 1]; if (next) focus(next.id); else add(sheet.cells.length); }
      return;
    }
    if (offer) {
      const move = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (move) { event.preventDefault(); offer.chosen = (offer.chosen + move + offer.hits.length) % offer.hits.length; page(".offer").childNodes.forEach((item, i) => item.setAttribute("aria-selected", String(i === offer.chosen))); return; }
      if (event.key === "Tab" || event.key === "Enter") { event.preventDefault(); return take(offer.chosen); }
      if (event.key === "Escape") { event.preventDefault(); return close(); }
      if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) close();
    }
    if (event.key === "Escape") { leaving = true; return; }
    const start = value.lastIndexOf("\n", from - 1) + 1, before = value.slice(start, from), end = value.indexOf("\n", to) < 0 ? value.length : value.indexOf("\n", to), block = value.slice(start, end).split("\n");
    const change = made => { event.preventDefault(); put(box, made.join("\n"), start, end); if (made.length > 1) box.setSelectionRange(start, start + made.join("\n").length); };
    if (event.key === "Tab" && !leaving) {
      if (event.shiftKey) change(block.map(line => line.replace(/^ {1,4}/, "")));
      else if (block.length > 1) change(block.map(line => line.trim() ? `    ${line}` : line));
      else { event.preventDefault(); put(box, " ".repeat(4 - before.length % 4), from, to); }
    } else if (event.key !== "Tab") leaving = false;
    if (event.key === "Enter") { const indent = /^\s*/.exec(before)[0] + (/:\s*(#.*)?$/.test(before) ? "    " : ""); if (indent) { event.preventDefault(); put(box, `\n${indent}`, from, to); } }
    if (event.key === "Backspace" && from === to && before && !before.trim()) { event.preventDefault(); put(box, "", from - ((before.length - 1) % 4 + 1), to); }
    if (event.key === "/" && control) { const all = block.every(line => /^\s*#/.test(line) || !line.trim()); change(block.map(line => all ? line.replace(/^(\s*)# ?/, "$1") : line.trim() ? `# ${line}` : line)); }
  }

  // ---------------------------------------------------------------- suggestions while writing

  let offer = null;
  function close() { page(".offer")?.remove(); offer = null; }

  function suggest(box) {
    const { selectionStart: here, value } = box, before = value.slice(0, here), pieces = pythonPieces(before), [kind, piece] = pieces.at(-1) ?? [], names = store.names[sheet.id] ?? [], tables = names.filter(n => n.columns);
    close();
    if (kind === "comment") return;
    let found = [], start = "";
    if (kind === "string" && !/^\w*(['"]).*\1$/s.test(piece)) {
      start = /[^'"]*$/.exec(piece)[0];
      const isFile = /(load|read_\w+)\(\s*$/.test(pieces.slice(0, -1).map(([, text]) => text).join(""));
      found = isFile ? app.files.map(f => [f.id, "file"]) : [...tables.flatMap(t => t.columns.map(c => [c, t.name])), ...[...columns.values()].flat().map(c => [c.name, c.kind])];
    } else {
      const [, owner, word] = /(?:([\p{L}_][\p{L}\p{N}_]*)\s*\.\s*)?([\p{L}\p{N}_]*)$/u.exec(before);
      start = word;
      if (!owner && start.length < 2 || /^\d/.test(start) || !owner && /\.\s*[\p{L}\p{N}_]*$/u.test(before)) return;
      const table = tables.find(t => t.name === owner);
      if (owner) found = [...(table?.columns ?? []).filter(c => /^[\p{L}_][\p{L}\p{N}_]*$/u.test(c)).map(c => [c, "column"]), ...(PY_AFTER[table ? "table" : owner] ?? []).map(name => [name, ""])];
      else found = [...names.map(n => [n.name, n.columns ? "table" : ""]), ...pythonPieces(sheet.cells.map(c => c.code).join("\n")).filter(([k]) => k === "name").map(([, text]) => [text, ""]), ...PY_FUNCTIONS.map(name => [name, "function"]), ...PY_WORDS.map(name => [name, ""])];
    }
    const wanted = start.toLowerCase(), once = new Set(), early = text => text.toLowerCase().startsWith(wanted) ? 0 : 1;
    const hits = found.filter(([text]) => !once.has(text) && once.add(text) && text !== start && text.toLowerCase().includes(wanted)).map(([text, sign], rank) => ({ text, sign, rank })).sort((a, b) => early(a.text) - early(b.text) || a.rank - b.rank).slice(0, 8);
    if (!hits.length || start && hits.every(f => early(f.text))) return;
    offer = { box, hits, chosen: 0, from: here - start.length, to: here };
    const above = before.split("\n"), across = above.at(-1).length - start.length, high = hits.length * 30 + 12, ruler = suggest.ruler ??= document.createElement("canvas").getContext("2d");
    ruler.font = getComputedStyle(box).font;
    const list = h("ul", { class: "offer", role: "listbox" }, hits.map((f, i) => h("li", { role: "option", "aria-selected": String(i === 0), onmousedown: event => { event.preventDefault(); take(i); } }, h("span", {}, f.text), h("small", {}, f.sign))));
    const { left, top } = box.getBoundingClientRect(), down = top + above.length * LINE + 4;
    list.style.setProperty("top", `${down + high > innerHeight ? down - LINE - high - 8 : down}px`);
    list.style.setProperty("left", `${Math.min(left + 4 + across * ruler.measureText("0").width, innerWidth - 260)}px`);
    document.body.append(list);
  }

  function take(index) { const { box, hits, from, to } = offer; close(); put(box, hits[index].text, from, to); close(); }

  // ---------------------------------------------------------------- running

  async function mayRun() {
    if (store.agreed) return true;
    const yes = await choose("Let code run in this folder?", "Code can do whatever you can do on this computer: read, change and delete files, and use the internet. Only run what you understand, or what is from somebody you trust.", [["yes", "Let it run", "main"], [null, "Cancel", "quiet"]]);
    if (yes) store.agreed = (await call("/api/python/agree", {})).agreed;
    return Boolean(yes);
  }

  const run = attempt(async cell => {
    if (!cell.code.trim() || running?.cell === cell || queue.includes(cell) || !await mayRun()) return;
    queue.push(cell);
    show(cell);
    if (!running) await goOn();
  });

  const runAll = attempt(async () => {
    if (running || !await mayRun()) return;
    queue = sheet.cells.filter(c => c.code.trim());
    queue.forEach(show);
    await goOn(true);
  });

  // One cell after the other. When all of them run, an error ends it, because the next ones need what is missing.
  async function goOn(isAll = false) {
    const mine = sheet, page_id = sheet.id;
    while (queue.length) {
      const cell = queue.shift(), id = crypto.randomUUID();
      running = { cell, id };
      show(cell);
      const tail = setInterval(async () => {
        const said = page(`.cell[data-id="${cell.id}"] .putout .printed`);
        if (!said || running?.id !== id) return;
        const { text } = await call("/api/python/so_far", { run: id }).catch(() => ({ text: "" })); // it may just have ended
        if (text && said.isConnected) { said.hidden = false; said.textContent = text; }
      }, 700);
      let answer;
      try { answer = await call("/api/python/run", { id: page_id, cell: cell.id, code: cell.code, run: id }); } catch (e) { answer = { parts: [{ error: { what: e.message || "PandexAI isn't running any more." } }], seconds: 0, names: store?.names[page_id] ?? [], gone: false }; } finally { clearInterval(tail); }
      running = null;
      if (!store) return;
      const wasThere = store.seen[page_id] ??= {};
      if (answer.is_new || answer.gone) for (const old of Object.values(wasThere)) old.is_old = true;
      wasThere[cell.id] = answer;
      store.names[page_id] = answer.names;
      if (isAll && answer.parts.some(p => p.error) || answer.stopped) { const left = queue; queue = []; if (sheet === mine && isShown()) left.forEach(show); }
      if (sheet === mine && isShown()) { sheet.cells.forEach(c => { if (c === cell || seen(c)?.is_old) show(c); }); drawShelf(); }
      if (answer.parts.some(p => p.saved)) await refresh();
    }
  }

  const stop = attempt(async () => {
    const left = queue;
    queue = [];
    left.forEach(show);
    if (running) await call("/api/python/stop", { run: running.id });
  });

  // ---------------------------------------------------------------- what a cell puts out

  function partOf(part, cell) {
    if (part.table) return tableOf(part.table);
    if (part.picture) { const src = `data:image/png;base64,${part.picture}`; return h("figure", { class: "drawing" }, h("img", { src, alt: "The chart that this cell has drawn" }), h("a", { href: src, download: "chart.png" }, "Save the picture")); }
    if (part.saved) return h("p", { class: "saved-file" }, icon("good"), h("span", {}, `${part.saved} is in your folder now, with ${amount(part.rows, "row")}. `, link("Open it", () => go("file", part.saved))));
    if (part.error) return errorOf(part.error, cell);
    return h("pre", { class: "printed" }, part.text);
  }

  function tableOf({ index, heads, columns: names, rows, row_count: count, column_count: width }) {
    const right = names.map(c => c.kind === "number"), written = value => value === null ? "blank" : value === true ? "yes" : value === false ? "no" : String(value);
    return h("div", { class: "tablet" }, h("div", { class: "scroll data", tabindex: 0, role: "region", "aria-label": "A table that this cell shows" }, h("table", {},
      h("thead", {}, h("tr", {}, index.map(name => h("th", { class: "row", scope: "col" }, name)), names.map((c, i) => h("th", { scope: "col", class: right[i] ? "right" : null }, c.name)))),
      h("tbody", {}, rows.map((row, r) => h("tr", {}, heads[r].map(value => h("th", { class: "row", scope: "row" }, written(value))), row.map((value, i) => h("td", { class: [right[i] ? "right" : "", value === null ? "blank" : ""].join(" ").trim() || null, title: String(value).length > 40 ? String(value) : null }, written(value)))))))),
    h("p", { class: "hint" }, `${rows.length < count ? `The first ${number(rows.length)} of ${amount(count, "row")}` : amount(count, "row")}, ${names.length < width ? `the first ${number(names.length)} of ${amount(width, "column")}` : amount(width, "column")}`));
  }

  function errorOf({ what, line, code, hint, full, missing }, cell) {
    const get = attempt(async event => {
      const knob = event.currentTarget;
      knob.disabled = true;
      knob.lastChild.textContent = `Getting ${missing.package}`;
      try { await call("/api/python/install", { module: missing.module }); } finally { knob.disabled = false; knob.lastChild.textContent = `Install ${missing.package}`; }
      tell(`${missing.package} is there now.`);
      run(cell);
    });
    return h("div", { class: "mistake", role: "alert" }, h("p", {}, icon("bad"), h("b", {}, missing ? `This needs ${missing.package}, which isn't installed yet.` : what)), line && !missing ? h("p", { class: "where" }, `Line ${line}`, code ? h("code", {}, code.trim()) : null) : null, hint ? h("p", {}, hint) : null,
      missing ? h("div", {}, button(`Install ${missing.package}`, get, "main", "download"), h("p", { class: "hint" }, "It comes from PyPI, where Python's packages are kept. This needs the internet once.")) : null,
      full && !missing ? h("details", {}, h("summary", {}, "Everything that Python says about it"), h("pre", { class: "printed" }, full)) : null);
  }

  // ---------------------------------------------------------------- the shelf

  function drawShelf() {
    const box = page(".shelf");
    if (!box) return;
    const { scrollTop } = box, names = store.names[sheet.id] ?? [], tab = (name, text) => h("button", { type: "button", "aria-pressed": String(view === name), onclick: () => { view = name; drawShelf(); } }, text);
    box.replaceChildren(h("div", { class: "switcher", role: "group", "aria-label": "What to show" }, tab("files", "Files"), tab("names", "In memory")), ...(view === "files" ? fileShelf() : nameShelf(names)));
    box.scrollTop = scrollTop;
  }

  const variable = id => { const name = id.split(/[/\\]/).pop().replace(/\.\w+$/, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "_").replace(/^_+|_+$/g, ""); return !name || /^\d/.test(name) || PY_WORDS.includes(name) || PY_FUNCTIONS.includes(name) ? `table_${name}`.replace(/_$/, "") : name; };
  const loading = id => `${variable(id)} = load(${JSON.stringify(id)})`;

  function entry(key, title, note, found, open, look) {
    return h("div", { class: "table" }, h("button", { type: "button", class: "line", "aria-expanded": String(open), title, onclick: () => { if (open) opened.delete(key); else opened.add(key); if (!open && look.learn) look.learn(); drawShelf(); } }, icon("next"), h("b", {}, title)),
      look.act ? h("button", { type: "button", class: "iconly", "aria-label": look.name, title: look.name, onclick: look.act }, icon("look")) : h("small", { class: "size" }, note),
      open ? h("ul", {}, found ? found.map(([name, kind]) => h("li", {}, h("button", { type: "button", title: "Put it into the code", onclick: () => insert(JSON.stringify(name)) }, h("span", {}, name), h("small", {}, kind)))) : h("li", { class: "hint" }, "Looking at its columns")) : null);
  }

  function fileShelf() {
    if (!app.files.length) return [h("p", { class: "hint" }, "Add a file first. Then your code can load it.")];
    return app.files.slice(0, 200).map(f => entry(f.id, f.id, "", columns.get(f.id)?.map(c => [c.name, c.kind]), opened.has(f.id), {
      name: "Load it in a new cell", act: () => { const empty = sheet.cells.find(c => c.id === at && !c.code.trim()) ?? sheet.cells.find(c => !c.code.trim()), code = `${loading(f.id)}\n${variable(f.id)}`; if (empty) { put(boxOf(empty.id), code, 0, 0); run(empty); } else run(add(at ? sheet.cells.findIndex(c => c.id === at) + 1 : sheet.cells.length, code)); },
      learn: attempt(async () => { columns.set(f.id, (await preview(f.id)).columns); if (isShown()) drawShelf(); }),
    }));
  }

  function nameShelf(names) {
    if (!names.length) return [h("p", { class: "hint" }, "What your cells make is listed here, such as tables and numbers.")];
    return names.map(n => n.columns ? entry(`memory|${n.name}`, n.name, n.what, n.columns.map(c => [c, ""]), opened.has(`memory|${n.name}`), {})
      : h("div", { class: "table" }, h("button", { type: "button", class: "line plain", title: "Put it into the code", onclick: () => insert(n.name) }, h("span"), h("b", {}, n.name)), h("small", { class: "size" }, n.what)));
  }

  function insert(text) { const box = boxOf(at) ?? boxOf(sheet.cells.at(-1).id), { selectionStart: from, selectionEnd: to, value } = box, inside = /["']/.test(value[from - 1] ?? "") && /["']/.test(value[to] ?? ""); put(box, inside ? text.replace(/^"|"$/g, "") : text, from, to); close(); }

  // ---------------------------------------------------------------- the first steps

  async function hello() {
    const box = page(".cells .hello"), file = app.files.find(f => f.id === usualFile());
    const words = h("p", {}, "Everything that Python and pandas can do, on your own files. ", h("code", {}, "load"), " reads a file, ", h("code", {}, "save"), " puts a table into your folder, ", h("code", {}, "show"), " shows something in between, and ", h("code", {}, "sql"), " asks in SQL.");
    box.replaceChildren(words);
    if (!file) return;
    let found;
    try { found = (await preview(file.id)).columns; } catch { return; }
    if (!box.isConnected) return;
    const isCode = name => /(^|[_ ])(id|no|nr|number|code|key|zip|plz|year|month)$|Id$/i.test(name), t = variable(file.id), said = JSON.stringify;
    const amounts = found.filter(c => c.kind === "number" && !isCode(c.name)), what = (amounts.find(c => /amount|total|sales|revenue|profit|value|price|cost|sum/i.test(c.name)) ?? amounts.at(-1))?.name;
    const groups = found.filter(c => !["number", "date", "blank"].includes(c.kind)), group = (groups.find(c => !isCode(c.name) && !/name|mail|note|comment|address/i.test(c.name)) ?? groups.at(-1))?.name, date = found.find(c => c.kind === "date")?.name, begin = `${loading(file.id)}\n`;
    const tries = [["Look at a table", `${begin}${t}.head(10)`],
      what && group ? ["One sum for each group", `${begin}${t}.groupby(${said(group)})[${said(what)}].sum().sort_values(ascending=False)`] : null,
      what && date ? ["A chart", `import matplotlib.pyplot as plt\n\n${begin}${t}.set_index(${said(date)})[${said(what)}].resample("MS").sum().plot()\nplt.title(${said(`${what} per month`)})`] : ["Numbers about every column", `${begin}${t}.describe()`]].filter(Boolean);
    box.append(h("div", { class: "tries" }, tries.map(([name, code]) => h("button", { type: "button", onclick: () => { const [cell] = sheet.cells; put(boxOf(cell.id), code, 0, cell.code.length); box.remove(); run(cell); } }, h("b", {}, name), h("code", {}, code)))));
  }

  // Where a file was made by one of these pages.
  const origin = source => h("div", { class: "origin" }, icon("python"), h("p", {}, "Made by the Python page ", h("b", {}, source.from ?? "that is removed"), `, ${when(source.fetched)}. Run it again when something has changed.`), source.page ? h("div", {}, button("Open the page", () => go("python", source.page), "", "edit")) : null);

  return { draw, origin };
}
