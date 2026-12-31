"use strict";
/* exported createFigures */
// Key figures: a number that is explained once, and used by its name from then on. While it is being written,
// the chart next to it shows what it says about a real table.

function createFigures({ h, icon, button, link, field, select, call, attempt, tell, trouble, choose, go, app, refresh, amount, label, preview, usualFile, shown }) {
  const page = selector => document.querySelector(selector);
  const KINDS = [["total", "The total of"], ["average", "The average of"], ["highest", "The highest"], ["lowest", "The lowest"], ["different", "How many different"], ["rows", "The number of rows"]];
  const SIGNS = [[" / ", "÷", "divided by"], [" * ", "×", "times"], [" + ", "+", "plus"], [" - ", "−", "minus"], ["(", "(", "bracket"], [")", ")", "closing bracket"]];
  let store = null, draft = null, asked = 0, timer = 0;

  const isShown = () => shown()?.startsWith("figures|");
  const q = name => /^\w+$/.test(name) ? name : `"${name}"`;

  async function draw(value) {
    if (!store || !value) store = await call("/api/figures", {});
    if (!isShown()) return;
    if (value) return drawForm(value);
    draft = null;
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Key figures"), h("p", {}, "Explain a number once, such as the margin, and use it by its name in every chart, calculation and alert.")), app.files.length ? button("New key figure", () => go("figures", "new"), store.figures.length ? "main" : "", "plus") : null),
      h("div", { class: "column wide" }, store.problems.map(p => h("div", { class: "note warn" }, icon("warn"), h("p", {}, `This line in pandex-figures.txt can't be read: “${p.line}”. ${p.why}`))),
        store.figures.length ? h("ul", { class: "watched figures" }, store.figures.map(entry)) : h("div", { class: "nothing" }, h("p", {}, "There is none yet. Good ones to start with are the profit margin, the average order, or what a customer spends."), app.files.length ? button("Make the first one", () => go("figures", "new"), "main", "figures") : button("Add data first", () => go("add"), "main", "plus")))));
  }

  const allOf = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0] ?? "";
  const usedIn = f => { const names = f.used.map(u => u.kind === "alert" ? `the alert ${u.name}` : u.name); return names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : allOf(names); };

  function entry(f) {
    return h("li", {}, icon("figures"), h("div", {}, h("h2", {}, f.name), h("p", {}, f.formula, f.unit ? h("span", { class: "unit" }, ` in ${f.unit}`) : ""), h("small", {}, [f.note, f.used.length ? `Used in ${usedIn(f)}` : "Not used yet"].filter(Boolean).join(". "))), h("span", {}),
      h("div", { class: "doing" }, h("button", { type: "button", class: "iconly", title: "Change it", "aria-label": `Change ${f.name}`, onclick: () => go("figures", f.name) }, icon("edit")),
        h("button", { type: "button", class: "iconly", title: "Remove it", "aria-label": `Remove ${f.name}`, onclick: attempt(async () => {
          if (f.used.length && !await choose(`Remove ${f.name}?`, `It is used in ${usedIn(f)}. What is made with it can't be shown any more then.`, [[true, "Remove it", "main"], [null, "Cancel", "quiet"]])) return;
          const { removed } = store = await call("/api/figures/remove", { name: f.name });
          await refresh(); draw();
          tell(`${f.name} is removed.`, "Undo", attempt(async () => { store = await call("/api/figures/back", removed); await refresh(); if (shown() === "figures|") draw(); }));
        }) }, icon("bin"))));
  }

  // ---------------------------------------------------------------- writing one

  const columnsOf = async file => { try { return (await preview(file)).columns; } catch { return []; } };

  async function drawForm(value) {
    if (!app.files.length) return go("add");
    const known = store.figures.find(f => f.name === value);
    if (value !== "new" && !known) return go("figures");
    draft = { was: known?.name ?? "", name: known?.name ?? "", formula: known?.formula ?? "", unit: known?.unit ?? "", note: known?.note ?? "", file: draft?.file ?? usualFile(), kind: "total", column: null };
    const mine = draft;
    draft.columns = await columnsOf(draft.file);
    if (draft !== mine || !isShown()) return;
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, known ? known.name : "New key figure"), h("p", {}, "The number and the chart are from your data, and change while you write.")), h("div", { class: "actions" }, button("Back to the key figures", () => go("figures"), "quiet", "back"))),
      h("div", { class: "work" }, h("section", { class: "sheet trial", "aria-label": "What it says about your data" }), h("aside", { class: "tools" }))));
    drawFields();
    look(0);
  }

  // Words are put in where the cursor is, with spaces around them.
  function put(text) {
    const box = page(".formula"), [from, to] = document.activeElement === box || box.dataset.touched ? [box.selectionStart, box.selectionEnd] : [box.value.length, box.value.length];
    const before = box.value.slice(0, from), after = box.value.slice(to), gap = before && !/[\s(]$/.test(before) && !/^[\s)]/.test(text) ? " " : "", tight = /\s$/.test(before) ? text.trimStart() : text;
    box.value = `${before}${gap}${tight}${after && !/^[\s)]/.test(after) && !/[\s(]$/.test(tight) ? " " : ""}${after}`;
    const at = before.length + gap.length + tight.length;
    box.focus();
    box.setSelectionRange(at, at);
    box.dataset.touched = "yes";
    draft.formula = box.value;
    look();
  }

  function drawFields() {
    const d = draft, box = page(".tools"), numbers = d.columns.filter(c => c.kind === "number"), usable = d.kind === "different" ? d.columns : numbers;
    if (!usable.some(c => c.name === d.column)) d.column = usable[0]?.name ?? null;
    const typed = (key, more) => h("input", { type: "text", autocomplete: "off", value: d[key], oninput: event => { d[key] = event.target.value; if (key !== "note") look(); }, ...more });
    const formula = h("textarea", { class: "formula", rows: 3, maxlength: 400, spellcheck: "false", placeholder: "total profit / total amount", oninput: event => { d.formula = event.target.value; event.target.dataset.touched = "yes"; look(); } });
    formula.value = d.formula;
    box.replaceChildren(h("form", { class: "panel", onsubmit: event => { event.preventDefault(); keep(); } },
      field("Name", typed("name", { maxlength: 60, placeholder: "Margin" })),
      field("How it is calculated", formula),
      h("div", { class: "pieces" },
        h("div", { class: "pair two-up" }, select("What to put in", numbers.length ? KINDS : KINDS.slice(-2), d.kind, kind => { d.kind = kind; redraw(); }), d.kind === "rows" ? null : select("Of which column", usable.map(c => [c.name, c.name]), d.column, column => { d.column = column; })),
        h("div", { class: "signs" }, button("Put it in", () => put(d.kind === "rows" ? "number of rows" : `${d.kind === "different" ? "number of different" : d.kind} ${q(d.column)}`), "", "plus"), SIGNS.map(([text, sign, name]) => h("button", { type: "button", class: "sign", title: name, "aria-label": name, onclick: () => put(text) }, sign)))),
      h("div", { class: "pair two-up" }, field("Unit", typed("unit", { maxlength: 6, placeholder: "% or €" })), field("Try it on", select("", app.files.map(f => [f.id, label(f.id)]), d.file, attempt(async file => { d.file = file; d.columns = await columnsOf(file); redraw(); look(0); })))),
      field("What it means", typed("note", { maxlength: 300, placeholder: "What is left of the sales" }), "For everybody who works with it. You can leave it empty."),
      d.trouble ? trouble(d.trouble) : null,
      h("button", { class: "button main", disabled: d.saving }, d.was ? "Save it" : "Keep this key figure"),
      d.was && store.figures.find(f => f.name === d.was)?.used.length ? h("p", { class: "hint" }, `${usedIn(store.figures.find(f => f.name === d.was))} will use the new version.`) : null));
  }
  function redraw() { const at = [...page(".tools").querySelectorAll("button, select, input, textarea")].indexOf(document.activeElement); drawFields(); if (at >= 0) page(".tools").querySelectorAll("button, select, input, textarea")[at]?.focus({ preventScroll: true }); }

  // ---------------------------------------------------------------- what it says about the data

  function look(delay = 450) {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const d = draft, turn = ++asked, box = page(".trial");
      if (!d || !box) return;
      if (!d.formula.trim()) return box.replaceChildren(h("div", { class: "report" }, h("h1", {}, "What should it say?"), h("p", { class: "detail" }, "Choose a number on the right and press “Put it in”. Then a sign, and the next number. The margin, for example, is the total profit divided by the total sales.")));
      box.classList.add("later");
      let seen = null, lost = null;
      try { seen = await call("/api/figures/look", { file: d.file, formula: d.formula, unit: d.unit, name: d.name }); } catch (e) { if (!e.message) throw e; lost = e.message; }
      if (turn !== asked || draft !== d || !isShown()) return;
      box.classList.remove("later");
      box.replaceChildren(seen ? h("iframe", { title: "The number and its chart", sandbox: "allow-scripts", src: `/chart/${seen.page}` }) : h("div", { class: "report" }, h("h1", {}, "This can't be calculated yet"), h("p", { class: "detail" }, lost)));
    }, delay);
  }

  async function keep() {
    const d = draft;
    d.saving = true;
    d.trouble = null;
    redraw();
    try {
      store = await call("/api/figures/keep", { was: d.was, name: d.name, formula: d.formula, unit: d.unit, note: d.note, file: d.file });
      await refresh();
      go("figures");
      tell(`${d.name.trim()} is there now. You find it wherever a number is chosen.`);
    } catch (e) { if (!e.message) throw e; d.saving = false; d.trouble = e.message; redraw(); }
  }

  return { draw, count: () => amount(app.figures.length, "key figure") };
}
