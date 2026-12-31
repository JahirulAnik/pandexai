"use strict";
/* exported createPivots */
// Pivot tables, as in Excel: columns of a table are dragged to the lines, the heads, the numbers or the filters.
// The page in the frame adds everything up at once. Here is what it should show, and what stands around it.

function createPivots({ h, icon, button, link, field, select, call, attempt, tell, choose, go, app, refresh, amount, number, label, openFile, toFrame, usualFile, shown }) {
  const page = selector => document.querySelector(selector);
  const UNITS = [["year", "Years"], ["quarter", "Quarters"], ["month", "Months"], ["week", "Weeks"], ["day", "Days"], ["weekday", "Weekdays"]];
  const KINDS = { total: "Total", average: "Average", highest: "Highest", lowest: "Lowest", different: "How many different" };
  const ZONES = [["filters", "Filters", "look"], ["columns", "Columns", "columns"], ["rows", "Lines", "menu"], ["values", "Numbers", "figures"]];
  const MOST = { filters: 6, columns: 3, rows: 4, values: 8 };
  let open = null, ready = null, timer = 0;

  const isShown = () => shown()?.startsWith("pivot|");
  const fieldOf = name => open.fields.find(f => f.name === name);
  const usualKind = f => /price|rate|rating|age\b|score|percent|discount/i.test(f.name) ? "average" : "total";
  const capital = text => text.charAt(0).toUpperCase() + text.slice(1);

  async function draw(value) {
    const { pivots } = await call("/api/pivots", {});
    if (!isShown()) return;
    if (value) return show(value, pivots);
    open = null;
    const files = app.files.map(f => [f.id, label(f.id)]);
    const names = p => p.name || capital(p.line.replace(/^pivot of /, "").replaceAll('"', ""));
    let file = usualFile();
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Pivot tables"), h("p", {}, "Drag columns to the lines and the heads of a table, and see all totals at once."))),
      h("div", { class: "column wide" }, files.length ? h("form", { class: "begin", onsubmit: event => { event.preventDefault(); go("pivot", `new|${file}`); } }, field("New pivot table from", select("", files, file, id => { file = id; })), h("button", { class: `button ${pivots.length ? "" : "main"}` }, icon("pivot"), "Make it")) : h("div", { class: "nothing" }, h("p", {}, "There is no data here yet."), button("Add data", () => go("add"), "main", "plus")),
        pivots.length ? h("ul", { class: "watched figures" }, [...pivots].reverse().map(p => h("li", {}, icon("pivot"), h("div", {}, h("h2", {}, h("button", { type: "button", class: "title", onclick: () => go("pivot", p.id) }, names(p))), p.name ? h("p", {}, p.line.replace(/^pivot of /, "")) : null, h("small", {}, label(p.file))), h("span", {}),
          h("div", { class: "doing" }, h("button", { type: "button", class: "iconly", title: "Remove it", "aria-label": `Remove ${names(p)}`, onclick: attempt(async () => {
            const { removed } = await call("/api/pivot/remove", { id: p.id });
            draw("");
            tell(`${names(p)} is removed.`, "Undo", attempt(async () => { await call("/api/pivot/back", removed); if (shown() === "pivot|") draw(""); }));
          }) }, icon("bin")))))) : null)));
  }


  // ---------------------------------------------------------------- one table

  async function show(value, pivots) {
    const [, file] = value.startsWith("new|") ? [null, value.slice(4)] : [value, null], known = pivots.find(p => p.id === value);
    if (!file && !known) return go("pivot");
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, known?.name || "Pivot table"), h("p", {}, label(file ?? known.file)))), h("div", { class: "work" }, h("section", { class: "sheet pivoting" }, h("p", { class: "getting" }, "Getting the numbers")), h("aside", { class: "tools" }))));
    let made = ready?.pivot.id === value ? ready : null;
    ready = null;
    try { made ??= await call("/api/pivot/open", file ? { file } : { id: value, anew: true }); } catch (e) {
      if (!e.message) throw e;
      return page(".pivoting")?.replaceChildren(h("div", { class: "report" }, h("h1", {}, "This table can't be made"), h("p", { class: "detail" }, e.message), h("div", { class: "ways" }, button("Back to the pivot tables", () => go("pivot"), "", "back"))));
    }
    if (!isShown()) return;
    if (file) { ready = made; return location.replace(`#pivot=${made.pivot.id}`); } // it has an address of its own now
    fill(made);
  }

  function fill(made) {
    open = { ...made, search: "", chosen: open?.pivot.id === made.pivot.id ? open.chosen : [] };
    const name = h("input", { type: "text", class: "naming", maxlength: 80, value: open.pivot.name, placeholder: "Pivot table", "aria-label": "Name of this table", onchange: attempt(async event => { open.pivot = (await call("/api/pivot/keep", { id: open.pivot.id, name: event.target.value })).pivot; }) });
    page(".head").replaceChildren(h("div", {}, name, h("p", {}, label(open.pivot.file))), h("div", { class: "actions" },
      button("Excel", save, "quiet", "sheet"), button("Put it on a dashboard", putOnDashboard, "quiet", "dashboard"), button("Print", () => toFrame({ pandexai: "print" }), "quiet", "print"), button("All pivot tables", () => go("pivot"), "quiet", "back")));
    page(".pivoting").replaceChildren(h("iframe", { title: "The pivot table", sandbox: "allow-scripts allow-modals allow-downloads", src: `/chart/${open.page}` }));
    drawPanel();
  }

  // Every change goes to the frame at once, and a moment later into the folder.
  function change(changes) {
    Object.assign(open.wish, changes);
    toFrame({ pandexai: "pivot", wish: open.wish });
    drawPanel();
    clearTimeout(timer);
    timer = setTimeout(keep, 500);
  }
  const keep = attempt(async () => { if (open) open.pivot = (await call("/api/pivot/keep", { id: open.pivot.id, wish: open.wish })).pivot; });

  // A column that the page doesn't hold yet, because the table is so big or it is a number of something.
  async function fetchMore() {
    const { id } = open.pivot;
    clearTimeout(timer);
    page(".pivoting")?.classList.add("later");
    try {
      await call("/api/pivot/keep", { id, wish: open.wish });
      const made = await call("/api/pivot/open", { id });
      if (shown() === `pivot|${id}`) fill(made);
    } catch (e) { if (!e.message) throw e; tell(e.message); } finally { page(".pivoting")?.classList.remove("later"); }
  }

  function message(data) {
    if (!open) return;
    if (data.pandexai === "missing") return fetchMore();
    if (data.pandexai === "shown" || data.pandexai === "chosen") open.chosen = data.chosen;
    if (data.pandexai === "chosen") open.waiting?.();
    if (data.pandexai === "behind") behind(data);
  }
  // Which values are picked in the filters is only known in the frame.
  const picked = () => new Promise(done => { open.waiting = done; toFrame({ pandexai: "chosen" }); setTimeout(done, 700); });

  // ---------------------------------------------------------------- the columns and where they go

  const isNumber = f => f.is_number && f.kind === "number";
  const small = text => /^.[A-Z]/.test(text) ? text : text.charAt(0).toLowerCase() + text.slice(1);
  function chipText(zone, entry) {
    if (zone === "values") return entry.figure ?? entry.formula ?? (entry.kind === "rows" ? "Number of rows" : `${KINDS[entry.kind]} ${small(fieldOf(entry.name)?.label ?? entry.name)}`);
    const name = zone === "filters" ? entry : entry.name, text = fieldOf(name)?.label ?? name, unit = UNITS.find(([id]) => id === entry.unit)?.[1];
    return !unit ? text : open.fields.filter(f => f.kind === "date").length > 1 ? `${unit}, ${small(text)}` : unit;
  }

  function entryFor(zone, f) {
    if (zone === "values") return f.figure ? { figure: f.figure } : f.rows ? { kind: "rows", ...(f.table ? { table: f.table } : {}) } : { kind: isNumber(f) ? usualKind(f) : "different", name: f.name };
    if (zone === "filters") return f.name;
    if (f.kind !== "date") return { name: f.name };
    const taken = [...open.wish.rows, ...open.wish.columns].filter(d => d.name === f.name).map(d => d.unit);
    return { name: f.name, unit: ["year", "month", "quarter", "week", "weekday", "day"].find(u => !taken.includes(u)) ?? "day" };
  }

  function add(zone, f, at = Infinity) {
    const list = [...open.wish[zone]], entry = entryFor(zone, f);
    if (zone !== "values" && (f.figure || f.rows)) return tell(`${f.label} is a number. It belongs to “Numbers”.`);
    if (zone === "filters" && f.kind === "date") return tell("The dates can always be filtered, with the button above the table.");
    if (list.length >= MOST[zone]) return tell(`There is room for ${MOST[zone]} here. Take one out first.`);
    const same = other => JSON.stringify(other) === JSON.stringify(entry);
    if (zone === "values" ? list.some(same) : zone === "filters" ? list.some(same) : [...open.wish.rows, ...open.wish.columns].some(same)) return tell(`${chipText(zone, entry)} is there already.`);
    if (f.values > 5000 && zone !== "values") tell(`${f.label} has ${number(f.values)} different values. Only the first lines are shown.`);
    if (zone === "columns" && f.kind !== "date" && f.values > 60) return tell(`${f.label} has ${number(f.values)} different values. That is too wide for the heads. Put it into the lines.`);
    list.splice(at, 0, entry);
    change({ [zone]: list });
  }

  function move(from, index, to, at = Infinity) {
    const entry = open.wish[from][index], f = from === "filters" ? fieldOf(entry) : fieldOf(entry.name);
    if (from === to) {
      const list = open.wish[from].filter((_e, i) => i !== index);
      list.splice(at > index ? at - 1 : at, 0, entry);
      return change({ [from]: list });
    }
    if (from === "values" && entry.kind !== "different" && !f) return;
    const keepUnit = from !== "values" && from !== "filters" && to !== "values" && to !== "filters";
    open.wish[from] = open.wish[from].filter((_e, i) => i !== index);
    if (!keepUnit) { const before = JSON.stringify(open.wish[to]); add(to, f, at); if (JSON.stringify(open.wish[to]) === before) open.wish[from].splice(index, 0, entry); else return; return change({}); }
    if (open.wish[to].length >= MOST[to]) { open.wish[from].splice(index, 0, entry); return tell(`There is room for ${MOST[to]} here. Take one out first.`); }
    const list = [...open.wish[to]];
    list.splice(at, 0, entry);
    change({ [to]: list });
  }
  const without = (zone, index) => change({ [zone]: open.wish[zone].filter((_e, i) => i !== index) });

  // What can be done with a chip, for those who don't drag.
  function menuOf(zone, index, at) {
    page(".chip-menu")?.remove();
    const entry = open.wish[zone][index], f = zone === "filters" ? fieldOf(entry) : fieldOf(entry.name), item = (text, action, on = false) => h("button", { type: "button", role: "menuitem", class: on ? "on" : null, onclick: () => { close(); action(); } }, text, on ? icon("good") : null);
    const close = () => { menu.remove(); removeEventListener("pointerdown", outside, true); at.isConnected && at.focus({ preventScroll: true }); }, outside = event => { if (!menu.contains(event.target)) { menu.remove(); removeEventListener("pointerdown", outside, true); } };
    const replace = next => change({ [zone]: open.wish[zone].map((e, i) => i === index ? next : e) });
    const menu = h("div", { class: "chip-menu", role: "menu", onkeydown: event => {
      const items = [...menu.querySelectorAll("button")], i = items.indexOf(document.activeElement);
      if (event.key === "Escape") { event.stopPropagation(); close(); }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); items[(i + (event.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus(); }
    } },
      entry.unit ? [h("p", {}, "Show it by"), UNITS.map(([unit, text]) => item(text, () => replace({ ...entry, unit }), unit === entry.unit)), h("hr", {})] : null,
      zone === "values" && entry.name ? [h("p", {}, "Calculate"), Object.entries(KINDS).filter(([kind]) => kind === "different" || f?.is_number).map(([kind, text]) => item(text, () => replace({ kind, name: entry.name }), kind === entry.kind)), h("hr", {})] : null,
      index > 0 ? item(zone === "values" ? "Move to the left" : "Move up", () => move(zone, index, zone, index - 1)) : null, index < open.wish[zone].length - 1 ? item(zone === "values" ? "Move to the right" : "Move down", () => move(zone, index, zone, index + 2)) : null,
      zone !== "values" ? ZONES.filter(([id]) => id !== zone && id !== "values" && !(id === "filters" && f?.kind === "date")).map(([id, name]) => item(`Move to “${name}”`, () => move(zone, index, id))) : null,
      item("Take it out", () => without(zone, index)));
    at.after(menu);
    addEventListener("pointerdown", outside, true);
    menu.querySelector("button")?.focus();
  }

  function drawPanel() {
    const box = page(".tools"), { wish } = open, words = open.search.trim().toLowerCase();
    if (!box) return;
    const at = [...box.querySelectorAll("button, select, input")].indexOf(document.activeElement), scrolled = page(".fields")?.scrollTop ?? 0;
    const used = name => [...wish.rows, ...wish.columns, ...wish.values].some(e => e.name === name) || wish.filters.includes(name);
    const tables = [...new Set(open.fields.map(f => f.of ?? ""))], own = open.figures.map(f => ({ figure: f.name, label: f.name })), rows = (tables.filter(Boolean).length ? tables : [null]).map(table => ({ rows: true, table, label: table ? `Rows of ${table}` : "Number of rows" }));
    const chip = f => h("button", { type: "button", class: `chip${f.name && used(f.name) ? " used" : ""}`, title: f.kind ? `${amount(f.values, "different value")}` : null, onclick: () => add(f.figure || f.rows || isNumber(f) ? "values" : f.kind === "date" ? "columns" : "rows", f), onpointerdown: event => drag(event, f, null) }, icon(f.figure || f.rows || isNumber(f) ? "figures" : f.kind === "date" ? "calendar" : "tag"), h("span", {}, f.label));
    const fits = f => !words || `${f.label} ${f.name ?? ""} ${f.of ?? ""}`.toLowerCase().includes(words), group = (title, list) => list.some(fits) ? h("div", { class: "field-group" }, title ? h("h3", {}, title) : null, h("div", { class: "tags" }, list.filter(fits).map(chip))) : null;
    box.replaceChildren(h("div", { class: "panel pivot-panel" },
      h("div", { class: "field-list" }, h("h2", {}, "Columns of your data"), open.fields.length > 12 ? h("input", { type: "search", placeholder: "Search", "aria-label": "Search a column", value: open.search, oninput: event => { open.search = event.target.value; drawPanel(); page(".field-list input").focus(); } }) : null,
        h("div", { class: "fields" }, own.length ? group("Key figures", own) : null, tables.map(table => group(table ? capital(table.replaceAll("_", " ")) : own.length ? "Columns" : null, [...open.fields.filter(f => (f.of ?? "") === table), ...rows.filter(r => (r.table ?? "") === table)])))),
      h("div", { class: "zones" }, ZONES.map(([zone, name, sign]) => h("section", { class: "zone", "data-zone": zone, "aria-label": name }, h("h3", {}, icon(sign), name), wish[zone].length ? h("ul", {}, wish[zone].map((entry, i) => h("li", { "data-at": i }, h("button", { type: "button", class: "chip in", "aria-haspopup": "menu", title: "Drag it, or press it for more", onclick: event => menuOf(zone, i, event.currentTarget), onpointerdown: event => drag(event, zone === "filters" ? fieldOf(entry) : fieldOf(entry.name) ?? { label: chipText(zone, entry), figure: entry.figure, rows: entry.kind === "rows" }, { zone, index: i }) }, h("span", {}, chipText(zone, entry)), icon("more"))))) : h("p", { class: "hint" }, "Drag something here")))),
      h("div", { class: "pair two-up" }, field("Numbers as", select("", [["", "What they are"], ["all", "Share of everything"], ["row", "Share of the line"], ["column", "Share of the column"]], wish.part ?? "", part => change({ part: part || null }))),
        field("Order", select("", [["", "By name"], ["high", "Highest first"], ["low", "Lowest first"]], wish.order ?? "", order => change({ order: order || null })))),
      field("Only the first of each group", h("input", { type: "number", min: 1, max: 500, placeholder: "All", value: wish.top ?? "", onchange: event => change({ top: Math.max(1, Math.round(Number(event.target.value))) || null }) }))));
    page(".fields").scrollTop = scrolled;
    if (at >= 0 && !page(".chip-menu")) box.querySelectorAll("button, select, input")[at]?.focus({ preventScroll: true });
  }

  // ---------------------------------------------------------------- dragging

  function drag(event, f, from) {
    if (event.button || event.pointerType === "touch") return;
    const [startX, startY] = [event.clientX, event.clientY];
    let ghost = null, target = null;
    const mark = h("li", { class: "mark" });
    const moving = e => {
      if (!ghost && Math.hypot(e.clientX - startX, e.clientY - startY) < 6) return;
      if (!ghost) {
        ghost = h("div", { class: "chip ghost" }, h("span", {}, from ? chipText(from.zone, open.wish[from.zone][from.index]) : f.label));
        document.body.append(ghost);
        document.body.classList.add("pulling");
        page(".pivoting iframe").style.pointerEvents = "none";
      }
      ghost.style.setProperty("translate", `${e.clientX + 10}px ${e.clientY + 8}px`);
      const zone = document.elementFromPoint(e.clientX, e.clientY)?.closest(".zone");
      for (const other of document.querySelectorAll(".zone.over")) if (other !== zone) other.classList.remove("over");
      zone?.classList.add("over");
      mark.remove();
      target = null;
      if (!zone) return;
      const items = [...zone.querySelectorAll("li:not(.mark)")], before = items.find(item => { const box = item.getBoundingClientRect(); return e.clientY < box.top + box.height / 2; });
      target = { zone: zone.dataset.zone, at: before ? Number(before.dataset.at) : items.length };
      if (items.length) before ? before.before(mark) : items.at(-1).after(mark);
    };
    const end = e => {
      removeEventListener("pointermove", moving);
      removeEventListener("pointerup", end);
      removeEventListener("pointercancel", end);
      if (!ghost) return;
      ghost.remove();
      mark.remove();
      document.body.classList.remove("pulling");
      page(".pivoting iframe").style.pointerEvents = "";
      for (const zone of document.querySelectorAll(".zone.over")) zone.classList.remove("over");
      if (e.type === "pointercancel") return drawPanel();
      if (target && from) move(from.zone, from.index, target.zone, target.at);
      else if (target) add(target.zone, f, target.at);
      else if (from) without(from.zone, from.index); // pulled out of the table
      drawPanel();
    };
    addEventListener("pointermove", moving);
    addEventListener("pointerup", end);
    addEventListener("pointercancel", end);
  }

  // ---------------------------------------------------------------- what comes out of it

  const save = attempt(async () => {
    tell("Writing the Excel file");
    clearTimeout(timer);
    await keep();
    await picked();
    const { file } = await call("/api/pivot/save", { id: open.pivot.id, picks: open.chosen });
    tell("The Excel file is ready.", "Open it", () => openFile(file));
  });

  const putOnDashboard = attempt(async () => {
    const fitting = app.dashboards.filter(d => d.file === open.pivot.file);
    const wanted = fitting.length ? await choose("Put it on which dashboard?", "It follows the filters there.", [...fitting.slice(0, 6).map(d => [d.id, d.title, ""]), ["", "A new one", "main"], [null, "Cancel", "quiet"]]) : "";
    if (wanted === null) return;
    clearTimeout(timer);
    await keep();
    tell("Building the dashboard");
    const { dashboard } = await call("/api/pivot/dashboard", { id: open.pivot.id, dashboard: wanted || null, title: open.pivot.name || label(open.pivot.file) });
    await refresh();
    go("dashboard", dashboard);
  });

  // The rows that a number was calculated from.
  const behind = attempt(async asked => {
    const dialog = page("dialog"), { conditions, measure, value } = asked, seen = conditions.filter(c => c.name !== undefined), words = seen.map(c => c.name).join(", ") || "All of it";
    const close = () => { dialog.classList.remove("wide"); dialog.close(); };
    const body = h("div", { class: "behind-rows" }, h("p", { class: "hint" }, "Getting the rows"));
    dialog.classList.add("wide");
    dialog.replaceChildren(h("h2", {}, `${words}: ${value}`), h("p", {}, asked.label), body, h("div", { class: "ways" }, button("Close", close, "main")));
    dialog.oncancel = () => dialog.classList.remove("wide");
    dialog.showModal();
    let found;
    try { found = await call("/api/pivot/behind", { id: open.pivot.id, measure, conditions }); } catch (e) { if (!e.message) throw e; return body.replaceChildren(h("p", { class: "hint" }, e.message)); }
    const right = found.columns.map((_c, i) => found.rows.every(r => r[i] === null || typeof r[i] === "number"));
    dialog.querySelector("p").textContent = `${asked.label}, from ${amount(found.row_count, "row")} of ${label(found.file)}`;
    body.replaceChildren(h("div", { class: "scroll data", tabindex: 0 }, h("table", {}, h("thead", {}, h("tr", {}, h("th", { class: "row" }, ""), found.columns.map((c, i) => h("th", { scope: "col", class: right[i] ? "right" : null }, c)))),
      h("tbody", {}, found.rows.map((row, i) => h("tr", {}, h("th", { class: "row", scope: "row" }, String(found.row_numbers[i])), row.map((v, j) => v === null || v === "" ? h("td", { class: "blank" }, "blank") : h("td", { class: right[j] ? "right" : null }, String(v)))))))), found.row_count > found.rows.length ? h("p", { class: "hint" }, `The first ${found.rows.length} are shown. The Excel file has all of them.`) : "");
    dialog.querySelector(".ways").prepend(button("Save them as an Excel file", attempt(async () => { const { saved_file: file } = await call("/api/pivot/behind", { id: open.pivot.id, measure, conditions, save: `Rows of ${words}`.slice(0, 70) }); close(); tell("The rows are saved.", "Open them", () => openFile(file)); }), "", "sheet"));
  });

  return { draw, message };
}
