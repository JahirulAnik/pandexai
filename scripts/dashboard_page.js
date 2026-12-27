"use strict";

// This page answers every click by itself. It holds the rows and adds them up the way the
// pandas scripts do. Everything up to "drawing" only calculates, and is tested against pandas.

// ---------------------------------------------------------------- periods

// Days are counted from 1970-01-01, so no time zone can move them.
const DAY = 86400000;
const UNITS = ["day", "week", "month", "quarter", "year"];

function periodStart(day, unit) {
  const date = new Date(day * DAY), year = date.getUTCFullYear(), month = date.getUTCMonth();
  if (unit === "day") return day;
  if (unit === "week") return day - (date.getUTCDay() + 6) % 7;
  if (unit === "month") return Date.UTC(year, month, 1) / DAY;
  if (unit === "quarter") return Date.UTC(year, month - month % 3, 1) / DAY;
  return Date.UTC(year, 0, 1) / DAY;
}

function nextPeriod(start, unit) {
  if (unit === "day") return start + 1;
  if (unit === "week") return start + 7;
  const date = new Date(start * DAY), months = { month: 1, quarter: 3, year: 12 }[unit];
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + months, 1) / DAY;
}

function periodsBetween(first, last, unit) {
  const periods = [];
  for (let start = periodStart(first, unit); start <= last; start = nextPeriod(start, unit)) periods.push(start);
  return periods;
}

// The first and last period are often cut off: an export made on the 6th, or a chosen range.
// Six days next to a whole month would look like a collapse.
function isComplete(start, unit, first, last, usualGap) {
  const end = nextPeriod(start, unit), slack = Math.max(usualGap, (end - start) * 0.1);
  return first - start <= slack && end - 1 - last <= slack;
}

// ---------------------------------------------------------------- adding up

function lineCount(data) {
  return data.counts ? data.counts.length : data.rowCount;
}

// A selection is {range: [first day, last day] or null, picks: Map of dimension -> Set of codes}.
function matchingLines(data, selection, exceptDim = -1) {
  const tests = [...selection.picks].filter(([dim, codes]) => dim !== exceptDim && codes.size)
    .map(([dim, codes]) => [data.dims[dim].codes, codes]);
  const days = selection.range && data.dims[data.date].codes;
  const lines = [];
  for (let i = 0, count = lineCount(data); i < count; i++) {
    if (days && (days[i] === null || days[i] < selection.range[0] || days[i] > selection.range[1])) continue;
    if (tests.every(([codes, wanted]) => wanted.has(codes[i]))) lines.push(i);
  }
  return lines;
}

function emptySum(measure) {
  if (measure.kind === "ratio") return { top: emptySum(measure.top), bottom: emptySum(measure.bottom) };
  if (measure.kind === "different") return { seen: new Set() };
  return { count: 0, total: 0, low: Infinity, high: -Infinity };
}

function addLine(sum, measure, data, i) {
  if (measure.kind === "ratio") {
    addLine(sum.top, measure.top, data, i);
    addLine(sum.bottom, measure.bottom, data, i);
  } else if (measure.kind === "rows") {
    sum.count += data.counts ? data.counts[i] : 1;
  } else if (measure.kind === "different") {
    const dim = data.dims[measure.dim], code = dim.codes[i];
    if (code !== null && code !== dim.blank) sum.seen.add(code);
  } else {
    const amount = data.amounts[measure.amount], single = amount.values;
    const count = single ? +(single[i] !== null) : amount.count[i];
    if (!count) return;
    sum.count += count;
    sum.total += single ? single[i] : amount.sum[i];
    sum.low = Math.min(sum.low, single ? single[i] : amount.min[i]);
    sum.high = Math.max(sum.high, single ? single[i] : amount.max[i]);
  }
}

// Nothing to add up gives null, never 0: no sales data is not the same as no sales.
function resultOf(sum, measure) {
  if (measure.kind === "ratio") {
    const top = resultOf(sum.top, measure.top), bottom = resultOf(sum.bottom, measure.bottom);
    return top === null || !bottom ? null : top / bottom;
  }
  if (measure.kind === "rows") return sum.count;
  if (measure.kind === "different") return sum.seen.size;
  if (!sum.count) return null;
  return { total: sum.total, average: sum.total / sum.count, lowest: sum.low, highest: sum.high }[measure.kind];
}

function addUp(data, lines, measure, keyOf = () => 0) {
  const sums = new Map();
  for (const i of lines) {
    const key = keyOf(i);
    if (key === null || key === undefined) continue;
    let sum = sums.get(key);
    if (!sum) sums.set(key, sum = emptySum(measure));
    addLine(sum, measure, data, i);
  }
  const results = new Map();
  for (const [key, sum] of sums) {
    const value = resultOf(sum, measure);
    if (value !== null) results.set(key, value);
  }
  return results;
}

const isAdditive = measure => measure.kind === "total" || measure.kind === "rows";

// ---------------------------------------------------------------- what each visual shows
//
// A view holds the finished numbers of a visual. The chart and its table are both drawn from
// it, so they can't disagree.

const NO_FILTER = { range: null, picks: new Map() };

function spanOf(data, dimIndex, selection) {
  const dim = data.dims[dimIndex];
  if (!dim.span) {
    let first = Infinity, last = -Infinity;
    for (const day of dim.codes) if (day !== null) { first = Math.min(first, day); last = Math.max(last, day); }
    dim.span = [first, last];
  }
  let [first, last] = dim.span;
  if (selection.range && dimIndex === data.date) {
    first = Math.max(first, selection.range[0]);
    last = Math.min(last, selection.range[1]);
  }
  return [first, last];
}

// A month chart filtered to one month has nothing to show, so it goes on to weeks or days.
function fittingUnit(data, unit, first, last) {
  const finest = UNITS.indexOf(data.step);
  let index = UNITS.indexOf(unit);
  while (index > finest && periodsBetween(first, last, UNITS[index]).length < 3) index--;
  return UNITS[index];
}

// The values that get their own color, plus "Other" for the rest. A color always stands for
// the same value, whatever is filtered.
function seriesOf(data, dimIndex, selection) {
  const dim = data.dims[dimIndex], picked = selection.picks.get(dimIndex);
  let codes = dim.series;
  const slots = new Map(codes.map((code, slot) => [code, slot]));
  if (picked && picked.size && picked.size <= 6) {
    codes = [...picked].sort((a, b) => a - b);
    const free = [0, 1, 2, 3, 4, 5].filter(slot => !codes.some(code => slots.get(code) === slot));
    for (const code of codes) if (!slots.has(code)) slots.set(code, free.shift());
    return codes.map(code => ({ code, name: dim.values[code], slot: slots.get(code) }));
  }
  const series = codes.map(code => ({ code, name: dim.values[code], slot: slots.get(code) }));
  if (dim.values.length > codes.length) series.push({ code: null, name: "Other", slot: null });
  return series;
}

function timeView(data, visual, selection) {
  const measure = visual.measures[0], [time, split] = visual.by, dim = data.dims[time.dim];
  const lines = matchingLines(data, selection);
  const [first, last] = spanOf(data, time.dim, selection);
  if (!(first <= last)) return { kind: "time", unit: time.unit, periods: [], series: [] };

  const unit = fittingUnit(data, time.unit, first, last);
  const starts = periodsBetween(first, last, unit), position = new Map(starts.map((start, i) => [start, i]));
  const place = i => dim.codes[i] === null ? undefined : position.get(periodStart(dim.codes[i], unit));
  const empty = isAdditive(measure) || measure.kind === "different" ? 0 : null;
  const valuesFor = some => {
    const found = addUp(data, some, measure, place);
    return starts.map((_start, i) => found.has(i) ? found.get(i) : empty);
  };

  let series;
  if (!split) {
    series = [{ code: null, name: null, slot: 0, values: valuesFor(lines) }];
  } else {
    const codes = data.dims[split.dim].codes, listed = seriesOf(data, split.dim, selection);
    const own = new Set(listed.map(s => s.code));
    series = listed.map(s => ({ ...s, values: valuesFor(lines.filter(i => s.code === null ? !own.has(codes[i]) : codes[i] === s.code)) }));
    series = series.filter(s => s.values.some(v => v));
  }
  const gap = dim === data.dims[data.date] ? data.usualGap : 0;
  const periods = starts.map(start => ({ start, complete: isComplete(start, unit, first, last, gap) }));
  return { kind: "time", unit, last, periods, series, canZoom: time.dim === data.date && UNITS.indexOf(unit) > UNITS.indexOf(data.step) };
}

function rank(entries, dim) {
  return entries.sort((a, b) => dim.ordered ? a.code - b.code : b.value - a.value || a.code - b.code);
}

