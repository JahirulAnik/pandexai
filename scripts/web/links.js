"use strict";
/* exported createLinks */
// The page on which tables are linked. Every table is a sheet of paper, and a link is a thread from the
// hole next to one column to the hole next to another one.

function createLinks({ h, icon, button, link, select, call, attempt, tell, trouble, go, refresh, amount, number, label, shown }) {
  const page = selector => document.querySelector(selector), SVG = "http://www.w3.org/2000/svg";
  const WIDTH = 190, ROW = 29, HEAD = 58, GAP = 30, EDGE = 28, SHOWN = 7;
  let model = null, first = null, chosen = null, open = new Set(), problem = null;

  const isShown = () => shown() === "links|";
  const keyOf = l => `${l.table}|${l.to}`;
  const name = id => { const at = id.lastIndexOf("::"); return at > 0 ? id.slice(at + 2) : label(id).replace(/\.[^.,]+$/, "").replace(/, (clean version|prepared|combined).*$/, ""); };

  async function draw() {
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Linked tables"), h("p", {}, "Connect your tables once, and every dashboard can use all of them together."))), h("p", { class: "hint", role: "status" }, "Reading your tables")));
    first = chosen = problem = null;
    const seen = await call("/api/links", {});
    if (isShown()) show(seen);
  }

  function show(seen) {
    model = seen;
    if (chosen && !model.links.some(l => keyOf(l) === chosen)) chosen = null;
    page(".view").replaceChildren(page(".view .head"), ...(model.tables.length > 1 ? [h("div", { class: "work" }, h("section", { class: "canvas scroll", "aria-label": "Tables and their links" }), h("aside", { class: "tools links-side" }))]
      : [h("div", { class: "nothing column" }, h("p", {}, "You need at least two tables, such as a list of orders and a list of customers. A workbook with several sheets works too."), button("Add data", () => go("add"), "main", "plus"))]));
    if (model.tables.length > 1) { drawCanvas(); drawSide(); }
  }

  // An action on the server that gives back the whole page.
  const change = (path, message, done) => attempt(async () => {
    try { show(await call(path, message)); problem = null; if (done) tell(done); refresh(); } catch (e) { if (!e.message || !isShown()) throw e; problem = e.message; first = null; drawCanvas(); drawSide(); }
  })();
  const add = (a, b) => { first = null; chosen = null; return change("/api/links/add", { table: a.table, column: a.column, to: b.table, to_column: b.column }); };

  // ---------------------------------------------------------------- the sheets and the threads

  // Orders on the left, what they look up to the right of them, and what isn't linked at the end.
  function places() {
    const level = new Map(), linked = new Set(model.links.flatMap(l => [l.table, l.to])), looksUp = model.links.filter(l => l.unique || l.to_unique).map(l => l.to_unique ? [l.table, l.to] : [l.to, l.table]);
    for (const id of linked) level.set(id, 0);
    for (let round = 0; round < linked.size; round += 1) for (const [from, to] of looksUp) if (level.get(to) <= level.get(from) && level.get(from) < 4) level.set(to, level.get(from) + 1);
    // A table that only shares a column, such as the targets of each region, stands next to the one it shares it with.
    const inOrder = new Set(looksUp.flat());
    for (const l of model.links) for (const [one, other] of [[l.table, l.to], [l.to, l.table]]) if (!inOrder.has(one) && inOrder.has(other)) level.set(one, Math.max(0, level.get(other) - 1));
    const columns = [];
    for (const table of model.tables) if (linked.has(table.id)) (columns[level.get(table.id)] ??= []).push(table);
    // The threads get as much room as there is.
    const full = columns.filter(Boolean), space = page(".canvas")?.clientWidth || 900, apart = Math.max(50, Math.min(130, (space - 2 * EDGE - full.length * WIDTH) / Math.max(1, full.length - 1))), found = new Map(), heightOf = t => HEAD + rowsOf(t).length * ROW + (t.columns.length > SHOWN ? ROW : 0) + 10;
    let right = EDGE, bottom = EDGE;
    full.forEach((tables, i) => {
      let y = EDGE;
      for (const table of tables) { found.set(table.id, { x: EDGE + i * (WIDTH + apart), y, height: heightOf(table) }); y += heightOf(table) + GAP; }
      bottom = Math.max(bottom, y);
      right = EDGE + (i + 1) * (WIDTH + apart);
    });
    // Short columns are moved down a little, so that the threads stay short.
    for (const tables of full) { const last = found.get(tables.at(-1).id), free = bottom - GAP - (last.y + last.height); for (const table of tables) found.get(table.id).y += Math.max(0, free) / 2; }
    const loose = model.tables.filter(t => !linked.has(t.id)), across = Math.max(1, Math.floor((space - EDGE) / (WIDTH + 28)));
    let y = bottom + (full.length ? 34 : 0), tallest = 0;
    loose.forEach((table, i) => {
      if (i && i % across === 0) { y += tallest + GAP; tallest = 0; }
      found.set(table.id, { x: EDGE + (i % across) * (WIDTH + 28), y, height: heightOf(table) });
      tallest = Math.max(tallest, heightOf(table));
      right = Math.max(right, EDGE + (i % across + 1) * (WIDTH + 28));
    });
    return { found, loose: loose.length ? bottom + 34 : null, width: right - (loose.length ? 0 : apart - EDGE), height: (loose.length ? y + tallest : bottom - GAP) + EDGE };
  }

  // The columns with a link are always there. The others follow as far as there is room.
  function rowsOf(table) {
    if (open.has(table.id) || table.columns.length <= SHOWN) return table.columns;
    const needed = new Set(model.links.flatMap(l => [[l.table, l.column], [l.to, l.to_column]]).filter(([id]) => id === table.id).map(([, column]) => column));
    const extra = [...table.columns].sort((a, b) => (b.kind === "ID" || b.unique) - (a.kind === "ID" || a.unique)).filter(c => !needed.has(c.name)).slice(0, Math.max(0, SHOWN - needed.size)).map(c => c.name);
    return table.columns.filter(c => needed.has(c.name) || extra.includes(c.name));
  }

  const svg = (tag, attributes, ...children) => { const e = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attributes)) if (v !== null) e.setAttribute(k, v); e.append(...children); return e; };
  const curve = (a, b) => { const reach = Math.max(38, Math.abs(b.x - a.x) * 0.45); return `M${a.x},${a.y}C${a.x + a.side * reach},${a.y} ${b.x + b.side * reach},${b.y} ${b.x},${b.y}`; };

  function drawCanvas() {
    const box = page(".canvas"), at = places(), scrolled = [box.scrollLeft, box.scrollTop], focused = document.activeElement?.dataset?.hole;
    const hole = (id, column, side) => {
      const { x, y } = at.found.get(id), rows = rowsOf(model.tables.find(t => t.id === id)), row = rows.findIndex(c => c.name === column);
      return { x: x + (side > 0 ? WIDTH : 0), y: y + (row < 0 ? 24 : HEAD + (row + 0.5) * ROW), side };
    };
    const ties = [];
    const threads = model.links.map(l => {
      const a = at.found.get(l.table), b = at.found.get(l.to), sides = a.x === b.x ? [1, 1] : a.x < b.x ? [1, -1] : [-1, 1];
      const from = hole(l.table, l.column, sides[0]), to = hole(l.to, l.to_column, sides[1]), isChosen = chosen === keyOf(l), state = `${isChosen ? " chosen" : ""}${l.missing ? " torn" : ""}`;
      // The thread is tied in the hole. Where many rows begin, it splits up before it gets there.
      const tie = (p, isOne) => svg("g", { class: `thread${state}` }, svg("path", { class: "line", d: isOne ? `M${p.x - p.side * 12},${p.y}H${p.x + p.side * 12}` : [-6, 0, 6].map(dy => `M${p.x + p.side * 12},${p.y}L${p.x},${p.y + dy}`).join("") + `M${p.x},${p.y}H${p.x - p.side * 12}` }), svg("circle", { class: "knot", cx: p.x - p.side * 12, cy: p.y, r: 4 }));
      ties.push(tie(from, l.unique), tie(to, l.to_unique));
      const d = curve({ ...from, x: from.x + from.side * 12 }, { ...to, x: to.x + to.side * 12 }), group = svg("g", { class: `thread${state}` }, svg("path", { class: "wide", d }), svg("path", { class: "line", d }));
      group.addEventListener("click", () => { chosen = isChosen ? null : keyOf(l); drawCanvas(); drawSide(); });
      return group;
    });
    const ends = new Set(model.links.flatMap(l => [`${l.table}|${l.column}`, `${l.to}|${l.to_column}`]));
    const sheets = model.tables.map(table => {
      const { x, y } = at.found.get(table.id), rows = rowsOf(table);
      const card = h("article", { class: "slip", "aria-label": name(table.id) },
        h("header", {}, h("b", { title: label(table.id) }, name(table.id)), table.versions.length > 1 ? select(`Version of ${name(table.id)}`, table.versions.map(v => [v, v === table.id ? "Original" : (label(v).split(", ").at(-1) ?? "").replace(/^./, c => c.toUpperCase())]), table.use, file => change("/api/links/use", { table: table.id, file })) : h("small", {}, table.problem ? "can't be read" : amount(table.rows, "row"))),
        rows.map(c => {
          const end = { table: table.id, column: c.name }, isFirst = first && first.table === table.id && first.column === c.name;
          return h("button", { type: "button", class: `column${ends.has(`${table.id}|${c.name}`) ? " linked" : ""}`, "data-hole": `${table.id}|${c.name}`, "aria-pressed": String(Boolean(isFirst)), title: c.unique ? "Every row has its own value here" : null,
            onpointerdown: event => pull(event, end), onclick: () => press(end) }, h("span", {}, c.name), h("small", {}, c.kind));
        }),
        table.columns.length > SHOWN ? h("button", { type: "button", class: "more", onclick: () => { open.has(table.id) ? open.delete(table.id) : open.add(table.id); drawCanvas(); } }, open.has(table.id) ? "Show fewer" : `${table.columns.length - rows.length} more columns`) : null);
      card.style.setProperty("left", `${x}px`);
      card.style.setProperty("top", `${y}px`);
      return card;
    });
    const area = h("div", { class: "area" }, svg("svg", { width: at.width, height: at.height, "aria-hidden": "true" }, ...threads), svg("svg", { class: "above", width: at.width, height: at.height, "aria-hidden": "true" }, ...ties, svg("path", { class: "pulled" })), at.loose !== null && model.links.length ? h("p", { class: "loose" }, "Not linked yet") : null, sheets);
    area.style.setProperty("width", `${at.width}px`);
    area.style.setProperty("height", `${at.height}px`);
    area.querySelector(".loose")?.style.setProperty("top", `${at.loose - 24}px`);
    box.replaceChildren(area);
    box.scrollTo(...scrolled);
    if (focused) box.querySelector(`[data-hole="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  }

  // ---------------------------------------------------------------- linking by hand

  let dragged = false;
  // One column after the other: this works with the keyboard and with a finger too.
  function press(end) {
    if (dragged) return;
    problem = null;
    if (!first || first.table === end.table) { first = first?.table === end.table && first.column === end.column ? null : end; chosen = null; drawCanvas(); drawSide(); return; }
    add(first, end);
  }

  function pull(event, from) {
    if (event.button || event.pointerType === "touch") return;
    dragged = false;
    const area = page(".area"), start = [event.clientX, event.clientY], card = event.currentTarget.closest(".slip");
    const move = moved => {
      if (!dragged && Math.hypot(moved.clientX - start[0], moved.clientY - start[1]) < 6) return;
      dragged = true;
      const box = area.getBoundingClientRect(), row = event.target.closest(".column"), side = moved.clientX - box.left > card.offsetLeft + WIDTH / 2 ? 1 : -1;
      const a = { x: card.offsetLeft + (side > 0 ? WIDTH - 12 : 12), y: card.offsetTop + row.offsetTop + ROW / 2, side };
      area.classList.add("pulling");
      area.querySelector(".pulled").setAttribute("d", curve(a, { x: moved.clientX - box.left, y: moved.clientY - box.top, side: -side }));
      for (const e of area.querySelectorAll(".over")) e.classList.remove("over");
      over(moved)?.classList.add("over");
    };
    const over = moved => { const e = document.elementFromPoint(moved.clientX, moved.clientY)?.closest(".column"); return e && !card.contains(e) ? e : null; };
    const end = moved => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", end);
      if (!dragged) return;
      setTimeout(() => { dragged = false; }, 0);
      const target = over(moved);
      if (!target) return drawCanvas();
      const at = target.dataset.hole.lastIndexOf("|");
      add(from, { table: target.dataset.hole.slice(0, at), column: target.dataset.hole.slice(at + 1) });
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", end);
  }

  // ---------------------------------------------------------------- what the links mean, in words

  function inWords(l) {
    const [a, b] = [name(l.table), name(l.to)];
    if (l.missing) return `One of the columns “${l.column}” and “${l.to_column}” isn't there any more. Remove this link, or choose another version of the table.`;
    if (!l.unique && !l.to_unique) return `“${l.column}” and “${l.to_column}” mean the same. A filter works for both tables, and numbers of both can stand next to each other.`;
    const [many, one] = l.to_unique ? [a, b] : [b, a];
    return `Every row in ${many} finds its row in ${one}, so charts about ${many} can use all columns of ${one}.`;
  }
  const fits = l => l.missing ? null : l.matched === l.filled ? `All ${amount(l.filled, "row")} find a match.` : `${number(l.matched)} of ${amount(l.filled, "row")} find a match.`;
  const lost = l => l.without?.length ? `Not found in ${name(l.to)}: ${l.without.join(", ")}${l.without_count > l.without.length ? ` and ${number(l.without_count - l.without.length)} more` : ""}.` : null;
  const pair = l => [h("b", {}, name(l.table)), icon("next"), h("b", {}, name(l.to))];
  const by = l => l.column === l.to_column ? `by ${l.column}` : `${l.column} is ${l.to_column}`;

  function drawSide() {
    const box = page(".links-side"), one = model.links.find(l => keyOf(l) === chosen), wanted = model.suggestions;
    box.replaceChildren(...[
      problem ? trouble(problem) : null,
      first ? h("div", { class: "panel" }, h("h2", {}, "Now the other table"), h("p", {}, "Press the column that means the same as ", h("b", {}, first.column), ` in ${name(first.table)}.`), button("Cancel", () => { first = null; drawCanvas(); drawSide(); })) : null,
      one ? h("div", { class: "panel" }, h("h2", { class: "pairing" }, pair(one)), h("p", {}, inWords(one)), h("p", {}, [fits(one), lost(one)].filter(Boolean).join(" ")),
        button("Remove this link", () => change("/api/links/remove", { table: one.table, to: one.to }, "The link is removed."), "", "bin")) : null,
      !first && !one && wanted.length ? h("div", { class: "panel" }, h("header", {}, h("h2", {}, wanted.length === 1 ? "These two belong together" : "These tables belong together"), h("p", {}, "Their columns have the same values.")),
        h("ul", { class: "pairs" }, wanted.map(l => h("li", {}, h("div", {}, h("span", { class: "pairing" }, pair(l)), h("small", {}, `${by(l)}. ${fits(l)}`)), button("Link", () => add({ table: l.table, column: l.column }, { table: l.to, column: l.to_column }))))),
        wanted.length > 1 ? button(`Link all ${wanted.length}`, () => change("/api/links/add", { links: wanted }, "Your tables are linked."), "main") : null) : null,
      !first && !one && !wanted.length ? h("p", { class: "hint" }, "Drag from one column to another to link two tables. Or press the two columns one after the other.") : null,
      model.links.length ? h("div", { class: "panel plain" }, h("h2", {}, amount(model.links.length, "link")), h("ul", { class: "pairs" }, model.links.map(l => h("li", {}, h("button", { type: "button", "aria-pressed": String(keyOf(l) === chosen), onclick: () => { chosen = keyOf(l) === chosen ? null : keyOf(l); first = null; drawCanvas(); drawSide(); } }, h("span", { class: "pairing" }, pair(l)), h("small", { class: l.missing ? "bad" : null }, l.missing ? "A column is missing" : by(l))))))) : null,
      !first && !one && model.links.length ? h("p", { class: "hint" }, "Every dashboard of these tables can use the others now. ", link("Go to your files", () => go("home"))) : null,
    ].filter(Boolean));
  }

  return { draw };
}
