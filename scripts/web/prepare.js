"use strict";
/* exported createPrepare */
// The page on which a table is changed step by step. Every form and every menu only writes one line in
// plain words, such as: split "name" at " " into "first", "last". The server does what it says.

function createPrepare({ h, icon, button, link, field, select, call, attempt, tell, trouble, choose, go, app, refresh, amount, number, label, preview, conditions, shown }) {
  const page = selector => document.querySelector(selector);
  const drafts = new Map();
  let work = null, functions = null;

  const isShown = () => work && shown() === `prepare|${work.asked}`;
  // Names always go in quotes, so that a column can be called "in" or "Unit price, net".
  const q = name => `"${String(name).replaceAll('"', '""')}"`;
  const all = names => names.map(q).join(", ");
  const inFormula = name => `[${name}]`;
  const asFormulaValue = value => /^-?\d+(\.\d+)?$/.test(value.trim()) ? value.trim() : /^\[.+\]$/.test(value.trim()) ? value.trim() : q(value.trim());

  // ---------------------------------------------------------------- the page

  async function draw(id) {
    const { file, steps, made } = await call("/api/prepare/open", { file: id });
    if (shown() !== `prepare|${id}`) return;
    work = { asked: id, file, made, saved: JSON.stringify(steps), steps: drafts.get(file) ?? steps, until: null, table: null, form: null, busy: false, saving: null };
    page("main").replaceChildren(h("div", { class: "view" },
      h("header", { class: "head" }, h("div", {}, h("h1", {}, `Prepare ${label(file)}`), h("p", { class: "about" }, "Reading the file")), h("div", { class: "actions" }, button("Back to the file", () => go("file", made && id === made ? made : file), "quiet", "back"), h("span", { class: "save" }))),
      h("div", { class: "work" }, h("section", { class: "sheet", "aria-label": "The table after these steps" }), h("aside", { class: "tools steps-side" }))));
    await look();
  }

  // Asks for the table after the steps. Only the newest question counts.
  let asked = 0;
  async function ask(steps, until) {
    const mine = work, turn = ++asked;
    mine.busy = true;
    page(".sheet")?.classList.add("later");
    try {
      const seen = await call("/api/prepare/look", { file: mine.file, steps, until });
      return work === mine && turn === asked ? seen : null;
    } finally { if (turn === asked) { mine.busy = false; page(".sheet")?.classList.remove("later"); } }
  }

  async function look() {
    try {
      const seen = await ask(work.steps, work.until);
      if (seen) { work.table = seen; drawAll(); }
    } catch (e) {
      if (!e.message || !isShown()) throw e;
      page(".sheet").replaceChildren(h("div", { class: "report" }, h("h1", {}, "This file can't be read"), h("p", { class: "detail" }, e.message)));
      page(".about").textContent = "";
    }
  }

  function drawAll() {
    if (!isShown()) return;
    drawTable();
    drawSteps();
    const last = work.table.steps.at(-1), first = work.table.steps[0];
    page(".about").textContent = work.steps.length ? `${amount(first.row_count, "row")} and ${amount(first.column_count, "column")} became ${amount(last.row_count, "row")} and ${amount(last.column_count, "column")}` : `${amount(first.row_count, "row")}, ${amount(first.column_count, "column")}. The file itself stays as it is.`;
    const isNew = JSON.stringify(work.steps) !== work.saved || !work.made;
    page(".save").replaceChildren(button(work.saving ? "Saving" : work.made ? "Save the changes" : "Save the prepared version", save, "main"));
    page(".save .button").disabled = !work.steps.length || !isNew || Boolean(work.table.failed) || Boolean(work.saving);
  }

  // Takes new steps if they work. Returns the reason if the one at this place doesn't.
  async function take(steps, place, until = work.until) {
    const seen = await ask(steps, until);
    if (!seen) return null;
    if (seen.failed && seen.failed.step === place) return seen.failed.why;
    const before = new Set(work.table.columns.map(c => c.name)), fresh = seen.columns.map(c => c.name).filter(name => !before.has(name));
    Object.assign(work, { steps, until, table: seen, form: null, fresh: fresh.length < seen.columns.length ? fresh : [] });
    drafts.set(work.file, steps);
    drawAll();
    return null;
  }

  const add = attempt(async line => {
    const at = work.until ?? work.steps.length, mine = work;
    const why = await take([...work.steps.slice(0, at), line, ...work.steps.slice(at)], at, work.until === null ? null : at + 1);
    if (!why || work !== mine) return;
    if (work.form) { work.form.trouble = why; drawSteps(); } else tell(why);
  });

  const remove = attempt(async index => {
    const before = work.steps, until = work.until;
    await take(before.filter((_, i) => i !== index), -1, null);
    tell("The step is removed.", "Undo", attempt(() => take(before, -1, until)));
  });
  const swap = attempt(async (index, by) => {
    const steps = [...work.steps];
    [steps[index], steps[index + by]] = [steps[index + by], steps[index]];
    await take(steps, -1, index + by + 1);
  });

  const save = attempt(async () => {
    const run = work.saving = crypto.randomUUID(), mine = work;
    drawAll();
    try {
      let result = await call("/api/prepare/save", { file: mine.file, steps: mine.steps, run });
      if (result.changed_by_hand) {
        if (!await choose("Somebody has changed the prepared version by hand", "Saving makes it again from the original and these steps. What was changed by hand gets lost.", [[true, "Make it again", "main"], [null, "Keep it", "quiet"]])) return;
        result = await call("/api/prepare/save", { file: mine.file, steps: mine.steps, replace: true, run });
      }
      drafts.delete(mine.file);
      await refresh();
      if (work === mine) go("file", result.id);
      tell(`${amount(mine.steps.length, "step")} saved. They are done again by themselves when the file changes.`);
    } finally { mine.saving = null; if (work === mine) drawAll(); }
  });

  // ---------------------------------------------------------------- the table

  function drawTable() {
    const { columns, rows, row_count: count, column_count: width, failed } = work.table, right = columns.map(c => c.kind === "number"), box = page(".sheet"), old = box.querySelector(".data"), place = old && [old.scrollLeft, old.scrollTop];
    const head = (c, i) => {
      const quality = h("i", { class: c.blank ? "quality gaps" : "quality" });
      quality.style.setProperty("--part", count ? (count - c.blank) / count : 1);
      return h("th", { scope: "col", class: [right[i] && "right", work.fresh?.includes(c.name) && "fresh"].filter(Boolean).join(" ") || null }, h("button", { type: "button", "aria-haspopup": "menu", onclick: event => openMenu(event.currentTarget, c) }, h("span", {}, c.name), h("small", {}, c.kind, c.blank ? h("span", { class: "gaps" }, `, ${number(c.blank)} blank`) : ""), quality));
    };
    const until = work.until === null ? work.steps.length : work.until, shownSteps = failed ? Math.min(until, failed.step) : until;
    box.replaceChildren(
      h("div", { class: "scroll data", tabindex: 0, role: "region", "aria-label": "The first rows" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", { class: "row", scope: "col" }, h("span", { hidden: true }, "Row")), columns.map(head))),
        h("tbody", {}, rows.map((row, r) => h("tr", {}, h("th", { class: "row", scope: "row" }, String(r + 1)), row.map((value, i) => value === null || value === "" ? h("td", { class: right[i] ? "right blank" : "blank" }, "blank")
          : h("td", { class: right[i] ? "right" : null, title: String(value).length > 40 ? String(value) : null }, value === true ? "yes" : value === false ? "no" : String(value)))))))),
      h("div", { class: "under" }, h("span", {}, `${count > rows.length ? `The first ${rows.length} of ${amount(count, "row")}` : `All ${amount(count, "row")}`}${width > columns.length ? `, ${number(width - columns.length)} more columns aren't shown` : ""}`),
        h("span", {}, shownSteps === 0 ? "Before the first step" : work.until === null && !failed ? "After all steps" : `After step ${shownSteps}`)));
    const data = box.querySelector(".data"), fresh = box.querySelector("th.fresh");
    if (place) [data.scrollLeft, data.scrollTop] = place;
    // A new column is usually at the far end. It comes into view by itself.
    if (fresh) {
      data.scrollLeft = Math.max(0, Math.min(data.scrollLeft, fresh.offsetLeft - 80));
      const over = fresh.offsetLeft + fresh.offsetWidth - data.scrollLeft - data.clientWidth;
      if (over > 0) data.scrollLeft += over + 12;
    }
  }

  // ---------------------------------------------------------------- the menu of a column

  function closeMenu(back = false) {
    const box = page(".column-menu");
    if (!box) return;
    box.remove();
    removeEventListener("pointerdown", closeMenu.outside, true);
    if (back) closeMenu.from?.focus({ preventScroll: true });
  }

  function openMenu(from, column) {
    const isOpen = page(".column-menu") && closeMenu.from === from;
    closeMenu();
    if (isOpen) return;
    const { name, kind, blank } = column, does = (text, line) => ({ text, act: () => add(line) }), form = (text, id, draft) => ({ text: `${text}`, more: true, act: () => openForm(id, { column: name, columns: [name], ...draft }) });
    const made = (text, suffix, formula) => does(text, `add ${q(`${name} ${suffix}`)} = ${formula}`), f = inFormula(name);
    const groups = [
      [form("Rename", "rename"), does("Remove", `remove columns ${q(name)}`), form("Move", "move")],
      [does(kind === "number" ? "Lowest first" : kind === "text" ? "Sort A to Z" : "Oldest first", `sort by ${q(name)}`), does(kind === "number" ? "Highest first" : kind === "text" ? "Sort Z to A" : "Newest first", `sort by ${q(name)} descending`), form("Only some rows", "rows"), does("Remove duplicates", `remove duplicates by ${q(name)}`)],
      [form("Replace values", "replace"), blank ? form(`Fill ${amount(blank, "blank")}`, "fill") : null, form("Change the type", "kind", { to: kind === "text" ? "number" : "text" })],
      kind === "text" ? [form("Split", "split"), does("Remove extra spaces", `trim ${q(name)}`), form("Upper and lower case", "tidy", { how: "title case" })] : null,
      kind === "date" ? [made("Add the year", "year", `year(${f})`), made("Add the month", "month", `startofmonth(${f})`), made("Add the weekday", "weekday", `weekday(${f})`), form("Other parts of the date", "date")] : null,
      kind === "number" ? [form("Calculate with it", "formula", { name: "", formula: `${f} * ` }), made("Add its share of the total", "share", `${f} / total(${f})`), form("Compare with other rows", "window", { of: name })] : null,
      [form("Group by it", "group"), form("Turn columns into rows", "unpivot"), kind === "text" || kind === "date" ? form("Turn its values into columns", "pivot") : null],
    ].filter(Boolean).map(group => group.filter(Boolean));
    const facts = h("div", { class: "column-facts" }, h("p", { class: "hint" }, "Looking at the column"));
    const box = h("div", { class: "column-menu", role: "menu", "aria-label": name, onkeydown: event => {
      const items = [...box.querySelectorAll("[role=menuitem]")], at = items.indexOf(document.activeElement);
      if (event.key === "Escape") { event.preventDefault(); closeMenu(true); }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); items[(at + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length].focus(); }
      if (event.key === "Tab") closeMenu();
    } }, h("header", {}, h("b", {}, name), h("small", {}, kind)), facts, groups.map(group => h("div", { role: "group" }, group.map(item => h("button", { type: "button", role: "menuitem", onclick: () => { closeMenu(); item.act(); } }, h("span", {}, item.text), item.more ? icon("next") : null)))));
    document.body.append(box);
    const place = from.getBoundingClientRect();
    const settle = () => {
      box.style.setProperty("left", `${Math.max(8, Math.min(place.left, innerWidth - box.offsetWidth - 8))}px`);
      box.style.setProperty("top", `${Math.max(8, Math.min(place.bottom + 4, innerHeight - box.offsetHeight - 8))}px`);
    };
    settle();
    closeMenu.from = from;
    closeMenu.outside = event => { if (!box.contains(event.target) && !from.contains(event.target)) closeMenu(); };
    addEventListener("pointerdown", closeMenu.outside, true);
    box.querySelector("[role=menuitem]").focus({ preventScroll: true });
    call("/api/prepare/column", { column: name, until: work.until }).then(seen => { if (facts.isConnected) { facts.replaceChildren(...factsOf(seen)); settle(); } }, () => facts.remove());
  }

  function factsOf({ kind, blank, different, spread, common, lowest, highest, average, filled }) {
    const exact = value => typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : value, bars = spread ?? [], top = Math.max(...bars.map(b => b.count), 1);
    const bar = b => { const box = h("i", { title: `${exact(b.from)} to ${exact(b.to)}: ${amount(b.count, "row")}` }); box.style.setProperty("--part", b.count / top); return box; };
    return [
      bars.length > 1 ? h("div", { class: "spread", role: "img", "aria-label": "How the values are spread" }, bars.map(bar)) : null,
      h("p", {}, [different === filled && filled > 1 ? "every value is different" : `${number(different)} different`, blank ? `${number(blank)} blank` : "no blanks", kind === "number" && average !== undefined ? `average ${exact(average)}` : null].filter(Boolean).join(", ")),
      lowest !== undefined ? h("p", {}, `from ${exact(lowest)} to ${exact(highest)}`) : null,
      common && different < filled ? h("p", {}, `mostly ${common.slice(0, 3).map(c => `“${c.value}” (${number(c.count)})`).join(", ")}`) : null,
    ].filter(Boolean);
  }

  // ---------------------------------------------------------------- the list of steps

  // "split "name" at " " into ..." with the names set apart instead of quotes.
  const said = step => step.split(/"((?:[^"]|"")*)"/).map((part, i) => i % 2 ? h("b", {}, part.replaceAll('""', '"').replace(/^\s+$/, spaces => spaces.length === 1 ? "a space" : "spaces") || "nothing") : part);

  function drawSteps() {
    const box = page(".steps-side");
    if (!box || !isShown()) return;
    const { steps, table, until, form } = work, active = document.activeElement?.closest?.(".steps-side") ? [...box.querySelectorAll("button, select, input, textarea")].indexOf(document.activeElement) : -1;
    const entry = (step, i) => {
      const failed = table.failed?.step === i, after = table.steps[i + 1], before = table.steps[i], isChosen = until === i + 1, skipped = table.failed && i > table.failed.step;
      const change = after && before && after.row_count !== before.row_count ? `${number(before.row_count)} rows became ${number(after.row_count)}` : null;
      return h("li", { class: [failed && "failed", skipped && "skipped", isChosen && "now"].filter(Boolean).join(" ") || null },
        work.editing === i ? editLine(step, i) : h("button", { type: "button", class: "line", "aria-pressed": String(isChosen), title: "See the table after this step", onclick: () => see(isChosen ? null : i + 1) }, h("span", {}, said(step)), failed ? h("small", {}, table.failed.why) : [change, after?.note].filter(Boolean).length ? h("small", {}, [change, after.note].filter(Boolean).join(". ")) : null),
        work.editing === i ? null : h("button", { type: "button", class: "iconly", "aria-label": `Remove the step ${step}`, title: "Remove it", onclick: () => remove(i) }, icon("close")),
        isChosen || failed ? h("div", { class: "more" }, link("Edit", () => { work.editing = i; drawSteps(); page(".edit-line input")?.focus(); }), i > 0 ? link("Move up", () => swap(i, -1)) : null, i < steps.length - 1 ? link("Move down", () => swap(i, 1)) : null) : null);
    };
    box.replaceChildren(
      h("section", { class: "panel" }, h("header", {}, h("h2", {}, steps.length ? amount(steps.length, "step") : "No steps yet"), steps.length ? null : h("p", {}, "Click on a column to change it, or choose something below.")),
        steps.length ? h("ol", { class: "recipe" }, steps.map(entry)) : null,
        until !== null && !table.failed ? h("p", { class: "hint" }, "You see the table after the marked step. A new step goes right behind it. ", link("Show the end", () => see(null))) : null),
      form ? formPanel() : chooser());
    if (active >= 0) box.querySelectorAll("button, select, input, textarea")[active]?.focus({ preventScroll: true });
  }

  const see = attempt(async until => { work.until = until; work.fresh = []; await look(); });

  function editLine(step, i) {
    const box = h("input", { type: "text", spellcheck: "false", "aria-label": "The step", value: step }), problem = h("div", {});
    return h("form", { class: "edit-line", onsubmit: attempt(async event => {
      event.preventDefault();
      const why = await take(work.steps.map((s, j) => j === i ? box.value.trim() : s), i);
      if (why) problem.replaceChildren(trouble(why)); else { work.editing = null; drawSteps(); }
    }) }, box, problem, h("div", {}, h("button", { class: "button" }, "Change it"), link("Cancel", () => { work.editing = null; drawSteps(); })));
  }

  // ---------------------------------------------------------------- the forms for new steps

  const columnsNow = () => work.table.columns;
  const kindOf = name => columnsNow().find(c => c.name === name)?.kind;
  const draftOf = () => work.form.draft;
  const change = changes => { Object.assign(draftOf(), changes); work.form.trouble = null; drawSteps(); };
  const note = (key, value) => { draftOf()[key] = value; work.form.trouble = null; const main = page(".step-form .main"); if (main) main.disabled = !FORMS[work.form.id].step(draftOf()); };

  const pickColumn = (text, key, of = () => true) => { const fitting = columnsNow().filter(of), draft = draftOf(); if (!fitting.some(c => c.name === draft[key])) draft[key] = fitting[0]?.name; return field(text, select("", fitting.map(c => [c.name, c.name]), draft[key], value => change({ [key]: value }))); };
  const pickOne = (text, key, entries) => { const draft = draftOf(); draft[key] ??= entries[0][0]; return field(text, select("", entries, draft[key], value => change({ [key]: value }))); };
  const word = (text, key, example = "", hint = null, extra = {}) => field(text, h("input", { type: "text", spellcheck: "false", autocomplete: "off", placeholder: example, value: draftOf()[key] ?? "", oninput: event => note(key, event.target.value), ...extra }), hint);
  const tick = (text, key, hint = null) => h("label", { class: "pick" }, h("input", { type: "checkbox", checked: Boolean(draftOf()[key]), onchange: event => change({ [key]: event.target.checked }) }), h("span", {}, text, hint ? h("small", {}, hint) : null));
  function pickColumns(text, key = "columns", names = columnsNow().map(c => c.name)) {
    const chosen = draftOf()[key] = (draftOf()[key] ?? []).filter(name => names.includes(name));
    return h("fieldset", {}, h("legend", {}, text), h("div", { class: "picks" }, names.map(name => h("label", { class: "pick" }, h("input", { type: "checkbox", checked: chosen.includes(name), onchange: event => change({ [key]: event.target.checked ? [...chosen, name] : chosen.filter(c => c !== name) }) }), h("span", {}, name)))),
      names.length > 6 ? h("p", { class: "hint" }, link("All", () => change({ [key]: [...names] })), " ", link("None", () => change({ [key]: [] }))) : null);
  }

  // Values that the column has are offered while typing.
  const common = new Map();
  function valueField(text, key, column, example = "") {
    const id = `${work.file}|${column}|${work.steps.length}`, list = h("datalist", { id: `values-${key}` }, (common.get(id) ?? []).map(value => h("option", { value })));
    if (column && !common.has(id)) { common.set(id, []); call("/api/prepare/column", { column, until: work.until }).then(seen => { common.set(id, (seen.common ?? []).map(c => c.value)); if (list.isConnected) list.replaceChildren(...common.get(id).map(value => h("option", { value }))); }, () => {}); }
    return h("div", {}, word(text, key, example, null, { list: `values-${key}` }), list);
  }

  const MEASURES = [["total", "The total of"], ["average", "The average of"], ["highest", "The highest"], ["lowest", "The lowest"], ["number of rows", "The number of rows"], ["number of different", "The number of different"]];
  const needsColumn = what => what !== "number of rows";
  const measureLine = ({ what, of }) => needsColumn(what) ? `${what} ${q(of)}` : what;
  const numbersOnly = c => c.kind === "number", withDate = c => c.kind === "date", withText = c => c.kind === "text";
  function measurePicker(draft, set) {
    const fitting = columnsNow().filter(c => draft.what === "number of different" || numbersOnly(c));
    draft.what ??= columnsNow().some(numbersOnly) ? "total" : "number of rows";
    if (needsColumn(draft.what) && !fitting.some(c => c.name === draft.of)) draft.of = fitting[0]?.name;
    return [select("What to calculate", MEASURES.filter(([what]) => !needsColumn(what) || what === "number of different" || columnsNow().some(numbersOnly)), draft.what, what => set({ what })), needsColumn(draft.what) ? select("Column", fitting.map(c => [c.name, c.name]), draft.of, of => set({ of })) : null];
  }

  const otherFiles = () => app.files.filter(f => f.id !== work.file && f.id !== work.made);
  const theirs = new Map();
  function columnsOfOther(file) {
    if (!file) return [];
    if (!theirs.has(file)) { theirs.set(file, null); preview(file).then(data => { theirs.set(file, data.columns.map(c => c.name)); if (work?.form) drawSteps(); }, () => theirs.set(file, [])); }
    return theirs.get(file) ?? [];
  }

  // "is", "is at least" and the others, written for a rule or for a formula.
  const testField = (draft, kind) => { const fitting = Object.entries(conditions).filter(([id]) => kind === "text" ? !["least", "most", "between"].includes(id) : kind === "yes or no" ? ["is", "isnt", "blank", "filled"].includes(id) : id !== "contains"); if (!fitting.some(([id]) => id === draft.test)) draft.test = fitting[0][0]; return fitting.map(([id, [text]]) => [id, text]); };
  const formulaTest = { is: (c, a) => `${c} = ${a}`, isnt: (c, a) => `${c} <> ${a}`, contains: (c, a) => `contains(${c}, ${a})`, least: (c, a) => `${c} >= ${a}`, most: (c, a) => `${c} <= ${a}`, blank: c => `isblank(${c})`, filled: c => `not isblank(${c})` };
  const formulaTests = kind => [["is", "is"], ["isnt", "is not"], ...(kind === "text" ? [["contains", "contains"]] : [["least", "is at least"], ["most", "is at most"]]), ["blank", "is blank"], ["filled", "is filled in"]];

  const FORMS = {
    rows: {
      group: "Rows", name: "Only some rows",
      fields: d => { const c = pickColumn("Look at", "column"), kind = kindOf(d.column), tests = testField(d, kind), many = conditions[d.test][1], example = kind === "date" ? "2025-03" : kind === "number" ? "100" : ""; d.mode ??= "keep"; return [pickOne("What to do", "mode", [["keep", "Keep the rows where"], ["remove", "Remove the rows where"]]), c, field("It", select("", tests, d.test, test => change({ test }))), many ? valueField(many === 2 ? "From" : "Value", "a", kind === "text" ? d.column : null, d.test === "among" ? "open, shipped" : example) : null, many === 2 ? word("To", "b", example) : null]; },
      step: d => conditions[d.test]?.[1] >= 1 && !d.a?.trim() || conditions[d.test]?.[1] === 2 && !d.b?.trim() ? null : `${d.mode} rows where ${conditions[d.test][2](q(d.column), d.a?.trim(), d.b?.trim())}`,
    },
    duplicates: { group: "Rows", name: "Remove duplicates", fields: d => [pickOne("Two rows are the same", "by", [["row", "If everything in them is the same"], ["columns", "If these columns are the same"]]), d.by === "columns" ? pickColumns("Columns") : null], step: d => d.by === "columns" ? d.columns?.length ? `remove duplicates by ${all(d.columns)}` : null : "remove duplicates" },
    sort: {
      group: "Rows", name: "Sort",
      fields: d => { d.by ??= [{ column: d.column ?? columnsNow()[0]?.name, down: false }]; return [d.by.map((level, i) => h("div", { class: "pair" }, select(i ? "Then by" : "Sort by", columnsNow().map(c => [c.name, c.name]), level.column, column => { level.column = column; change({}); }), select("Order", [["", "Lowest or A first"], ["down", "Highest or Z first"]], level.down ? "down" : "", down => { level.down = Boolean(down); change({}); }), i ? h("button", { type: "button", class: "iconly", "aria-label": "Leave this out", onclick: () => { d.by.splice(i, 1); change({}); } }, icon("close")) : h("span", {}))), d.by.length < 3 ? button("Then by", () => { d.by.push({ column: columnsNow().find(c => !d.by.some(b => b.column === c.name))?.name ?? columnsNow()[0].name, down: false }); change({}); }, "quiet", "plus") : null]; },
      step: d => `sort by ${d.by.map(level => `${q(level.column)}${level.down ? " descending" : ""}`).join(", ")}`,
    },
    ends: {
      group: "Rows", name: "First or last rows",
      fields: d => [pickOne("What to do", "what", [["keep the first", "Keep the first rows"], ["keep the last", "Keep the last rows"], ["remove the first", "Remove the first rows"], ["remove the last", "Remove the last rows"], ["highest", "Keep the rows with the highest"], ["lowest", "Keep the rows with the lowest"]]), ["highest", "lowest"].includes(d.what) ? pickColumn("Column", "column", c => c.kind !== "text") : null, word("How many", "count", "100", null, { inputmode: "numeric" })],
      step: d => /^[1-9]\d*$/.test(d.count?.trim() ?? "") ? ["highest", "lowest"].includes(d.what) ? `keep the ${d.count.trim()} rows with the ${d.what} ${q(d.column)}` : `${d.what} ${d.count.trim()} rows` : null,
    },
    names: { group: "Rows", name: "Use a row as the names", about: "For files with a title above the table. The rows above it are removed.", fields: () => word("Which row holds the names", "row", "2", null, { inputmode: "numeric" }), step: d => /^[1-9]\d*$/.test(d.row?.trim() ?? "") ? `use row ${d.row.trim()} as the names` : null },
    append: { group: "Rows", name: "Add rows of another file", fields: () => [otherFiles().length ? pickOne("File", "file", otherFiles().map(f => [f.id, label(f.id)])) : h("p", { class: "hint" }, "There is no other file here yet."), h("p", { class: "hint" }, "Columns with the same name go under each other.")], step: d => d.file ? `add rows from ${q(d.file)}` : null },
    number: { group: "Rows", name: "Number the rows", fields: () => word("Name of the new column", "name", "no"), step: d => d.name?.trim() ? `number the rows as ${q(d.name.trim())}` : null },

    rename: { group: "Columns", name: "Rename", fields: d => [pickColumn("Column", "column"), word("New name", "to", d.column)], step: d => d.to?.trim() && d.to.trim() !== d.column ? `rename ${q(d.column)} to ${q(d.to.trim())}` : null },
    keep: { group: "Columns", name: "Remove or keep", fields: () => [pickOne("What to do", "mode", [["remove", "Remove these columns"], ["keep", "Keep only these columns"]]), pickColumns("Columns")], step: d => d.columns?.length ? `${d.mode} columns ${all(d.columns)}` : null },
    move: { group: "Columns", name: "Move", fields: d => [pickColumn("Column", "column"), pickOne("Where to", "to", [["first", "To the beginning"], ["last", "To the end"], ["before", "Before another column"], ["after", "After another column"]]), ["before", "after"].includes(d.to) ? pickColumn("Which one", "beside", c => c.name !== d.column) : null], step: d => ["before", "after"].includes(d.to) ? `move ${q(d.column)} ${d.to} ${q(d.beside)}` : `move ${q(d.column)} ${d.to}` },
    split: {
      group: "Columns", name: "Split",
      fields: d => [pickColumn("Column", "column"), pickOne("Where", "at", [[" ", "At a space"], [",", "At a comma"], [";", "At a semicolon"], ["-", "At a dash"], ["/", "At a slash"], ["other", "At another sign"], ["after", "After a number of letters"]]), d.at === "other" ? word("Sign", "sign") : d.at === "after" ? word("After how many", "count", "2", null, { inputmode: "numeric" }) : tick("From the end", "last", "“Anna Maria Lee” becomes “Anna Maria” and “Lee”."), word("Names of the new columns", "into", "first name, last name")],
      step: d => { const names = (d.into ?? "").split(",").map(n => n.trim()).filter(Boolean), how = d.at === "after" ? /^[1-9]\d*$/.test(d.count ?? "") ? `after ${d.count} letters` : null : d.at === "other" ? d.sign ? `at ${d.last ? "the last " : ""}${q(d.sign)}` : null : `at ${d.last ? "the last " : ""}${q(d.at)}`; return names.length > 1 && how ? `split ${q(d.column)} ${how} into ${all(names)}` : null; },
    },
    join: { group: "Columns", name: "Join", about: "Put texts from several columns into one.", fields: () => [pickColumns("Columns, in the order you tick them"), word("Between them", "sign", "a space"), word("Name of the new column", "name", "full name")], step: d => d.columns?.length > 1 && d.name?.trim() ? `join ${all(d.columns)} with ${q(d.sign || " ")} as ${q(d.name.trim())}` : null },

    replace: { group: "Values", name: "Replace", fields: d => [pickColumn("In the column", "column"), valueField("Replace", "old", kindOf(d.column) === "text" ? d.column : null, "Leave it empty for blanks"), word("With", "new", "Leave it empty for a blank"), kindOf(d.column) === "text" ? tick("Also inside longer texts", "inside", "“€” in “12 €”, for example.") : null], step: d => d.old || d.new ? `replace ${d.inside && d.old ? "text " : ""}${d.old ? q(d.old) : "blank"} with ${d.new ? q(d.new) : d.inside ? '""' : "blank"} in ${q(d.column)}` : null },
    fill: { group: "Values", name: "Fill blanks", fields: d => { const isNumber = kindOf(d.column) === "number"; return [pickColumn("In the column", "column"), pickOne("With", "how", [["the value above", "The value above"], ["the value below", "The value below"], ...(isNumber ? [["the average", "The average"], ["the median", "The median, the middle value"]] : []), ["the most common value", "The most common value"], ["own", "Something I type"]]), d.how === "own" ? word("Value", "value", isNumber ? "0" : "unknown") : null]; }, step: d => d.how === "own" ? d.value?.trim() ? `fill blanks in ${q(d.column)} with ${q(d.value.trim())}` : null : `fill blanks in ${q(d.column)} with ${d.how}` },
    kind: { group: "Values", name: "Change the type", fields: d => [pickColumns("Columns"), pickOne("Into", "to", [["number", "Numbers"], ["whole number", "Whole numbers"], ["date", "Dates"], ["text", "Text"], ["yes or no", "Yes or no"]]), d.to === "date" ? tick("The day comes first", "day", "05/06/2024 is the 5th of June. Usually this is found out from the other dates.") : null], step: d => d.columns?.length ? `change ${all(d.columns)} to ${d.to}${d.to === "date" && d.day ? ", the day comes first" : ""}` : null },
    tidy: { group: "Values", name: "Clean up text", fields: () => [pickOne("What to do", "how", [["trim", "Remove extra spaces"], ["title case", "Write It Like This"], ["upper case", "WRITE IT LIKE THIS"], ["lower case", "write it like this"]]), pickColumns("Columns", "columns", columnsNow().filter(withText).map(c => c.name))], step: d => d.columns?.length ? d.how === "trim" ? `trim ${all(d.columns)}` : `change ${all(d.columns)} to ${d.how}` : null },

    formula: { group: "New column", name: "Calculate", fields: formulaFields, step: d => d.name?.trim() && d.formula?.trim() ? `add ${q(d.name.trim())} = ${d.formula.trim().replace(/^=\s*/, "").replace(/\s+/g, " ")}` : null },
    cases: {
      group: "New column", name: "If … then", fields: caseFields,
      step: d => { if (!d.name?.trim() || !d.cases?.length || d.cases.some(c => !c.then?.trim() || !["blank", "filled"].includes(c.test) && !c.a?.trim())) return null; return `add ${q(d.name.trim())} = ${d.cases.reduceRight((rest, c) => `if(${formulaTest[c.test](inFormula(c.column), asFormulaValue(c.a ?? ""))}, ${asFormulaValue(c.then)}, ${rest})`, d.otherwise?.trim() ? asFormulaValue(d.otherwise) : "blank")}`; },
    },
    date: { group: "New column", name: "Part of a date", fields: d => [columnsNow().some(withDate) ? pickColumn("Date", "column", withDate) : h("p", { class: "hint" }, "This table has no column with dates. Change the type of one first."), pickOne("Which part", "part", [["year", "Year"], ["quarter", "Quarter"], ["startofmonth", "Month, as a date"], ["month", "Month, as a number"], ["monthname", "Name of the month"], ["week", "Week"], ["weekday", "Weekday"], ["day", "Day of the month"], ["hour", "Hour"]]), word("Name of the new column", "name", `${d.column ?? "date"} ${d.part ?? "year"}`)], step: d => kindOf(d.column) === "date" ? `add ${q(d.name?.trim() || `${d.column} ${{ startofmonth: "month", monthname: "month name" }[d.part] ?? d.part}`)} = ${d.part}(${inFormula(d.column)})` : null },
    window: {
      group: "New column", name: "Compare with other rows",
      fields: d => [pickOne("What to add", "what", [["share", "Its share of the total"], ["rank", "Its rank, highest first"], ["running", "The running total"], ["previous", "The value in the row before"], ["difference", "The difference to the row before"], ["total", "The total of all"], ["average", "The average of all"]]), columnsNow().some(numbersOnly) ? pickColumn("Of", "of", numbersOnly) : h("p", { class: "hint" }, "This table has no column with numbers."), field("Separately for each", select("", [["", "No, over the whole table"], ...columnsNow().filter(c => c.name !== d.of).map(c => [c.name, c.name])], d.per ?? "", per => change({ per }))), ["running", "previous", "difference"].includes(d.what) ? h("p", { class: "hint" }, "It goes by the order of the rows. Sort them by date first.") : null, word("Name of the new column", "name", `${d.of ?? "amount"} ${d.what ?? "share"}`)],
      step: d => { if (!d.of || kindOf(d.of) !== "number") return null; const c = inFormula(d.of), per = d.per ? ` per ${inFormula(d.per)}` : "", formula = { share: `${c} / total(${c}${per})`, rank: `rank(${c}${per})`, running: `running(${c}${per})`, previous: `previous(${c}${per})`, difference: `${c} - previous(${c}${per})`, total: `total(${c}${per})`, average: `average(${c}${per})` }[d.what]; return `add ${q(d.name?.trim() || `${d.of} ${d.what}`)} = ${formula}`; },
    },
    lookup: {
      group: "New column", name: "Look up in another file", about: "Like VLOOKUP: finds the row that fits in another file and brings columns from there.",
      fields: d => { if (!otherFiles().length) return h("p", { class: "hint" }, "There is no other file here yet."); const file = pickOne("File", "file", otherFiles().map(f => [f.id, label(f.id)])), names = columnsOfOther(d.file); if (!names.length) return [file, h("p", { class: "hint" }, "Looking at its columns")]; const mine = pickColumn("Match this column", "column"); if (!names.includes(d.theirs)) d.theirs = names.find(n => n.toLowerCase() === d.column?.toLowerCase()) ?? names[0]; return [file, mine, field(`With this one in ${label(d.file)}`, select("", names.map(n => [n, n]), d.theirs, value => change({ theirs: value }))), pickColumns("Bring these columns", "bring", names.filter(n => n !== d.theirs))]; },
      step: d => d.file && d.bring?.length ? `add columns ${all(d.bring)} from ${q(d.file)} by ${d.column === d.theirs ? q(d.column) : `${q(d.column)} = ${q(d.theirs)}`}` : null,
    },

    group: {
      group: "Whole table", name: "Group", about: "One row for each value, with totals.",
      fields: d => { d.measures ??= [{}]; return [pickColumns("One row for each"), h("fieldset", {}, h("legend", {}, "Calculate"), d.measures.map((m, i) => h("div", { class: "pair rule" }, h("div", {}, measurePicker(m, changes => { Object.assign(m, changes); change({}); }), h("input", { type: "text", "aria-label": "Name of the column", placeholder: "Name of the column", value: m.name ?? "", oninput: event => { m.name = event.target.value; } })), d.measures.length > 1 ? h("button", { type: "button", class: "iconly", "aria-label": "Leave this out", onclick: () => { d.measures.splice(i, 1); change({}); } }, icon("close")) : h("span", {}))), button("Add another", () => { d.measures.push({}); change({}); }, "quiet", "plus"))]; },
      step: d => d.columns?.length && d.measures?.every(m => !needsColumn(m.what) || m.of) ? `group by ${all(d.columns)}: ${d.measures.map(m => `${measureLine(m)}${m.name?.trim() ? ` as ${q(m.name.trim())}` : ""}`).join(", ")}` : null,
    },
    unpivot: { group: "Whole table", name: "Columns into rows", about: "For tables with a column for each month, for example. Power BI calls it unpivot.", fields: d => [pickOne("Which columns", "mode", [["these", "These become rows"], ["others", "All but these become rows"]]), pickColumns(d.mode === "others" ? "These stay as they are" : "These become rows"), word("Name for the old column names", "names", "month"), word("Name for the values", "values", "amount")], step: d => d.columns?.length && d.names?.trim() && d.values?.trim() ? `unpivot ${d.mode === "others" ? "everything except " : ""}${all(d.columns)} into ${q(d.names.trim())}, ${q(d.values.trim())}` : null },
    pivot: { group: "Whole table", name: "Rows into columns", about: "Each value of a column becomes a column of its own.", fields: d => { d.measure ??= {}; return [pickColumn("Make columns from", "column"), h("div", { class: "field" }, h("span", {}, "Fill them with"), h("div", { class: "stack" }, measurePicker(d.measure, changes => { Object.assign(d.measure, changes); change({}); }))), pickColumns("One row for each", "rows", columnsNow().map(c => c.name).filter(n => n !== d.column))]; }, step: d => d.rows?.length && (!needsColumn(d.measure?.what) || d.measure?.of) ? `pivot ${q(d.column)} with ${measureLine(d.measure)} by ${all(d.rows)}` : null },
    write: { name: "Write a step", about: "For people who know how a step is written.", fields: () => word("Step", "line", 'remove rows where "status" = cancelled'), step: d => d.line?.trim() || null },
  };

  function openForm(id, draft = {}) {
    work.form = { id, draft: { ...draft }, trouble: null };
    work.editing = null;
    drawSteps();
    const first = page(".step-form :is(select, input, textarea)");
    first?.focus({ preventScroll: true });
    page(".step-form")?.scrollIntoView({ block: "nearest" });
  }

  function chooser() {
    const groups = Map.groupBy(Object.entries(FORMS).filter(([, form]) => form.group), ([, form]) => form.group);
    return h("section", { class: "panel chooser" }, h("h2", {}, "Add a step"), [...groups].map(([name, forms]) => h("div", {}, h("h3", {}, name), h("div", { class: "chips" }, forms.map(([id, form]) => h("button", { type: "button", onclick: () => openForm(id) }, form.name))))),
      h("p", { class: "hint" }, "Do you know what you want? ", link("Write the step yourself", () => openForm("write"))));
  }

  function formPanel() {
    const { id, draft, trouble: why } = work.form, form = FORMS[id], fields = form.fields(draft);
    return h("form", { class: "panel step-form", onsubmit: event => { event.preventDefault(); const line = form.step(draft); if (line && !work.busy) add(line); } },
      h("header", {}, h("h2", {}, h("button", { type: "button", class: "back", "aria-label": "Back to all steps", onclick: () => { work.form = null; drawSteps(); } }, icon("back")), form.name), form.about ? h("p", {}, form.about) : null),
      fields, why ? trouble(why) : null, h("button", { class: "button main", disabled: !form.step(draft) }, "Add this step"));
  }

  function formulaFields(d) {
    if (!functions) { functions = []; call("/api/prepare/functions", {}).then(found => { functions = found.functions; if (work?.form?.id === "formula") drawSteps(); }, () => {}); }
    const box = h("textarea", { rows: 3, spellcheck: "false", placeholder: "[price] * [quantity]", value: d.formula ?? "", oninput: event => note("formula", event.target.value) });
    const insert = (text, inside = false) => { const { selectionStart: from, selectionEnd: to } = box; box.setRangeText(text, from, to, "end"); note("formula", box.value); box.focus(); if (inside) { const start = from + text.indexOf("(") + 1; box.setSelectionRange(start, from + text.length - 1); } };
    return [word("Name of the new column", "name", "total"), field("Formula", box, "Columns go in square brackets, text in quotes. It works like in Excel."),
      h("div", { class: "form tight" }, select("Insert a column", [["", "Insert a column"], ...columnsNow().map(c => [c.name, c.name])], "", name => { insert(`[${name}]`); }), select("Insert a function", [["", "Insert a function"], ...functions.map(f => [f.example, f.example])], "", example => insert(example, true)))];
  }

  function caseFields(d) {
    d.cases ??= [{ column: d.column ?? columnsNow()[0]?.name }];
    const input = (c, key, text, example) => h("input", { type: "text", "aria-label": text, placeholder: example, value: c[key] ?? "", oninput: event => { c[key] = event.target.value; note("cases", d.cases); } });
    return [word("Name of the new column", "name", "size"), d.cases.map((c, i) => { const tests = formulaTests(kindOf(c.column)); if (!tests.some(([id]) => id === c.test)) c.test = tests[0][0]; return h("fieldset", { class: "case" }, h("legend", {}, i ? "Otherwise, if" : "If"), select("Column", columnsNow().map(x => [x.name, x.name]), c.column, column => { c.column = column; change({}); }), select("Has to be", tests, c.test, test => { c.test = test; change({}); }),
      ["blank", "filled"].includes(c.test) ? null : input(c, "a", "Value", kindOf(c.column) === "number" ? "100" : kindOf(c.column) === "date" ? "2025-03-31" : "open"), h("span", {}, "then"), input(c, "then", "Result", "big"), i ? h("button", { type: "button", class: "link", onclick: () => { d.cases.splice(i, 1); change({}); } }, "Leave this out") : null); }),
    button("Add another case", () => { d.cases.push({ column: d.cases.at(-1).column }); change({}); }, "quiet", "plus"), word("Otherwise", "otherwise", "small", "Without this, the others stay blank. A column can be a result too: [amount]")];
  }

  return { draw, close: () => closeMenu() };
}
