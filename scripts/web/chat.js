"use strict";
/* global joined */
// The chat next to the files. The server holds the conversation; this only draws what it says and
// passes on what the person writes. Whatever the AI writes becomes text, never HTML.

// The AI writes plain text with a few marks in it. This finds the paragraphs, lists and tables.
function blocks(text) {
  const found = [];
  let gap = true;
  for (const line of text.split("\n")) {
    const last = found[found.length - 1], item = /^\s*(?:([-*•])|\d+[.)])\s+(.*)$/.exec(line), kind = item && (item[1] ? "ul" : "ol");
    if (!line.trim()) { gap = true; continue; }
    if (item) {
      if (last?.kind === kind) last.items.push(item[2]); else found.push({ kind, items: [item[2]] });
    } else if (/^\s*\|.*\|\s*$/.test(line)) {
      const cells = line.trim().slice(1, -1).split("|").map(cell => cell.trim());
      if (cells.every(cell => /^:?-+:?$/.test(cell))) continue;
      if (last?.kind === "table" && !gap) last.rows.push(cells); else found.push({ kind: "table", rows: [cells] });
    } else if (last?.items && /^\s{2,}/.test(line)) last.items[last.items.length - 1] += ` ${line.trim()}`;
    else if (last?.kind === "p" && !gap) last.text += `\n${line.trim()}`;
    else found.push({ kind: "p", text: line.trim().replace(/^#{1,6}\s+(.*?)\s*#*$/, "**$1**") });
    gap = false;
  }
  return found;
}

// Bold parts, and the numbers that nobody calculated.
function inline(text, unsure = []) {
  const tokens = unsure.map(number => number.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).sort((a, b) => b.length - a.length);
  const marked = tokens.length ? new RegExp(`(?<![\\d.,])(${tokens.join("|")})(?!\\d|[.,]\\d)`) : null;
  return text.split(/\*\*(.+?)\*\*/s).flatMap((part, i) => {
    const plain = part.replace(/`([^`]+)`/g, "$1"), strong = i % 2 === 1;
    return (marked ? plain.split(marked) : [plain]).map((piece, j) => ({ text: piece, strong, unsure: j % 2 === 1 })).filter(piece => piece.text);
  });
}

function money(dollars) {
  if (dollars < 0.01) return "less than 1 cent";
  return dollars < 1 ? `about ${Math.round(dollars * 100)} ${Math.round(dollars * 100) === 1 ? "cent" : "cents"}` : `about $${dollars.toFixed(2)}`;
}

function createChat({ h, icon, button, link, field, call, attempt, tell, trouble, go, where, label, app, refresh, known, columnsOf, tools, describe, changed, openQuestion }) {
  const KEYS = "https://platform.claude.com/keys/api-keys", CREDIT = "https://platform.claude.com/spending/billing", OLLAMA = "https://ollama.com/download";
  const page = selector => document.querySelector(selector);
  const panel = page(".chat");
  let log = [], state = { busy: false, cost: 0 }, setup = null, following = false, draft = "", waiting = null, at = null, sawDashboard = false;

  // ---------------------------------------------------------------- opening and closing

  const isOpen = () => !panel.hidden;
  function open(focus = true) {
    if (!isOpen()) {
      panel.hidden = false;
      document.body.classList.add("chatting");
      remember("open");
      draw();
      changed();
    }
    if (focus) (page(".chat textarea") || page(".chat h2"))?.focus();
  }
  function close() {
    panel.hidden = true;
    waiting = null;
    document.body.classList.remove("chatting");
    remember(null);
    changed();
    page(".side .ask")?.focus();
  }
  function remember(value) { try { value ? localStorage.setItem("chat", value) : localStorage.removeItem("chat"); } catch { /* then it is closed the next time */ } }

  // ---------------------------------------------------------------- what the server says

  async function follow() {
    if (following) return;
    following = true;
    try {
      const reader = (await fetch("/api/chat")).body.pipeThrough(new TextDecoderStream()).getReader();
      let rest = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const lines = (rest + value).split("\n");
        rest = lines.pop();
        for (const line of lines) await take(JSON.parse(line));
      }
    } catch { /* the app was closed: the next call says so */ }
    following = false;
    if (state.busy) setTimeout(() => call("/api/ping", {}).then(follow, () => {}), 800);
  }

  async function take({ chat, reports = [], at: place, entry, more, report, summary }) {
    for (const old of reports) known.set(old.id, old);
    if (chat) { ({ log, ...state } = chat); return draw(); }
    if (report) known.set(report.id, report);
    if (summary) { const was = state.busy; state = summary; if (was && !state.busy) answered(); return drawFoot(); }
    if (more !== undefined) log[place].text += more; else log[place] = entry;
    const isDone = entry?.who === "step" && entry.state === "done";
    if (isDone) await refresh();
    drawTalk();
    if (isDone) show(entry);
  }

  // The result of a step appears in the middle of the page, unless the person went somewhere else meanwhile.
  function show(step) {
    const now = JSON.stringify(where()), isLook = step.tool === "profile" || step.looked;
    if (now !== at || isLook || sawDashboard && !step.dashboard || !step.dashboard && !step.made && !step.report) return;
    sawDashboard ||= Boolean(step.dashboard);
    step.dashboard ? go("dashboard", step.dashboard) : step.made ? go("file", step.made) : go("report", step.report);
    at = JSON.stringify(where());
  }

  function answered() {
    drawTalk();
    const last = log[log.length - 1];
    if (!isOpen()) tell(last?.kind === "problem" ? "The chat could not answer." : "The answer in the chat is ready.", "Show", () => open());
  }

  const act = path => attempt(async () => { at = JSON.stringify(where()); sawDashboard = false; await call(path, {}); await follow(); });

  async function say(text) {
    text = text.trim();
    if (!text) return;
    if (!app.ai.kind) { waiting = text; setup ??= {}; open(false); return draw(); }
    if (state.busy) return tell("Wait until the answer is there, or stop it.");
    draft = "";
    setup = null;
    open(false);
    at = JSON.stringify(where());
    sawDashboard = false;
    state.busy = true;
    log = [...log, { who: "person", text }];  // until the server's own version of the chat is here
    draw();
    if (matchMedia("(hover: hover)").matches) page(".chat textarea").focus();
    try { await call("/api/chat/say", { text, view: where() }); } catch (e) { state.busy = false; log.pop(); draft = text; draw(); throw e; }
    follow();
  }
  const send = attempt(say);

  // ---------------------------------------------------------------- drawing the conversation

  function draw() {
    if (!isOpen()) return;
    const isSetup = setup || !app.ai.kind, box = page(".chat textarea"), typing = document.activeElement === box && box ? [box.selectionStart, box.selectionEnd] : null;
    panel.replaceChildren(
      h("header", {}, h("h2", { tabindex: "-1" }, "Ask"),
        app.ai.kind ? h("button", { type: "button", class: "ai", title: "Choose another AI", "aria-expanded": String(Boolean(setup)), onclick: () => { setup = setup ? null : {}; draw(); } }, app.ai.name) : h("span"),
        log.length && !isSetup ? h("button", { type: "button", class: "iconly", "aria-label": "New chat", title: "New chat", onclick: startOver }, icon("plus")) : null,
        h("button", { type: "button", class: "iconly", "aria-label": "Close the chat", title: "Close", onclick: close }, icon("close"))),
      isSetup ? h("div", { class: "talk" }, h("div", { class: "strip" }, drawSetup())) : h("div", { class: "talk", role: "log", "aria-label": "The conversation", tabindex: "0" }, h("div", { class: "strip" })),
      isSetup ? "" : composer(), isSetup ? "" : h("p", { class: "foot" }));
    if (isSetup) return;
    drawTalk(true);
    drawFoot();
    if (typing) { page(".chat textarea").focus({ preventScroll: true }); page(".chat textarea").setSelectionRange(...typing); }
  }

  const startOver = attempt(async () => {
    await call("/api/chat/new", {});
    await follow();
    page(".chat textarea")?.focus();
    tell("A new chat. The old one is put away.", "Bring it back", act("/api/chat/undo"));
  });

  function drawTalk(jump = false) {
    const strip = page(".chat .strip"), talk = strip?.parentElement;
    if (!strip || setup || !app.ai.kind) return;
    const isAtEnd = jump || talk.scrollHeight - talk.scrollTop - talk.clientHeight < 90;
    talk.setAttribute("aria-busy", String(state.busy));
    // A step that didn't work and was done again in another way is of no interest.
    const shown = log.filter((entry, i) => entry.state !== "failed" || entry.who === "step" && i === log.length - 1);
    const isWriting = ["running", "writing"].includes(shown[shown.length - 1]?.state);
    place(strip, [...(shown.length ? shown.map(drawOnce).filter(Boolean) : [drawEmpty()]), ...(state.busy && !isWriting ? [thinking] : [])]);
    if (isAtEnd) talk.scrollTop = talk.scrollHeight;
  }

  const thinking = h("p", { class: "thinking" }, h("span", {}, "Thinking")), drawn = new WeakMap();
  // Most of the chat stays as it is while an answer grows. Whoever has marked some text there, or
  // stands on a button, must not lose it.
  function drawOnce(entry) {
    const looks = JSON.stringify([entry, state.busy, known.has(entry.report), entry === log[log.length - 1]]), old = drawn.get(entry);
    if (old?.looks === looks) return old.node;
    const node = drawEntry(entry) || null;
    drawn.set(entry, { looks, node });
    return node;
  }
  function place(parent, nodes) {
    const wanted = new Set(nodes);
    for (const child of [...parent.childNodes]) if (!wanted.has(child)) child.remove();
    nodes.forEach((node, i) => { if (parent.childNodes[i] !== node) parent.insertBefore(node, parent.childNodes[i] ?? null); });
  }

  function drawEntry(entry) {
    if (entry.who === "person") return h("div", { class: "asked" }, h("p", {}, entry.text));
    if (entry.who === "step") return drawStep(entry);
    if (entry.who === "ai") return drawAnswer(entry);
    if (entry.kind === "problem") return drawProblem(entry, entry === log[log.length - 1]);
    const before = log[log.indexOf(entry) - 1], isSaid = before?.who === "step" && before.state === "stopped";
    return entry.text && !isSaid ? h("p", { class: "aside" }, entry.text) : null;
  }

  function drawStep(step) {
    const tool = tools[step.tool], files = step.files.map(label).join(", "), told = known.has(step.report) ? describe(known.get(step.report)) : null;
    const line = (title, text, extra) => [icon(tool.sign), h("b", {}, title), text ? h("span", {}, text) : null, extra];
    if (step.state === "running") return h("div", { class: "step" }, line(`${tool.doing} ${step.title || files || "your file"}`, null, h("div", { class: "track" })));
    if (step.state !== "done") return h("div", { class: "step quiet" }, line(step.state === "stopped" ? `${tool.name}: stopped` : `${tool.name}: didn't work`));
    if (step.dashboard) return h("button", { type: "button", class: "step", onclick: () => reveal("dashboard", step.dashboard) }, line(step.title, step.changed ? "The dashboard is changed." : "The dashboard is ready."), icon("next"));
    if (step.query || step.made) {
      const title = step.query ? step.made ? `SQL: ${label(step.made)}` : "A question in SQL" : `${tool.name}: ${files}`;
      return h("button", { type: "button", class: "step", title: step.query || null, onclick: () => step.made ? reveal("file", step.made) : openQuestion(step.query) }, line(title, step.about), icon("next"));
    }
    if (step.figure) return h("button", { type: "button", class: "step", onclick: () => reveal("figures", step.figure) }, line(step.title, step.about), icon("next"));
    if (step.alert) return h("button", { type: "button", class: "step", onclick: () => reveal("alerts", null) }, line(step.title, step.about), icon("next"));
    if (!told) return h("div", { class: "step quiet" }, line(`${tool.name}: ${step.title || files}`));
    return h("button", { type: "button", class: "step", onclick: () => reveal("report", step.report) }, line(`${told.step}: ${files}`, told.headline), icon("next"));
  }
  // On a phone the chat covers everything, so it has to step aside.
  const reveal = (kind, id) => { if (matchMedia("(max-width: 760px)").matches) close(); go(kind, id); };

  function drawAnswer(entry) {
    const words = text => inline(text, entry.unsure).map(({ text: part, strong, unsure }) => {
      const piece = unsure ? h("mark", { title: "PandexAI did not calculate this number" }, part) : part;
      return strong ? h("strong", {}, piece) : piece;
    });
    const drawn = blocks(entry.text).map(block => block.kind === "p" ? h("p", {}, words(block.text))
      : block.kind === "table" ? h("div", { class: "scroll", tabindex: 0 }, h("table", {}, block.rows.map((row, i) => h("tr", {}, row.map(cell => h(i ? "td" : "th", {}, words(cell)))))))
        : h(block.kind, {}, block.items.map(item => h("li", {}, words(item)))));
    const several = entry.unsure?.length > 1, numbers = joined(entry.unsure || []);
    return h("div", { class: "answer" }, drawn, entry.unsure ? h("div", { class: "unsure" }, icon("warn"), h("p", {}, `PandexAI did not calculate ${several ? "these numbers" : "this number"}: ${numbers}. `,
      state.busy ? null : link(`Have ${several ? "them" : "it"} calculated`, () => send(`Calculate ${numbers} instead of estimating ${several ? "them" : "it"}.`)))) : null);
  }

  function drawProblem(entry, isLast) {
    const ways = { again: () => button("Try again", act("/api/chat/again")), new: () => button("New chat", startOver), connect: () => button("Change it", () => { setup = { kind: app.ai.kind }; draw(); }),
      credit: () => [button("Buy credit", () => window.open(CREDIT, "_blank", "noopener")), button("Try again", act("/api/chat/again"))] };
    return h("div", { class: "failed" }, trouble(entry.text), isLast && !state.busy && ways[entry.way_out] ? h("div", { class: "ways" }, ways[entry.way_out]()) : null);
  }

  function ideas() {
    const { name, value } = where();
    if (name === "dashboard") return ["What does this dashboard tell me?", "Which other chart would make sense here?", "Show everything per quarter"];
    if (name === "report") return ["Explain this to me in simple words", "What should I do next?"];
    if (!app.files.length) return ["What can you do for me?"];
    const columns = name === "file" ? columnsOf(value) : [], number = columns.find(c => c.kind === "number" && /amount|total|sales|revenue|price|umsatz|betrag|preis/i.test(c.name)) || columns.find(c => c.kind === "number");
    const group = columns.find(c => c.kind === "text"), day = columns.find(c => c.kind === "date");
    return ["What is in this file?", group && number ? `Which ${group.name} has the highest ${number.name}?` : "What stands out here?", day && number ? `Show the ${number.name} per month` : null, "Clean this file and make a dashboard"].filter(Boolean);
  }

  function drawEmpty() {
    return h("div", { class: "empty" }, h("h3", {}, "Say what you want in your own words"), h("p", {}, "The AI presses the same buttons as you do, so every number is calculated. If it writes one that isn't, you will see a mark."),
      h("ul", {}, ideas().map(text => h("li", {}, h("button", { type: "button", onclick: () => send(text) }, text)))));
  }

  function composer() {
    const box = h("textarea", { rows: 1, maxlength: 6000, "aria-label": "Your message", placeholder: "Ask or say what you want", value: draft, oninput: event => { draft = event.target.value; fit(event.target); go_.disabled = !state.busy && !draft.trim(); },
      onkeydown: event => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!state.busy) send(draft); } } });
    // A model on this computer needs a while to get going, so it starts as soon as somebody wants to write.
    box.addEventListener("focus", () => call("/api/chat/open", {}).catch(() => {}), { once: true });
    const go_ = h("button", { class: "send" });
    queueMicrotask(() => fit(box));
    return h("form", { class: "say", onsubmit: event => { event.preventDefault(); if (state.busy) attempt(() => call("/api/chat/stop", {}))(); else send(draft); } }, box, go_);
  }
  const fit = box => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight + 2, 168)}px`; };

  function drawFoot() {
    const foot = page(".chat .foot"), go_ = page(".chat .send");
    if (!foot) return;
    go_.replaceChildren(icon(state.busy ? "stop" : "send"));
    go_.setAttribute("aria-label", state.busy ? "Stop" : "Send");
    go_.title = state.busy ? "Stop" : "Send";
    go_.disabled = state.busy ? Boolean(state.stopping) : !draft.trim();
    const isClaude = app.ai.kind === "claude";
    if (state.long && !state.busy) foot.replaceChildren(isClaude ? "This chat is long, so every question costs more. " : "This chat is long, so the AI forgets how it began. ", link("Start a new one", startOver));
    else foot.replaceChildren(!isClaude ? "Nothing leaves this computer." : state.cost ? `This chat has cost ${money(state.cost)} so far.` : "Claude sees your questions and the results, never a whole file.");
  }

  // ---------------------------------------------------------------- choosing an AI

  function drawSetup() {
    if (setup?.kind === "claude") return drawClaude();
    if (setup?.kind === "local") return drawLocal();
    const choice = (kind, title, text, action) => h("section", { class: "who" }, h("h3", {}, title, app.ai.kind === kind ? h("span", { class: "now" }, "in use") : null), text.map(line => h("p", {}, line)), button(app.ai.kind === kind ? "Change it" : action, () => { setup = { kind }; draw(); }, app.ai.kind ? "" : kind === "claude" ? "main" : ""));
    return [
      h("h3", { class: "title" }, waiting ? "First choose who answers" : "Who should answer?"),
      choice("claude", "Claude", ["Understands you best. You pay Anthropic directly with your own key, roughly 10 cents a question.", "Your questions, the names of files and columns, and the results with some example rows are sent to Anthropic. A whole file never is."], "Use Claude"),
      choice("local", "A free model on this computer", ["Costs nothing, and nothing leaves this computer.", "It is slower and misunderstands you more often. It needs the free program Ollama and some space on the disk."], "Use a free model"),
      app.ai.kind || app.ai.key_end ? h("div", { class: "ways" }, app.ai.kind ? button("Back to the chat", () => { setup = null; draw(); }, "quiet", "back") : null,
        link(app.ai.key_end ? "Forget the key" : "Turn the chat off", attempt(async () => { app.ai = await call("/api/ai/disconnect", {}); setup = null; await refresh(); draw(); tell("Forgotten. The chat is off until you choose an AI again."); }))) : null,
    ];
  }

  const back = () => h("button", { type: "button", class: "back", "aria-label": "Back to the choice", onclick: () => { setup = {}; draw(); } }, icon("back"));
  // An AI is chosen. A question that was asked before that gets its answer now.
  function begin() {
    const text = waiting;
    setup = waiting = null;
    draw();
    text ? send(text) : page(".chat textarea")?.focus();
  }
  async function connect(message) {
    setup = { ...setup, busy: true, problem: null };
    draw();
    try {
      app.ai = await call("/api/ai/connect", message);
      await refresh();
    } catch (e) { setup = { ...setup, busy: false, problem: e.message }; return draw(); }
    begin();
  }

  function drawClaude() {
    const { ai } = app, model = setup.model ?? (ai.claude_models.some(m => m.id === ai.model) ? ai.model : ai.claude_models[0].id), hasKey = ai.key_end && !setup.other;
    const key = hasKey ? null : h("input", { type: "password", autocomplete: "off", spellcheck: "false", placeholder: "sk-ant-", value: setup.key || "", oninput: event => { setup.key = event.target.value; } });
    return h("form", { class: "setup", onsubmit: event => { event.preventDefault(); connect({ kind: "claude", model, key: hasKey ? null : setup.key }); } },
      h("h3", { class: "title" }, back(), "Claude"),
      hasKey ? h("p", {}, `Your key ends in ${ai.key_end}. `, link("Use another one", () => { setup.other = true; draw(); })) : [
        h("section", {}, h("h4", {}, "1. Make a key"), h("p", {}, "You do that on Anthropic's page, where you also sign in or open an account. The account needs some credit, which costs at least $5."),
          h("div", { class: "ways" }, h("a", { class: "button", href: KEYS, target: "_blank", rel: "noopener noreferrer" }, icon("window"), "Open the page for keys"), h("a", { href: CREDIT, target: "_blank", rel: "noopener noreferrer" }, "Buy credit"))),
        h("section", {}, h("h4", {}, "2. Paste it here"), field("Your key", key, `It stays on this computer, ${ai.locked ? "locked with your Windows account" : "in a file that only you can read"}, and is sent to nobody but Anthropic.`)),
      ],
      h("fieldset", {}, h("legend", {}, hasKey ? "Model" : "3. Choose a model"), ai.claude_models.map(m => h("label", { class: "pick" }, h("input", { type: "radio", name: "model", value: m.id, checked: m.id === model, onchange: () => { setup.model = m.id; } }), h("span", {}, m.name, h("small", {}, m.what))))),
      setup.problem ? trouble(setup.problem) : null,
      h("button", { class: "button main", disabled: setup.busy }, setup.busy ? "Connecting" : "Connect"),
      setup.busy ? h("p", { class: "hint", role: "status" }, "The first time this takes about a minute, because a small addition is downloaded.") : h("p", { class: "hint" }, "Anthropic doesn't train its models with what is sent unless you allow it, and usually deletes it within 30 days."));
  }

  const gigabytes = n => (n / 1e9).toLocaleString(undefined, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
  const lookAround = async () => { const mine = setup; mine.found = null; draw(); try { mine.found = await call("/api/ai/look", {}); } catch (e) { mine.problem = e.message; } if (setup === mine) draw(); };
  function drawLocal() {
    const { found } = setup, { download } = app.ai, title = h("h3", { class: "title" }, back(), "A free model on this computer");
    if (download?.state === "running") {
      const bar = h("div", { class: "progress", role: "progressbar", "aria-valuenow": Math.round(download.done / download.all * 100), "aria-label": "Download" }, h("span"));
      bar.firstChild.style.width = `${download.done / download.all * 100}%`;
      watch();
      return [title, h("p", {}, `Downloading ${download.model}. You can go on working meanwhile.`), bar, h("div", { class: "ways between" }, h("span", { class: "hint" }, `${gigabytes(download.done)} of ${gigabytes(download.all)} GB`), link("Stop", attempt(async () => { app.ai = await call("/api/ai/download/stop", {}); draw(); })))];
    }
    if (!found) { if (found === undefined) queueMicrotask(lookAround); return [title, h("p", { class: "thinking" }, h("span", {}, "Looking for Ollama"))]; }
    if (!found.running) return [title, h("p", {}, "Ollama is a free program that runs AI models on your own computer. It isn't running here yet."), h("p", {}, "Install it, start it once, and come back."),
      h("div", { class: "ways" }, h("a", { class: "button main", href: OLLAMA, target: "_blank", rel: "noopener noreferrer" }, icon("window"), "Get Ollama"), button("Look again", lookAround, "", "refresh"))];
    const offers = found.offers.filter(o => !found.models.some(m => m.id === o.id));
    return [title,
      found.models.length ? h("section", {}, h("h4", {}, "Already here"), h("ul", { class: "models" }, found.models.map(m => h("li", {}, h("div", {}, h("b", {}, m.id), h("small", {}, `${m.size} GB`)), button("Use it", () => connect({ kind: "local", model: m.id }), found.models.length === 1 ? "main" : ""))))) : null,
      offers.length ? h("section", {}, h("h4", {}, found.models.length ? "Or download another one" : "Download a model"), h("ul", { class: "models" }, offers.map(o => h("li", {}, h("div", {}, h("b", {}, o.id), h("small", {}, `${o.size} GB${o.best ? ", suits this computer" : ""}`)),
        button("Download", attempt(async () => { app.ai = await call("/api/ai/download", { model: o.id }); draw(); }), o.best && !found.models.length ? "main" : ""))))) : null,
      download?.state === "failed" || setup.problem ? trouble(setup.problem || download.problem) : null,
      h("p", { class: "hint" }, "Without a strong graphics card, an answer takes a minute or longer.")];
  }

  let watching = 0;
  function watch() {
    clearTimeout(watching);
    watching = setTimeout(async () => {
      try { app.ai = await call("/api/ai"); } catch { return; }
      if (app.ai.download?.state === "done" && app.ai.kind === "local") { begin(); return tell("The model is ready. Nothing you ask it leaves this computer."); }
      if (setup?.kind === "local") draw(); else watch();
    }, 1000);
  }

  // ---------------------------------------------------------------- the rest of the page

  addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") { event.preventDefault(); isOpen() ? close() : open(); }
    if (event.key === "Escape" && isOpen() && panel.contains(event.target)) close();
  });

  return {
    isOpen, open, close, say: send,
    toggle: () => isOpen() ? close() : open(),
    setUp: () => { setup = {}; open(); draw(); },
    start() {
      let was = null;
      try { was = localStorage.getItem("chat"); } catch { /* it stays closed */ }
      if (was && matchMedia("(min-width: 1181px)").matches) open(false);
      return follow();
    },
    moved() { if (isOpen() && !log.length && !setup) drawTalk(); },
  };
}

if (typeof module !== "undefined") module.exports = { blocks, inline, money };