function groupView(data, visual, selection) {
  const measure = visual.measures[0], dimIndex = visual.by[0].dim, dim = data.dims[dimIndex];
  const picked = selection.picks.get(dimIndex) || new Set();
  // A bar chart keeps showing the bars that weren't picked, only fainter.
  const lines = matchingLines(data, selection, dimIndex);
  const values = addUp(data, lines, measure, i => dim.codes[i]);
  const all = rank([...values].map(([code, value]) => ({ code, value, name: dim.values[code] })), dim);
  const limit = visual.top || (dim.ordered ? 24 : 10);
  const shown = all.length > limit + 1 || visual.top ? all.slice(0, limit) : all;
  const hidden = all.length - shown.length;
  const top = new Set(shown.map(g => g.code));
  const whole = isAdditive(measure) ? all.reduce((sum, g) => sum + g.value, 0) : null;
  const other = hidden ? addUp(data, lines.filter(i => values.has(dim.codes[i]) && !top.has(dim.codes[i])), measure).get(0) : null;
  const groups = shown.map(g => ({ ...g, faded: picked.size > 0 && !picked.has(g.code) }));

  const split = visual.by[1];
  if (!split) return { kind: "groups", dim: dimIndex, groups, other: hidden ? { count: hidden, value: other } : null, whole };

  const codes = data.dims[split.dim].codes, series = seriesOf(data, split.dim, selection), own = new Set(series.map(s => s.code));
  const seriesAt = i => series.findIndex(s => s.code === codes[i] || (s.code === null && !own.has(codes[i])));
  const cells = addUp(data, lines, measure, i => top.has(dim.codes[i]) ? dim.codes[i] * 10 + seriesAt(i) : null);
  return {
    kind: "stacked", dim: dimIndex, split: split.dim, series, whole, other: hidden ? { count: hidden, value: other } : null,
    groups: groups.map(g => ({ ...g, parts: series.map((_s, k) => cells.get(g.code * 10 + k) ?? 0) })),
  };
}

function shareView(data, visual, selection) {
  const measure = visual.measures[0], dimIndex = visual.by[0].dim, codes = data.dims[dimIndex].codes;
  const lines = matchingLines(data, selection), series = seriesOf(data, dimIndex, selection), own = new Set(series.map(s => s.code));
  const parts = series.map(s => ({
    ...s, value: addUp(data, lines.filter(i => s.code === null ? !own.has(codes[i]) : codes[i] === s.code), measure).get(0) ?? 0,
  }));
  return { kind: "share", dim: dimIndex, parts, whole: parts.reduce((sum, p) => sum + p.value, 0) };
}

function heatView(data, visual, selection) {
  const measure = visual.measures[0], [across, down] = [visual.by[1], visual.by[0]].map(d => data.dims[d.dim]);
  const lines = matchingLines(data, selection), limit = 12;
  const pick = dim => {
    const values = addUp(data, lines, measure, i => dim.codes[i]);
    const size = addUp(data, lines, { kind: "rows" }, i => dim.codes[i]);
    const codes = [...values.keys()].sort((a, b) => size.get(b) - size.get(a) || a - b).slice(0, limit);
    return { codes: codes.sort((a, b) => a - b), hidden: values.size - codes.length };
  };
  const rows = pick(down), columns = pick(across), width = across.values.length;
  const cells = addUp(data, lines, measure, i => down.codes[i] * width + across.codes[i]);
  return {
    kind: "heat", rows: rows.codes.map(c => down.values[c]), columns: columns.codes.map(c => across.values[c]),
    hidden: rows.hidden + columns.hidden,
    cells: rows.codes.map(r => columns.codes.map(c => cells.get(r * width + c) ?? null)),
  };
}

function listView(data, visual, selection) {
  const [first] = visual.by, dim = data.dims[first.dim], isTime = dim.type === "date";
  const picked = isTime ? new Set() : selection.picks.get(first.dim) || new Set();
  const lines = matchingLines(data, selection, isTime ? -1 : first.dim);
  let unit = null, keyOf = i => dim.codes[i];
  if (isTime) {
    const [from, to] = spanOf(data, first.dim, selection);
    unit = from <= to ? fittingUnit(data, first.unit, from, to) : first.unit;
    keyOf = i => dim.codes[i] === null ? null : periodStart(dim.codes[i], unit);
  }
  const columns = visual.measures.map(measure => addUp(data, lines, measure, keyOf));
  const keys = [...new Set(columns.flatMap(values => [...values.keys()]))];
  let groups = keys.map(key => {
    const values = columns.map(v => v.get(key) ?? null);
    return { code: key, name: isTime ? null : dim.values[key], values, value: values[0] ?? -Infinity };
  });
  rank(groups, { ordered: isTime || dim.ordered });
  const count = groups.length;
  if (visual.top) groups = groups.slice(0, visual.top);
  return {
    kind: "list", dim: first.dim, unit, hidden: count - groups.length,
    groups: groups.map(g => ({ ...g, faded: picked.size > 0 && !picked.has(g.code) })),
    totals: visual.measures.map(measure => addUp(data, lines, measure).get(0) ?? null),
  };
}

function cardView(data, visual, selection) {
  const measure = visual.measures[0], lines = matchingLines(data, selection);
  const view = { kind: "card", value: addUp(data, lines, measure).get(0) ?? null, periods: [], values: [], change: null };
  if (data.date === null) return view;
  const time = timeView(data, { ...visual, by: [{ dim: data.date, unit: data.unit }] }, selection);
  if (!time.series.length) return view;
  const values = time.series[0].values;
  const finished = time.periods.map((p, i) => i).filter(i => time.periods[i].complete && values[i] !== null);
  Object.assign(view, { unit: time.unit, periods: time.periods, values });
  if (finished.length >= 2) {
    const [before, latest] = finished.slice(-2);
    view.change = {
      start: time.periods[latest].start, startBefore: time.periods[before].start, value: values[latest], valueBefore: values[before],
      percent: values[before] ? (values[latest] - values[before]) / Math.abs(values[before]) * 100 : null,
    };
  }
  return view;
}

const VIEWS = {
  card: cardView, line: timeView, columns: timeView, bars: groupView, stacked: groupView, share: shareView, heatmap: heatView,
  table: listView,
};

function viewOf(data, visual, selection = NO_FILTER) {
  return VIEWS[visual.type](data, visual, selection);
}

// ---------------------------------------------------------------- names, and which visuals are possible

// "Ship country" inside a sentence, but "ID" and "EAN" stay as they are.
function inSentence(label) {
  return /^.[A-Z]/.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1);
}

function plural(text) {
  if (text.endsWith("s")) return text;
  return /[^aeiou]y$/.test(text) ? `${text.slice(0, -1)}ies` : `${text}s`;
}

function measureLabel(data, measure) {
  if (measure.kind === "rows") return "Number of rows";
  if (measure.kind === "ratio") return `${measureLabel(data, measure.top)} / ${inSentence(measureLabel(data, measure.bottom))}`;
  if (measure.kind === "different") return `Number of different ${plural(inSentence(data.dims[measure.dim].label))}`;
  return `${measure.kind.charAt(0).toUpperCase()}${measure.kind.slice(1)} ${inSentence(data.amounts[measure.amount].label)}`;
}

function titleOf(data, visual, unit) {
  if (visual.title) return visual.title;
  const what = visual.measures.length > 1 ? "Overview" : measureLabel(data, visual.measures[0]);
  const by = visual.by.map(d => d.unit ? unit || d.unit : inSentence(data.dims[d.dim].label));
  return by.length ? `${what} by ${by.join(" and ")}` : what;
}

// The same rules as _pick_type in visuals.py. The first one is the usual choice.
function possibleTypes(data, measures, by) {
  const additive = measures.every(isAdditive);
  if (!by.length) return ["card"];
  if (data.dims[by[0].dim].type === "date") return by.length === 1 ? ["line", "columns", "table"] : ["line"];
  if (by.length === 1) return additive ? ["bars", "share", "table"] : ["bars", "table"];
  return additive ? ["stacked", "heatmap"] : ["heatmap"];
}

// ---------------------------------------------------------------- writing the layout down

function quoted(name) {
  return /^[\p{L}\p{N}_]+$/u.test(name) ? name : `"${name}"`;
}

function measureText(data, measure) {
  if (measure.kind === "rows") return "number of rows";
  if (measure.kind === "ratio") return `${measureText(data, measure.top)} / ${measureText(data, measure.bottom)}`;
  if (measure.kind === "different") return `number of different ${quoted(data.dims[measure.dim].name)}`;
  return `${measure.kind} ${quoted(data.amounts[measure.amount].name)}`;
}

// One visual as a line that visuals.py reads back: Revenue: total amount by month of day top 10 wide
function visualText(data, visual) {
  const by = visual.by.map(d => d.unit ? `${d.unit} of ${quoted(data.dims[d.dim].name)}` : quoted(data.dims[d.dim].name));
  const isTable = visual.type === "table";
  let text = (isTable ? "table of " : "") + visual.measures.map(m => measureText(data, m)).join(", ");
  if (by.length) text += ` by ${by.join(" and ")}`;
  if (visual.top) text += ` top ${visual.top}`;
  if (!isTable && visual.type !== possibleTypes(data, visual.measures, visual.by)[0]) text += ` as ${visual.type}`;
  if (visual.unit) text += ` in ${visual.unit}`;
  if (visual.size) text += ` ${visual.size}`;
  return visual.title ? `${visual.title.replaceAll(":", " -").replaceAll('"', "'")}: ${text}` : text;
}

function layoutText(data) {
  const lines = [
    "# A PandexAI dashboard. Save this file as pandex-dashboard.txt next to your data, and",
    "# /pandex dashboard builds the same dashboard again from the newest numbers.",
    `title: ${data.title}`,
  ];
  if (data.color) lines.push(`color: ${data.color}`);
  if (data.logo) lines.push("# For the logo, put the picture next to this file and remove the # here:", "# logo: logo.png");
  if (data.filters.length) lines.push(`filter: ${data.filters.map(d => data.dims[d].name).join(", ")}`);
  return [...lines, "", ...data.visuals.map(v => visualText(data, v)), ""].join("\n");
}

