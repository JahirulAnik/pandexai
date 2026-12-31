"use strict";
/* exported createAlerts */
// Numbers that are watched. An alert is written as a sentence, and the chart next to it shows how often it
// would have rung until now.

function createAlerts({ h, icon, button, link, field, select, call, attempt, tell, trouble, go, app, refresh, when, amount, label, preview, usualFile, conditions, shown }) {
  const page = selector => document.querySelector(selector), SVG = "http://www.w3.org/2000/svg";
  const PERS = [["", "Of all rows together"], ["day", "Of each day"], ["week", "Of each week"], ["month", "Of each month"], ["quarter", "Of each quarter"], ["year", "Of each year"]];
  const TESTS = { below: "is below", above: "is above", change: "changes by more than", unusual: "is unlike it usually is" };
  const KINDS = [["total", "The total"], ["average", "The average"], ["highest", "The highest value"], ["lowest", "The lowest value"], ["different", "How many different ones"], ["rows", "The number of rows"]];
  const SERVERS = [["", "Another one"], ["smtp.gmail.com", "Gmail"], ["smtp.office365.com", "Microsoft 365"], ["smtp.mail.yahoo.com", "Yahoo"], ["smtp.mail.me.com", "iCloud"], ["smtp.ionos.de", "IONOS"], ["smtp.strato.de", "Strato"]];
  let store = null, draft = null, open = null, asked = 0;

  const isShown = () => shown()?.startsWith("alerts|");
  const exact = (value, unit = "") => value === null || value === undefined ? "–" : unit === "%" ? `${(value * 100).toLocaleString(undefined, { maximumFractionDigits: 1 })}%` : `${value.toLocaleString(undefined, { maximumFractionDigits: Math.abs(value) >= 1000 ? 0 : 2 })}${unit ? `\u00a0${unit}` : ""}`;
  const q = name => /^\w+$/.test(name) ? name : `"${name}"`;
  const svg = (tag, attributes, ...children) => { const e = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attributes)) if (v !== null && v !== undefined) e.setAttribute(k, v); e.append(...children); return e; };

  async function draw(value) {
    const head = h("header", { class: "head" }, h("div", {}, h("h1", {}, "Alerts"), h("p", {}, "PandexAI tells you when a number gets too high or too low, as soon as your data changes.")));
    if (!store) page("main").replaceChildren(h("div", { class: "view" }, head));
    store = await call("/api/alerts", {});
    if (!isShown()) return;
    if (value) return drawForm(value);
    draft = null;
    head.append(button("New alert", () => go("alerts", "new"), store.alerts.length ? "main" : "", "plus"));
    page("main").replaceChildren(h("div", { class: "view" }, head, h("div", { class: "work" }, h("div", { class: "watch" }, list(), news()), h("aside", { class: "tools ways" }))));
    drawWays();
    if (store.news.some(n => !n.read)) { await call("/api/alerts/read", {}); refresh(); }
  }

  // ---------------------------------------------------------------- the list

  function list() {
    if (!store.alerts.length) return h("div", { class: "nothing" }, h("p", {}, "Nothing is watched yet. An alert can be about any number, such as the sales of each week or the share of returned orders."), button("Make the first alert", () => go("alerts", "new"), "main", "alerts"));
    const ringing = a => a.seen?.rings, order = [...store.alerts].sort((a, b) => ringing(b) - ringing(a));
    return h("ul", { class: "watched" }, order.map(a => h("li", { class: ringing(a) ? "rings" : a.seen?.problem ? "lost" : null },
      icon(ringing(a) ? "ringing" : a.seen?.problem ? "warn" : "alerts"),
      h("div", {}, h("h2", {}, a.name), h("p", {}, a.seen?.problem ? `This number can't be looked at. ${a.seen.problem}` : a.seen?.text ?? ""), h("small", {}, `${inWords(a)}, ${label(a.file)}`)),
      a.seen?.past?.length > 2 ? spark(a) : h("span", {}),
      h("div", { class: "doing" }, h("button", { type: "button", class: "iconly", title: "Change it", "aria-label": `Change ${a.name}`, onclick: () => go("alerts", a.id) }, icon("edit")),
        h("button", { type: "button", class: "iconly", title: "Remove it", "aria-label": `Remove ${a.name}`, onclick: attempt(async () => { store = await call("/api/alerts/remove", { id: a.id }); await refresh(); draw(); tell(`${a.name} is removed.`, "Undo", attempt(async () => { await call("/api/alerts/keep", a); await refresh(); if (shown() === "alerts|") draw(); })); }) }, icon("bin"))))));
  }

  const limitOf = a => a.test === "change" ? `${a.limit}%` : exact(a.limit, a.unit);
  const inWords = a => `Rings when ${a.what}${a.per ? ` per ${a.per}` : ""}${a.only.length ? `, where ${a.only.join(" and ")},` : ""} ${TESTS[a.test]}${a.test === "unusual" ? "" : ` ${limitOf(a)}`}`;

  // The past in small. The line that should not be crossed is dashed.
  function spark(a) {
    const values = a.seen.past.filter(v => v !== null), limit = a.test === "below" || a.test === "above" ? a.limit : null, all = limit === null ? values : [...values, limit], low = Math.min(...all), high = Math.max(...all), W = 150, H = 44;
    const x = i => 4 + i * (W - 8) / (values.length - 1), y = v => high === low ? H / 2 : 5 + (high - v) / (high - low) * (H - 10);
    return svg("svg", { class: "spark", viewBox: `0 0 ${W} ${H}`, width: W, height: H, "aria-hidden": "true" }, limit === null ? "" : svg("path", { class: "limit", d: `M0,${y(limit)}H${W}` }), svg("path", { class: "past", d: `M${values.map((v, i) => `${x(i)},${y(v)}`).join("L")}` }), svg("circle", { cx: x(values.length - 1), cy: y(values.at(-1)), r: 3.5 }));
  }

  function news() {
    if (!store.news.length) return h("span", { hidden: true });
    return h("section", { class: "group" }, h("h2", {}, "What happened"), h("ul", { class: "rows" }, store.news.slice(0, 30).map(n => h("li", { class: n.read ? null : "unread" }, h("div", {}, h("b", {}, n.title), h("p", {}, n.text)), h("small", {}, when(n.when))))));
  }

  // ---------------------------------------------------------------- how somebody is told

  function drawWays() {
    const { computer, mail, chat } = store.ways, box = page(".ways");
    const save = (message, done) => attempt(async () => { store.ways = await call("/api/alerts/way", message); open = null; drawWays(); if (done) tell(done); })();
    const flip = (name, on, change) => h("label", { class: "switch" }, h("input", { type: "checkbox", role: "switch", checked: on, "aria-label": name, onchange: event => change(event.target.checked) }));
    const way = (sign, name, text, flipper, more, problem) => h("li", {}, icon(sign), h("div", {}, h("b", {}, name), h("p", {}, text), problem ? h("p", { class: "bad" }, sign === "window" ? problem : `The last message didn't arrive. ${problem}`) : null, more), flipper);
    box.replaceChildren(h("div", { class: "panel" }, h("h2", {}, "How you are told"), h("ul", {},
      way("window", "On this computer", "As a message in the corner of the screen", flip("Messages on this computer", computer.on, on => save({ way: "computer", on })), computer.on ? link("Try it", attempt(async () => { store.ways = await call("/api/alerts/try", {}); tell("The message should be on your screen now."); })) : null, computer.problem),
      way("mail", "By mail", mail.on ? `To ${mail.to.join(", ")}` : "Also when you aren't at this computer", flip("Mails", mail.on, on => on && !mail.host ? (open = "mail", drawWays()) : save({ way: "mail", on })), null, mail.problem),
      open === "mail" || mail.on ? h("li", { class: "wide" }, open === "mail" ? mailForm(mail, save) : link("Change the mail settings", () => { open = "mail"; drawWays(); })) : null,
      way("ask", "In a chat", chat.on ? `Through ${chat.host}` : "Slack, Teams, Discord or Google Chat", flip("Messages in a chat", chat.on, on => on && !chat.has_address ? (open = "chat", drawWays()) : save({ way: "chat", on })), null, chat.problem),
      open === "chat" || chat.on ? h("li", { class: "wide" }, open === "chat" ? chatForm(save) : link("Use another chat", () => { open = "chat"; drawWays(); })) : null)),
    h("p", { class: "hint" }, "Alerts can only ring while PandexAI is running. ", link("Keep it running", () => go("settings"))));
  }

  const cancel = () => button("Cancel", () => { open = null; drawWays(); });

  function mailForm(mail, save) {
    const text = (name, value, more = {}) => h("input", { type: "text", spellcheck: "false", autocomplete: "off", value: value ?? "", name, ...more }), server = text("host", mail.host, { placeholder: "smtp.example.com" }), port = text("port", mail.port || "587");
    const kind = select("", SERVERS, SERVERS.some(([host]) => host === mail.host) ? mail.host : "", host => { if (host) { server.value = host; port.value = "587"; } });
    const user = text("user", mail.user, { placeholder: "you@example.com" }), secret = h("input", { type: "password", autocomplete: "off", name: "secret", placeholder: mail.has_secret ? "The one you saved" : "" }), to = text("to", mail.to.join(", "), { placeholder: "you@example.com" });
    const form = h("form", { class: "small-form", onsubmit: event => { event.preventDefault(); wait(form, save({ way: "mail", host: server.value, port: port.value, user: user.value, secret: secret.value, to: to.value }, "The test mail is sent. Look whether it has arrived.")); } },
      field("Who sends your mail", kind), h("div", { class: "hostport" }, field("Server", server), field("Port", port)), field("User", user), field("Password", secret, "Gmail, Yahoo and iCloud want an app password, which you make in your account under Security. It stays on this computer, locked."), field("Send the alerts to", to),
      h("div", { class: "ends" }, h("button", { class: "button main" }, "Send a test mail"), cancel()));
    return form;
  }

  function chatForm(save) {
    const address = h("input", { type: "password", autocomplete: "off", placeholder: "https://" });
    const form = h("form", { class: "small-form", onsubmit: event => { event.preventDefault(); wait(form, save({ way: "chat", address: address.value }, "The test message is sent.")); } },
      field("Address of the chat", address, "Your chat gives you one: in Slack it is called incoming webhook, in Teams a workflow that posts when a webhook request is received. Whoever has it can write there, so it stays on this computer, locked."),
      h("div", { class: "ends" }, h("button", { class: "button main" }, "Send a test message"), cancel()));
    return form;
  }

  function wait(form, promise) { const main = form.querySelector(".main"); main.disabled = true; promise.finally(() => { main.disabled = false; }); }

  // ---------------------------------------------------------------- one alert

  const blank = () => ({ file: usualFile(), kind: null, column: null, what: null, per: "week", only: [], test: "below", limit: null, unit: "", name: "", tell: ["computer", "mail", "chat"], figures: null });

  async function drawForm(value) {
    const known = store.alerts.find(a => a.id === value), [, dashboard] = value.split("|");
    if (!app.files.length) return go("home");
    draft = known ? { ...blank(), ...known, own: true, limit: known.unit === "%" && known.test !== "change" ? known.limit * 100 : known.limit } : blank();
    if (dashboard) {
      const { figures, file } = await call("/api/dashboard/figures", { id: dashboard });
      if (figures.length) Object.assign(draft, { file, figures, own: true, dashboard }, pickFigure(figures[0]));
    }
    draft.columns = await columnsOf(draft.file);
    if (!draft.own) usual();
    if (!isShown()) return;
    page("main").replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, known ? known.name : "New alert"), h("p", { class: "about" }, "The chart shows how the number went on until now.")), h("div", { class: "actions" }, button("Back to the alerts", () => go("alerts"), "quiet", "back"))),
      h("div", { class: "work" }, h("section", { class: "sheet course", "aria-label": "How the number went on" }), h("aside", { class: "tools" }))));
    drawFields();
    look();
  }

  const pickFigure = f => ({ what: f.what, unit: f.unit ?? "", name: f.title, per: draft.per });
  const columnsOf = async file => { try { return (await preview(file)).columns; } catch { return []; } };
  function usual() {
    const numbers = draft.columns.filter(c => c.kind === "number"), first = numbers.find(c => /amount|sales|revenue|total|umsatz|profit/i.test(c.name)) ?? numbers[0];
    Object.assign(draft, { kind: first ? "total" : "rows", column: first?.name ?? null, per: draft.columns.some(c => c.kind === "date") ? "week" : "" });
  }
  // In a table that a database has added up, each row stands for several, and the column rows says how many.
  const isSums = d => app.sources[d.file?.split("::")[0]]?.sums && d.columns.some(c => c.name === "rows");
  const isFigure = d => d.kind?.startsWith("=");
  const whatOf = d => d.own ? d.what : isFigure(d) ? d.kind.slice(1) : d.kind === "rows" ? isSums(d) ? "total rows" : "number of rows" : d.kind === "average" && isSums(d) ? `total ${q(d.column)} / total rows` : `${d.kind === "different" ? "number of different" : d.kind} ${q(d.column)}`;
  const change = (changes, again = true) => { Object.assign(draft, changes); draft.trouble = null; drawFields(); if (again) look(); else drawCourse(); };

  function drawFields() {
    const box = page(".tools"), d = draft, usable = d.kind === "different" ? d.columns : d.columns.filter(c => c.kind === "number"), dated = d.columns.some(c => c.kind === "date") || d.own, needsPast = d.test === "change" || d.test === "unusual";
    if (!box) return;
    const at = [...box.querySelectorAll("button, select, input")].indexOf(document.activeElement), names = app.files.map(f => [f.id, label(f.id)]);
    const limit = h("input", { type: "number", step: "any", "aria-label": d.test === "change" ? "Percent" : "The limit", value: d.limit ?? "", placeholder: d.test === "change" ? "20" : "", oninput: event => { d.limit = event.target.value === "" ? null : Number(event.target.value); drawCourse(); }, onchange: () => { d.trouble = null; } });
    box.replaceChildren(h("form", { class: "panel", onsubmit: event => { event.preventDefault(); keep(); } },
      d.figures ? field("Which number", select("", [...d.figures.map((f, i) => [i, f.title]), ["own", "Another number"]], d.own ? d.figures.findIndex(f => f.what === d.what) : "own", i => i === "own" ? (d.figures = null, d.own = false, usual(), change({})) : change(pickFigure(d.figures[i])))) : [
        field("Which table", select("", names, d.file, async file => { d.file = file; d.columns = await columnsOf(file); d.only = []; d.own = false; usual(); change({}); })),
        d.own ? h("div", { class: "field" }, h("span", {}, "Which number"), h("p", { class: "chosen" }, h("span", {}, d.what), link("Another one", () => { d.own = false; usual(); change({}); }))) : h("div", { class: "field" }, h("span", {}, "Which number"), h("div", { class: "pair two-up" }, select("What to calculate", [...app.figures.map(f => [`=${f.name}`, f.name]), ...KINDS], d.kind, kind => { d.kind = kind; if (isFigure(d)) return change({ unit: app.figures.find(f => f.name === kind.slice(1)).unit }); const fitting = kind === "different" ? d.columns : d.columns.filter(c => c.kind === "number"); if (!fitting.some(c => c.name === d.column)) d.column = fitting[0]?.name ?? null; change({}); }), d.kind === "rows" || isFigure(d) ? null : select("Of which column", usable.map(c => [c.name, c.name]), d.column, column => change({ column }))))],
      dated ? field("Counted how", select("", needsPast ? PERS.slice(1) : PERS, d.per ?? "", per => change({ per }))) : null,
      onlyField(d),
      h("div", { class: "field" }, h("span", {}, "Tell me when it"), select("When", Object.entries(TESTS).filter(([id]) => dated || !["change", "unusual"].includes(id)), d.test, test => { const past = ["change", "unusual"].includes(test); change({ test, ...(past && !d.per ? { per: "week" } : {}) }, past && !d.per); }),
        d.test === "unusual" ? h("p", { class: "hint" }, "It rings when the number is far outside of where most of the earlier ones are.") : h("div", { class: "limit-line" }, limit, d.test === "change" ? h("span", {}, "%") : h("input", { type: "text", maxlength: 6, "aria-label": "Unit, such as € or kg", placeholder: "Unit", value: d.unit, onchange: event => change({ unit: event.target.value.trim() }, false) }))),
      field("Name", h("input", { type: "text", maxlength: 80, value: d.name, placeholder: whatOf(d).replace(/^./, c => c.toUpperCase()), onchange: event => { d.name = event.target.value.trim(); } })),
      d.trouble ? trouble(d.trouble) : null,
      h("button", { class: "button main", disabled: d.saving }, d.id ? "Save the alert" : "Watch this number")));
    if (at >= 0) box.querySelectorAll("button, select, input")[at]?.focus({ preventScroll: true });
  }

  // "Only rows where": one condition after the other.
  function onlyField(d) {
    const text = d.only.map((c, i) => h("p", { class: "chosen" }, h("span", {}, c), h("button", { type: "button", class: "iconly", "aria-label": `Remove the condition ${c}`, onclick: () => change({ only: d.only.filter((_c, j) => j !== i) }) }, icon("close"))));
    if (!d.adding) return h("div", { class: "field" }, h("span", {}, "Only some rows"), text, h("div", {}, link(d.only.length ? "Add another condition" : "Add a condition, such as only one region", () => { d.adding = { column: d.columns[0]?.name, test: "is", a: "", b: "" }; drawFields(); })));
    const a = d.adding, tests = Object.entries(conditions).map(([id, [words]]) => [id, words]), many = conditions[a.test][1], value = name => h("input", { type: "text", "aria-label": "Value", value: a[name], oninput: event => { a[name] = event.target.value; } });
    return h("div", { class: "field" }, h("span", {}, "Only rows where"), text, h("div", { class: "adding" }, select("Column", d.columns.map(c => [c.name, c.name]), a.column, column => { a.column = column; }), select("Has to", tests, a.test, test => { a.test = test; drawFields(); }), many ? value("a") : null, many > 1 ? value("b") : null,
      h("div", { class: "ends" }, button("Add it", () => { if (many && !a.a.trim() || many > 1 && !a.b.trim()) return; const made = conditions[a.test][2](q(a.column), a.a.trim(), a.b.trim()); d.adding = null; change({ only: [...d.only, made] }); }), button("Cancel", () => { d.adding = null; drawFields(); }, "quiet"))));
  }

  // ---------------------------------------------------------------- how it went on

  async function look() {
    const d = draft, turn = ++asked;
    page(".course")?.classList.add("later");
    try {
      const seen = await call("/api/alerts/look", { file: d.file, what: whatOf(d), per: d.per || null, only: d.only, test: "below", limit: 0 });
      if (turn !== asked || draft !== d) return;
      d.seen = seen;
      if (d.limit === null && (d.test === "below" || d.test === "above") && seen.periods.length > 4) d.limit = suggest(seen, d);
      d.lost = null;
    } catch (e) { if (!e.message) throw e; if (turn !== asked || draft !== d) return; d.seen = null; d.lost = e.message; }
    if (!isShown()) return;
    drawFields();
    drawCourse();
  }

  // A first limit that would have rung once or twice until now, as a round number.
  function suggest(seen, d) {
    const values = seen.periods.filter(p => p.complete && p.value !== null).map(p => p.value).sort((a, b) => a - b), value = d.test === "below" ? values[1] : values.at(-2), size = 10 ** Math.max(0, Math.floor(Math.log10(Math.abs(value) || 1)) - 1);
    return value === undefined ? null : d.unit === "%" ? Math.round(value * 1000) / 10 : Math.round(value / size) * size;
  }

  const limitIn = d => d.limit === null ? null : d.unit === "%" && d.test !== "change" ? d.limit / 100 : d.limit;
  const quantile = (sorted, share) => { const at = (sorted.length - 1) * share, low = Math.floor(at); return sorted[low] + (sorted[Math.min(low + 1, sorted.length - 1)] - sorted[low]) * (at - low); };
  function usualBefore(values) {
    if (values.length < 8) return null;
    const sorted = [...values].sort((a, b) => a - b), low = quantile(sorted, 0.25), high = quantile(sorted, 0.75), wide = Math.max(high - low, Math.abs(quantile(sorted, 0.5)) * 0.05);
    return [low - 1.8 * wide, high + 1.8 * wide];
  }

  function drawCourse() {
    const box = page(".course"), d = draft;
    if (!box || !d) return;
    box.classList.remove("later");
    if (d.lost) return box.replaceChildren(h("div", { class: "report" }, h("h1", {}, "This number can't be calculated"), h("p", { class: "detail" }, d.lost)));
    if (!d.seen) return box.replaceChildren(h("div", { class: "report" }, h("p", { class: "detail" }, "Calculating")));
    const limit = limitIn(d), points = d.seen.periods, done = points.filter(p => p.complete && p.value !== null);
    if (!points.length) {
      const rings = limit !== null && d.seen.value !== null && (d.test === "below" ? d.seen.value < limit : d.seen.value > limit);
      return box.replaceChildren(h("div", { class: "report" }, h("p", { class: "figure" }, exact(d.seen.value, d.unit)), h("p", { class: "detail" }, limit === null ? "This is what it is now." : rings ? "It would ring right now." : "It wouldn't ring now.")));
    }
    const rung = points.map((p, i) => {
      if (p.value === null || !p.complete && !(d.test === "above" && d.seen.adds_up)) return false;
      const before = points.slice(0, i).filter(b => b.complete && b.value !== null).map(b => b.value);
      if (d.test === "unusual") { const usual = usualBefore(before); return Boolean(usual && (p.value < usual[0] || p.value > usual[1])); }
      if (limit === null) return false;
      return d.test === "below" ? p.value < limit : d.test === "above" ? p.value > limit : Boolean(before.length && before.at(-1) && Math.abs(p.value - before.at(-1)) / Math.abs(before.at(-1)) * 100 > limit);
    });
    const count = rung.filter(Boolean).length, line = d.test === "below" || d.test === "above" ? limit : null, W = Math.min(900, Math.max(280, box.clientWidth - 108)), H = Math.round(Math.min(330, Math.max(220, W * 0.42))), top = 26, bottom = 40, left = 12, right = line === null ? 12 : 16 + 7.500 * exact(line, d.unit).length; // as wide as it is shown, so that the letters keep their size
    const all = [0, ...points.map(p => p.value ?? 0), line ?? 0], low = Math.min(...all), high = Math.max(...all), band = (W - left - right) / points.length, y = v => top + (high - v) / (high - low || 1) * (H - top - bottom), thick = Math.min(30, band * 0.72);
    const bars = points.map((p, i) => { const value = p.value ?? 0, bar = svg("rect", { class: `bar-of${rung[i] ? " rung" : ""}${p.complete ? "" : " running"}`, x: left + band * (i + 0.5) - thick / 2, y: Math.min(y(0), y(value)), width: thick, height: Math.max(1, Math.abs(y(0) - y(value))), rx: Math.min(3, thick / 3) }); bar.append(svg("title", {}, `${short(p.period, d.per)}: ${exact(p.value, d.unit)}${p.complete ? "" : ", not finished"}`)); return bar; });
    const every = Math.max(1, Math.ceil(points.length / Math.max(3, Math.floor(W / 84)))), names = points.map((p, i) => i % every ? "" : svg("text", { x: i || band > 60 ? left + band * (i + 0.5) : left, y: H - 14, "text-anchor": i || band > 60 ? "middle" : "start" }, short(p.period, d.per)));
    const chart = svg("svg", { class: "past-chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${done.length} finished periods` }, ...bars, svg("path", { class: "ground", d: `M${left},${y(0)}H${W - right}` }), ...names.filter(Boolean), line === null ? "" : svg("path", { class: "limit", d: `M${left},${y(line)}H${W - right + 4}` }), line === null ? "" : svg("text", { class: "limit-text", x: W - right + 9, y: y(line) + 4.5 }, exact(line, d.unit)));
    const last = done.at(-1);
    box.replaceChildren(h("div", { class: "course-in" }, h("p", { class: "figure" }, exact(last?.value ?? null, d.unit)), h("p", { class: "detail" }, last ? `${headOf(whatOf(d))}, ${short(last.period, d.per)}` : "There is no finished period yet."), chart,
      h("p", { class: "verdict" }, limit === null && d.test !== "unusual" ? "Type a limit, and you see here how often it would have rung." : count ? `It would have rung ${count === 1 ? "once" : `${count} times`} in the last ${amount(points.length, d.per)}.` : `It wouldn't have rung in the last ${amount(points.length, d.per)}.`)));
  }

  const headOf = text => text.charAt(0).toUpperCase() + text.slice(1);
  function short(period, per) {
    if (per === "year" || per === "quarter") return per === "quarter" ? `${period.slice(4)} ${period.slice(0, 4)}` : period;
    const day = new Date(`${per === "month" ? `${period}-01` : period.split("/")[0]}T00:00:00Z`);
    return day.toLocaleDateString("en-GB", { timeZone: "UTC", ...(per === "month" ? { month: "short", year: "numeric" } : { day: "numeric", month: "short" }) });
  }

  async function keep() {
    const d = draft;
    d.saving = true;
    drawFields();
    try {
      store = await call("/api/alerts/keep", { id: d.id, file: d.file, what: whatOf(d), per: d.per || null, only: d.only, test: d.test, limit: d.test === "unusual" ? null : limitIn(d), unit: d.unit, name: d.name, tell: d.tell });
      await refresh();
      if (d.dashboard) { go("dashboard", d.dashboard); tell("The number is watched from now on.", "Show", () => go("alerts")); } else go("alerts");
    } catch (e) { if (!e.message) throw e; d.saving = false; d.trouble = e.message; drawFields(); }
  }

  // Something rang while the window was open.
  const ring = attempt(async () => {
    const seen = await call("/api/alerts", {}), latest = seen.news.find(n => !n.read);
    if (latest) tell(`${latest.title}: ${latest.text}`, "Look", () => go("alerts"));
    if (shown() === "alerts|") draw();
  });

  return { draw, ring };
}
