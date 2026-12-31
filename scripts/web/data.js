"use strict";
/* exported createSources */
// Where data comes from: the page for adding it, and the line above a file that says where it is
// from and how fresh it is.

const BOOK = /\.(xlsx|xlsm|xlsb|xls|ods|db|sqlite3?)$/i;
const READABLE = ".csv,.tsv,.tab,.txt,.xlsx,.xlsm,.xlsb,.xls,.ods,.json,.jsonl,.ndjson,.xml,.parquet,.db,.sqlite,.sqlite3,.dta,.sas7bdat,.pdf";

function createSources({ h, icon, button, link, field, select, call, attempt, tell, trouble, go, app, refresh, chooseFiles, when, amount, number, label, shown, redraw, openQuestion, madeByPython }) {
  const page = selector => document.querySelector(selector);
  const OFTEN = [[0, "Only when I ask"], [15, "Every 15 minutes"], [60, "Every hour"], [1440, "Every day"]];
  const USUAL = 1e6, MOST = 2e7;  // rows. MAX_ROWS and MOST_ROWS in sources.py
  let work = null;

  // ---------------------------------------------------------------- the places

  const WEB = {
    title: "From the web", label: "Address", example: "https://example.com/prices.csv", about: "Paste the address of a file, or of a page with a table on it.",
    help: [["A file", "Its address, such as https://example.com/prices.csv. CSV, Excel, JSON, XML, Parquet and ZIP files work."], ["A table on a page", "The address of the page. If it has several tables, you choose one."],
      ["GitHub", "The address of the page that shows the file."], ["What doesn't work", "Pages that you have to sign in to. Download the file there and add it here."]],
  };
  const PLACES = {
    folder: { group: "computer", sign: "folder", name: "A whole folder", what: "Every file in it under each other, new ones too", title: "From a folder", form: folderForm },
    pdf: {
      group: "computer", sign: "pdf", name: "Tables in a PDF", what: "Price lists, invoices, bank statements", title: "From a PDF", form: pdfForm,
      help: [["What works", "PDFs that a program has made. If you can mark the text in it with the mouse, it works."], ["Several pages", "A table that goes on over several pages becomes one."], ["What doesn't work", "Scans and photos. They are pictures, and there are no letters in them."], ["Have a look", "A PDF doesn't say where a column begins, so compare the result with the original once."]],
    },
    paste: { group: "computer", sign: "paste", name: "Paste a table", what: "Copied from Excel, an email or a web page", title: "Paste a table", form: pasteForm },
    web: { group: "web", sign: "web", name: "Web address", what: "A file, or a page with a table on it", form: webForm, ...WEB },
    sheets: {
      group: "web", sign: "sheet", name: "Google Sheets", what: "With the link you share", form: webForm, title: "From Google Sheets", label: "Link", example: "https://docs.google.com/spreadsheets/d/...", about: "Paste the link of the sheet.",
      help: [["1", "Open the sheet and choose “Share” at the top right."], ["2", "Under “General access” choose “Anyone with the link”. “Viewer” is enough."], ["3", "Choose “Copy link” and paste it here."], ["Good to know", "Anybody who has the link can then read the sheet. If that isn't allowed, choose “File”, “Download”, “Microsoft Excel” and add the file."]],
    },
    cloud: {
      group: "web", sign: "cloud", name: "OneDrive, SharePoint or Dropbox", what: "With a link to the file", form: webForm, title: "From OneDrive, SharePoint or Dropbox", label: "Link", example: "https://company.sharepoint.com/...", about: "Paste the link to the file.",
      help: [["1", "Choose “Share” for the file."], ["2", "Allow anyone with the link to view it. A link that needs a sign-in doesn't work here."], ["3", "Choose “Copy link” and paste it here."],
        ["Without a link", "OneDrive and Dropbox also put your files into a folder on this computer. Add the file from there, or use “A whole folder”."]],
    },
    snowflake: {
      group: "database", sign: "snow", name: "Snowflake", what: "Tables, views and your own queries", form: databaseForm,
      help: [["Account", "In Snowflake, open the account menu and choose “View account details”. The account identifier looks like myorg-account1. The address of the page works too."], ["Sign in", "The easiest way is in the browser, the way you always sign in. A window opens for it."],
        ["Access token", "Your administrator can make one under “Users & roles”. Snowflake only accepts it from networks that a policy allows."], ["Warehouse", "The one that does the work for you. Without it, the usual one of your user is used."]],
    },
    sqlserver: {
      group: "database", sign: "database", name: "SQL Server", what: "Also Azure SQL and Fabric", form: databaseForm,
      help: [["Server", "Its name, such as sql01.company.com, or PC-NAME\\SQLEXPRESS for one on this computer."], ["Sign in", "With your Windows account if the server belongs to your company, or with a user and password of the database."], ["Only reading", "PandexAI only reads there, and writes nothing unless you put a table there yourself. For reading, a user who can only read is the safest."]],
    },
    postgresql: { group: "database", sign: "database", name: "PostgreSQL", what: "Also Supabase, Neon and Amazon RDS", form: databaseForm, help: [["Server", "Its name or address, such as db.company.com."], ["Database and user", "Whoever runs the database can tell you both."], ["Only reading", "PandexAI only reads there, and writes nothing unless you put a table there yourself. For reading, a user who can only read is the safest."]] },
    mysql: { group: "database", sign: "database", name: "MySQL or MariaDB", what: "Also the database of most online shops", form: databaseForm, help: [["Server", "Its name or address, such as db.company.com. An online shop often allows it only after you turn on remote access."], ["Database and user", "They are in the settings of your web host."], ["Only reading", "PandexAI only reads there, and writes nothing unless you put a table there yourself. For reading, a user who can only read is the safest."]] },
    odbc: {
      group: "database", sign: "database", name: "Another database", what: "Oracle, BigQuery, Access and others, through ODBC", form: databaseForm,
      help: [["Driver", "The ODBC driver of the database has to be on this computer. The maker of the database offers it, often for free."], ["Connection string", "For a source that is set up in Windows: DSN=Name. Otherwise as the maker describes it, such as Driver={Microsoft Access Driver (*.mdb, *.accdb)};DBQ=C:\\data\\shop.accdb"]],
    },
  };
  // What a person has to look up in each program. The words are the ones that they find there.
  const KEPT = "It is kept on this computer, locked with your account, and only used for reading.";
  const PROGRAMS = {
    shopify: { sign: "cart", what: "Orders, products and customers of your shop", fields: [["host", "Address of the shop", "my-shop.myshopify.com"], ["user", "Client ID", ""], ["secret", "Client secret"]],
      help: [["1", "Open dev.shopify.com with the account of your shop, and create an app there. Only its name is needed."], ["2", "Give it the permissions read_orders, read_products and read_customers. For orders that are older than 60 days also read_all_orders. Then release the version."], ["3", "Install it in your shop. Under “Settings” of the app are the client ID and the secret."], ["An older app", "If your app has an access token that begins with shpat_, paste that as the secret and leave the client ID empty."]] },
    woocommerce: { sign: "cart", what: "Orders, products and customers of your shop", fields: [["host", "Address of the shop", "https://www.my-shop.com"], ["user", "Consumer key", "ck_..."], ["secret", "Consumer secret"]],
      help: [["1", "In WordPress open “WooCommerce”, “Settings”, “Advanced”, “REST API”."], ["2", "Choose “Add key”, and “Read” for the permissions."], ["3", "WordPress shows the key and the secret only once. Copy both."]] },
    analytics: { sign: "visits", what: "Visits, sources, pages and sales of your website", fields: [["host", "Property ID", "123456789"], ["file", "Key file of a service account"]],
      help: [["Property ID", "In Google Analytics under “Admin”, “Property details”. It is only a number."], ["1", "In Google Cloud (console.cloud.google.com) choose a project, and turn on the “Google Analytics Data API” there."], ["2", "Under “IAM & Admin”, “Service accounts”, create one, and add a key of the type JSON. A file is downloaded."], ["3", "In Google Analytics under “Admin”, “Property access management”, add the address of the service account as a viewer."]] },
    salesforce: { sign: "people", what: "Accounts, opportunities, leads and your own objects", fields: [["host", "Address", "company.my.salesforce.com"], ["user", "Consumer key", ""], ["secret", "Consumer secret"]],
      help: [["Who can do it", "The administrator of your Salesforce."], ["1", "In “Setup” open the “External Client App Manager” and create an app with OAuth. The permission “Manage user data via APIs (api)” is enough."], ["2", "Turn on the client credentials flow for it, and choose a user it runs as. It sees what this user may see."], ["3", "The consumer key and secret are in the OAuth settings of the app."]] },
    hubspot: { sign: "people", what: "Deals, contacts, companies and tickets", fields: [["secret", "Service key"]],
      help: [["1", "In HubSpot open “Development”, “Keys”, “Service keys”, and create one."], ["2", "Give it the permissions to read what you need, such as crm.objects.deals.read and crm.objects.contacts.read."], ["3", "Copy the key and paste it here. The token of an older private app works too."]] },
    stripe: { sign: "card", what: "Payments, invoices, subscriptions and fees", fields: [["secret", "Restricted key", "rk_live_..."]],
      help: [["1", "In Stripe open “Developers”, “API keys”, and create a restricted key."], ["2", "Choose “Read” for what you need, such as charges, customers, invoices and balance. Leave everything else at “None”."], ["Why a restricted one", "The usual secret key can also move money. PandexAI never needs that."]] },
    airtable: { sign: "sheet", what: "Every table of your bases", fields: [["secret", "Personal access token", "pat..."]],
      help: [["1", "In Airtable open the “Builder hub”, “Personal access tokens”, and create one."], ["2", "Give it the scopes data.records:read and schema.bases:read, and the bases that you need."], ["3", "Copy the token and paste it here."]] },
    api: { sign: "plug", what: "Whatever gives out JSON on the web, with a key or without",
      help: [["Which programs", "Nearly every one has a web address for its data. Look for “API” in its help."], ["Address", "The one that gives a list, such as https://api.example.com/v1/orders?limit=100."], ["Signing in", "The help of the program says how the key is sent. Most often it is a bearer token."], ["Several pages", "If the program gives its list in parts, PandexAI follows them as far as it recognizes how."]] },
  };
  for (const [id, { sign, what, help }] of Object.entries(PROGRAMS)) PLACES[id] = { group: "program", sign, get name() { return id === "api" ? "Another program" : app.engines[id].name; }, what, help, form: programForm };
  const isProgram = kind => Boolean(app.engines[kind]?.program);
  const signOf = kind => PLACES[kind]?.sign ?? "database";

  // ---------------------------------------------------------------- choosing a place

  function drawPlaces() {
    const entry = (sign, name, what, target) => h("button", { type: "button", class: "tool", onclick: () => go("add", target) }, icon(sign), h("b", {}, name), h("span", {}, what), icon("next"));
    const group = (name, title, more = null) => h("section", {}, h("h2", {}, title), more, Object.entries(PLACES).filter(([, place]) => place.group === name).map(([id, place]) => entry(place.sign, place.name, place.what, id)));
    const connected = app.connections.length ? h("ul", { class: "connected" }, app.connections.map(c => h("li", {}, entry(signOf(c.engine), c.name, `${app.engines[c.engine].name}${c.engine === "odbc" || !c.host ? "" : isProgram(c.engine) ? `, ${c.host}` : ` on ${c.host}`}`, `connection:${c.id}`),
      h("button", { type: "button", class: "iconly", "aria-label": `Forget the connection ${c.name}`, title: "Forget it", onclick: attempt(async () => { app.connections = await call("/api/connection/remove", { id: c.id }); drawPlaces(); tell(`${c.name} is forgotten. Files that came from it stay.`); }) }, icon("close"))))) : null;
    page("main").replaceChildren(h("div", { class: "view" },
      h("header", { class: "head" }, h("div", {}, h("h1", {}, "Add data"), h("p", {}, "Everything you add becomes a file in your folder. Where it came from is never changed."))),
      h("section", { class: "sheet landing" }, h("div", {}, h("h2", {}, "Drop files here"), h("p", {}, "Excel, CSV, JSON, XML, Parquet, SQLite and others, also several at once. It works everywhere in this window.")), button("Choose files", chooseFiles, "main", "plus")),
      h("div", { class: "places" }, group("computer", "On this computer"), group("web", "On the web"), group("program", "In a program"), group("database", "In a database", connected)),
      h("p", { class: "hint bring-back" }, "Is a file gone that you still need? ", link("Bring it back", () => go("versions")))));
  }

  // ---------------------------------------------------------------- the page of one place

  function draw(value) {
    if (!value) { work = null; return drawPlaces(); }
    const [kind, id] = value.split(":"), connection = kind === "connection" ? app.connections.find(c => c.id === id) : null;
    const place = PLACES[connection?.engine ?? kind];
    if (!place) return go("add");
    if (work?.value !== value) work = { value, kind: connection?.engine ?? kind, place, connection, form: {}, found: null, table: null, name: "", every: 0, trouble: null, busy: null, search: "" };
    page("main").replaceChildren(h("div", { class: "view" },
      h("header", { class: "head" }, h("div", {}, h("h1", {}, connection ? connection.name : place.title ?? `From ${place.name === "Another database" ? "another database" : place.name}`), h("p", {}, connection ? `${app.engines[connection.engine].name}${connection.engine === "odbc" || !connection.host ? "" : isProgram(connection.engine) ? `, ${connection.host}` : ` on ${connection.host}`}` : place.what)),
        h("div", { class: "actions" }, connection && !isProgram(connection.engine) ? button("Ask it with SQL", () => openQuestion("", connection.id), "quiet", "sql") : null, button("All places", () => go("add"), "quiet", "back"))),
      h("div", { class: "work" }, h("section", { class: "sheet", "aria-label": "What was found" }), h("aside", { class: "tools" }))));
    if (connection && !work.found && !work.busy && !work.trouble) seeTables(); else drawParts();
  }

  const isShown = () => work && shown() === `add|${work.value}`;
  const change = changes => { Object.assign(work, changes); drawParts(); };
  const type = (key, value) => { work.form[key] = value; work.trouble = null; };

  function drawParts() {
    if (!isShown()) return;
    const box = page(".tools"), controls = () => [...box.querySelectorAll("button, select, input, textarea")], at = controls().indexOf(document.activeElement);
    page(".sheet").replaceChildren(...paper());
    const form = work.busy ? null : work.found ? foundForm() : work.place.form();
    box.replaceChildren(work.busy ? waiting() : h("form", { class: "panel", onsubmit: event => { event.preventDefault(); form.act(); } }, h("header", {}, h("h2", {}, form.title), form.about ? h("p", {}, form.about) : null),
      form.fields, work.trouble && trouble(work.trouble), form.button ? h("button", { class: "button main", disabled: form.ready === false }, form.button) : null));
    if (at >= 0) controls()[at]?.focus({ preventScroll: true });
  }

  function waiting() {
    const { text, run, started } = work.busy, clock = h("span", {}, "Just started");
    const timer = setInterval(() => {
      if (!clock.isConnected) return clearInterval(timer);
      clock.textContent = amount(Math.round((Date.now() - started) / 1000), "second");
    }, 1000);
    return h("div", { class: "panel busy", role: "status" }, h("h2", {}, text), h("div", { class: "track" }), h("div", {}, clock, link("Stop", attempt(() => call("/api/stop", { run })))));
  }

  // Does something that takes a moment. Whoever goes to another page in the meantime isn't pulled back.
  async function during(text, action) {
    const mine = work, run = crypto.randomUUID();
    Object.assign(mine, { busy: { text, run, started: Date.now() }, trouble: null });
    drawParts();
    try { return await action(run); } catch (e) {
      if (!e.message) throw e;
      if (work === mine) mine.trouble = e.message === "Stopped." ? null : e.message; else tell(e.message);
      return null;
    } finally {
      mine.busy = null;
      if (work === mine) drawParts();
    }
  }

  // ---------------------------------------------------------------- the paper: help, and then the first rows

  function paper() {
    const { found, place, busy } = work, table = found && found.tables[work.isDatabase ? work.table : work.table ?? 0];
    if (work.kind === "paste" && !found) return [pasteField()];
    if (!found) return [h("div", { class: "help" }, h("h2", {}, "What you need"), h("dl", {}, (place.help ?? []).map(([name, text]) => [h("dt", {}, name), h("dd", {}, text)])))];
    if (!table) return [h("div", { class: "help" }, h("h2", {}, "Choose a table"), h("p", {}, "Its first rows appear here."))];
    const caption = table.row_count !== undefined ? `${table.row_count > (table.rows?.length ?? 0) ? `The first ${table.rows?.length} of ${amount(table.row_count, "row")}` : `All ${amount(table.row_count, "row")}`}, ${amount(table.columns.length, "column")}`
      : table.rows ? `The first ${amount(table.rows.length, "row")}, ${amount(table.columns.length, "column")}` : "";
    return [
      table.columns ? printed(table) : h("div", { class: "help" }, h("h2", {}, table.name), h("p", {}, busy || work.isDatabase ? "Its first rows appear here in a moment." : "This is a big file. You see its rows as soon as you have added it.")),
      !work.isDatabase && found.tables.length > 1 ? h("div", { class: "tabs", role: "group", "aria-label": "Tables" }, found.tables.map((t, i) => h("button", { type: "button", "aria-pressed": String(i === (work.table ?? 0)), onclick: () => change({ table: i }) }, t.name))) : null,
      caption ? h("div", { class: "under" }, h("span", {}, caption), found.files ? h("span", {}, found.files.length > 1 ? `From ${found.files[0]}, the first of ${amount(found.files.length, "file")}` : `From ${found.files[0]}`) : null) : null,
    ].filter(Boolean);
  }

  function printed({ columns, rows }) {
    const right = columns.map((_, i) => rows.some(r => typeof r[i] === "number") && rows.every(r => r[i] === null || typeof r[i] === "number"));
    return h("div", { class: "scroll data", tabindex: 0, role: "region", "aria-label": "The first rows" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", { class: "row", scope: "col" }, h("span", { hidden: true }, "Row")), columns.map((name, i) => h("th", { scope: "col", class: right[i] ? "right" : null }, name)))),
      h("tbody", {}, rows.map((row, r) => h("tr", {}, h("th", { class: "row", scope: "row" }, String(r + 1)), row.map((value, i) => value === null || value === "" ? h("td", { class: right[i] ? "right blank" : "blank" }, "blank")
        : h("td", { class: right[i] ? "right" : null, title: String(value).length > 40 ? String(value) : null }, String(value))))))));
  }

  // ---------------------------------------------------------------- the forms

  const text = (key, extra = {}) => h("input", { type: "text", spellcheck: "false", autocomplete: "off", value: work.form[key] ?? "", oninput: event => type(key, event.target.value), ...extra });

  function webForm() {
    const { label, example, about } = work.place;
    return { title: "Where is it?", about, button: "Look at it", fields: field(label, text("address", { inputmode: "url", placeholder: example })), act: () => lookAt({ kind: "web", address: work.form.address }, `Looking at ${hostOf(work.form.address)}`) };
  }
  const hostOf = address => { try { return new URL(/^\w+:\/\//.test(address) ? address : `https://${address}`).hostname || "the address"; } catch { return "the address"; } };

  function folderForm() {
    const choose = attempt(async () => {
      const { path, works } = await call("/api/source/folder", {});
      if (path) { type("path", path); drawParts(); } else if (!works) tell("The window for choosing a folder can't be opened here. Type the folder instead.");
    });
    return {
      title: "Which folder?", button: "Look at it", about: "Files that get added there later are included the next time it is fetched.",
      fields: [field("Folder", text("path", { placeholder: app.folder.includes("\\") ? "C:\\Reports\\Exports" : "/home/me/exports" })), button("Choose a folder", choose, "", "folder"),
        field("Only files named", text("files", { placeholder: "*" }), "Leave it empty for all of them. sales*.xlsx takes the Excel files that start with “sales”.")],
      act: () => lookAt({ kind: "folder", path: work.form.path, files: work.form.files }, "Looking into the folder"),
    };
  }

  async function lookAt(source, words) {
    const found = await during(words, run => call("/api/source/look", { source, run }));
    if (!found) return;
    let table = 0;
    found.tables.forEach((t, i) => { if ((t.row_count ?? 0) * (t.columns?.length ?? 0) > (found.tables[table].row_count ?? 0) * (found.tables[table].columns?.length ?? 0)) table = i; });
    change({ source, found, table: found.kind === "html" || found.kind === "pdf" ? table : 0, name: found.name || "data" });
    page(".tools .main")?.focus({ preventScroll: true });
  }

  // ---------------------------------------------------------------- pasting

  function pasteField() {
    const take = (event, given) => { const html = given?.getData("text/html") ?? "", plain = given?.getData("text/plain") ?? event.target.value; if (plain.trim()) { event.preventDefault(); understand(plain, html); } };
    return h("textarea", { class: "pasted", spellcheck: "false", "aria-label": "Paste the table here", placeholder: "Click here and press Ctrl V", value: work.form.text ?? "", oninput: event => type("text", event.target.value), onpaste: event => take(event, event.clipboardData) });
  }

  function pasteForm() {
    return { title: "Paste it on the paper", about: "Copy the cells together with their column names. A list with commas or semicolons works too.", button: "Read it", ready: true, fields: null, act: () => understand(work.form.text ?? "", "") };
  }

  async function understand(plain, html, header = true) {
    const table = await during("Reading the table", () => call("/api/source/paste", { text: plain, html, header }));
    if (table) change({ found: { kind: "paste", tables: [table] }, table: 0, name: work.name || "Pasted table", form: { text: plain, html, header } });
  }

  // ---------------------------------------------------------------- PDFs

  const pdfs = h("input", { type: "file", accept: ".pdf", onchange: event => { const [file] = event.target.files; event.target.value = ""; if (file) takePdf(file); } });
  function pdfForm() { return { title: "Which PDF?", about: "You can also drop it anywhere in this window.", button: "Choose a PDF", fields: null, act: () => pdfs.click() }; }

  // It is looked into first. Only the table that somebody chooses gets into the folder.
  async function takePdf(file) {
    if (shown() !== "add|pdf") { go("add", "pdf"); await new Promise(done => setTimeout(done, 60)); }
    if (!work) return;
    work.found = null;
    const found = await during(`Looking for tables in ${file.name}`, async run => {
      const answer = await fetch(`/api/file?name=${encodeURIComponent(file.name)}`, { method: "PUT", headers: { "X-Pandexai": "app" }, body: file }), sent = await answer.json();
      if (!answer.ok) throw new Error(sent.error);
      const source = { kind: "file", token: sent.pdf };
      return { ...await call("/api/source/look", { source, run }), source };
    });
    if (!found) return;
    let table = 0;
    found.tables.forEach((t, i) => { if (t.row_count * t.columns.length > found.tables[table].row_count * found.tables[table].columns.length) table = i; });
    change({ source: found.source, found: { ...found, from: file.name }, table, name: found.name });
  }

  // ---------------------------------------------------------------- programs

  function programForm() {
    const { kind, form } = work, about = PROGRAMS[kind];
    const secret = (name, hint, example = "") => field(name, h("input", { type: "password", autocomplete: "off", placeholder: example, value: form.secret ?? "", oninput: event => type("secret", event.target.value) }), hint);
    const file = name => { const chooser = h("input", { type: "file", accept: ".json,application/json", onchange: async event => { const [chosen] = event.target.files; if (!chosen) return; type("secret", await chosen.text()); form.fileName = chosen.name; drawParts(); } }); return h("div", { class: "field" }, h("span", {}, name), h("div", {}, button(form.fileName ?? "Choose the file", () => chooser.click(), "", "file")), h("p", { class: "hint" }, KEPT)); };
    const ways = [["none", "It needs no key"], ["token", "A bearer token"], ["header", "A header of its own"], ["password", "User and password"], ["address", "The key stands in the address"]], way = form.sign_in ?? "none";
    const fields = kind === "api" ? [field("Address of the list", text("host", { inputmode: "url", placeholder: "https://api.example.com/v1/orders" })), field("Signing in", select("", ways, way, value => { type("sign_in", value); drawParts(); })),
      way === "header" ? field("Name of the header", text("user", { placeholder: "X-Api-Key" })) : way === "password" ? field("User", text("user")) : way === "address" ? field("Name of the key in the address", text("user", { placeholder: "api_key" })) : null, way === "none" ? null : secret(way === "password" ? "Password" : "Key", KEPT)]
      : about.fields.map(([key, name, example]) => key === "secret" ? secret(name, KEPT, example) : key === "file" ? file(name) : field(name, text(key, { placeholder: example })));
    return {
      title: "Connect", about: "You only do this once. PandexAI only reads there, and never changes anything.", button: "Connect", fields,
      act: async () => {
        const { fileName: _name, ...sent } = form, made = await during(`Asking ${work.place.name === "Another program" ? "the program" : work.place.name}`, run => call("/api/connection", { ...sent, engine: kind, run }));
        if (!made) return;
        app.connections = made.connections;
        work = { ...work, value: `connection:${made.id}`, connection: made.connections.find(c => c.id === made.id), form: {} };
        took(made.tables);
        go("add", work.value);
      },
    };
  }

  // A shop of many years has a lot of orders, and usually only the newer ones are needed.
  function howLong() {
    const { engine } = work.connection, spans = [["", engine === "analytics" ? "The last two years" : "Everything"], ["31", "The last month"], ["92", "The last three months"], ["365", "The last year"], ...(engine === "analytics" ? [["1825", "The last five years"]] : [["730", "The last two years"]])];
    return engine === "api" ? null : field("How much of it", select("", spans, work.days ?? "", days => change({ days })), "Every time it is fetched, the time begins anew from that day.");
  }

  // ---------------------------------------------------------------- databases

  function databaseForm() {
    const { kind, form } = work, isWindows = form.sign_in === "windows", inBrowser = kind === "snowflake" && (form.sign_in ?? "browser") === "browser";
    const secret = (label, hint) => field(label, h("input", { type: "password", autocomplete: "off", value: form.secret ?? "", oninput: event => type("secret", event.target.value) }), hint);
    const signIn = entries => field("Sign in", select("", entries, form.sign_in ?? entries[0][0], value => { type("sign_in", value); drawParts(); }));
    const kept = "It is kept on this computer, locked with your account.";
    const fields = {
      snowflake: () => [field("Account", text("host", { placeholder: "myorg-account1" })), field("User", text("user", { placeholder: "me@company.com" })), signIn([["browser", "In the browser"], ["token", "With an access token"]]), inBrowser ? null : secret("Access token", kept),
        field("Warehouse", text("warehouse", { placeholder: "Your usual one" })), field("Database", text("database", { placeholder: "All of them" })), field("Role", text("role", { placeholder: "Your usual one" }))],
      sqlserver: () => [field("Server", text("host", { placeholder: "sql01.company.com" })), field("Database", text("database", { placeholder: "sales" })), signIn([["password", "User and password"], ["windows", "My Windows account"]]), isWindows ? null : field("User", text("user")), isWindows ? null : secret("Password", kept),
        h("label", { class: "pick" }, h("input", { type: "checkbox", checked: Boolean(form.trust), onchange: event => type("trust", event.target.checked) }), h("span", {}, "The server has a certificate of its own", h("small", {}, "Usual for servers inside a company. Turn it on only for a server you trust.")))],
      odbc: () => [field("Connection string", text("host", { placeholder: "DSN=Sales" })), secret("Password", `Only if it needs one. ${kept}`)],
      usual: () => [h("div", { class: "hostport" }, field("Server", text("host", { placeholder: "db.company.com" })), field("Port", text("port", { inputmode: "numeric", placeholder: String(app.engines[kind].port) }))), field("Database", text("database", { placeholder: "sales" })), field("User", text("user")), secret("Password", kept)],
    };
    return {
      title: "Connect", about: "You only do this once. PandexAI remembers the connection for every folder.", button: "Connect", fields: (fields[kind] ?? fields.usual)(),
      act: async () => {
        const usual = kind === "snowflake" ? { sign_in: "browser" } : {};
        const made = await during(inBrowser ? "Waiting for you to sign in in the browser" : "Connecting", run => call("/api/connection", { ...usual, ...form, engine: kind, run }));
        if (!made) return;
        app.connections = made.connections;
        work = { ...work, value: `connection:${made.id}`, connection: made.connections.find(c => c.id === made.id), form: {} };
        took(made.tables);
        go("add", work.value);
      },
    };
  }

  const took = tables => Object.assign(work, { isDatabase: true, found: { kind: "database", tables }, table: null });
  async function seeTables() {
    const found = await during("Looking at the tables", run => call("/api/source/look", { source: { kind: isProgram(work.kind) ? "program" : "database", connection: work.connection.id }, run }));
    if (found) { took(found.tables); drawParts(); }
  }
  const sourceOf = table => isProgram(work.kind) ? { kind: "program", connection: work.connection.id, table: table.name, label: table.label, ...(work.days ? { days: Number(work.days) } : {}) } : ({ kind: "database", connection: work.connection.id, schema: table.schema, table: table.name, ...(work.take === "sums" ? { sums: work.sums } : work.take === "many" ? { limit: MOST } : {}) });
  const about = n => n >= 1e9 ? `${(n / 1e9).toLocaleString(undefined, { maximumFractionDigits: 1 })} billion` : n >= 1e6 ? `${(n / 1e6).toLocaleString(undefined, { maximumFractionDigits: 1 })} million` : number(n >= 1e4 ? Math.round(n / 1e3) * 1e3 : n);

  async function pickTable(index) {
    const mine = work, table = work.found.tables[index];
    Object.assign(work, { table: index, name: table.label ?? table.name, isNamed: false, trouble: null, take: null, sums: null });
    drawParts();
    if (table.columns) return;
    try {
      const { tables: [seen] } = await call("/api/source/look", { source: sourceOf(table) });
      Object.assign(table, seen);
    } catch (e) { if (work === mine && mine.table === index) mine.trouble = e.message; }
    if (work === mine && mine.table === index) drawParts();
  }

  function tableList() {
    const { tables } = work.found, wanted = work.search.toLowerCase(), hits = tables.map((t, i) => [t, i]).filter(([t]) => `${t.schema}.${t.label ?? t.name}`.toLowerCase().includes(wanted)), most = 200;
    const several = new Set(tables.map(t => t.schema)).size > 1;
    const list = h("div", { class: "found", role: "group", "aria-label": "Tables" }, hits.slice(0, most).map(([t, i]) => h("button", { type: "button", "aria-pressed": String(i === work.table), onclick: () => pickTable(i) }, h("b", {}, t.label ?? t.name), h("small", {}, [several ? t.schema : null, t.is_view ? "view" : null, t.size ? `${about(t.size)} rows` : null].filter(Boolean).join(", ")))),
      hits.length > most ? h("p", { class: "hint" }, `${number(hits.length - most)} more. Type part of the name to find them.`) : null, hits.length ? null : h("p", { class: "hint" }, tables.length ? "No table has this in its name." : "This user can't see any table there."));
    return h("div", { class: "finder" }, tables.length > 8 ? h("input", { type: "text", spellcheck: "false", "aria-label": "Find a table", placeholder: `Find one of ${amount(tables.length, "table")}`, value: work.search, oninput: event => { work.search = event.target.value; const box = page(".finder"); box.replaceWith(tableList()); page(".finder input").focus(); } }) : null, list);
  }

  // A table that is too big to fetch is added up where it is, and only the sums come here. The first rows
  // of it alone would give wrong totals.
  function howMuch(table) {
    if (!table?.columns) return null;
    const { engine } = work.connection, isBig = table.size > USUAL, canAdd = engine !== "odbc";
    work.sums ??= firstSums(table);
    work.take ??= isBig && canAdd && (work.sums.date || work.sums.groups.length) ? "sums" : "all";
    if (!work.isNamed) work.name = work.take === "sums" && work.sums.date ? `${table.name} per ${work.sums.unit}` : table.name;
    const s = work.sums, dates = table.columns.filter((_c, i) => table.kinds[i] === "date"), numbers = table.columns.filter((_c, i) => table.kinds[i] === "number");
    const picks = (key, title, names) => h("fieldset", {}, h("legend", {}, title), h("div", { class: "fits" }, names.map(name => h("label", { class: "pick" }, h("input", { type: "checkbox", checked: s[key].includes(name), onchange: event => { s[key] = event.target.checked ? [...s[key], name] : s[key].filter(n => n !== name); change({}); } }), h("span", {}, name)))));
    const units = [["day", "Each day"], ["week", "Each week"], ["month", "Each month"]];
    return [
      field("How much of it", select("", [["all", isBig ? "Only the first million rows" : "All its rows"], canAdd ? ["sums", "Only sums, added up in the database"] : null, isBig || !table.size ? ["many", "Up to 20 million rows"] : null].filter(Boolean), work.take, take => change({ take })),
        work.take === "all" && isBig ? "Totals of these rows alone would be wrong. The sums are better for a dashboard." : work.take === "many" ? "It becomes a Parquet file, which is small and quick to read. It can take some minutes, and this computer needs enough memory." : null),
      work.take !== "sums" ? null : [
        dates.length ? h("div", { class: "field" }, h("span", {}, "One row for"), h("div", { class: "pair two-up" }, select("How often", [...units, ["", "All of the time"]], s.date ? s.unit : "", unit => { if (unit) s.unit = unit; s.date = unit ? s.date ?? dates[0] : null; change({}); }), s.date ? select("Which date", dates.map(d => [d, d]), s.date, date => { s.date = date; change({}); }) : null)) : null,
        picks("groups", dates.length && s.date ? "And for each" : "One row for each", table.columns.filter((c, i) => c !== s.date && !(table.kinds[i] === "number" && s.amounts.includes(c)))),
        numbers.length ? picks("amounts", "Add up", numbers.filter(c => !s.groups.includes(c))) : null,
        h("p", { class: "hint" }, "Totals stay exact, because the database adds up all its rows. The column “rows” says how many there were."),
      ]];
  }

  // What is usually wanted: the first date, a column or two whose values come again and again, and the amounts.
  function firstSums({ columns, kinds, rows }) {
    const isCode = name => /(^|[_ ])(id|no|nr|number|code|key|zip|plz|year|month)$|Id$/i.test(name), different = i => new Set(rows.map(r => r[i])).size;
    return {
      date: columns.find((_c, i) => kinds[i] === "date") ?? null, unit: "day",
      groups: columns.filter((c, i) => kinds[i] === "text" && !isCode(c) && different(i) > 1 && different(i) <= Math.max(3, rows.length / 2)).slice(0, 2),
      amounts: columns.filter((c, i) => kinds[i] === "number" && !isCode(c)).slice(0, 4),
    };
  }

  // ---------------------------------------------------------------- taking what was found

  function foundForm() {
    const { found, isDatabase, kind } = work, count = found.tables.length, table = found.tables[work.table ?? 0];
    const title = isDatabase && isProgram(kind) ? "What do you need?" : isDatabase ? "Choose a table" : kind === "paste" ? "This is what was read" : found.files ? amount(found.files.length, "file") : count > 1 ? `${count} tables found` : "Found it";
    const another = () => change({ found: null, table: null, trouble: null }), more = isDatabase && work.table !== null ? isProgram(kind) ? howLong() : howMuch(table) : null;
    return {
      title, ready: Boolean(table && work.name.trim()) && (!isDatabase || work.table !== null) && !(work.take === "sums" && !work.sums.date && !work.sums.groups.length), button: kind === "folder" && found.files.length > 1 ? `Add ${amount(found.files.length, "file")} as one table` : "Add this table",
      fields: [
        isDatabase ? tableList() : h("p", { class: "chosen" }, h("span", {}, kind === "paste" ? "From the clipboard" : found.from ?? work.source.address ?? work.source.path), link("Change", another)),
        kind === "paste" ? h("label", { class: "pick" }, h("input", { type: "checkbox", checked: work.form.header !== false, onchange: event => understand(work.form.text, work.form.html, event.target.checked) }), h("span", {}, "The first row holds the names of the columns")) : null,
        found.files?.length > 1 ? h("p", { class: "hint" }, "A new column “source_file” says which file each row is from.") : null,
        more,
        field("Name", h("input", { type: "text", maxlength: 80, value: work.name, oninput: event => { work.name = event.target.value; work.isNamed = true; page(".panel .main").disabled = !work.name.trim() || isDatabase && work.table === null; } })),
        kind === "paste" || kind === "pdf" ? null : field("Fetch it again", select("", OFTEN, work.every, value => { work.every = Number(value); }), "While PandexAI is running. Dashboards that use it follow by themselves."),
      ],
      act: add,
    };
  }

  async function add() {
    const { kind, found, isDatabase, form, name, every } = work, index = work.table ?? 0, table = found.tables[index];
    let result;
    if (kind === "paste") result = await during("Adding it", () => call("/api/source/paste", { ...form, name, keep: true }));
    else {
      const chosen = found.kind === "html" || found.kind === "pdf" ? index + 1 : found.tables.length > 1 ? table.name : undefined;
      const source = isDatabase ? sourceOf(table) : { ...work.source, table: chosen };
      result = await during(`Fetching ${name}`, run => call("/api/source/add", { source, name, every, run }));
    }
    if (!result) return;
    const wasShown = isShown(), limit = result.limited_to;
    if (isDatabase) Object.assign(work, { table: null, name: "" }); else work = null;
    await refresh();
    if (wasShown) go("file", result.id);
    if (limit) tell(`The table is longer. The first ${number(limit)} rows were added.`); else if (!wasShown) tell(`${name} is added.`, "Show", () => go("file", result.id));
  }

  // ---------------------------------------------------------------- the line above a file

  const fetching = new Map();
  function origin(id) {
    const source = app.sources[id];
    if (!source) return null;
    if (source.kind === "prepared") {
      return h("div", { class: "origin" }, icon("prepare"), h("p", {}, "Made from ", h("b", {}, source.from.map(label).join(", ")), ` in ${amount(source.steps, "step")}. It follows by itself when something changes there.`), h("div", {}, button("Change the steps", () => go("prepare", id), "", "edit")));
    }
    if (source.kind === "sql") {
      return h("div", { class: "origin" }, icon("sql"), h("p", {}, "The answer to a question about ", h("b", {}, source.from.map(label).join(", ") || "no file"), source.from.length ? ". It follows by itself when something changes there." : "."), h("div", {}, button("Open the question", () => openQuestion(source.query), "", "edit")));
    }
    if (source.kind === "python") return madeByPython(source);
    if (source.kind === "file") return h("div", { class: "origin" }, icon("pdf"), h("p", {}, "From ", h("b", {}, source.from), `, ${when(source.fetched)}. Compare it with the PDF once.`));
    const run = fetching.get(id);
    const again = attempt(async () => {
      const mine = crypto.randomUUID();
      fetching.set(id, mine);
      redraw();
      try {
        const { undo } = await call("/api/source/refresh", { file: id, run: mine });
        if (undo) tell("The new numbers are here. The version you had changed by hand was put aside.", "Bring it back", attempt(async () => { await call("/api/undo", { undo }); await refresh(); redraw(); }));
        else tell("The newest numbers are here.");
      } catch (e) { if (e.message !== "Stopped.") throw e; } finally { fetching.delete(id); await refresh(); redraw(); }
    });
    const place = source.kind === "program" ? "plug" : source.kind === "database" ? "database" : source.kind === "folder" ? "folder" : "web";
    return h("div", { class: `origin${source.problem ? " late" : ""}` }, icon(source.problem ? "warn" : place),
      h("p", { title: source.address ?? null }, "From ", h("b", {}, source.from), `, fetched ${when(source.fetched)}.`, source.limited_to ? ` Only the first ${number(source.limited_to)} rows.` : "", source.problem ? h("span", {}, ` The last try didn't work. ${source.problem}`) : null),
      h("div", {}, run ? [h("span", { class: "track", role: "status", "aria-label": "Fetching the newest numbers" }), link("Stop", attempt(() => call("/api/stop", { run })))] : [
        select("Fetch it again", OFTEN, source.every, attempt(async value => { app.sources = await call("/api/source/every", { file: id, every: Number(value) }); tell(Number(value) ? "It is fetched by itself while PandexAI is running." : "It is only fetched when you ask for it."); })),
        button("Fetch now", again, "", "refresh")]));
  }

  // Where else the table is kept.
  function stored(id) {
    return Object.entries(app.stored).filter(([key]) => key.split("::")[0] === id).map(([file, s]) => {
      const run = fetching.get(`stored|${file}`), sheet = file.split("::")[1];
      const send = (message, done) => attempt(async () => {
        const mine = crypto.randomUUID();
        if (!message.do) { fetching.set(`stored|${file}`, mine); redraw(); }
        try { app.stored = (await call("/api/store/change", { file, run: mine, ...message })).stored; tell(done); } catch (e) { if (e.message !== "Stopped.") throw e; } finally { fetching.delete(`stored|${file}`); await refresh(); redraw(); }
      })();
      return h("div", { class: `origin${s.problem ? " late" : ""}` }, icon(s.problem ? "warn" : "database"),
        h("p", {}, sheet ? `${sheet} is also in ` : "Also in ", h("b", {}, s.in), ` as ${s.table}, written ${when(s.when)}, ${amount(s.rows, "row")}.`, s.problem ? h("span", {}, ` The last try didn't work. ${s.problem}`) : s.rights_are_lost ? " Its columns are different now, so whoever may read it has to be allowed there again." : null),
        h("div", {}, run ? [h("span", { class: "track", role: "status", "aria-label": "Writing the table" }), link("Stop", attempt(() => call("/api/stop", { run })))] : [
          select("Write it again", [["", "Only when I ask"], ["1", "When this file changes"]], s.follow ? "1" : "", value => send({ do: "follow", on: Boolean(value) }, value ? "The table there follows this file from now on." : "It is only written when you ask for it.")),
          button("Write now", () => send({}, `${s.table} has the newest rows.`), "", "refresh"),
          h("button", { type: "button", class: "iconly", title: "Forget it here. The table there stays.", "aria-label": `Forget ${s.table}`, onclick: () => send({ do: "forget" }, `It is forgotten here. ${s.table} stays where it is.`) }, icon("close"))]));
    });
  }

  return { draw, origin, stored, takePdf, signOf: id => ({ web: "web", folder: "folder", database: "database", sql: "sql", program: "plug", file: "pdf", python: "python" })[app.sources[id]?.kind] };
}