// ---------------------------------------------------------------- colors

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function mix(a, b, share) {
  return "#" + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * share + parseInt(b.slice(i, i + 2), 16) * (1 - share))
    .toString(16).padStart(2, "0")).join("");
}

function contrast(a, b) {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

// A company's yellow can't be seen on white. It is made darker (or lighter, on a dark page)
// until it can, and stays as it is if it already can.
function readable(color, surface) {
  const toward = luminance(surface) > 0.5 ? 0 : 255;
  let channels = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16));
  const hex = () => "#" + channels.map(c => Math.round(c).toString(16).padStart(2, "0")).join("");
  const needed = toward ? 4.5 : 3; // thin lines need more on a dark page to look equally strong
  for (let step = 0; step < 40 && contrast(hex(), surface) < needed; step++) channels = channels.map(c => c + (toward - c) * 0.06);
  return hex();
}

if (typeof module !== "undefined") {
  module.exports = {
    viewOf, layoutText, visualText, possibleTypes, titleOf, measureLabel, readable, contrast, periodStart, nextPeriod, UNITS,
  };
}

// ---------------------------------------------------------------- drawing

if (typeof document !== "undefined") (() => {
  const pristine = document.documentElement.cloneNode(true); // what "Save" writes, with new data in it
  const data = JSON.parse(document.getElementById("data").textContent);
  const selection = { range: null, picks: new Map() };
  const state = { editing: false, tables: new Set(), sorts: new Map(), menu: null, search: "" };
  const page = selector => document.querySelector(selector);

  // Inside another page this one can't save files. The PandexAI app introduces itself, lends its
  // colors, and has the buttons of the heading ("bar") in its own window. Other viewers, such as
  // Claude's, don't, so there the layout can be copied.
  const framed = window.parent !== window;
  let host = null;
  if (framed) {
    addEventListener("message", event => {
      const wish = event.source === window.parent ? event.data?.pandexai : null;
      if (host?.bar && wish === "edit") { state.editing = true; render(); }
      if (host?.bar && wish === "print") print();
      if (host?.bar && wish === "save") window.parent.postMessage({ pandexai: "save", text: layoutText(data), logo: data.logo }, "*");
      if (wish !== "host") return;
      host = event.data;
      if (host.theme) document.documentElement.dataset.theme = host.theme;
      for (const name of ["page", "surface", "ink", "ink-2", "grid", "axis", "border", "wash"])
        if (/^(oklch\([\d. ]+\)|#[\da-f]{6})$/i.test(host.look?.[name])) document.documentElement.style.setProperty(`--${name}`, host.look[name]);
      render();
    });
    window.parent.postMessage({ pandexai: "ready" }, "*");
  }

  // Names from the data are only ever added as text, never as HTML.
  function build(namespace, name, attributes, children) {
    const element = namespace ? document.createElementNS(namespace, name) : document.createElement(name);
    for (const [key, value] of Object.entries(attributes || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
      else if (key === "style") Object.assign(element.style, value);
      else element.setAttribute(key, value === true ? "" : value);
    }
    element.append(...children.flat().filter(c => c !== null && c !== undefined && c !== false));
    return element;
  }
  const h = (name, attributes, ...children) => build(null, name, attributes, children);
  const s = (name, attributes, ...children) => build("http://www.w3.org/2000/svg", name, attributes, children);

  const SIGNS = {
    left: "M15 10H5M9 5.500 4.500 10 9 14.500", right: "M5 10h10M11 5.500 15.500 10 11 14.500", width: "M3.500 10h13M6.500 7l-3 3 3 3M13.500 7l3 3-3 3",
    edit: "M12.500 4.250l3.250 3.250L7 16.250H3.750V13zM10.750 6 14 9.250", close: "M5.500 5.500l9 9M14.500 5.500l-9 9", plus: "M10 4.500v11M4.500 10h11",
    table: "M3.250 4.250h13.500v11.500H3.250zM3.250 8h13.500M3.250 11.850h13.500M8 4.250v11.500", chart: "M4.250 16.250V10M10 16.250V4M15.750 16.250V7.500",
  };
  const sign = name => s("svg", { class: "sign", viewBox: "0 0 20 20", "aria-hidden": "true" }, s("path", { d: SIGNS[name] }));

  const color = slot => slot === null ? "var(--rest)" : `var(--series-${slot + 1})`;
  const measurer = document.createElement("canvas").getContext("2d");
  function textWidth(text, size = 12, weight = 400) {
    measurer.font = `${weight} ${size}px system-ui, -apple-system, "Segoe UI", sans-serif`;
    return measurer.measureText(text).width;
  }
  function shorten(text, width) {
    if (textWidth(text) <= width) return text;
    let end = text.length;
    while (end > 1 && textWidth(text.slice(0, end) + "…") > width) end--;
    return text.slice(0, end) + "…";
  }

  function format(value, unit, compact = false) {
    if (value === null || value === undefined || !Number.isFinite(value)) return "–";
    if (unit === "%") return `${(value * 100).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
    const size = Math.abs(value);
    const options = compact && size >= 10000 ? { notation: "compact", maximumFractionDigits: 1 }
      : { maximumFractionDigits: size >= 1000 || Number.isInteger(value) ? 0 : size >= 1 ? 2 : 3 };
    return value.toLocaleString(undefined, options) + (unit ? ` ${unit}` : "");
  }
  // In tooltips and tables the exact amount matters more than a short one.
  function exact(value, unit) {
    if (value === null || value === undefined || unit === "%") return format(value, unit);
    return value.toLocaleString(undefined, { maximumFractionDigits: Math.abs(value) >= 1 ? 2 : 4 }) + (unit ? ` ${unit}` : "");
  }
  const percent = value => `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
  const dateText = (day, options) => new Date(day * DAY).toLocaleDateString(undefined, { timeZone: "UTC", ...options });
  function periodText(start, unit) {
    const year = new Date(start * DAY).getUTCFullYear();
    if (unit === "year") return String(year);
    if (unit === "quarter") return `Q${new Date(start * DAY).getUTCMonth() / 3 + 1} ${year}`;
    if (unit === "month") return dateText(start, { month: "short", year: "numeric" });
    const day = dateText(start, { day: "numeric", month: "short", year: "numeric" });
    return unit === "week" ? `Week of ${day}` : day;
  }
  function axisText(start, unit) {
    if (unit === "year") return ["", String(new Date(start * DAY).getUTCFullYear())];
    if (unit === "quarter") return [`Q${new Date(start * DAY).getUTCMonth() / 3 + 1}`, String(new Date(start * DAY).getUTCFullYear())];
    const top = unit === "month" ? dateText(start, { month: "short" }) : dateText(start, { day: "numeric", month: "short" });
    return [top, String(new Date(start * DAY).getUTCFullYear())];
  }

  function niceTicks(low, high, count = 4) {
    if (low === high) high = low + (Math.abs(low) || 1);
    const rough = (high - low) / count, power = 10 ** Math.floor(Math.log10(rough));
    const step = [1, 2, 2.5, 5, 10].map(f => f * power).find(f => f >= rough * 0.999);
    const ticks = [];
    for (let tick = Math.floor(low / step + 1e-9) * step; tick <= high + step * 0.999; tick += step) ticks.push(+tick.toPrecision(12));
    return ticks;
  }

  const tooltip = page(".tooltip");
  function showTooltip(x, y, title, rows) {
    tooltip.replaceChildren(
      title ? h("p", {}, title) : "",
      ...rows.map(row => h("div", {}, row.color ? h("i", { style: { background: row.color } }) : null, h("b", {}, row.value), row.name ? h("span", {}, row.name) : null)),
    );
    tooltip.hidden = false;
    const box = tooltip.getBoundingClientRect();
    tooltip.style.left = `${Math.max(8, Math.min(x + 14, innerWidth - box.width - 8))}px`;
    tooltip.style.top = `${y + 16 + box.height > innerHeight ? Math.max(8, y - box.height - 12) : y + 16}px`;
  }
  const hideTooltip = () => { tooltip.hidden = true; };
  function tooltipEvents(title, rows) {
    return {
      onpointermove: event => showTooltip(event.clientX, event.clientY, title, rows()),
      onpointerleave: hideTooltip,
      onfocus: event => {
        if (!event.currentTarget.matches(":focus-visible")) return;
        const box = event.currentTarget.getBoundingClientRect();
        showTooltip(box.left + box.width / 2, box.top + box.height / 2, title, rows());
      },
      onblur: hideTooltip,
    };
  }

  // Something that filters the page when it is clicked, or chosen with the keyboard.
  function pickable(key, label, pressed, choose) {
    return {
      class: "pick", tabindex: 0, role: "button", "aria-label": label, "aria-pressed": String(pressed), "data-key": key,
      onclick: choose, onkeydown: event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); } },
    };
  }

  function togglePick(dim, code) {
    const codes = selection.picks.get(dim) || new Set();
    codes.has(code) ? codes.delete(code) : codes.add(code);
    codes.size ? selection.picks.set(dim, codes) : selection.picks.delete(dim);
    render();
  }
  const isPicked = (dim, code) => Boolean(selection.picks.get(dim)?.has(code));

  // A bar with rounded corners only at the end that carries the value.
  function barPath(x0, x1, y, thickness) {
    const length = Math.abs(x1 - x0), r = Math.min(4, length, thickness / 2), d = x1 >= x0 ? 1 : -1;
    return `M${x0},${y}H${x1 - d * r}Q${x1},${y} ${x1},${y + r}V${y + thickness - r}Q${x1},${y + thickness} ${x1 - d * r},${y + thickness}H${x0}Z`;
  }

  function legend(series, dim, isLine) {
    return h("ul", { class: "legend" }, series.map(item => h("li", {}, h("button", {
      type: "button", disabled: item.code === null, "aria-pressed": item.code === null ? null : String(isPicked(dim, item.code)),
      onclick: () => togglePick(dim, item.code),
    }, h("i", { class: isLine ? "key" : "", style: { background: color(item.slot) } }), item.name))));
  }

  function drawGroups(view, visual, width, key) {
    const rows = view.groups;
    const texts = rows.map(r => format(r.value, visual.unit, true));
    const labelWidth = Math.min(width * 0.42, Math.max(...rows.map(r => textWidth(r.name)))) + 10;
    const valueWidth = Math.max(...texts.map(t => textWidth(t))) + 8;
    const low = Math.min(0, ...rows.map(r => r.value)), high = Math.max(0, ...rows.map(r => r.value));
    const from = labelWidth + (low < 0 ? valueWidth : 0), to = Math.max(from + 20, width - valueWidth);
    const x = value => high === low ? from : from + (value - low) / (high - low) * (to - from);
    const rowHeight = Math.max(28, Math.min(40, 250 / rows.length)), thickness = Math.min(22, rowHeight - 12), height = rows.length * rowHeight;

    const drawn = rows.map((row, i) => {
      const y = i * rowHeight + (rowHeight - thickness) / 2, end = x(row.value), start = x(0);
      const share = view.whole ? percent(row.value / view.whole * 100) : null;
      const readout = () => [
        { value: exact(row.value, visual.unit), name: share && `${share} of all` },
        ...(row.parts || []).map((part, k) => ({ color: color(view.series[k].slot), value: exact(part, visual.unit), name: view.series[k].name })).filter((_p, k) => row.parts[k]),
      ];
      let marks;
      if (row.parts) {
        let edge = start;
        const filled = row.parts.map((part, k) => [part, k]).filter(([part]) => part > 0);
        marks = filled.map(([part, k], n) => {
          const next = edge + (x(part) - start), isLast = n === filled.length - 1, right = isLast ? next : Math.max(edge, next - 2);
          const path = isLast ? barPath(edge, right, y, thickness) : `M${edge},${y}H${right}V${y + thickness}H${edge}Z`;
          edge = next;
          return s("path", { class: "mark", d: path, fill: color(view.series[k].slot) });
        });
      } else {
        marks = s("path", { class: "mark", d: barPath(start, end, y, thickness), fill: "var(--accent)" });
      }
      const events = tooltipEvents(row.name, readout);
      const attributes = pickable(`${key}/${row.code}`, `${row.name}: ${exact(row.value, visual.unit)}`, isPicked(view.dim, row.code), () => togglePick(view.dim, row.code));
      const group = s("g", { ...attributes, ...events },
        s("rect", { class: "hit", x: 0, y: i * rowHeight, width, height: rowHeight, rx: 4, fill: "transparent" }),
        s("text", { class: "strong", x: 0, y: y + thickness / 2, "dominant-baseline": "central" }, shorten(row.name, labelWidth - 10)),
        marks,
        s("text", { class: "number", x: row.value < 0 ? end - 6 : end + 6, y: y + thickness / 2, "dominant-baseline": "central", "text-anchor": row.value < 0 ? "end" : "start" }, texts[i]));
      if (row.faded) group.classList.add("faded");
      return group;
    });
    const chart = s("svg", { viewBox: `0 0 ${width} ${height}`, height }, s("line", { class: "axis", x1: x(0), x2: x(0), y1: 0, y2: height }), drawn);
    return view.series ? [legend(view.series, view.split, false), chart] : [chart];
  }

  function drawTime(view, visual, width, key) {
    const single = view.series.length === 1 && view.series[0].name === null, isColumns = visual.type === "columns";
    const values = view.series.flatMap(line => line.values).filter(v => v !== null), count = view.periods.length;
    const fromZero = isColumns || isAdditive(visual.measures[0]) || visual.measures[0].kind === "different";
    const lowest = Math.min(...values), highest = Math.max(...values);
    const ticks = niceTicks(fromZero ? Math.min(0, lowest) : lowest, fromZero ? Math.max(0, highest) : highest);
    const bottom = ticks[0], top = ticks[ticks.length - 1];

    const lastIndex = single ? view.series[0].values.findLastIndex((v, i) => v !== null && view.periods[i].complete) : -1;
    const endText = single && !isColumns && lastIndex >= 0 ? format(view.series[0].values[lastIndex], visual.unit, true) : null;
    const left = Math.max(...ticks.map(t => textWidth(format(t, visual.unit, true)))) + 10;
    const right = 14 + (endText && lastIndex === count - 1 ? textWidth(endText, 12, 600) : 0), plotTop = 12, plotHeight = 200, height = plotTop + plotHeight + 40;
    const plotWidth = Math.max(20, width - left - right), band = plotWidth / count;
    const x = i => isColumns || count === 1 ? left + band * (i + 0.5) : left + i * plotWidth / (count - 1);
    const y = value => plotTop + (top - value) / (top - bottom) * plotHeight;

    const chart = s("svg", {
      viewBox: `0 0 ${width} ${height}`, height, tabindex: 0, role: "img", "data-key": `${key}/time`,
      "aria-label": `${titleOf(data, visual, view.unit)}, ${count} periods. Use the arrow keys to read them.`,
    });
    for (const tick of ticks) {
      chart.append(
        s("line", { class: tick === 0 ? "axis" : "grid", x1: left, x2: left + plotWidth, y1: y(tick), y2: y(tick) }),
        s("text", { class: "number", x: left - 8, y: y(tick), "text-anchor": "end", "dominant-baseline": "central" }, format(tick, visual.unit, true)));
    }
    const labels = view.periods.map(p => axisText(p.start, view.unit));
    const spacing = count > 1 ? x(1) - x(0) : plotWidth;
    const every = Math.max(1, Math.ceil((Math.max(...labels.map(l => Math.max(textWidth(l[0]), 28))) + 12) / spacing));
    let year = null;
    for (let i = 0; i < count; i += every) {
      const [name, label] = labels[i];
      if (name) chart.append(s("text", { x: x(i), y: plotTop + plotHeight + 18, "text-anchor": "middle" }, name));
      if (label !== year) chart.append(s("text", { x: x(i), y: plotTop + plotHeight + (name ? 33 : 18), "text-anchor": "middle" }, label));
      year = label;
    }

    const columns = [];
    if (isColumns) {
      const thickness = Math.min(24, Math.max(1, band - 2));
      view.series[0].values.forEach((value, i) => {
        if (value === null) return;
        const base = y(Math.max(bottom, Math.min(0, top))), end = y(value), r = Math.min(4, Math.abs(base - end), thickness / 2), d = end <= base ? 1 : -1, x0 = x(i) - thickness / 2, x1 = x(i) + thickness / 2;
        const column = s("path", { d: `M${x0},${base}V${end + d * r}Q${x0},${end} ${x0 + r},${end}H${x1 - r}Q${x1},${end} ${x1},${end + d * r}V${base}Z`, fill: "var(--accent)" });
        if (!view.periods[i].complete) column.classList.add("unfinished");
        columns[i] = column;
        chart.append(column);
      });
    } else {
      for (const line of view.series) {
        const stroke = single ? "var(--accent)" : color(line.slot);
        // Consecutive points form a stretch; a period without data, or one that isn't over yet, ends it.
        const stretch = keep => {
          const paths = [];
          let points = [];
          line.values.forEach((value, i) => {
            if (value !== null && keep(i)) points.push([x(i), y(value)]);
            if ((value === null || !keep(i) || i === count - 1) && points.length) { paths.push(points); points = []; }
          });
          return paths;
        };
        const finished = i => view.periods[i].complete;
        if (single && fromZero) for (const points of stretch(finished)) if (points.length > 1) chart.append(s("path", { class: "area", fill: stroke, d: `M${points[0][0]},${y(0)}L${points.join("L")}L${points[points.length - 1][0]},${y(0)}Z` }));
        for (const points of stretch(i => true)) if (points.length > 1) chart.append(s("path", { class: "line unfinished", stroke, d: `M${points.join("L")}` }));
        for (const points of stretch(finished)) chart.append(points.length > 1 ? s("path", { class: "line", stroke, d: `M${points.join("L")}` }) : s("circle", { class: "dot", r: 4, cx: points[0][0], cy: points[0][1], fill: stroke }));
        if (single && lastIndex >= 0) {
          chart.append(s("circle", { class: "dot", r: 5, cx: x(lastIndex), cy: y(line.values[lastIndex]), fill: stroke }));
          if (lastIndex === count - 1) chart.append(s("text", { class: "strong", x: x(lastIndex) + 9, y: y(line.values[lastIndex]), "dominant-baseline": "central", style: { fontWeight: 600 } }, endText));
        }
      }
    }

    const cross = s("g", { style: { pointerEvents: "none" } });
    let current = -1;
    const show = (i, clientX, clientY) => {
      current = i;
      const period = view.periods[i];
      cross.replaceChildren(...(isColumns ? [] : [s("line", { class: "cross", x1: x(i), x2: x(i), y1: plotTop, y2: plotTop + plotHeight })]),
        ...(isColumns ? [] : view.series.filter(l => l.values[i] !== null).map(l => s("circle", { class: "dot", r: 5, cx: x(i), cy: y(l.values[i]), fill: single ? "var(--accent)" : color(l.slot) }))));
      columns.forEach((column, k) => { column.style.filter = k === i ? "brightness(1.12)" : ""; });
      const rows = view.series.map(l => ({ color: single ? null : color(l.slot), value: exact(l.values[i], visual.unit), name: l.name, order: l.values[i] ?? -Infinity }));
      if (!single) rows.sort((a, b) => b.order - a.order);
      const notes = period.complete ? [] : [{ value: "Not complete:", name: i === count - 1 ? `data until ${dateText(view.last, { day: "numeric", month: "short", year: "numeric" })}` : "the data starts later" }];
      showTooltip(clientX, clientY, periodText(period.start, view.unit), [...rows, ...notes]);
    };
    const hide = () => { cross.replaceChildren(); columns.forEach(column => { column.style.filter = ""; }); hideTooltip(); };
    const zoom = i => {
      if (!view.canZoom || i < 0) return;
      selection.range = [view.periods[i].start, nextPeriod(view.periods[i].start, view.unit) - 1];
      render();
    };
    const nearest = event => {
      const box = chart.getBoundingClientRect(), position = (event.clientX - box.left) * width / box.width - left;
      return Math.max(0, Math.min(count - 1, isColumns || count === 1 ? Math.floor(position / band) : Math.round(position / plotWidth * (count - 1))));
    };
    chart.append(cross, s("rect", {
      x: left - 8, y: 0, width: plotWidth + 16, height: height - 6, fill: "transparent", style: { cursor: view.canZoom ? "zoom-in" : "default" },
      onpointermove: event => show(nearest(event), event.clientX, event.clientY), onpointerleave: hide, onclick: event => zoom(nearest(event)),
    }));
    chart.addEventListener("keydown", event => {
      const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (event.key === "Enter") zoom(current);
      if (event.key === "Escape") hide();
      if (!move) return;
      event.preventDefault();
      const i = Math.max(0, Math.min(count - 1, current < 0 ? (move > 0 ? 0 : count - 1) : current + move)), box = chart.getBoundingClientRect();
      show(i, box.left + x(i) * box.width / width, box.top + 20);
    });
    chart.addEventListener("blur", hide);
    return single ? [chart] : [legend(view.series, visual.by[1].dim, true), chart];
  }

  function drawShare(view, visual, width, key) {
    const parts = view.parts.filter(p => p.value > 0).sort((a, b) => (a.code === null) - (b.code === null) || b.value - a.value);
    const space = width - 2 * (parts.length - 1);
    let edge = 0;
    const blocks = parts.map((part, i) => {
      const size = Math.max(1, part.value / view.whole * space), x = edge;
      edge += size + 2;
      return s("g", tooltipEvents(part.name, () => [{ color: color(part.slot), value: exact(part.value, visual.unit), name: `${percent(part.value / view.whole * 100)} of all` }]),
        s("rect", { x, y: 0, width: size, height: 24, fill: "transparent" }),
        s("rect", { x, y: 8, width: size, height: 8, rx: i === 0 || i === parts.length - 1 ? 4 : 1, fill: color(part.slot) }));
    });
    const rows = parts.map(part => {
      const name = [h("i", { style: { background: color(part.slot) } }), part.name];
      return h("tr", {}, h("td", {}, part.code === null ? h("span", { class: "named" }, name) : h("button", {
        type: "button", class: "named", "data-key": `${key}/${part.code}`, "aria-pressed": String(isPicked(view.dim, part.code)), onclick: () => togglePick(view.dim, part.code),
      }, name)), h("td", {}, format(part.value, visual.unit, true)), h("td", {}, percent(part.value / view.whole * 100)));
    });
    return [s("svg", { viewBox: `0 0 ${width} 24`, height: 24, "aria-hidden": "true" }, blocks), h("table", { class: "parts" }, h("tbody", {}, rows))];
  }

  function drawHeat(view, visual) {
    const values = view.cells.flat().filter(v => v !== null), low = Math.min(...values), high = Math.max(...values);
    const [accent, surface] = ["--accent", "--surface"].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim());
    return [h("div", { class: "scroll" }, h("table", { class: "heat" },
      h("thead", {}, h("tr", {}, h("th", {}), view.columns.map(name => h("th", { scope: "col" }, name)))),
      h("tbody", {}, view.rows.map((name, r) => h("tr", {}, h("th", { scope: "row" }, name), view.cells[r].map((value, c) => {
        if (value === null) return h("td", {}, "");
        const background = mix(accent, surface, high === low ? 0.4 : 0.06 + (value - low) / (high - low) * 0.9);
        return h("td", {
          style: { background, color: contrast(background, "#ffffff") > contrast(background, "#0b0b0b") ? "#ffffff" : "#0b0b0b" },
          ...tooltipEvents(`${name}, ${view.columns[c]}`, () => [{ value: exact(value, visual.unit) }]),
        }, format(value, visual.unit, true));
      })))),
    ))];
  }

  // The numbers of any view as rows and columns, for "Show as table" and for the table visual.
  function gridOf(view, visual) {
    const names = visual.measures.map(m => measureLabel(data, m)), unit = visual.unit;
    if (view.kind === "time") {
      const heads = view.series.map(l => l.name ?? names[0]);
      return { head: [view.unit.charAt(0).toUpperCase() + view.unit.slice(1), ...heads], rows: view.periods.map((p, i) => ({ name: periodText(p.start, view.unit) + (p.complete ? "" : " (not complete)"), key: p.start, values: view.series.map(l => l.values[i]) })) };
    }
    if (view.kind === "groups" || view.kind === "stacked") {
      const label = data.dims[view.dim].label, rows = view.groups.map(g => ({ name: g.name, code: g.code, faded: g.faded, values: [g.value, ...(g.parts || [])] }));
      if (view.other) rows.push({ name: `${view.other.count} more`, values: [view.other.value] });
      const total = view.whole === null ? null : { name: "Total", values: [view.whole] };
      return { head: [label, names[0], ...(view.series || []).map(x => x.name)], rows, total, dim: view.dim };
    }
    if (view.kind === "share") return { head: [data.dims[view.dim].label, names[0], "Share"], dim: view.dim, rows: view.parts.map(p => ({ name: p.name, code: p.code, values: [p.value, p.value / view.whole], units: [unit, "%"] })), total: { name: "Total", values: [view.whole] } };
    if (view.kind === "heat") return { head: ["", ...view.columns], rows: view.rows.map((name, r) => ({ name, values: view.cells[r] })) };
    const isTime = view.unit !== null;
    return {
      head: [isTime ? view.unit.charAt(0).toUpperCase() + view.unit.slice(1) : data.dims[view.dim].label, ...names], dim: isTime ? undefined : view.dim, hidden: view.hidden,
      rows: view.groups.map(g => ({ name: isTime ? periodText(g.code, view.unit) : g.name, key: g.code, code: isTime ? null : g.code, faded: g.faded, values: g.values })),
      total: { name: "All", values: view.totals },
    };
  }

  function drawGrid(view, visual, _width, key) {
    const grid = gridOf(view, visual), sort = state.sorts.get(key);
    const rows = [...grid.rows];
    if (sort) rows.sort((a, b) => {
      const [p, q] = sort.column === 0 ? [a.key ?? a.name, b.key ?? b.name] : [a.values[sort.column - 1] ?? -Infinity, b.values[sort.column - 1] ?? -Infinity];
      return (typeof p === "string" ? p.localeCompare(q) : p - q) * sort.direction;
    });
    const cells = row => grid.head.slice(1).map((_head, i) => h("td", {}, row.values[i] === undefined ? "" : exact(row.values[i], row.units ? row.units[i] : visual.unit)));
    return [h("div", { class: "scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, grid.head.map((name, column) => h("th", { scope: "col", "aria-sort": sort?.column === column ? (sort.direction > 0 ? "ascending" : "descending") : null }, h("button", {
        type: "button", onclick: () => {
          state.sorts.set(key, { column, direction: sort?.column === column ? -sort.direction : column ? -1 : 1 });
          render();
        },
      }, name + (sort?.column === column ? (sort.direction > 0 ? " ↑" : " ↓") : "")))))),
      h("tbody", {}, rows.map(row => h("tr", { class: row.faded ? "faded" : "" },
        h("td", {}, grid.dim !== undefined && row.code !== null && row.code !== undefined ? h("button", { type: "button", "data-key": `${key}/${row.code}`, "aria-pressed": String(isPicked(grid.dim, row.code)), onclick: () => togglePick(grid.dim, row.code) }, row.name) : row.name), cells(row))),
        grid.total ? h("tr", { class: "sum" }, h("td", {}, grid.total.name), cells(grid.total)) : null),
    ))];
  }

  function isEmpty(view) {
    if (view.kind === "time") return !view.series.length || !view.series.some(l => l.values.some(v => v !== null));
    if (view.kind === "share") return !view.whole;
    if (view.kind === "heat") return !view.rows.length;
    return !view.groups.length;
  }

  function drawVisual(visual, key, width) {
    const view = viewOf(data, visual, selection), asTable = visual.type === "table" || state.tables.has(key);
    if (isEmpty(view)) return { view, content: [h("p", { class: "empty" }, "No data for this selection.")] };
    const draw = asTable ? drawGrid : { time: drawTime, groups: drawGroups, stacked: drawGroups, share: drawShare, heat: drawHeat }[view.kind];
    return { view, content: draw(view, visual, width, key) };
  }

  function drawCard(visual, width) {
    const view = viewOf(data, visual, selection), change = view.change;
    const parts = [h("p", { class: "label" }, titleOf(data, visual)), h("p", { class: "value", title: exact(view.value, visual.unit) }, format(view.value, visual.unit, true))];
    if (change) {
      const difference = change.value - change.valueBefore, arrow = difference > 0 ? "▲ " : difference < 0 ? "▼ " : "";
      // From 28% to 27% is one point less, not 3.6% less.
      const size = visual.unit === "%" ? `${(Math.abs(difference) * 100).toLocaleString(undefined, { maximumFractionDigits: 1 })} points`
        : change.percent === null ? format(Math.abs(difference), visual.unit, true) : percent(Math.abs(change.percent));
      const short = { day: "numeric", month: "short" };
      const when = view.unit === "week" ? `week of ${dateText(change.start, short)} vs ${dateText(change.startBefore, short)}`
        : `${periodText(change.start, view.unit)} vs ${periodText(change.startBefore, view.unit)}`;
      parts.push(h("p", { class: "change" }, h("b", {}, arrow + size), ` ${when}`));
    }
    const points = view.values.map((value, i) => [i, value]).filter(([i, value]) => value !== null && view.periods[i].complete).slice(-24);
    if (points.length >= 3) {
      const low = Math.min(...points.map(p => p[1])), high = Math.max(...points.map(p => p[1])), height = 34;
      const x = n => 5 + n * (width - 10) / (points.length - 1), y = value => high === low ? height / 2 : 5 + (high - value) / (high - low) * (height - 10);
      const [n, value] = [points.length - 1, points[points.length - 1][1]];
      parts.push(s("svg", { viewBox: `0 0 ${width} ${height}`, height, "aria-hidden": "true" },
        s("path", { class: "line", stroke: "var(--rest)", d: `M${points.map(([, v], k) => `${x(k)},${y(v)}`).join("L")}` }), s("circle", { class: "dot", r: 4, cx: x(n), cy: y(value), fill: "var(--accent)" })));
    }
    return parts;
  }

  // ---------------------------------------------------------------- filters

  function closeMenu() { state.menu = null; state.search = ""; }
  addEventListener("pointerdown", event => { if (state.menu !== null && !event.target.closest(".choice")) { closeMenu(); renderFilters(); } });
  addEventListener("keydown", event => { if (event.key === "Escape" && state.menu !== null) { const name = state.menu; closeMenu(); renderFilters(); page(`[data-menu="${name}"]`)?.focus(); } });

  function choice(name, label, isOn, contents) {
    const open = state.menu === name;
    return h("div", { class: "choice" }, h("button", {
      type: "button", class: `button${isOn ? " on" : ""}`, "aria-expanded": String(open), "data-menu": name,
      onclick: () => { state.menu = open ? null : name; state.search = ""; renderFilters(); page(".menu input, .menu .row")?.focus(); },
    }, label), open ? h("div", { class: "menu" }, contents()) : null);
  }

  function dateChoice() {
    const [first, last] = data.days, year = periodStart(last, "year"), full = { day: "numeric", month: "short", year: "numeric" };
    const presets = [
      ["All dates", null], ["Last 7 days", [last - 6, last]], ["Last 30 days", [last - 29, last]], ["Last 90 days", [last - 89, last]],
      ["Last 12 months", [nextPeriod(periodStart(last, "month"), "month") - 365, last]], [String(new Date(last * DAY).getUTCFullYear()), [year, last]],
      [String(new Date(last * DAY).getUTCFullYear() - 1), [periodStart(year - 1, "year"), year - 1]],
    ].filter(([, range], i) => i === 0 || (range[0] >= first - 366 && range[1] >= first && last - first > range[1] - range[0]));
    const same = range => JSON.stringify(range) === JSON.stringify(selection.range);
    const choose = range => { selection.range = range; closeMenu(); render(); };
    const iso = day => new Date(day * DAY).toISOString().slice(0, 10), parse = text => Date.parse(`${text}T00:00:00Z`) / DAY;
    const range = selection.range, text = range ? presets.find(([, r]) => same(r))?.[0] ?? `${dateText(Math.max(first, range[0]), full)} – ${dateText(Math.min(last, range[1]), full)}` : "All dates";
    return choice("date", [`${data.dims[data.date].label}: `, h("b", {}, text)], Boolean(range), () => {
      const from = h("input", { type: "date", value: iso(range ? range[0] : first), "aria-label": "From" }), to = h("input", { type: "date", value: iso(range ? range[1] : last), "aria-label": "To" });
      const apply = () => { const days = [parse(from.value), parse(to.value)]; if (days.every(Number.isFinite) && days[0] <= days[1]) { selection.range = days; render(); } };
      from.addEventListener("change", apply);
      to.addEventListener("change", apply);
      return [...presets.map(([name, r]) => h("button", { type: "button", class: "row", "aria-current": String(same(r)), onclick: () => choose(r) }, name)), h("div", { class: "custom" }, h("label", {}, "From", from), h("label", {}, "To", to))];
    });
  }

  function categoryChoice(index) {
    const dim = data.dims[index], picked = selection.picks.get(index) || new Set();
    const text = !picked.size ? "All" : picked.size === 1 ? dim.values[[...picked][0]] : `${picked.size} selected`;
    return choice(`d${index}`, [`${dim.label}: `, h("b", {}, text)], picked.size > 0, () => {
      const sizes = addUp(data, matchingLines(data, selection, index), { kind: "rows" }, i => dim.codes[i]);
      const list = h("div", { class: "list" });
      const fill = () => list.replaceChildren(...dim.values.map((name, code) => [name, code]).filter(([name]) => name.toLowerCase().includes(state.search.toLowerCase())).slice(0, 300)
        .map(([name, code]) => h("label", {}, h("input", { type: "checkbox", checked: picked.has(code), onchange: () => togglePick(index, code) }), h("span", {}, name), h("small", {}, (sizes.get(code) ?? 0).toLocaleString()))));
      fill();
      return [
        dim.values.length > 8 ? h("input", { type: "search", placeholder: "Search", "aria-label": `Search ${dim.label}`, value: state.search, oninput: event => { state.search = event.target.value; fill(); } }) : null,
        list, picked.size ? h("button", { type: "button", class: "row", onclick: () => { selection.picks.delete(index); render(); } }, "Clear") : null,
      ];
    });
  }

  function renderFilters() {
    const active = selection.picks.size > 0 || selection.range !== null;
    const rows = matchingLines(data, selection), shown = data.counts ? rows.reduce((sum, i) => sum + data.counts[i], 0) : rows.length;
    const chips = [...selection.picks].filter(([dim]) => !data.filters.includes(dim)).map(([dim, codes]) => h("button", {
      type: "button", class: "button chip on", "aria-label": `Remove filter ${data.dims[dim].label}`, onclick: () => { selection.picks.delete(dim); render(); },
    }, `${data.dims[dim].label}: `, h("b", {}, codes.size === 1 ? data.dims[dim].values[[...codes][0]] : `${codes.size} selected`), " ", sign("close")));
    page(".filters").replaceChildren(...[
      data.date === null ? null : dateChoice(), ...data.filters.map(categoryChoice), ...chips,
      active ? h("button", { type: "button", class: "button", onclick: () => { selection.range = null; selection.picks.clear(); render(); } }, "Reset filters") : null,
      h("span", { class: "count" }, active ? `${shown.toLocaleString()} of ${data.rowCount.toLocaleString()} rows` : `${data.rowCount.toLocaleString()} rows`),
    ].filter(Boolean));
  }

  // ---------------------------------------------------------------- the page

  const usualSize = visual => ({ line: "wide", columns: "wide", stacked: "half", heatmap: "half", table: "wide" })[visual.type] ?? "narrow";
  const SIZES = ["narrow", "half", "wide", "full"], SPANS = { narrow: 4, half: 6, wide: 8, full: 12 };

  // The page has twelve columns. Tiles nobody gave a size are widened where a row would have a gap.
  function spansOf(visuals) {
    const spans = visuals.map(v => SPANS[v.size || usualSize(v)]);
    let row = [];
    const fill = () => {
      const free = 12 - row.reduce((sum, i) => sum + spans[i], 0), flexible = row.filter(i => !visuals[i].size);
      if (free > 0 && flexible.length) {
        if (row.length === 1) spans[row[0]] = spans[row[0]] === 4 ? 6 : 12;
        else flexible.forEach((i, n) => { spans[i] += Math.floor(free / flexible.length) + (n < free % flexible.length ? 1 : 0); });
      }
      row = [];
    };
    visuals.forEach((_visual, i) => {
      if (row.reduce((sum, k) => sum + spans[k], 0) + spans[i] > 12) fill();
      row.push(i);
    });
    fill();
    return spans;
  }

  function move(from, to) {
    data.visuals.splice(to, 0, ...data.visuals.splice(from, 1));
    state.tables.clear();
    state.sorts.clear();
    render();
  }

  // Cards and charts are two separate rows, so "left" means the previous one of the same kind.
  function neighbor(index, step) {
    const isCard = data.visuals[index].type === "card";
    for (let i = index + step; i >= 0 && i < data.visuals.length; i += step) if ((data.visuals[i].type === "card") === isCard) return i;
    return -1;
  }

  function editTools(visual, index) {
    const tool = (label, sign, action, off) => h("button", { type: "button", class: "icon", title: label, "aria-label": `${label}: ${titleOf(data, visual)}`, disabled: off, onclick: action }, sign);
    const size = visual.size || usualSize(visual);
    return [
      tool("Move back", sign("left"), () => move(index, neighbor(index, -1)), neighbor(index, -1) < 0),
      tool("Move forward", sign("right"), () => move(index, neighbor(index, 1)), neighbor(index, 1) < 0),
      visual.type === "card" ? null : tool(`Change the width (now ${size})`, sign("width"), () => { visual.size = SIZES[(SIZES.indexOf(size) + 1) % SIZES.length]; render(); }),
      tool("Edit", sign("edit"), () => openEditor(index)),
      tool("Remove", sign("close"), () => { data.visuals.splice(index, 1); render(); }),
    ];
  }

  function dragging(index) {
    if (!state.editing) return {};
    return {
      draggable: "true",
      ondragstart: event => { event.dataTransfer.setData("text/plain", String(index)); event.dataTransfer.effectAllowed = "move"; },
      ondragover: event => { event.preventDefault(); event.currentTarget.classList.add("over"); },
      ondragleave: event => event.currentTarget.classList.remove("over"),
      ondrop: event => {
        event.preventDefault();
        event.currentTarget.classList.remove("over");
        const from = Number(event.dataTransfer.getData("text/plain"));
        if (Number.isInteger(from) && data.visuals[from] && (data.visuals[from].type === "card") === (data.visuals[index].type === "card")) move(from, index);
      },
    };
  }

  function renderVisuals() {
    const cards = [], charts = [];
    data.visuals.forEach((visual, index) => {
      const key = `v${index}`, tools = h("div", { class: "tools" });
      if (visual.type === "card") {
        cards.push([visual, h("div", { class: "tile card", ...dragging(index) }, state.editing ? tools : null, h("div", { class: "body" }))]);
      } else {
        const asTable = state.tables.has(key);
        if (visual.type !== "table") tools.append(h("button", {
          type: "button", class: "icon", "data-key": `${key}/table`, title: asTable ? "Show as chart" : "Show as table", "aria-label": `${asTable ? "Show as chart" : "Show as table"}: ${titleOf(data, visual)}`,
          onclick: () => { asTable ? state.tables.delete(key) : state.tables.add(key); render(); },
        }, sign(asTable ? "chart" : "table")));
        const tile = h("figure", { class: "tile", ...dragging(index) }, h("div", { class: "head" }, h("div", {}, h("h2", {}), h("p", { class: "note" })), tools), h("div", { class: "body" }));
        charts.push([visual, tile, key]);
      }
      if (state.editing) tools.append(...editTools(visual, index).filter(Boolean));
    });
    const spans = spansOf(charts.map(([visual]) => visual));
    charts.forEach(([, tile], i) => { tile.style.setProperty("--span", spans[i]); tile.classList.toggle("large", spans[i] > 6); });
    const add = kind => state.editing ? [h("button", { type: "button", class: "add", onclick: () => openEditor(null, kind) }, sign("plus"), kind === "card" ? " Add a key figure" : " Add a chart or table")] : [];
    page(".cards").replaceChildren(...cards.map(([, tile]) => tile), ...add("card"));
    page(".visuals").replaceChildren(...charts.map(([, tile]) => tile), ...add("chart"));
    // The tiles have to be on the page before their width is known.
    for (const [visual, tile] of cards) tile.querySelector(".body").replaceChildren(...drawCard(visual, tile.querySelector(".body").clientWidth));
    for (const [visual, tile, key] of charts) {
      const body = tile.querySelector(".body"), { view, content } = drawVisual(visual, key, body.clientWidth);
      body.replaceChildren(...content);
      tile.querySelector("h2").textContent = titleOf(data, visual, view.unit);
      const notes = [];
      if (view.kind === "time" && view.unit !== visual.by[0].unit) notes.push(`shown by ${view.unit}`);
      if (view.other) notes.push(`${view.other.count} more not shown${isAdditive(visual.measures[0]) ? `, ${format(view.other.value, visual.unit, true)} together` : ""}`);
      if (view.hidden) notes.push(`${view.hidden} more not shown`);
      if (view.kind === "time" && view.canZoom && !state.editing) notes.push(`click a ${view.unit} to zoom in`);
      tile.querySelector(".note").textContent = notes.join(", ");
    }
  }

  function render() {
    const key = document.activeElement?.dataset?.key;
    hideTooltip();
    document.body.classList.toggle("editing", state.editing);
    renderHeader();
    renderFilters();
    renderVisuals();
    if (key) document.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
  }

  const isDark = () => (document.documentElement.dataset.theme ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
  function applyColor() {
    const style = document.documentElement.style;
    if (!data.color) { style.removeProperty("--accent"); style.removeProperty("--on-accent"); return; }
    const accent = readable(data.color, isDark() ? "#191919" : "#ffffff");
    style.setProperty("--accent", accent);
    style.setProperty("--on-accent", contrast(accent, "#ffffff") >= 3 ? "#ffffff" : "#0b0b0b");
  }

  function renderHeader() {
    page("h1").textContent = data.title;
    document.title = data.title;
    page(".source").textContent = `${data.source}, ${dateText(Date.parse(`${data.built}T00:00:00Z`) / DAY, { day: "numeric", month: "long", year: "numeric" })}`;
    const logo = page(".logo");
    logo.hidden = !data.logo;
    if (data.logo) logo.src = data.logo;
    applyColor();
    const button = (label, action, kind = "") => h("button", { type: "button", class: `button ${kind}`, onclick: action }, label);
    page(".top").hidden = Boolean(host?.bar);
    const saving = framed ? [button("Copy layout", copyLayout, "main")] : [button("Save dashboard", saveDashboard, "main"), button("Save layout", saveLayout)];
    page(".actions").replaceChildren(...[
      ...(state.editing ? saving : []),
      data.locked ? null : button(state.editing ? "Done" : "Edit dashboard", () => { state.editing = !state.editing; render(); }),
      host ? null : button(isDark() ? "Light" : "Dark", () => { document.documentElement.dataset.theme = isDark() ? "light" : "dark"; render(); }),
      framed && !host ? null : button("Print or PDF", () => print()),
    ].filter(Boolean));
    let settings = page(".settings");
    if (state.editing && !settings) page(".top").after(settings = editSettings());
    if (!state.editing && settings) settings.remove();
  }

  // ---------------------------------------------------------------- building your own

  function editSettings() {
    const slow = { timer: 0 }, problem = h("p", { role: "status" });
    const how = host ? "\"Save\" keeps your changes for everyone who opens this dashboard."
      : framed ? "\"Copy layout\" copies your changes as text. Paste it into the chat to get the dashboard built with them."
      : "\"Save dashboard\" downloads this page with your changes. \"Save layout\" downloads them as a small file, to build the same dashboard again from new data.";
    const title = h("input", { type: "text", value: data.title, "aria-label": "Title", oninput: event => { data.title = event.target.value; renderHeader(); } });
    const color = h("input", { type: "color", value: data.color || "#257de0", "aria-label": "Color", oninput: event => { data.color = event.target.value; clearTimeout(slow.timer); slow.timer = setTimeout(render, 60); } });
    const logo = h("input", { type: "file", accept: "image/png,image/jpeg,image/gif,image/webp,image/svg+xml", "aria-label": "Logo", onchange: event => {
      const file = event.target.files[0];
      if (!file) return;
      problem.textContent = file.size > 500000 ? "This picture is too big for a logo. Use one under 500 KB." : "";
      if (file.size > 500000) return;
      const reader = new FileReader();
      reader.onload = () => setLogo(reader.result);
      reader.readAsDataURL(file);
    } });
    const setLogo = picture => { data.logo = picture; pick.textContent = picture ? "Change the logo" : "Choose a logo"; none.hidden = !picture; renderHeader(); };
    const pick = h("button", { type: "button", class: "button", onclick: () => logo.click() }, data.logo ? "Change the logo" : "Choose a logo");
    const none = h("button", { type: "button", class: "button", hidden: !data.logo, onclick: () => setLogo(null) }, "Remove the logo");
    const choices = data.dims.map((dim, i) => [dim, i]).filter(([dim]) => dim.type === "category" && dim.values.length > 1);
    const filters = h("div", { class: "choice" });
    const showFilters = open => filters.replaceChildren(h("button", { type: "button", class: "button", "aria-expanded": String(open), onclick: () => showFilters(!open) }, "Choose filters"),
      open ? h("div", { class: "menu" }, h("div", { class: "list" }, choices.map(([dim, i]) => h("label", {}, h("input", { type: "checkbox", checked: data.filters.includes(i), onchange: event => {
        data.filters = event.target.checked ? [...data.filters, i] : data.filters.filter(d => d !== i);
        if (!event.target.checked) selection.picks.delete(i);
        render();
      } }), h("span", {}, dim.label))))) : "");
    showFilters(false);
    addEventListener("pointerdown", event => { if (filters.isConnected && !filters.contains(event.target)) showFilters(false); });
    return h("section", { class: "settings", "aria-label": "Dashboard settings" },
      h("label", {}, "Title", title), h("label", {}, "Color", color), h("span", { class: "logos" }, pick, none), filters,
      problem, h("p", {}, `Drag the tiles to rearrange them. ${how}`));
  }

  async function copyLayout() {
    const text = layoutText(data), settings = page(".settings");
    settings.querySelector(".copied")?.remove();
    const done = await navigator.clipboard.writeText(text).then(() => true, () => false);
    // A viewer may refuse the clipboard. Then the text is shown, selected, to copy by hand.
    const box = done ? h("p", { class: "copied", role: "status" }, "Copied.") : h("textarea", { class: "copied", readonly: true, rows: 8, "aria-label": "The layout" }, text);
    settings.append(box);
    if (!done) box.select();
  }

  function download(name, text, type) {
    const link = h("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  function savedPage() {
    const kept = { ...data, dims: data.dims.map(({ span: _span, ...dim }) => dim) };
    const copy = pristine.cloneNode(true);
    copy.querySelector("#data").textContent = JSON.stringify(kept).replaceAll("<", "\\u003c");
    copy.querySelector("title").textContent = data.title;
    return `<!doctype html>\n${copy.outerHTML}\n`;
  }
  const saveDashboard = () => download("dashboard.html", savedPage(), "text/html");
  const saveLayout = () => download("pandex-dashboard.txt", layoutText(data), "text/plain");

  function options(entries, selected) {
    return entries.map(([value, label]) => h("option", { value, selected: String(value) === String(selected) }, label));
  }

  const KINDS = [["rows", "Number of rows"], ["total", "Total of"], ["average", "Average of"], ["lowest", "Lowest"], ["highest", "Highest"], ["different", "Number of different"]];
  const TYPE_NAMES = { card: "Key figure", line: "Line", columns: "Columns", bars: "Bars", stacked: "Stacked bars", share: "Share of the whole", heatmap: "Heatmap", table: "Table" };

  function openEditor(index, kind = "chart") {
    const dialog = page(".editor"), isNew = index === null;
    const close = () => { dialog.close(); dialog.replaceChildren(); };
    const category = data.dims.findIndex(d => d.type === "category" && d.values.length > 1), usual = data.amounts.length ? { kind: data.amounts[0].usual, amount: 0 } : { kind: "rows" };
    const firstBy = category >= 0 ? [{ dim: category }] : data.date !== null ? [{ dim: data.date, unit: data.unit }] : [];
    const draft = structuredClone(isNew ? { type: kind === "card" ? "card" : null, title: null, measures: [usual], by: kind === "card" ? [] : firstBy, top: null, unit: null, size: null } : data.visuals[index]);

    // One measure: what is calculated, and from which column.
    function measureFields(measure, change) {
      const columns = measure.kind === "different" ? data.dims.map((d, i) => [i, d.label]) : data.amounts.map((a, i) => [i, a.label]);
      const make = (kindOf, column) => kindOf === "rows" ? { kind: kindOf } : kindOf === "different" ? { kind: kindOf, dim: column } : { kind: kindOf, amount: column };
      const possible = KINDS.filter(([k]) => k === "rows" || (k === "different" ? data.dims.length : data.amounts.length));
      return h("div", { class: "pair" },
        h("select", { "aria-label": "What to calculate", onchange: event => { const k = event.target.value, sameList = (k === "different") === (measure.kind === "different") && measure.kind !== "rows"; change(make(k, sameList ? measure.dim ?? measure.amount : 0)); } }, options(possible, measure.kind)),
        measure.kind === "rows" ? null : h("select", { "aria-label": "Column", onchange: event => change(make(measure.kind, Number(event.target.value))) }, options(columns, measure.dim ?? measure.amount)));
    }

    function draw() {
      const dims = data.dims.map((d, i) => [d, i]), text = event => event.target.value.trim() || null;
      const types = possibleTypes(data, draft.measures, draft.by);
      if (!types.includes(draft.type)) draft.type = types[0];
      if (draft.type !== "table") draft.measures.length = 1;
      const only = draft.measures[0], main = only.kind === "ratio" ? only.top : only, below = only.kind === "ratio" ? only.bottom : null;
      const byValue = d => d ? `${d.dim}/${d.unit || ""}` : "";
      const byOf = value => { const [dim, unit] = value.split("/"); return value ? { dim: Number(dim), ...(unit ? { unit } : {}) } : null; };
      const firstChoices = [["", "Nothing, one number"], ...dims.flatMap(([d, i]) => d.type === "date" ? UNITS.slice(UNITS.indexOf(data.step)).map(unit => [`${i}/${unit}`, `${d.label}: ${unit}`]) : d.values.length > 1 ? [[`${i}/`, d.label]] : [])];
      const secondChoices = [["", "Nothing"], ...dims.filter(([d, i]) => d.type === "category" && d.values.length > 1 && i !== draft.by[0]?.dim).map(([d, i]) => [`${i}/`, d.label])];
      const field = (label, ...content) => h("div", { class: "field" }, h("span", {}, label), content);
      const redraw = change => value => { change(value); draw(); };

      const preview = h("div", { class: "preview" }, h("div", { class: `tile${draft.type === "card" ? " card" : ""}` }, h("div", { class: "head" }, h("h2", {})), h("div", { class: "body" })));
      dialog.replaceChildren(h("form", { class: "form", method: "dialog", onsubmit: event => event.preventDefault() },
        h("div", { class: "fields" },
          h("h2", {}, isNew ? "Add a visual" : "Edit this visual"),
          field(draft.type === "table" ? "Columns" : "What to show", draft.type === "table"
            ? [...draft.measures.map((m, i) => h("div", { class: "pair" }, measureFields(m, redraw(value => { draft.measures[i] = value; })), draft.measures.length > 1 ? h("button", { type: "button", class: "icon", "aria-label": "Remove this column", onclick: redraw(() => draft.measures.splice(i, 1)) }, sign("close")) : null)),
              draft.measures.length < 6 ? h("button", { type: "button", class: "button", onclick: redraw(() => draft.measures.push({ kind: "rows" })) }, sign("plus"), " Add a column") : null]
            : measureFields(main, redraw(value => { draft.measures[0] = below ? { kind: "ratio", top: value, bottom: below } : value; }))),
          draft.type === "table" ? null : field("Divided by", below ? [measureFields(below, redraw(value => { draft.measures[0].bottom = value; })), h("button", { type: "button", class: "button", onclick: redraw(() => { draft.measures[0] = main; draft.unit = draft.unit === "%" ? null : draft.unit; }) }, "Don't divide")]
            : h("button", { type: "button", class: "button", onclick: redraw(() => { draft.measures[0] = { kind: "ratio", top: main, bottom: { kind: "rows" } }; }) }, "Divide by something, for a rate or share")),
          field("For each", h("select", { "aria-label": "For each", onchange: event => { const by = byOf(event.target.value); draft.by = by ? [by, ...draft.by.slice(1).filter(d => d.dim !== by.dim)] : []; draw(); } }, options(firstChoices, byValue(draft.by[0])))),
          draft.by.length && draft.type !== "table" ? field("Split by", h("select", { "aria-label": "Split by", onchange: event => { const by = byOf(event.target.value); draft.by = by ? [draft.by[0], by] : [draft.by[0]]; draw(); } }, options(secondChoices, byValue(draft.by[1])))) : null,
          types.length > 1 ? field("Shown as", h("select", { "aria-label": "Shown as", onchange: event => { draft.type = event.target.value; draw(); } }, options(types.map(t => [t, TYPE_NAMES[t]]), draft.type))) : null,
          ["bars", "stacked", "table"].includes(draft.type) && data.dims[draft.by[0].dim].type === "category" ? field("How many at most", h("input", { type: "number", min: 1, max: 500, placeholder: "10", value: draft.top, onchange: event => { draft.top = Math.max(1, Math.round(Number(event.target.value))) || null; draw(); } })) : null,
          field("Unit, such as € or kg (% for shares)", h("input", { type: "text", maxlength: 6, value: draft.unit, onchange: event => { draft.unit = text(event)?.replace(/\s/g, "") ?? null; draw(); } })),
          field("Title", h("input", { type: "text", value: draft.title, placeholder: titleOf(data, { ...draft, title: null }), onchange: event => { draft.title = text(event); draw(); } })),
          h("div", { class: "ends" }, h("button", { type: "button", class: "button main", onclick: () => { isNew ? data.visuals.push(draft) : data.visuals.splice(index, 1, draft); close(); render(); } }, isNew ? "Add" : "Apply"), h("button", { type: "button", class: "button", onclick: close }, "Cancel"))),
        preview));
      const body = preview.querySelector(".body");
      if (draft.type === "card") {
        preview.querySelector(".head").remove();
        body.replaceChildren(...drawCard(draft, body.clientWidth));
      } else {
        const { view, content } = drawVisual(draft, "preview", body.clientWidth);
        body.replaceChildren(...content);
        preview.querySelector("h2").textContent = titleOf(data, draft, view.unit);
      }
    }
    dialog.showModal();
    draw();
  }

  // ---------------------------------------------------------------- start

  if (!framed) page("footer").textContent = `Made with PandexAI from ${data.rowCount.toLocaleString()} rows of ${data.source}. Everything is in this file: it works without internet and sends nothing anywhere.`;
  render();
  let width = innerWidth;
  addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; render(); } });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
})();
