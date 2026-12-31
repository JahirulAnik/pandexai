"use strict";
/* exported createSharing */
// The page "Team": the address for colleagues, who may come in and what they see, and how to reach the
// dashboards from outside of the network.

function createSharing({ h, icon, button, link, field, select, call, attempt, tell, trouble, choose, go, app, refresh, when, amount, label, sharing, shown }) {
  const page = selector => document.querySelector(selector);
  const WORDS = "amber anchor apple bamboo basil birch cedar cherry clover copper coral falcon fern ginger harbor hazel island ivory jasmine kettle lantern lemon maple meadow olive orchid pebble pepper quartz raven river saffron silver spruce sunset thunder tulip velvet walnut willow".split(" ");
  let online = null, choices = null, columnsShared = [], draft = blank(), timer = 0;

  function blank() { return { password: null, isOpen: false, trouble: null, form: null, open: null, place: null, own: null, busy: null }; }
  const isShown = () => shown() === "team|";
  const listed = (values, last = "and") => values.length > 1 ? `${values.slice(0, -1).join(", ")} ${last} ${values.at(-1)}` : values[0] ?? "";
  const few = (values, last) => values.length > 5 ? `${values.slice(0, 4).join(", ")} ${last} ${values.length - 4} more` : listed(values, last);
  const copy = attempt(async (text, what) => {
    try { await navigator.clipboard.writeText(text); tell(`The ${what} is copied.`); } catch { tell("The browser didn't allow it. Mark the address and copy it with Ctrl C."); }
  });
  const address = (text, what = "address") => h("div", { class: "address" }, h("strong", {}, text), button("Copy", () => copy(text, what), "", "copy"));

  function suggestPassword() {
    const [a, b, c] = crypto.getRandomValues(new Uint32Array(3));
    return `${WORDS[a % WORDS.length]}-${WORDS[b % WORDS.length]}-${1000 + c % 9000}`;
  }

  // Sends a change. What went wrong is shown where it was asked for.
  async function send(path, message, where = "trouble") {
    draft[where] = null;
    try { return await call(path, message); } catch (e) { if (!e.message) throw e; draft[where] = e.message; draw(); return null; }
  }
  const changeTeam = async (message, done) => {
    const team = await send("/api/team", message);
    if (!team) return;
    app.team = team;
    Object.assign(draft, { password: null, isOpen: false });
    await refresh();
    if (isShown()) online = await call("/api/online", {});
    draw();
    follow();
    if (done) tell(done);
  };

  function draw() {
    if (!isShown()) return;
    const main = page("main"), controls = () => [...main.querySelectorAll("button, input, select")], at = main.contains(document.activeElement) ? controls().indexOf(document.activeElement) : -1, { scrollTop } = main;
    main.replaceChildren(h("div", { class: "view" }, h("header", { class: "head" }, h("div", {}, h("h1", {}, "Team"))), h("div", { class: "column" }, door(), people(), which(), outside(), goodToKnow())));
    main.scrollTop = scrollTop;
    if (at >= 0) controls()[at]?.focus({ preventScroll: true });
  }

  async function start() {
    draw();
    const [seen, columns] = await Promise.all([call("/api/online", {}), call("/api/team/choices", {})]);
    online = seen;
    choices = columns.choices;
    columnsShared = columns.columns;
    draw();
    follow();
  }
  const leave = () => { draft = blank(); clearTimeout(timer); };

  // ---------------------------------------------------------------- the address for the team

  function door() {
    const { team } = app, isEach = team.mode === "each";
    const passwordForm = (text, extra) => {
      draft.password ??= suggestPassword();
      return h("form", { class: "field-form", onsubmit: event => { event.preventDefault(); changeTeam({ password: draft.password, ...extra }); } },
        h("div", { class: "rowed" }, field("Password for your team", h("input", { type: "text", autocomplete: "off", spellcheck: "false", value: draft.password, oninput: event => { draft.password = event.target.value; } })), h("button", { class: "button main" }, text)));
    };
    const another = text => button(text, () => { Object.assign(draft, { isOpen: true, password: null }); draw(); });
    const wrong = draft.trouble || !team.on && team.problem;
    return h("section", { class: "field-deep" }, team.on ? [
      h("h2", {}, "Your team can open the shared dashboards"),
      h("p", {}, isEach ? "Invite each person below. Later they open this address and sign in with their name. It works in the network of your office, and at home with a VPN." : "Send this address and the password to your colleagues. It works in the network of your office, and at home with a VPN."),
      address(team.links[0]), team.links[1] ? h("p", {}, `If that one doesn't open: ${team.links[1]}`) : null,
      !isEach && draft.isOpen ? passwordForm("Save", {}) : null, wrong && trouble(wrong),
      h("div", { class: "rowed" }, isEach || draft.isOpen ? null : another("Change the password"), button("Stop sharing", () => changeTeam({ on: false }))),
    ] : [
      h("h2", {}, "Let your team open dashboards from their own computers"),
      h("p", {}, isEach ? "They get one address, and each person signs in by themselves. They can filter and click through what you let them see, but they can't change it, and they never see your files."
        : "They get one address and one password. They can filter and click through everything you share, but they can't change it, and they never see your files."),
      isEach ? h("div", { class: "rowed" }, button("Start sharing", () => changeTeam({ on: true }), "main"))
        : team.has_password && !draft.isOpen ? h("div", { class: "rowed" }, button("Start sharing", () => changeTeam({ on: true }), "main"), another("Choose a new password")) : passwordForm("Start sharing", { on: true }),
      wrong && trouble(wrong),
    ]);
  }

  // ---------------------------------------------------------------- who may come in

  function people() {
    const { team } = app, isEach = team.mode === "each";
    const way = (mode, name, text) => h("label", { class: "pick" }, h("input", { type: "radio", name: "mode", checked: (team.mode === "each") === (mode === "each"), onchange: () => changeTeam({ mode }, mode === "each" ? "Only people with an invitation get in now." : team.has_password ? "The password for everybody works again." : null) }), h("span", {}, h("b", {}, name), h("small", {}, text)));
    return h("section", { class: "group" }, h("h2", { id: "who" }, "Who may come in"),
      h("div", { class: "either", role: "radiogroup", "aria-labelledby": "who" }, way("together", "One password for everybody", "Everybody sees the same."), way("each", "Each person signs in by themselves", "You decide which rows and columns somebody sees, and can take it back from one person.")),
      isEach ? [team.people.length ? h("ul", { class: "rows people" }, team.people.map(personRow)) : null,
        draft.form && !draft.form.id ? h("div", { class: "rows people" }, h("div", { class: "wide alone" }, personForm(null))) : h("div", { class: "below" }, button("Add a colleague", () => edit(null), team.people.length ? "" : "main", "plus"))] : null);
  }

  const seesOf = p => `${p.sees ? `Sees only rows where ${p.sees.column} is ${few(p.sees.values, "or")}` : p.hides.length ? "Sees all rows" : "Sees everything you share"}${p.hides.length ? `, but not ${few(p.hides, "or")}` : ""}`;
  const stateOf = p => p.has_password ? p.is_invited ? "Has a password, and a new invitation" : "Has signed up" : p.is_invited ? "Invited, but hasn't signed up yet" : "Not invited yet";

  function personRow(p) {
    const isOpen = draft.open?.id === p.id, seen = app.dashboards.filter(d => d.shared), sign = (name, title, action) => h("button", { type: "button", class: "iconly", title, "aria-label": `${title}: ${p.name}`, onclick: action }, icon(name));
    const toggle = kind => { draft.open = isOpen && draft.open.kind === kind ? null : { id: p.id, kind }; draft.form = null; draw(); };
    return h("li", {}, h("div", {}, h("b", {}, p.name), h("p", {}, seesOf(p)), h("small", { class: p.has_password ? null : "waits" }, stateOf(p))),
      h("div", { class: "doing" }, button(p.has_password ? "Invite again" : p.is_invited ? "New invitation" : "Invite", () => invite(p), p.has_password || p.is_invited ? "quiet" : ""),
        sign("look", "See what they see", () => toggle("look")), sign("edit", "Change", () => edit(p)), sign("bin", "Remove", () => remove(p))),
      draft.form?.id === p.id ? h("div", { class: "wide" }, personForm(p)) : null,
      isOpen && draft.open.kind === "look" ? h("div", { class: "wide" }, h("p", {}, seen.length ? `Open a dashboard the way ${p.name} gets it.` : "Share a dashboard first."), h("div", { class: "links" }, seen.map(d => h("a", { href: `/dashboard/${d.id}/as/${p.id}`, target: "_blank", rel: "noopener" }, d.title)))) : null,
      isOpen && draft.open.kind === "invitation" ? invitation(p, draft.open.invitation) : null);
  }

  const invite = attempt(async p => {
    const made = await call("/api/team/person/invite", { id: p.id });
    app.team = made;
    draft.form = null;
    draft.open = { id: p.id, kind: "invitation", invitation: made };
    draw();
  });

  function invitation(p, { paths, path }) {
    const outer = online?.tunnel.address, until = new Date(Date.now() + 14 * 864e5).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
    return h("div", { class: "wide invitation" }, h("p", {}, `Send this to ${p.name}. It works once, until ${until}, and ${p.name} chooses a password with it.`),
      outer ? address(`${outer}${path}`, "invitation") : address(paths[0], "invitation"), outer ? h("p", { class: "hint" }, `In your network this one works too: ${paths[0]}`) : paths[1] ? h("p", { class: "hint" }, `If it doesn't open: ${paths[1]}`) : null,
      app.team.on ? null : h("p", { class: "hint" }, "It opens as soon as sharing is on."));
  }

  const remove = attempt(async p => {
    if (!await choose(`Remove ${p.name}?`, `${p.name} can't open the dashboards any more. To let them in again, you add and invite them anew.`, [[true, "Remove", "main"], [null, "Cancel", "quiet"]])) return;
    app.team = await call("/api/team/person/remove", { id: p.id });
    Object.assign(draft, { form: null, open: null });
    draw();
  });

  function edit(p) {
    draft.open = null;
    draft.form = { id: p?.id ?? null, name: p?.name ?? "", some: Boolean(p?.sees), column: p?.sees?.column ?? null, values: [...p?.sees?.values ?? []], search: "", hides: [...p?.hides ?? []] };
    draw();
    page(".person input")?.focus();
  }

  function personForm(p) {
    const f = draft.form, known = choices ?? [], who = () => f.name.trim() || "they";
    const columns = f.column && !known.some(c => c.column === f.column) ? [{ column: f.column, values: [], dashboards: [] }, ...known] : known, column = columns.find(c => c.column === f.column);
    const all = column ? [...new Set([...column.values, ...f.values])] : [];
    const list = () => h("div", { class: "values", role: "group", "aria-label": `Values of ${f.column}` }, all.filter(v => v.toLowerCase().includes(f.search.toLowerCase())).slice(0, 300).map(v =>
      h("label", { class: "pick" }, h("input", { type: "checkbox", checked: f.values.includes(v), onchange: event => { f.values = event.target.checked ? [...f.values, v] : f.values.filter(x => x !== v); page(".person .many").textContent = many(); } }), h("span", {}, v))));
    const many = () => f.values.length ? `${few(f.values, "and")}` : "Nothing chosen yet";
    const save = attempt(async () => {
      const made = await send("/api/team/person", { id: f.id, name: f.name, sees: f.some ? { column: f.column, values: f.values } : null, hides: f.hides }, "wrong");
      if (!made) return;
      app.team = made;
      draft.form = null;
      if (p) { draw(); tell("Saved. It counts from now on."); } else await invite(made.people.find(x => x.id === made.id));
    });
    return h("form", { class: "person", onsubmit: event => { event.preventDefault(); save(); } },
      field("Name", h("input", { type: "text", maxlength: 80, autocomplete: "off", value: f.name, oninput: event => { f.name = event.target.value; } })),
      field("May see", select("", [["", "Everything you share"], ["some", "Only some rows"]], f.some ? "some" : "", value => { f.some = Boolean(value); f.column ??= columns[0]?.column ?? null; draw(); })),
      f.some && !columns.length ? h("p", { class: "hint" }, choices ? "Share a dashboard first. Then you can choose here by which column its rows belong to somebody." : "Looking at your dashboards") : null,
      f.some && columns.length ? [field("Rows are theirs if", select("", columns.map(c => [c.column, `${c.column} is one of these`]), f.column, value => { Object.assign(f, { column: value, values: [], search: "" }); draw(); })),
        h("div", { class: "field" }, all.length > 8 ? h("input", { type: "text", "aria-label": "Find a value", placeholder: `Find one of ${amount(all.length, "value")}`, value: f.search, oninput: event => { f.search = event.target.value; page(".person .values").replaceWith(list()); } }) : null, list(), h("p", { class: "hint many", role: "status" }, many())),
        h("p", { class: "hint" }, column?.dashboards.length ? `This column is in ${listed([...new Set(column.dashboards)])}. Other dashboards stay hidden from ${who() === "they" ? "them" : who()}.` : "No shared dashboard has this column at the moment.")] : null,
      columnsShared.length || f.hides.length ? h("div", { class: "field" }, h("span", {}, "Hide these columns"), h("div", { class: "values", role: "group", "aria-label": "Columns to hide" }, [...new Set([...columnsShared, ...f.hides])].map(c => h("label", { class: "pick" }, h("input", { type: "checkbox", checked: f.hides.includes(c), onchange: event => { f.hides = event.target.checked ? [...f.hides, c] : f.hides.filter(x => x !== c); } }), h("span", {}, c)))),
        h("p", { class: "hint" }, `Charts that use them are left out, and nothing of them is in the page that ${who() === "they" ? "they get" : `${who()} gets`}.`)) : null,
      draft.wrong && trouble(draft.wrong),
      h("div", { class: "ends" }, h("button", { class: "button main" }, p ? "Save" : "Add and invite"), button("Cancel", () => { draft.form = draft.wrong = null; draw(); }, "quiet")));
  }

  // ---------------------------------------------------------------- which dashboards

  function which() {
    return h("section", { class: "group" }, h("h2", {}, "Which dashboards"), app.dashboards.length ? h("ul", { class: "rows" }, app.dashboards.map(d => h("li", {}, h("div", {}, h("b", {}, d.title), h("p", {}, label(d.file))), sharing(d))))
      : h("p", {}, "You have no dashboards yet. Pick a file and choose “Dashboard”."));
  }

  // ---------------------------------------------------------------- from outside of the network

  function outside() {
    if (!online) return h("section", { class: "group" }, h("h2", {}, "From outside your network"), h("p", {}, "Looking"));
    return h("section", { class: "group" }, h("h2", {}, "From outside your network"), h("p", {}, "At home or on the way your colleagues can't reach this computer. There are two ways to change that."),
      h("ul", { class: "rows outside" }, files(), tunnel()));
  }

  const setFiles = async (message, text, done) => {
    draft.busy = text;
    draw();
    const answer = await send("/api/online/files", message, "lost");
    draft.busy = null;
    if (answer) { online.files = answer.files; draft.place = null; if (done) tell(done); }
    draw();
  };
  const pickFolder = attempt(async () => {
    const { path, works } = await call("/api/source/folder", {});
    if (path) await setFiles({ kind: "folder", path }, "Locking the dashboards", "The locked files are in the folder now.");
    else if (!works) { draft.place = { kind: "folder", path: "" }; draw(); }
  });

  function files() {
    const { place, files: made, when: written, problem, without } = online.files, isWeb = place?.kind === "ftp";
    const start = draft.place ? draft.place.kind === "ftp" ? webForm() : folderForm() : h("div", { class: "ends" }, button("Choose a folder", pickFolder, "", "folder"), button("Use your web space", () => { draft.place = { kind: "ftp", port: "21" }; draw(); }, "", "web"));
    return h("li", {}, icon("lock"), h("div", {}, h("b", {}, "Locked files"),
      h("p", {}, place ? `${isWeb ? `On ${place.host}${place.path ? `, in ${place.path}` : ""}` : `In ${place.path}`}. ${isWeb ? "Send your colleagues the address." : app.team.mode === "each" ? "Send each person their file, or share it with them there." : "Send your colleagues the file, or share it with them there."} It opens with ${app.team.mode === "each" ? "their own password" : "the password for your team"}.`
        : "PandexAI puts the dashboards into one file that only opens with the password, in a folder that OneDrive or Google Drive keeps in step, or on your web space. It works in any browser, even when this computer is off."),
      draft.busy ? h("p", { class: "doing-now", role: "status" }, draft.busy) : null,
      place && made.length ? h("ul", { class: "files" }, made.map(f => h("li", {}, f.address ? [h("a", { href: f.address, target: "_blank", rel: "noopener" }, f.address), link("Copy", () => copy(f.address, "address"))] : h("span", {}, f.name)))) : null,
      without?.length ? h("p", { class: "hint" }, `${few(without, "and")} ${without.length === 1 ? "gets a file" : "get files"} after choosing a password with the invitation.`) : null,
      place && written ? h("p", { class: "hint" }, `Written ${when(written)}. Newer numbers go there by themselves while PandexAI is running.`) : null,
      (draft.lost || problem) && trouble(draft.lost || problem),
      draft.busy ? null : place ? h("div", { class: "ends" }, button("Stop and take the files back", () => setFiles({ kind: null }, "Taking the files back", "The files are gone from there. Copies that somebody has saved stay locked."))) : start));
  }

  const typed = (key, more = {}) => h("input", { type: "text", spellcheck: "false", autocomplete: "off", value: draft.place[key] ?? "", oninput: event => { draft.place[key] = event.target.value; }, ...more });
  const cancel = key => button("Cancel", () => { draft[key] = null; draft.lost = draft.broken = null; draw(); }, "quiet");

  function folderForm() {
    return h("form", { class: "small-form", onsubmit: event => { event.preventDefault(); setFiles(draft.place, "Locking the dashboards", "The locked files are in the folder now."); } },
      field("Folder", typed("path", { placeholder: app.folder.includes("\\") ? "C:\\Users\\me\\OneDrive\\Dashboards" : "/home/me/OneDrive/Dashboards" })), h("div", { class: "ends" }, h("button", { class: "button main" }, "Put the files there"), cancel("place")));
  }

  function webForm() {
    return h("form", { class: "small-form", onsubmit: event => { event.preventDefault(); setFiles(draft.place, "Sending the locked files", "The locked files are on your web space now."); } },
      h("div", { class: "hostport" }, field("Server", typed("host", { placeholder: "ftp.example.com" })), field("Port", typed("port", { inputmode: "numeric" }))), field("User", typed("user")),
      field("Password", typed("secret", { type: "password" }), "Your provider gives you these for FTPS. The password stays on this computer, locked with your account."),
      field("Folder on the web space", typed("path", { placeholder: "dashboards" }), "Leave it empty if you are already in the right place."), field("Address of this folder", typed("address", { placeholder: "https://www.example.com/dashboards" }), "How a browser opens it. It has to begin with https."),
      h("div", { class: "ends" }, h("button", { class: "button main" }, "Put the files there"), cancel("place")));
  }

  const setTunnel = attempt(async message => {
    const answer = await send("/api/online/tunnel", message, "broken");
    if (!answer) return;
    online.tunnel = answer.tunnel;
    draft.own = null;
    draw();
    follow();
  });

  // Opening it takes a while, and the first time a download as well.
  function follow() {
    clearTimeout(timer);
    const t = online?.tunnel;
    if (!t || t.done === null && t.waiting === null && !t.is_lost || !isShown()) return;
    timer = setTimeout(attempt(async () => {
      const seen = await call("/api/online", {});
      if (!isShown()) return;
      // Drawing the page again every time would disturb somebody who is typing.
      const state = t => JSON.stringify({ ...t, waiting: t.waiting === null ? null : Math.floor(t.waiting / 60) }), isNew = state(seen.tunnel) !== state(online.tunnel);
      online.tunnel = seen.tunnel;
      if (isNew) draw();
      follow();
    }), t.done === null ? 5000 : 1000);
  }

  function tunnel() {
    const t = online.tunnel, size = Math.round((t.size ?? 0) / 1e6), isBusy = t.done !== null;
    const flip = h("label", { class: "switch" }, h("input", { type: "checkbox", role: "switch", checked: t.wanted || isBusy, disabled: isBusy, "aria-label": "An address on the internet", onchange: event => setTunnel({ on: event.target.checked }) }));
    return h("li", { class: "flips" }, icon("web"), h("div", {}, h("b", {}, "An address on the internet"),
      h("p", {}, "This computer can be reached from everywhere, for as long as it is on and PandexAI is running. The way leads through Cloudflare, a company that offers this for free, under its own terms and without a guarantee."),
      !t.possible ? h("p", { class: "hint" }, "There is no program for it for this kind of computer.") : !t.is_here && !isBusy ? h("p", { class: "hint" }, `The first time, PandexAI loads a program from Cloudflare for it, ${size} MB.`) : null,
      isBusy ? h("p", { class: "doing-now", role: "status" }, t.is_here ? "Opening the way" : `Loading the program, ${Math.round(t.done * 100)}%`) : null,
      t.is_lost ? h("p", { class: "doing-now", role: "status" }, "The connection was interrupted. It is opened again by itself.") : t.waiting !== null ? [h("p", { class: "doing-now", role: "status" }, t.own_address ? `Looking whether ${t.own_address} leads here` : `Cloudflare is making a new address known. That can take up to a quarter of an hour${t.waiting >= 60 ? `, ${amount(Math.floor(t.waiting / 60), "minute")} until now` : ""}`),
        !t.own_address && t.waiting > 900 ? h("p", { class: "hint" }, "It takes longer than usual. Leave it on, because another address would have to wait just as long. Locked files work at once.") : null,
        t.own_address && t.waiting > 60 ? h("p", { class: "hint" }, `It doesn't yet. In your account at Cloudflare this tunnel has to lead to http://127.0.0.1:${app.team.links[0]?.split(":").at(-1)}.`) : null] : null,
      t.on && t.address && !t.is_lost ? [address(t.address), t.own_address ? null : h("p", { class: "hint" }, "You get a new address every time PandexAI starts, and after this computer has slept for a while.")] : null,
      t.wanted && !app.team.on ? h("p", { class: "hint" }, "It opens as soon as sharing is on.") : null,
      (draft.broken || t.problem) && trouble(draft.broken || t.problem),
      draft.own ? ownForm() : t.possible && !isBusy ? h("p", {}, link(t.own_address ? `Change ${t.own_address}` : "Use an address that stays the same", () => { draft.own = { token: "", address: t.own_address ?? "" }; draw(); })) : null), t.possible ? flip : null);
  }

  function ownForm() {
    const input = (key, more) => h("input", { type: "text", spellcheck: "false", autocomplete: "off", value: draft.own[key], oninput: event => { draft.own[key] = event.target.value; }, ...more });
    return h("form", { class: "small-form", onsubmit: event => { event.preventDefault(); if (!draft.own.token.trim()) { draft.broken = "Paste the token first."; return draw(); } setTunnel({ ...draft.own, ...(online.tunnel.on ? { on: true } : {}) }); } },
      field("Address", input("address", { placeholder: "https://dashboards.example.com" }), `You make a tunnel in your account at Cloudflare and let it lead to http://127.0.0.1:${app.team.links[0]?.split(":").at(-1) ?? "8721"}. That needs a domain of your own.`),
      field("Token of the tunnel", input("token", { type: "password" }), "Cloudflare shows it when the tunnel is made. It stays on this computer, locked with your account."),
      h("div", { class: "ends" }, h("button", { class: "button main" }, "Save"), online.tunnel.own_address ? button("Use a new address each time", () => setTunnel({ token: "", ...(online.tunnel.on ? { on: true } : {}) })) : null, cancel("own")));
  }

  // ---------------------------------------------------------------- good to know

  function goodToKnow() {
    const point = (sign, ...text) => h("li", {}, icon(sign), h("span", {}, text));
    return h("section", { class: "group" }, h("h2", {}, "Good to know"), h("ul", { class: "points" }, point("refresh", "When a file changes, its dashboards show the new numbers by themselves."),
      point("window", "This computer has to be on and awake, with PandexAI running, when somebody wants to look. Only locked files work without it. ", app.keeps_running ? null : link("Keep PandexAI running", () => go("settings"))),
      point("lock", app.team.mode === "each" ? "People who may only see some rows get a page that holds no others. Colleagues only receive the columns that the charts use." : "Colleagues only receive the columns that the charts use. Anyone with the password can read those."),
      point("info", "The first time, Windows may ask whether PandexAI may use the network. Allow it for private networks.")));
  }

  return { draw: start, leave };
}
