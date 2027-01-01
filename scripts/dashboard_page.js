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

// The same period a year before. For weeks that is 52 weeks earlier, so that Mondays stay Mondays.
function yearEarlier(day, unit = "day") {
  if (unit === "week") return day - 364;
  const date = new Date(day * DAY), year = date.getUTCFullYear() - 1, month = date.getUTCMonth();
  return Date.UTC(year, month, Math.min(date.getUTCDate(), new Date(Date.UTC(year, month + 1, 0)).getUTCDate())) / DAY;
}

// The first and last period are often cut off: an export made on the 6th, or a chosen range.
// Six days next to a whole month would look like a collapse.
function isComplete(start, unit, first, last, usualGap) {
  const end = nextPeriod(start, unit), slack = Math.max(usualGap, (end - start) * 0.1);
  return first - start <= slack && end - 1 - last <= slack;
}

// ---------------------------------------------------------------- adding up

function lineCount(data) {
  return data.counts ? data.counts.length : data.tables ? data.tables.reduce((sum, t) => sum + t.lines, 0) : data.rowCount;
}

// With linked tables the rows of each one follow the other. Every number is counted in the rows of its
// own table. null as a code means that a table doesn't know this column.
const OWNERS = new WeakMap();
function ownerOf(data) {
  if (!data.tables) return null;
  if (!OWNERS.has(data)) {
    const owner = new Uint8Array(lineCount(data));
    let at = 0;
    data.tables.forEach((table, i) => { owner.fill(i, at, at + table.lines); at += table.lines; });
    OWNERS.set(data, owner);
  }
  return OWNERS.get(data);
}
function tablesOf(measure) {
  const parts = PARTS_OF[measure.kind];
  return parts ? [...new Set(parts.flatMap(part => tablesOf(measure[part])))].sort() : measure.table === undefined ? [] : [measure.table];
}
const tablesIn = visual => [...new Set([...visual.measures, ...(visual.against ? [visual.against] : [])].flatMap(tablesOf))].sort();
// The rows that belong to a number, to see how much there is of something.
const rowsLike = measure => { const [table] = tablesOf(measure); return table === undefined ? { kind: "rows" } : { kind: "rows", table }; };
const gapOf = (data, measure) => { const [table] = tablesOf(measure); return table === undefined || !data.tables ? data.usualGap : data.tables[table].usualGap; };

// A selection is {range: [first day, last day] or null, picks: Map of dimension -> Set of codes}.
function matchingLines(data, selection, exceptDim = -1) {
  const tests = [...selection.picks].filter(([dim, codes]) => dim !== exceptDim && codes.size)
    .map(([dim, codes]) => [data.dims[dim].codes, codes]);
  const days = selection.range && data.dims[data.date].codes, owner = ownerOf(data);
  const lines = [];
  for (let i = 0, count = lineCount(data); i < count; i++) {
    if (days && (days[i] === null ? !owner || data.tables[owner[i]].dated : days[i] < selection.range[0] || days[i] > selection.range[1])) continue;
    // A table that isn't linked to a filter stays as it is.
    if (tests.every(([codes, wanted]) => wanted.has(codes[i]) || owner && codes[i] === null)) lines.push(i);
  }
  return lines;
}

// A ratio, a sum, a difference and a product are put together from two others.
const PARTS_OF = { ratio: ["top", "bottom"], plus: ["a", "b"], minus: ["a", "b"], times: ["a", "b"] };

function emptySum(measure) {
  const parts = PARTS_OF[measure.kind];
  if (parts) return Object.fromEntries(parts.map(part => [part, emptySum(measure[part])]));
  if (measure.kind === "different") return { seen: new Set() };
  return { count: 0, total: 0, low: Infinity, high: -Infinity };
}

function addLine(sum, measure, data, i, owner) {
  const parts = PARTS_OF[measure.kind];
  if (parts) {
    for (const part of parts) addLine(sum[part], measure[part], data, i, owner);
  } else if (measure.kind === "number" || owner && owner[i] !== measure.table) {
    return;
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
  if (measure.kind === "number") return measure.value;
  if (PARTS_OF[measure.kind]) {
    const a = resultOf(sum.a, measure.a), b = resultOf(sum.b, measure.b);
    if (measure.kind === "times") return a === null || b === null ? null : a * b;
    // Where there is nothing to take away, the rest stays as it is.
    return a === null && b === null ? null : measure.kind === "plus" ? (a ?? 0) + (b ?? 0) : (a ?? 0) - (b ?? 0);
  }
  if (measure.kind === "rows") return measure.table === undefined || sum.count ? sum.count : null;
  if (measure.kind === "different") return measure.table === undefined || sum.seen.size ? sum.seen.size : null;
  if (!sum.count) return null;
  return { total: sum.total, average: sum.total / sum.count, lowest: sum.low, highest: sum.high }[measure.kind];
}

function addUp(data, lines, measure, keyOf = () => 0) {
  const sums = new Map(), owner = ownerOf(data);
  for (const i of lines) {
    const key = keyOf(i);
    if (key === null || key === undefined) continue;
    let sum = sums.get(key);
    if (!sum) sums.set(key, sum = emptySum(measure));
    addLine(sum, measure, data, i, owner);
  }
  const results = new Map();
  for (const [key, sum] of sums) {
    const value = resultOf(sum, measure);
    if (value !== null) results.set(key, value);
  }
  return results;
}

// Whether the results of the parts add up to the result of the whole.
function isAdditive(measure) {
  if (measure.kind === "plus" || measure.kind === "minus") return isAdditive(measure.a) && isAdditive(measure.b);
  if (measure.kind === "times") return measure.b.kind === "number" && isAdditive(measure.a) || measure.a.kind === "number" && isAdditive(measure.b);
  if (measure.kind === "ratio") return measure.bottom.kind === "number" && isAdditive(measure.top);
  return measure.kind === "total" || measure.kind === "rows";
}
const emptyValue = measure => isAdditive(measure) || measure.kind === "different" ? 0 : null;

// ---------------------------------------------------------------- how it will go on
//
// The same as in forecaster.py: the level and the direction of the newest periods, damped with every step,
// and the usual course of a year or week if the past clearly has one.

const SEASON = { day: 7, week: 52, month: 12, quarter: 4, year: 1 }, USUAL_STEPS = { day: 14, week: 8, month: 3, quarter: 2, year: 1 }, FEWEST = 6, LONGEST = 400;
const addAll = numbers => numbers.reduce((sum, n) => sum + n, 0);

function slowPart(values, season) {
  const n = values.length, half = Math.floor(season / 2);
  if (n < 3 * season) {
    const slope = addAll(values.slice(season).map((v, i) => v - values[i])) / ((n - season) * season), from = n - Math.floor(n / season) * season;
    const start = addAll(values.slice(from).map((v, i) => v - slope * (from + i))) / (n - from);
    return values.map((_v, i) => start + slope * i);
  }
  const ends = season % 2 ? 1 : 0.5;
  return values.map((_v, i) => i < half || i >= n - half ? null : (values[i - half] * ends + addAll(values.slice(i - half + 1, i + half)) + values[i + half] * ends) / season);
}

function course(values, season, times) {
  const sums = Array(season).fill(0), counts = Array(season).fill(0), slow = slowPart(values, season);
  if (times && slow.some(middle => middle !== null && middle <= 0)) return null;
  slow.forEach((middle, i) => { if (middle !== null) { sums[i % season] += times ? values[i] / middle : values[i] - middle; counts[i % season] += 1; } });
  let found = sums.map((sum, j) => sum / counts[j]);
  if (season > 12) found = found.map((_f, j) => addAll([-2, -1, 0, 1, 2].map(k => found[(j + k + season) % season])) / 5);
  const average = addAll(found) / season;
  return times && Math.min(...found) <= 0 ? null : found.map(f => times ? f / average : f - average);
}

function follow(values, alpha, beta, damping) {
  const first = values.slice(0, 12), middle = (first.length - 1) / 2, mean = addAll(first) / first.length;
  let slope = beta === null ? 0 : addAll(first.map((v, i) => (i - middle) * (v - mean))) / addAll(first.map((_v, i) => (i - middle) ** 2));
  let level = beta === null ? addAll(values.slice(0, 4)) / 4 : mean - slope * (middle + 1);
  const errors = [];
  for (const value of values) {
    const guess = level + damping * slope, error = value - guess;
    errors.push(error);
    level = guess + alpha * error;
    slope = beta === null ? 0 : damping * slope + alpha * beta * error;
  }
  return [level, slope, errors];
}

function forecastOf(past, unit, steps) {
  const values = past.slice(-LONGEST), n = values.length, season = SEASON[unit];
  if (n < FEWEST) return null;
  const ways = [[null, [0], 0]];
  if (season > 1 && n >= season + Math.max(2, Math.floor(season / 4))) {
    const parts = season > 12 ? 13 : season - 1;
    for (const [way, pattern] of [["plus", course(values, season, false)], ["times", Math.min(...values) > 0 ? course(values, season, true) : null]]) if (pattern) ways.push([way, pattern, parts]);
  }
  const least = Math.max(addAll(values.map(v => v * v)) / n * 1e-9, 1e-300);
  let best = null;
  for (const [way, pattern, parts] of ways) {
    const at = values.map((_v, i) => pattern[i % pattern.length]), plain = values.map((v, i) => way === "times" ? v / at[i] : v - at[i]);
    for (const [beta, damping, used] of [[null, 0, 2], ...[0.05, 0.1, 0.2, 0.4].flatMap(b => [0.85, 0.95, 0.98].map(d => [b, d, 5]))]) {
      for (const alpha of [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]) {
        const [level, slope, errors] = follow(plain, alpha, beta, damping), error = addAll(errors.map((e, i) => (way === "times" ? e * at[i] : e) ** 2)) / n;
        const score = n * Math.log(Math.max(error, least)) + (used + parts) * Math.log(n);
        if (!best || score < best.score) best = { score, way, pattern, alpha, beta, damping, level, slope, squares: addAll(errors.map(e => e * e)), used: used + parts };
      }
    }
  }
  const { way, pattern, alpha, beta, damping, level, slope } = best, left = Math.max(n - best.used, n / 4), spread = best.squares / left, width = 1.2816 * (1 + 0.72 / left);
  const result = { values: [], low: [], high: [], season: way !== null }, neverBelow = Math.min(...values) >= 0;
  let together = 0, more = 1 + (way ? season / n : 0);
  for (let step = 1; step <= steps; step++) {
    if (step > 1) more += (alpha * (1 + (beta ?? 0) * together)) ** 2;
    together += damping ** step;
    const part = pattern[(n + step - 1) % pattern.length], middle = level + slope * together, reach = width * Math.sqrt(spread * more);
    const numbers = [0, -reach, reach].map(r => way === "times" ? (middle + r) * part : middle + r + part).map(v => neverBelow ? Math.max(0, v) : v);
    ["values", "low", "high"].forEach((name, i) => result[name].push(numbers[i]));
  }
  return result;
}

// An average that is missing for a period lies between the ones around it.
function withoutGaps(values) {
  const known = values.map((v, i) => v === null ? -1 : i).filter(i => i >= 0);
  if (known.length < FEWEST || known.length < values.length * 2 / 3) return null;
  const filled = [...values];
  known.slice(1).forEach((b, k) => { const a = known[k]; for (let i = a + 1; i < b; i++) filled[i] = values[a] + (values[b] - values[a]) * (i - a) / (b - a); });
  return filled.slice(known[0], known.at(-1) + 1);
}

// Everything until the end of the chosen range is the past, also what lies before its beginning.
function goOn(data, visual, selection, view, gap) {
  const measure = visual.measures[0], dim = data.dims[visual.by[0].dim], { unit } = view, until = { ...selection, range: selection.range ? [-Infinity, selection.range[1]] : null };
  const [first, last] = spanOf(data, visual.by[0].dim, until, tablesOf(measure));
  if (!(first <= last)) return;
  const starts = periodsBetween(first, last, unit), found = addUp(data, matchingLines(data, until), measure, i => dim.codes[i] === null ? null : periodStart(dim.codes[i], unit));
  const done = starts.filter(start => isComplete(start, unit, first, last, gap)), numbers = done.map(start => found.get(start) ?? (isAdditive(measure) ? 0 : null)), values = withoutGaps(numbers);
  const newest = periodStart(last, unit), steps = (done.at(-1) < newest ? 1 : 0) + (visual.ahead === "auto" ? USUAL_STEPS[unit] : visual.ahead), guess = values && numbers.at(-1) !== null ? forecastOf(values, unit, steps) : null;
  view.forecast = null;
  if (!guess) return;
  const known = new Map(view.periods.map((p, i) => [p.start, i])), nothing = () => view.periods.map(() => null);
  const ahead = { values: nothing(), low: nothing(), high: nothing(), season: guess.season, from: known.get(done.at(-1)) ?? null, last: numbers.at(-1) };
  let start = done.at(-1);
  for (let step = 0; step < steps; step++) {
    start = nextPeriod(start, unit);
    let i = known.get(start);
    if (i === undefined) {
      i = view.periods.push({ start, complete: false, future: true }) - 1;
      view.series[0].values.push(null);
    }
    for (const name of ["values", "low", "high"]) ahead[name][i] = guess[name][step];
  }
  view.forecast = ahead;
}

// ---------------------------------------------------------------- what each visual shows
//
// A view holds the finished numbers of a visual. The chart and its table are both drawn from
// it, so they can't disagree.

const NO_FILTER = { range: null, picks: new Map() };

// The first and the last day of the tables that a chart is about. The targets may go on until December.
function spanOf(data, dimIndex, selection, tables = []) {
  const dim = data.dims[dimIndex], key = data.tables ? tables.join() : "", owner = ownerOf(data);
  dim.span ??= {};
  if (!dim.span[key]) {
    let first = Infinity, last = -Infinity;
    dim.codes.forEach((day, i) => { if (day !== null && (!owner || !tables.length || tables.includes(owner[i]))) { first = Math.min(first, day); last = Math.max(last, day); } });
    dim.span[key] = [first, last];
  }
  let [first, last] = dim.span[key];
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
  const [first, last] = spanOf(data, time.dim, selection, tablesIn(visual)), own = spanOf(data, time.dim, selection, tablesOf(measure));
  if (!(first <= last)) return { kind: "time", unit: time.unit, periods: [], series: [] };

  const unit = fittingUnit(data, time.unit, first, last);
  const starts = periodsBetween(first, last, unit), position = new Map(starts.map((start, i) => [start, i]));
  const place = i => dim.codes[i] === null ? undefined : position.get(periodStart(dim.codes[i], unit));
  // Where a table has no rows any more, or not yet, there is nothing instead of 0.
  const valuesFor = (some, what = measure, [from, to] = own) => {
    const found = addUp(data, some, what, place), empty = emptyValue(what);
    return starts.map((start, i) => found.has(i) ? found.get(i) : start >= periodStart(from, unit) && start <= to ? empty : null);
  };

  let series;
  if (!split) {
    series = [{ code: null, name: null, slot: 0, values: valuesFor(lines) }];
  } else {
    const codes = data.dims[split.dim].codes, listed = seriesOf(data, split.dim, selection);
    const named = new Set(listed.map(s => s.code));
    series = listed.map(s => ({ ...s, values: valuesFor(lines.filter(i => s.code === null ? !named.has(codes[i]) : codes[i] === s.code)) }));
    series = series.filter(s => s.values.some(v => v));
  }
  const gap = dim === data.dims[data.date] ? gapOf(data, measure) : 0;
  const periods = starts.map(start => ({ start, complete: isComplete(start, unit, ...own, gap) }));
  const view = { kind: "time", unit, last, periods, series, canZoom: time.dim === data.date && UNITS.indexOf(unit) > UNITS.indexOf(data.step) };
  if (visual.against) view.before = valuesFor(lines, visual.against, spanOf(data, time.dim, selection, tablesOf(visual.against)));
  if (!split && (visual.versus || visual.run || visual.change || visual.smooth)) compareOverTime(data, visual, selection, view, gap);
  if (!split && visual.ahead) goOn(data, visual, selection, view, gap);
  return view;
}

// Running totals, growth, moving averages, and the same time a year before. What lies outside the chosen
// range is needed for that too, so it is added up here for the whole file.
function compareOverTime(data, visual, selection, view, gap) {
  const measure = visual.measures[0], { unit, periods } = view, dim = data.dims[visual.by[0].dim], empty = emptyValue(measure);
  const everything = { ...selection, range: null }, [first, last] = spanOf(data, visual.by[0].dim, everything, tablesOf(measure)), all = matchingLines(data, everything), periodOf = i => dim.codes[i] === null ? null : periodStart(dim.codes[i], unit);
  const found = addUp(data, all, measure, periodOf);
  const known = new Set(periodsBetween(first, last, unit).filter(start => isComplete(start, unit, first, last, gap)));
  const valueAt = start => start < periodStart(first, unit) || start > last ? null : found.get(start) ?? empty;
  const sinceNewYear = (start, value, at = valueAt) => {
    if (value === null) return null;
    for (let p = periodStart(start - 1, unit), year = periodStart(start, "year"); p >= year; p = periodStart(p - 1, unit)) value += at(p) ?? 0;
    return value;
  };
  const adding = values => { let sum = 0; return values.map(value => value === null ? null : (sum += value)); };
  const smooth = values => visual.smooth ? values.map((_, i) => { const some = values.slice(Math.max(0, i - visual.smooth + 1), i + 1); return some.length < visual.smooth || some.includes(null) ? null : some.reduce((a, b) => a + b, 0) / some.length; }) : values;

  const single = view.series[0], starts = periods.map(p => p.start), added = visual.run === "year" ? values => values.map((value, i) => sinceNewYear(starts[i], value)) : visual.run ? adding : values => values;
  const values = smooth(added(single.values));
  let before = null;
  if (visual.against) {
    const other = addUp(data, all, visual.against, periodOf);
    before = smooth(visual.run === "year" ? view.before.map((value, i) => sinceNewYear(starts[i], value, start => other.get(start))) : added(view.before));
  } else if (visual.versus) {
    const earlier = starts.map(start => yearEarlier(start, unit)), old = earlier.map(start => known.has(start) ? valueAt(start) : null);
    before = smooth(visual.run === "year" ? old.map((value, i) => sinceNewYear(earlier[i], value)) : added(old));
  }
  if (visual.change) {
    const previous = i => i > 0 ? values[i - 1] : visual.run || visual.smooth || !known.has(periodStart(starts[0] - 1, unit)) ? null : valueAt(periodStart(starts[0] - 1, unit));
    single.values = values.map((value, i) => { const base = before ? before[i] : previous(i); return value === null || !base ? null : (value - base) / Math.abs(base); });
    view.isChange = true;
  } else {
    single.values = values;
    view.before = before;
  }
}

// Categories have no time of their own. They are compared for the chosen range, or for the newest year as
// far as it goes, with the same days a year before.
function comparedRanges(data, selection) {
  const last = data.days[1], now = selection.range ?? [periodStart(last, "year"), last];
  return { now, before: now.map(day => yearEarlier(day)) };
}

// Every place with its number, however many there are.
function mapView(data, visual, selection) {
  const view = groupView(data, { ...visual, top: 5000, versus: null, against: null }, selection), drawing = data.maps?.[view.dim];
  if (!drawing) return { ...view, kind: "map", groups: [], lost: [] };
  const lost = view.groups.filter(g => !drawing.places[g.code]);
  return { ...view, kind: "map", groups: view.groups.filter(g => drawing.places[g.code]), lost: lost.map(g => g.name) };
}

function rank(entries, dim) {
  return entries.sort((a, b) => dim.ordered ? a.code - b.code : b.value - a.value || a.code - b.code);
}

function groupView(data, visual, selection) {
  const measure = visual.measures[0], dimIndex = visual.by[0].dim, dim = data.dims[dimIndex];
  const picked = selection.picks.get(dimIndex) || new Set(), ranges = visual.versus === "year" && data.date !== null ? comparedRanges(data, selection) : null;
  // A bar chart keeps showing the bars that weren't picked, only fainter.
  const lines = matchingLines(data, ranges ? { ...selection, range: ranges.now } : selection, dimIndex);
  const values = addUp(data, lines, measure, i => dim.codes[i]);
  const earlier = ranges ? addUp(data, matchingLines(data, { ...selection, range: ranges.before }, dimIndex), measure, i => dim.codes[i]) : visual.against ? addUp(data, lines, visual.against, i => dim.codes[i]) : null;
  // Whoever bought something last year and nothing this year should be seen too.
  if (earlier && emptyValue(measure) === 0) for (const code of earlier.keys()) if (!values.has(code)) values.set(code, 0);
  const all = rank([...values].map(([code, value]) => ({ code, value, name: dim.values[code], ...(earlier ? { before: earlier.get(code) ?? null } : {}) })), dim);
  const limit = visual.top || (visual.type === "treemap" ? 24 : dim.ordered ? 24 : 10);
  const shown = all.length > limit + 1 || visual.top ? all.slice(0, limit) : all;
  const hidden = all.length - shown.length;
  const top = new Set(shown.map(g => g.code));
  const whole = isAdditive(measure) ? all.reduce((sum, g) => sum + g.value, 0) : null;
  const other = hidden ? addUp(data, lines.filter(i => values.has(dim.codes[i]) && !top.has(dim.codes[i])), measure).get(0) : null;
  const groups = shown.map(g => ({ ...g, faded: picked.size > 0 && !picked.has(g.code) }));

  const split = visual.by[1];
  if (!split) return { kind: "groups", dim: dimIndex, groups, other: hidden ? { count: hidden, value: other } : null, whole, ...(ranges ? { ranges } : {}) };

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
    const size = addUp(data, lines, rowsLike(measure), i => dim.codes[i]);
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

// Rows and columns with their totals. Totals are calculated from the rows of the file, so they are right
// for averages too.
function matrixView(data, visual, selection) {
  const measure = visual.measures[0], [down, across] = visual.by, rowDim = data.dims[down.dim], columnDim = data.dims[across.dim], lines = matchingLines(data, selection);
  let rows, keyOf = i => rowDim.codes[i], unit = null, hiddenRows = 0;
  if (rowDim.type === "date") {
    const [first, last] = spanOf(data, down.dim, selection, tablesOf(measure));
    unit = first <= last ? fittingUnit(data, down.unit, first, last) : down.unit;
    keyOf = i => rowDim.codes[i] === null ? null : periodStart(rowDim.codes[i], unit);
  }
  const rowTotals = addUp(data, lines, measure, keyOf), sizes = addUp(data, lines, rowsLike(measure), i => columnDim.codes[i]);
  rows = [...rowTotals].map(([code, total]) => ({ code, total, value: total, name: unit ? null : rowDim.values[code] }));
  rank(rows, { ordered: Boolean(unit) || rowDim.ordered });
  const most = visual.top || 60;
  if (rows.length > most) { hiddenRows = rows.length - most; rows = unit ? rows.slice(-most) : rows.slice(0, most); }
  const codes = [...sizes.keys()].sort((a, b) => sizes.get(b) - sizes.get(a) || a - b).slice(0, 12).sort((a, b) => a - b), width = columnDim.values.length, place = new Map(rows.map((row, i) => [row.code, i]));
  const cells = addUp(data, lines, measure, i => { const row = place.get(keyOf(i)); return row === undefined ? null : row * width + columnDim.codes[i]; });
  const columnTotals = addUp(data, lines, measure, i => columnDim.codes[i]);
  return {
    kind: "matrix", unit, dim: down.dim, columns: codes.map(code => ({ code, name: columnDim.values[code], total: columnTotals.get(code) ?? null })), hidden: hiddenRows + sizes.size - codes.length,
    rows: rows.map((row, r) => ({ code: row.code, name: row.name, total: row.total, values: codes.map(code => cells.get(r * width + code) ?? null) })), whole: addUp(data, lines, measure).get(0) ?? null,
  };
}

// A pivot table: every value is added up for each group of rows and of columns, and for all of their groups
// above. Averages and shares are calculated from the rows again, so the totals of them are right too.
const CYCLES = { month: ["quarter", "year"], quarter: ["year"], day: ["month"] };
const isCyclic = (by, d) => d.unit === "weekday" || (CYCLES[d.unit] ?? []).some(unit => by.some(other => other.dim === d.dim && other.unit === unit));
function partOf(day, unit) {
  if (unit === "weekday") return ((day + 3) % 7 + 7) % 7;
  const date = new Date(day * DAY);
  return unit === "month" ? date.getUTCMonth() : unit === "quarter" ? Math.floor(date.getUTCMonth() / 3) : date.getUTCDate();
}

function pivotView(data, visual, selection, sort = null) {
  const { by, measures } = visual, split = by.length - (visual.across ?? 0), owner = ownerOf(data), used = tablesIn(visual), WIDE = 2 ** 21, NONE = Infinity;
  const keys = by.map(d => {
    const { codes, type } = data.dims[d.dim], cyclic = isCyclic(by, d);
    return type !== "date" ? i => codes[i] : i => codes[i] === null ? NONE : cyclic ? partOf(codes[i], d.unit) : periodStart(codes[i], d.unit);
  });
  const side = () => [{ id: 0, level: 0, code: null, path: [], children: new Map() }], down = side(), across = side(), sums = new Map();
  const walk = (nodes, some, i, path) => {
    let at = nodes[0];
    path.length = 1;
    some.forEach((key, level) => {
      const code = key(i);
      let next = at.children.get(code);
      if (!next) nodes.push(next = { id: nodes.length, level: level + 1, code, path: [...at.path, code], children: new Map() }), at.children.set(code, next);
      path.push(next.id);
      at = next;
    });
  };
  const rowPath = [0], columnPath = [0], rowKeys = keys.slice(0, split), columnKeys = keys.slice(split);
  for (const i of matchingLines(data, selection)) {
    if (owner && !used.includes(owner[i])) continue;
    walk(down, rowKeys, i, rowPath);
    walk(across, columnKeys, i, columnPath);
    for (const r of rowPath) for (const c of columnPath) {
      let cell = sums.get(r * WIDE + c);
      if (!cell) sums.set(r * WIDE + c, cell = measures.map(emptySum));
      measures.forEach((measure, m) => addLine(cell[m], measure, data, i, owner));
    }
  }
  const plain = (r, c, m) => { const cell = sums.get(r * WIDE + c); return cell ? resultOf(cell[m], measures[m]) : null; };
  const value = (r, c, m) => {
    const own = plain(r, c, m);
    if (!visual.part || own === null || !isAdditive(measures[m])) return own;
    const whole = visual.part === "row" ? plain(r, 0, m) : visual.part === "column" ? plain(0, c, m) : plain(0, 0, m);
    return whole ? own / whole : null;
  };
  let hidden = 0;
  const own = visual.order ? { column: 0, measure: 0, direction: visual.order === "high" ? -1 : 1 } : null;
  const sorted = (node, isRow) => {
    let children = [...node.children.values()].sort((a, b) => a.code - b.code || 0);
    const arrange = order => {
      const values = new Map(children.map(n => [n.id, plain(n.id, order.column, order.measure)]));
      children.sort((a, b) => { const [x, y] = [values.get(a.id), values.get(b.id)]; return x === null || y === null ? (x === null) - (y === null) : (x - y) * order.direction; });
    };
    if (!isRow) return children;
    if (visual.top && node.level === split - 1) {
      arrange(own ?? { column: 0, measure: 0, direction: -1 });
      hidden += Math.max(0, children.length - visual.top);
      children = children.slice(0, visual.top);
    }
    if (sort ?? own) arrange(sort ?? own);
    return children;
  };
  const rows = [], columns = [];
  const list = (node, isRow, into) => { for (const child of sorted(node, isRow)) {
    const isGroup = child.children.size > 0, entry = { id: child.id, level: child.level, path: child.path, isGroup };
    if (isRow) into.push(entry);
    list(child, isRow, into);
    if (!isRow && (!isGroup || child.children.size > 1)) into.push(entry);
  } };
  list(down[0], true, rows);
  list(across[0], false, columns);
  return { kind: "pivot", split, rows, columns, value, hidden, count: sums.size };
}

// One dot for each value: how much on one side, how much on the other.
function scatterView(data, visual, selection) {
  const [a, b] = visual.measures, dimIndex = visual.by[0].dim, dim = data.dims[dimIndex], lines = matchingLines(data, selection, dimIndex), picked = selection.picks.get(dimIndex) || new Set();
  const across = addUp(data, lines, a, i => dim.codes[i]), up = addUp(data, lines, b, i => dim.codes[i]);
  const points = [...across].filter(([code]) => up.has(code)).map(([code, x]) => ({ code, name: dim.values[code], x, y: up.get(code), faded: picked.size > 0 && !picked.has(code) })).sort((p, q) => q.x - p.x || p.code - q.code);
  return { kind: "scatter", dim: dimIndex, points: points.slice(0, visual.top || 500), hidden: Math.max(0, points.length - (visual.top || 500)) };
}

// How often which amounts are in the file, in steps that are easy to read.
function spreadView(data, visual, selection) {
  const amounts = data.amounts[visual.measures[0].amount].values ?? [], values = matchingLines(data, selection).map(i => amounts[i]).filter(value => value !== null).sort((a, b) => a - b);
  if (!values.length) return { kind: "spread", bins: [], count: 0 };
  const low = values[0], high = values[values.length - 1], rough = (high - low) / Math.min(24, Math.max(5, Math.ceil(Math.sqrt(values.length)))) || 1, power = 10 ** Math.floor(Math.log10(rough));
  let step = [1, 2, 2.5, 5, 10].map(f => f * power).find(f => f >= rough * 0.999);
  if (values.every(Number.isInteger)) step = Math.max(1, Math.round(step));
  const start = Math.floor(low / step + 1e-9), count = Math.floor(high / step + 1e-9) - start + 1, bins = Array.from({ length: count }, (_, i) => ({ from: +((start + i) * step).toPrecision(12), to: +((start + i + 1) * step).toPrecision(12), count: 0 }));
  for (const value of values) bins[Math.min(count - 1, Math.floor(value / step + 1e-9) - start)].count += 1;
  const middle = (values.length - 1) / 2;
  return { kind: "spread", bins, count: values.length, middle: (values[Math.floor(middle)] + values[Math.ceil(middle)]) / 2, average: values.reduce((a, b) => a + b, 0) / values.length };
}

// Every step begins where the last one ended, up to the total.
function waterfallView(data, visual, selection) {
  const isTime = data.dims[visual.by[0].dim].type === "date", source = isTime ? timeView(data, visual, selection) : groupView(data, visual, selection);
  const steps = isTime ? source.periods.map((p, i) => ({ start: p.start, name: null, value: source.series[0].values[i] ?? 0 })) : source.groups.map(g => ({ code: g.code, name: g.name, value: g.value, faded: g.faded }));
  if (source.other) steps.push({ name: `${source.other.count} more`, value: source.other.value ?? 0 });
  let level = 0;
  for (const step of steps) { step.from = level; step.to = level += step.value; }
  return { kind: "waterfall", unit: isTime ? source.unit : null, dim: visual.by[0].dim, steps, whole: level };
}

const textView = (_data, visual) => ({ kind: "text", words: visual.words });

function listView(data, visual, selection) {
  const [first] = visual.by, dim = data.dims[first.dim], isTime = dim.type === "date";
  if (visual.versus || isTime && (visual.run || visual.change || visual.smooth)) return comparedList(data, visual, selection, isTime);
  const picked = isTime ? new Set() : selection.picks.get(first.dim) || new Set();
  const lines = matchingLines(data, selection, isTime ? -1 : first.dim);
  let unit = null, keyOf = i => dim.codes[i];
  if (isTime) {
    const [from, to] = spanOf(data, first.dim, selection, tablesIn(visual));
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

// A table with the year before, and how much it changed since.
function comparedList(data, visual, selection, isTime) {
  const single = visual.measures.length === 1, dimIndex = visual.by[0].dim, growth = (now, before) => now === null || !before ? null : (now - before) / Math.abs(before);
  const parts = visual.measures.map(measure => (isTime ? timeView : groupView)(data, { ...visual, measures: [measure], top: isTime ? null : 1e6 }, selection));
  const columns = visual.measures.flatMap((_measure, i) => [{ measure: i, shows: visual.change ? "change" : "value" }, ...(visual.versus && !visual.change ? [...(single ? [{ measure: i, shows: "before" }] : []), { measure: i, shows: "change" }] : [])]);
  const cell = (now, before, shows) => shows === "value" || visual.change ? now : shows === "before" ? before : growth(now, before);
  let groups, hidden = 0;
  if (isTime) {
    groups = parts[0].periods.map((p, i) => ({ code: p.start, name: null, complete: p.complete, values: columns.map(c => cell(parts[c.measure].series[0].values[i], parts[c.measure].before?.[i] ?? null, c.shows)) }));
  } else {
    const found = parts.map(part => new Map(part.groups.map(g => [g.code, g])));
    groups = parts[0].groups.map(g => ({ code: g.code, name: g.name, faded: g.faded, values: columns.map(c => { const one = found[c.measure].get(g.code); return cell(one?.value ?? null, one?.before ?? null, c.shows); }) }));
    if (visual.top) { hidden = Math.max(0, groups.length - visual.top); groups = groups.slice(0, visual.top); }
  }
  const ranges = isTime ? null : parts[0].ranges, wholeOf = (measure, range) => addUp(data, matchingLines(data, { ...selection, range }, dimIndex), measure).get(0) ?? null;
  const totals = ranges ? columns.map(c => cell(wholeOf(visual.measures[c.measure], ranges.now), wholeOf(visual.measures[c.measure], ranges.before), c.shows)) : null;
  return { kind: "list", dim: dimIndex, unit: isTime ? parts[0].unit : null, hidden, groups, totals, columns, ...(ranges ? { ranges } : {}) };
}

function cardView(data, visual, selection) {
  if (visual.against) {
    const lines = matchingLines(data, selection), [value, old] = [visual.measures[0], visual.against].map(measure => addUp(data, lines, measure).get(0) ?? null);
    return { ...cardView(data, { ...visual, versus: null, against: null }, selection), value, change: old === null || value === null ? null : { value, valueBefore: old, percent: old ? (value - old) / Math.abs(old) * 100 : null } };
  }
  if (visual.versus && data.date !== null) {
    const { now, before } = comparedRanges(data, selection), [value, old] = [now, before].map(range => addUp(data, matchingLines(data, { ...selection, range }), visual.measures[0]).get(0) ?? null);
    const usual = cardView(data, { ...visual, versus: null }, selection);
    return { ...usual, value, ranges: { now, before }, change: old === null || value === null ? null : { value, valueBefore: old, percent: old ? (value - old) / Math.abs(old) * 100 : null } };
  }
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
  card: cardView, line: timeView, area: timeView, bars: groupView, stacked: groupView, treemap: groupView, funnel: groupView, donut: shareView, waterfall: waterfallView,
  map: mapView, heatmap: heatView, matrix: matrixView, scatter: scatterView, spread: spreadView, table: listView, pivot: pivotView, text: textView,
};

function viewOf(data, visual, selection = NO_FILTER, sort = null) {
  const isTime = visual.by.length > 0 && data.dims[visual.by[0].dim].type === "date";
  const view = VIEWS[visual.type] ?? (isTime ? timeView : visual.type === "share" ? shareView : groupView);
  return view(data, visual, selection, sort);
}

// ---------------------------------------------------------------- names, and which visuals are possible

// A key figure can have a unit of its own, such as %. It counts as long as the visual has none.
const unitOf = (visual, i = 0) => visual.unit ?? visual.measures[i]?.unit ?? null;
const withUnit = visual => visual.unit || !visual.measures.length || visual.measures.some(m => m.unit !== visual.measures[0].unit) ? visual : { ...visual, unit: visual.measures[0].unit ?? null };

// "Ship country" inside a sentence, but "ID" and "EAN" stay as they are.
function inSentence(label) {
  return /^.[A-Z]/.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1);
}

function plural(text) {
  if (text.endsWith("s")) return text;
  return /[^aeiou]y$/.test(text) ? `${text.slice(0, -1)}ies` : `${text}s`;
}

const SIGN_OF = { ratio: "/", times: "*", plus: "+", minus: "-" };

// a - (b + c) and (a + b) / c need brackets, a + b * c doesn't. A key figure with a name never does.
function combined(measure, write) {
  const sum = m => !m.figure && (m.kind === "plus" || m.kind === "minus"), product = m => !m.figure && (m.kind === "ratio" || m.kind === "times"), [first, second] = PARTS_OF[measure.kind].map(part => measure[part]);
  const needs = (m, isSecond) => sum(m) && (product(measure) || isSecond) || product(m) && product(measure) && isSecond;
  return [first, second].map((m, i) => needs(m, i === 1) ? `(${write(m)})` : write(m)).join(` ${SIGN_OF[measure.kind]} `);
}

function measureLabel(data, measure) {
  if (measure.figure) return measure.figure;
  if (measure.kind === "rows") return measure.table ? `Number of ${plural(inSentence(data.tables[measure.table].label))}` : "Number of rows";
  if (measure.kind === "number") return String(measure.value);
  if (PARTS_OF[measure.kind]) {
    const text = combined(measure, m => inSentence(measureLabel(data, m))).replace(" - ", " \u2212 ").replace(" * ", " \u00d7 ");
    return text.replace(/^\(?\p{L}/u, start => start.toUpperCase());
  }
  if (measure.kind === "different") return `Number of different ${plural(inSentence(data.dims[measure.dim].label))}`;
  return `${measure.kind.charAt(0).toUpperCase()}${measure.kind.slice(1)} ${inSentence(data.amounts[measure.amount].label)}`;
}

function titleOf(data, visual, unit) {
  if (visual.title) return visual.title;
  if (visual.type === "text") return "";
  if (visual.type === "spread") return `Spread of ${inSentence(data.amounts[visual.measures[0].amount].label)}`;
  const names = visual.measures.map(m => measureLabel(data, m)), what = visual.type === "scatter" ? `${names[0]} and ${inSentence(names[1])}` : names.length > 1 ? "Overview" : names[0];
  if (visual.type === "pivot") {
    const listed = some => some.map(d => d.unit ? d.unit : inSentence(data.dims[d.dim].label)).join(" and "), split = visual.by.length - (visual.across ?? 0);
    return `${names[0]}${names.slice(1).map(name => `, ${inSentence(name)}`).join("")}${split ? ` by ${listed(visual.by.slice(0, split))}` : ""}${visual.across ? ` for each ${listed(visual.by.slice(split))}` : ""}${visual.part ? ", in shares" : ""}`;
  }
  const by = visual.by.map(d => d.unit ? unit || d.unit : inSentence(data.dims[d.dim].label)), text = by.length ? `${what} by ${by.join(" and ")}` : what;
  const more = [visual.run === "year" ? "added up within the year" : visual.run ? "added up" : null, visual.smooth ? `average of ${visual.smooth} ${plural(unit || visual.by[0]?.unit || "period")}` : null, visual.against ? `compared with ${inSentence(measureLabel(data, visual.against))}` : visual.versus && !visual.change ? "compared with last year" : null, visual.type === "share" && by.length === 2 ? "in shares" : null, visual.ahead ? "with a forecast" : null].filter(Boolean);
  const full = [text, ...more].join(", ");
  return !visual.change ? full : visual.against ? `How far ${inSentence(text)} is from ${inSentence(measureLabel(data, visual.against))}` : `Growth of ${inSentence(full)}${visual.versus ? ", compared with last year" : ""}`;
}

// The same rules as _pick_type in visuals.py. The first one is the usual choice.
function possibleTypes(data, measures, by) {
  const whole = measures.every(isAdditive) ? (...types) => types : () => [];
  if (!by.length) return ["card"];
  if (data.dims[by[0].dim].type === "date") return by.length === 1 ? ["line", "columns", ...whole("waterfall"), "table"] : ["line", ...whole("columns", "area", "share"), "matrix"];
  if (by.length === 1) return ["bars", "columns", ...whole("share", "donut", "treemap", "funnel", "waterfall"), ...(data.maps?.[by[0].dim] ? ["map"] : []), "table"];
  return [...whole("stacked"), "heatmap", "matrix"];
}

// ---------------------------------------------------------------- writing the layout down

function quoted(name) {
  return /^[\p{L}\p{N}_]+$/u.test(name) ? name : `"${name}"`;
}

function measureText(data, measure) {
  if (measure.figure) return measure.figure;
  if (measure.kind === "rows") return `number of rows${measure.table ? ` in ${quoted(data.tables[measure.table].name)}` : ""}`;
  if (measure.kind === "number") return String(measure.value);
  if (PARTS_OF[measure.kind]) return combined(measure, m => measureText(data, m));
  if (measure.kind === "different") return `number of different ${quoted(data.dims[measure.dim].name)}`;
  return `${measure.kind} ${quoted(data.amounts[measure.amount].name)}`;
}

// One visual as a line that visuals.py reads back: Revenue: total amount by month of day top 10 wide
function visualText(data, visual) {
  if (visual.type === "text") return `text: ${visual.words.replace(/\s+/g, " ")}`;
  const by = visual.by.map(d => d.unit ? `${d.unit} of ${quoted(data.dims[d.dim].name)}` : quoted(data.dims[d.dim].name));
  if (visual.type === "pivot") {
    const split = by.length - (visual.across ?? 0);
    const line = [`pivot of ${visual.measures.map(m => measureText(data, m)).join(", ")}`, split ? `by ${by.slice(0, split).join(", ")}` : "", visual.across ? `across ${by.slice(split).join(", ")}` : "", visual.part ? `as share of ${visual.part === "all" ? "all" : `the ${visual.part}`}` : "",
      visual.order ? `${visual.order === "high" ? "highest" : "lowest"} first` : "", visual.top ? `top ${visual.top}` : "", visual.unit ? `in ${visual.unit}` : "", visual.size ?? ""].filter(Boolean).join(" ");
    return visual.title ? `${visual.title.replaceAll(":", " -").replaceAll('"', "'")}: ${line}` : line;
  }
  const isListed = visual.type === "table" || visual.type === "scatter";
  let text = visual.type === "spread" ? `spread of ${quoted(data.amounts[visual.measures[0].amount].name)}` : (isListed ? `${visual.type} of ` : "") + visual.measures.map(m => measureText(data, m)).join(", ");
  if (by.length) text += ` by ${by.join(" and ")}`;
  if (visual.top) text += ` top ${visual.top}`;
  if (!isListed && visual.type !== "spread" && visual.type !== possibleTypes(data, visual.measures, visual.by)[0]) text += ` as ${visual.type}`;
  if (visual.run) text += visual.run === "year" ? " running within the year" : " running";
  if (visual.smooth) text += ` smoothed over ${visual.smooth}`;
  if (visual.versus) text += visual.against ? ` vs ${measureText(data, visual.against)}` : " vs last year";
  if (visual.change) text += " as growth";
  if (visual.ahead) text += visual.ahead === "auto" ? " forecast" : ` forecast ${visual.ahead}`;
  if (visual.goal !== null && visual.goal !== undefined) text += ` goal ${visual.goal}`;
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
  if (data.with) lines.push(`with: ${data.with.join(", ")}`, ...(data.links ?? []).map(link => `link: ${link}`));
  if (data.filters.length) lines.push(`filter: ${data.filters.map(d => data.dims[d].name).join(", ")}`);
  const pages = data.pages?.length ? data.pages : [null];
  return [...lines, "", ...pages.flatMap((name, page) => [...(name === null ? [] : [`page: ${name}`]), ...data.visuals.filter(v => (v.page ?? 0) === page).map(v => visualText(data, v)), ""])].join("\n");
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
    viewOf, forecastOf, layoutText, visualText, possibleTypes, titleOf, measureLabel, readable, contrast, periodStart, nextPeriod, yearEarlier, UNITS,
  };
}

// ---------------------------------------------------------------- drawing

if (typeof document !== "undefined") (() => {
  const pristine = document.documentElement.cloneNode(true); // what "Save" writes, with new data in it
  const data = JSON.parse(document.getElementById("data").textContent);
  const selection = { range: null, picks: new Map() };
  const state = { editing: false, tables: new Set(), sorts: new Map(), folds: new Map(), told: new Set(), menu: null, search: "", page: 0 };
  const page = selector => document.querySelector(selector);

  // Inside another page this one can't save files. The PandexAI app introduces itself, lends its
  // colors, and has the buttons of the heading ("bar") in its own window. Other viewers, such as
  // Claude's, don't, so there the layout can be copied.
  const framed = window.parent !== window;
  let host = null;
  if (framed) {
    addEventListener("message", event => {
      const wish = event.source === window.parent ? event.data?.pandexai : null;
      if (host?.bar && wish === "edit") { if (data.bare) openEditor(0); else { state.editing = true; render(); } }
      if (host?.bar && wish === "print") print();
      if (data.pivot && wish === "pivot") showPivot(event.data.wish);
      if (data.pivot && wish === "chosen") window.parent.postMessage({ pandexai: "chosen", chosen: chosenFilters() }, "*");
      if (host?.bar && wish === "save") window.parent.postMessage({ pandexai: "save", text: layoutText(data), logo: data.logo }, "*");
      if (wish !== "host") return;
      host = event.data;
      if (!data.color && /^#[\da-f]{6}$/i.test(host.color)) data.color = host.color;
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
      else if (key === "style") for (const [name, setting] of Object.entries(value)) { if (name.startsWith("--")) element.style.setProperty(name, setting); else element.style[name] = setting; }
      else element.setAttribute(key, value === true ? "" : value);
    }
    element.append(...children.flat(9).filter(c => c !== null && c !== undefined && c !== false));
    return element;
  }
  const h = (name, attributes, ...children) => build(null, name, attributes, children);
  const s = (name, attributes, ...children) => build("http://www.w3.org/2000/svg", name, attributes, children);

  const SIGNS = {
    left: "M15 10H5M9 5.500 4.500 10 9 14.500", right: "M5 10h10M11 5.500 15.500 10 11 14.500", width: "M3.500 10h13M6.500 7l-3 3 3 3M13.500 7l3 3-3 3",
    edit: "M12.500 4.250l3.250 3.250L7 16.250H3.750V13zM10.750 6 14 9.250", close: "M5.500 5.500l9 9M14.500 5.500l-9 9", plus: "M10 4.500v11M4.500 10h11", less: "M4.500 10h11", info: "M10 2.750a7.250 7.250 0 1 0 0 14.500 7.250 7.250 0 0 0 0-14.500zM10 9v4.500M10 6.500v.1", open: "M8 5l5 5-5 5",
    save: "M10 3.500v9M6.500 9.250 10 12.750l3.500-3.500M4 16.250h12", table: "M3.250 4.250h13.500v11.500H3.250zM3.250 8h13.500M3.250 11.850h13.500M8 4.250v11.500", chart: "M4.250 16.250V10M10 16.250V4M15.750 16.250V7.500",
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
    return value.toLocaleString(undefined, options) + (unit ? `\u00a0${unit}` : "");
  }
  // In tooltips and tables the exact amount matters more than a short one.
  function exact(value, unit) {
    if (value === null || value === undefined || unit === "%") return format(value, unit);
    return value.toLocaleString(undefined, { maximumFractionDigits: Math.abs(value) >= 1 ? 2 : 4 }) + (unit ? `\u00a0${unit}` : "");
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

  // What the grey marks and lines next to a number stand for.
  const otherName = visual => visual.against ? inSentence(measureLabel(data, visual.against)) : "a year before";
  const headOf = text => text.charAt(0).toUpperCase() + text.slice(1);

  // A bar with rounded corners only at the end that carries the value.
  function barPath(x0, x1, y, thickness) {
    const length = Math.abs(x1 - x0), r = Math.min(4, length, thickness / 2), d = x1 >= x0 ? 1 : -1;
    return `M${x0},${y}H${x1 - d * r}Q${x1},${y} ${x1},${y + r}V${y + thickness - r}Q${x1},${y + thickness} ${x1 - d * r},${y + thickness}H${x0}Z`;
  }

  // The same, standing up.
  function columnPath(x, base, end, thickness) {
    const r = Math.min(4, Math.abs(base - end), thickness / 2), d = end <= base ? 1 : -1, x0 = x - thickness / 2, x1 = x + thickness / 2;
    return `M${x0},${base}V${end + d * r}Q${x0},${end} ${x0 + r},${end}H${x1 - r}Q${x1},${end} ${x1},${end + d * r}V${base}Z`;
  }

  // From 28% to 27% is one point less, not 3.6% less.
  function changeText(now, old, unit) {
    const arrow = now > old ? "▲ " : now < old ? "▼ " : "";
    if (unit === "%") return `${arrow}${(Math.abs(now - old) * 100).toLocaleString(undefined, { maximumFractionDigits: 1 })} points`;
    return arrow + (old ? percent(Math.abs((now - old) / old) * 100) : format(Math.abs(now - old), unit, true));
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
    const goal = visual.goal ?? null, ends = rows.flatMap(r => r.parts ? [1, -1].map(sign => r.parts.reduce((sum, part) => sum + (part * sign > 0 ? part : 0), 0)) : [r.value, r.before ?? 0]);
    const low = Math.min(0, goal ?? 0, ...ends), high = Math.max(0, goal ?? 0, ...ends);
    const from = labelWidth + (low < 0 ? valueWidth : 0), to = Math.max(from + 20, width - valueWidth);
    const x = value => high === low ? from : from + (value - low) / (high - low) * (to - from);
    const rowHeight = Math.max(28, Math.min(40, 250 / rows.length)), thickness = Math.min(22, rowHeight - 12), height = rows.length * rowHeight;

    const drawn = rows.map((row, i) => {
      const y = i * rowHeight + (rowHeight - thickness) / 2, end = x(row.value), start = x(0);
      const share = view.whole ? percent(row.value / view.whole * 100) : null;
      const readout = () => [
        { value: exact(row.value, visual.unit), name: share && `${share} of all` },
        ...(row.before === null || row.before === undefined ? [] : [{ value: exact(row.before, visual.unit), name: `${otherName(visual)}${row.before ? `, ${changeText(row.value, row.before, visual.unit)}` : ""}` }]),
        ...(row.parts || []).map((part, k) => ({ color: color(view.series[k].slot), value: exact(part, visual.unit), name: view.series[k].name })).filter((_p, k) => row.parts[k]),
      ];
      let marks;
      if (row.parts) {
        // What is below zero grows to the other side.
        marks = [1, -1].flatMap(sign => {
          let edge = start;
          const filled = row.parts.map((part, k) => [part, k]).filter(([part]) => part * sign > 0);
          return filled.map(([part, k], n) => {
            const next = edge + (x(part) - start), isLast = n === filled.length - 1, right = isLast ? next : sign > 0 ? Math.max(edge, next - 2) : Math.min(edge, next + 2);
            const path = isLast ? barPath(edge, right, y, thickness) : `M${edge},${y}H${right}V${y + thickness}H${edge}Z`;
            edge = next;
            return s("path", { class: "mark", d: path, fill: color(view.series[k].slot) });
          });
        });
      } else {
        marks = s("path", { class: "mark", d: barPath(start, end, y, thickness), fill: "var(--accent)" });
      }
      if (row.before !== null && row.before !== undefined) marks = [marks, s("line", { class: "earlier", x1: x(row.before), x2: x(row.before), y1: y - 3, y2: y + thickness + 3 })];
      const textAt = row.value < 0 ? Math.min(end, x(row.before ?? row.value)) - 6 : Math.max(end, row.parts ? x(ends[i * 2]) : x(row.before ?? row.value)) + 6;
      const events = tooltipEvents(row.name, readout);
      const attributes = pickable(`${key}/${row.code}`, `${row.name}: ${exact(row.value, visual.unit)}`, isPicked(view.dim, row.code), () => togglePick(view.dim, row.code));
      const group = s("g", { ...attributes, ...events },
        s("rect", { class: "hit", x: 0, y: i * rowHeight, width, height: rowHeight, rx: 4, fill: "transparent" }),
        s("text", { class: "strong", x: 0, y: y + thickness / 2, "dominant-baseline": "central" }, shorten(row.name, labelWidth - 10)),
        marks,
        s("text", { class: "number", x: textAt, y: y + thickness / 2, "dominant-baseline": "central", "text-anchor": row.value < 0 ? "end" : "start" }, texts[i]));
      if (row.faded) group.classList.add("faded");
      return group;
    });
    const goalMark = goal === null ? null : [s("line", { class: "goal", x1: x(goal), x2: x(goal), y1: 0, y2: height }), s("text", { class: "strong halo", x: x(goal), y: height + 14, "text-anchor": x(goal) > width * 0.8 ? "end" : "middle" }, `Goal ${format(goal, visual.unit, true)}`)];
    const chart = s("svg", { viewBox: `0 0 ${width} ${height + (goalMark ? 18 : 0)}`, height: height + (goalMark ? 18 : 0) }, s("line", { class: "axis", x1: x(0), x2: x(0), y1: 0, y2: height }), drawn, goalMark);
    return view.series ? [legend(view.series, view.split, false), chart] : [chart];
  }

  // The grid, the names of the periods and what the pointer does: the same for every chart over time.
  function timeFrame(view, visual, width, key, ticks, { isColumns = false, unit = visual.unit, room = 0, tooltipRows, mark }) {
    const count = view.periods.length, bottom = ticks[0], top = ticks[ticks.length - 1], plotTop = 12, plotHeight = 200, height = plotTop + plotHeight + 40;
    const left = Math.max(...ticks.map(t => textWidth(format(t, unit, true)))) + 10, right = 14 + room, plotWidth = Math.max(20, width - left - right), band = plotWidth / count;
    const x = i => isColumns || count === 1 ? left + band * (i + 0.5) : left + i * plotWidth / (count - 1);
    const y = value => plotTop + (top - value) / (top - bottom) * plotHeight;
    const chart = s("svg", {
      viewBox: `0 0 ${width} ${height}`, height, tabindex: 0, role: "img", "data-key": `${key}/time`,
      "aria-label": `${titleOf(data, visual, view.unit)}, ${count} periods. Use the arrow keys to read them.`,
    });
    for (const tick of ticks) {
      chart.append(
        s("line", { class: tick === 0 ? "axis" : "grid", x1: left, x2: left + plotWidth, y1: y(tick), y2: y(tick) }),
        s("text", { class: "number", x: left - 8, y: y(tick), "text-anchor": "end", "dominant-baseline": "central" }, format(tick, unit, true)));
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

    const cross = s("g", { style: { pointerEvents: "none" } });
    let current = -1;
    const show = (i, clientX, clientY) => {
      current = i;
      const period = view.periods[i], notes = period.complete || period.future ? [] : [{ value: "Not complete:", name: i === count - 1 ? `data until ${dateText(view.last, { day: "numeric", month: "short", year: "numeric" })}` : "the data starts later" }];
      cross.replaceChildren(...mark(i, { x, y, line: s("line", { class: "cross", x1: x(i), x2: x(i), y1: plotTop, y2: plotTop + plotHeight }) }));
      showTooltip(clientX, clientY, periodText(period.start, view.unit), [...tooltipRows(i), ...notes]);
    };
    const hide = () => { cross.replaceChildren(); mark(-1, { x, y }); hideTooltip(); };
    const zoom = i => {
      if (!view.canZoom || i < 0 || view.periods[i].future) return;
      selection.range = [view.periods[i].start, nextPeriod(view.periods[i].start, view.unit) - 1];
      render();
    };
    const nearest = event => {
      const box = chart.getBoundingClientRect(), position = (event.clientX - box.left) * width / box.width - left;
      return Math.max(0, Math.min(count - 1, isColumns || count === 1 ? Math.floor(position / band) : Math.round(position / plotWidth * (count - 1))));
    };
    // Called when everything is drawn, so that the pointer finds what lies on top.
    const finish = () => {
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
      return chart;
    };
    return { chart, x, y, left, plotTop, plotHeight, plotWidth, band, finish };
  }

  // The line that should be reached, with its number.
  function goalLine(goal, unit, from, to, y) {
    const text = `Goal ${format(goal, unit, true)}`;
    return [s("line", { class: "goal", x1: from, x2: to, y1: y, y2: y }), s("text", { class: "strong halo", x: to, y: y - 6, "text-anchor": "end" }, text)];
  }
  const twoTimes = (view, visual) => view.before && !(visual.change && visual.against) ? [h("ul", { class: "legend" }, [["var(--accent)", visual.against ? measureLabel(data, visual.measures[0]) : "Current"], ["var(--rest)", headOf(otherName(visual))]].map(([background, name]) => h("li", {}, h("span", {}, h("i", { class: "key", style: { background } }), name))))] : [];

  // What will probably come, and between which numbers it should be in 8 of 10 cases.
  function forecastRows(view, visual, i) {
    const { values, low, high } = view.forecast ?? { values: [] };
    return values[i] === null || values[i] === undefined ? [] : [{ value: exact(roughly(values[i], high[i] - low[i]), visual.unit), name: "forecast" }, { value: `${exact(roughly(low[i], high[i] - low[i]), visual.unit)} to ${exact(roughly(high[i], high[i] - low[i]), visual.unit)}`, name: "in 8 of 10 cases" }];
  }
  // 12,483.71 would sound as if somebody knew.
  const roughly = (value, width) => { const step = 10 ** Math.floor(Math.log10(width / 20 || Math.abs(value) / 1000 || 1)); return Number((Math.round(value / step) * step).toPrecision(12)); };

  function drawTime(view, visual, width, key) {
    const ahead = view.forecast ?? { values: [], low: [], high: [], from: null };
    const single = view.series.length === 1 && view.series[0].name === null, isColumns = visual.type === "columns", before = view.before ?? [];
    const values = [...view.series.flatMap(line => line.values), ...before, ...ahead.low, ...ahead.high, visual.goal].filter(v => v !== null && v !== undefined), count = view.periods.length;
    const fromZero = isColumns || view.isChange || isAdditive(visual.measures[0]) || visual.measures[0].kind === "different";
    const lowest = Math.min(...values), highest = Math.max(...values);
    const ticks = niceTicks(fromZero ? Math.min(0, lowest) : lowest, fromZero ? Math.max(0, highest) : highest);
    const bottom = ticks[0], top = ticks[ticks.length - 1];
    const lastIndex = single ? view.series[0].values.findLastIndex((v, i) => v !== null && view.periods[i].complete) : -1;
    const endText = single && !isColumns && lastIndex >= 0 ? format(view.series[0].values[lastIndex], visual.unit, true) : null;
    const columns = [];
    const frame = timeFrame(view, visual, width, key, ticks, {
      isColumns, room: endText && lastIndex === count - 1 ? textWidth(endText, 12, 600) : 0,
      tooltipRows: i => {
        const guess = forecastRows(view, visual, i);
        if (view.periods[i].future) return guess;
        const rows = view.series.map(l => ({ color: single ? null : color(l.slot), value: exact(l.values[i], visual.unit), name: guess.length ? "until now" : l.name, order: l.values[i] ?? -Infinity }));
        if (!single) rows.sort((a, b) => b.order - a.order);
        const now = view.series[0].values[i], old = before[i];
        if (old !== null && old !== undefined) rows.push({ value: exact(old, visual.unit), name: `${otherName(visual)}${now !== null && old ? `, ${changeText(now, old, visual.unit)}` : ""}` });
        return [...rows, ...guess];
      },
      mark: (i, { x, y, line }) => {
        columns.forEach((column, k) => { column.style.filter = k === i ? "brightness(1.12)" : ""; });
        const guessed = ahead.values[i] ?? null;
        return i < 0 || isColumns ? [] : [line, guessed === null ? null : s("circle", { class: "dot", r: 5, cx: x(i), cy: y(guessed), fill: "var(--accent)" }), ...view.series.filter(l => l.values[i] !== null).map(l => s("circle", { class: "dot", r: 5, cx: x(i), cy: y(l.values[i]), fill: single ? "var(--accent)" : color(l.slot) }))];
      },
    });
    const { chart, x, y, left, plotWidth, band } = frame, coming = ahead.values.map((v, i) => v === null ? -1 : i).filter(i => i >= 0);
    if (coming.length && !isColumns) {
      // The range opens where the past ends, so that it doesn't look like a new line.
      const start = ahead.from === null ? [] : [[x(ahead.from), y(ahead.last)]];
      chart.append(s("path", { class: "range", d: `M${[...start, ...coming.map(i => [x(i), y(ahead.high[i])]), ...[...coming].reverse().map(i => [x(i), y(ahead.low[i])])].join("L")}Z` }), s("path", { class: "line ahead", d: `M${[...start, ...coming.map(i => [x(i), y(ahead.values[i])])].join("L")}` }));
    }
    // Consecutive points form a stretch; a period without data, or one that isn't over yet, ends it.
    const stretch = (line, keep) => {
      const paths = [];
      let points = [];
      line.forEach((value, i) => {
        if (value !== null && keep(i)) points.push([x(i), y(value)]);
        if ((value === null || !keep(i) || i === count - 1) && points.length) { paths.push(points); points = []; }
      });
      return paths;
    };

    if (isColumns) {
      const thickness = Math.min(24, Math.max(1, band - 2));
      view.series[0].values.forEach((value, i) => {
        if (value === null) return;
        const column = s("path", { d: columnPath(x(i), y(Math.max(bottom, Math.min(0, top))), y(value), thickness), fill: "var(--accent)" });
        if (!view.periods[i].complete) column.classList.add("unfinished");
        columns[i] = column;
        chart.append(column);
      });
      for (const i of coming) {
        const wide = view.periods[i].future ? thickness : thickness * 0.5, ground = y(Math.max(bottom, Math.min(0, top)));
        chart.append(s("path", { class: "column ahead", d: columnPath(x(i), ground, y(ahead.values[i]), wide) }), s("path", { class: "whisker", d: `M${x(i)},${y(ahead.low[i])}V${y(ahead.high[i])}M${x(i) - 4},${y(ahead.low[i])}h8M${x(i) - 4},${y(ahead.high[i])}h8` }));
      }
      before.forEach((value, i) => { if (value !== null) chart.append(s("line", { class: "earlier", x1: x(i) - thickness / 2 - 2, x2: x(i) + thickness / 2 + 2, y1: y(value), y2: y(value) })); });
    } else {
      for (const points of stretch(before, () => true)) chart.append(s("path", { class: "line", stroke: "var(--rest)", d: `M${points.join("L")}` }));
      for (const line of view.series) {
        const stroke = single ? "var(--accent)" : color(line.slot), finished = i => view.periods[i].complete;
        if (single && fromZero && !view.before) for (const points of stretch(line.values, finished)) if (points.length > 1) chart.append(s("path", { class: "area", fill: stroke, d: `M${points[0][0]},${y(0)}L${points.join("L")}L${points[points.length - 1][0]},${y(0)}Z` }));
        for (const points of stretch(line.values, () => true)) if (points.length > 1) chart.append(s("path", { class: "line unfinished", stroke, d: `M${points.join("L")}` }));
        for (const points of stretch(line.values, finished)) chart.append(points.length > 1 ? s("path", { class: "line", stroke, d: `M${points.join("L")}` }) : s("circle", { class: "dot", r: 4, cx: points[0][0], cy: points[0][1], fill: stroke }));
        if (single && lastIndex >= 0) {
          chart.append(s("circle", { class: "dot", r: 5, cx: x(lastIndex), cy: y(line.values[lastIndex]), fill: stroke }));
          if (lastIndex === count - 1) chart.append(s("text", { class: "strong", x: x(lastIndex) + 9, y: y(line.values[lastIndex]), "dominant-baseline": "central", style: { fontWeight: 600 } }, endText));
        }
      }
    }
    if (visual.goal !== null && visual.goal !== undefined) chart.append(...goalLine(visual.goal, visual.unit, left, left + plotWidth, y(visual.goal)));
    frame.finish();
    return single ? [...twoTimes(view, visual), chart] : [legend(view.series, visual.by[1].dim, true), chart];
  }

  // Parts on top of each other for every period: as columns, as areas, or as shares of 100%.
  function drawStackedTime(view, visual, width, key) {
    const isShare = visual.type === "share", isArea = visual.type === "area", unit = isShare ? "%" : visual.unit, count = view.periods.length;
    const sums = view.periods.map((_p, i) => view.series.reduce((sum, l) => sum + Math.max(0, l.values[i] ?? 0), 0));
    const part = (line, i) => { const value = line.values[i] ?? 0; return isShare ? (sums[i] ? Math.max(0, value) / sums[i] : 0) : isArea ? Math.max(0, value) : value; };
    const lows = view.periods.map((_p, i) => view.series.reduce((sum, l) => sum + Math.min(0, part(l, i)), 0)), highs = view.periods.map((_p, i) => view.series.reduce((sum, l) => sum + Math.max(0, part(l, i)), 0));
    const ticks = isShare ? [0, 0.25, 0.5, 0.75, 1] : niceTicks(Math.min(0, ...lows), Math.max(0, ...highs)), groups = [];
    const frame = timeFrame(view, visual, width, key, ticks, {
      isColumns: !isArea, unit,
      tooltipRows: i => [...view.series].reverse().filter(l => l.values[i]).map(l => ({ color: color(l.slot), value: exact(l.values[i], visual.unit), name: `${l.name}${sums[i] ? `, ${percent(Math.max(0, l.values[i]) / sums[i] * 100)}` : ""}` })),
      mark: (i, { line }) => { groups.forEach((group, k) => { group.style.filter = k === i ? "brightness(1.12)" : ""; }); return i < 0 || !isArea ? [] : [line]; },
    });
    const { chart, x, y, band } = frame;
    if (isArea) {
      const level = view.periods.map(() => 0);
      for (const line of view.series) {
        const base = [...level];
        view.periods.forEach((_p, i) => { level[i] += part(line, i); });
        chart.append(s("path", { class: "layer", fill: color(line.slot), d: `M${level.map((v, i) => `${x(i)},${y(v)}`).join("L")}L${base.map((v, i) => `${x(i)},${y(v)}`).reverse().join("L")}Z` }));
      }
      // What isn't complete yet is paler, as in the other charts.
      view.periods.forEach((period, i) => { if (!period.complete && count > 1) { const [a, b] = i === 0 ? [x(0), x(1)] : [x(i - 1), x(i)]; chart.append(s("rect", { class: "veil", x: a, y: 0, width: b - a, height: y(ticks[0]) - 1 })); } });
    } else {
      const thickness = Math.min(30, Math.max(1, band - 3));
      view.periods.forEach((period, i) => {
        const group = s("g", { class: period.complete ? null : "unfinished" });
        for (const sign of [1, -1]) {
          const filled = view.series.filter(l => part(l, i) * sign > 0);
          let level = 0;
          filled.forEach((line, n) => {
            const next = level + part(line, i), isLast = n === filled.length - 1, gap = isLast ? 0 : Math.min(1.5, Math.abs(y(next) - y(level)) / 3) * sign;
            group.append(s("path", { fill: color(line.slot), d: isLast ? columnPath(x(i), y(level), y(next), thickness) : `M${x(i) - thickness / 2},${y(level)}V${y(next) + gap}H${x(i) + thickness / 2}V${y(level)}Z` }));
            level = next;
          });
        }
        groups[i] = group;
        chart.append(group);
      });
    }
    frame.finish();
    return [legend(view.series, visual.by[1].dim, false), chart];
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
    return [s("svg", { viewBox: `0 0 ${width} 24`, height: 24, "aria-hidden": "true" }, blocks), partsTable(view, parts, visual, key, view.whole)];
  }

  function partsTable(view, parts, visual, key, whole) {
    return h("table", { class: "parts" }, h("tbody", {}, parts.map(part => {
      const name = [h("i", { style: { background: color(part.slot) } }), part.name];
      return h("tr", {}, h("td", {}, part.code === null ? h("span", { class: "named" }, name) : h("button", {
        type: "button", class: "named", "data-key": `${key}/${part.code}`, "aria-pressed": String(isPicked(view.dim, part.code)), onclick: () => togglePick(view.dim, part.code),
      }, name)), h("td", {}, format(part.value, visual.unit, true)), h("td", {}, percent(part.value / whole * 100)));
    })));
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

  // Groups as columns, for a few of them or for an order such as the days of the week.
  function drawColumnGroups(view, visual, width, key) {
    const rows = view.groups, goal = visual.goal ?? null, plotTop = 20, plotHeight = 190, values = [...rows.flatMap(r => [r.value, r.before ?? 0]), goal ?? 0];
    const ticks = niceTicks(Math.min(0, ...values), Math.max(0, ...values)), bottom = ticks[0], top = ticks[ticks.length - 1];
    const left = Math.max(...ticks.map(t => textWidth(format(t, visual.unit, true)))) + 10, band = Math.max(4, (width - left - 4) / rows.length), thickness = Math.min(38, band * 0.68), height = plotTop + plotHeight + 26;
    const x = i => left + band * (i + 0.5), y = value => plotTop + (top - value) / (top - bottom) * plotHeight, fits = rows.every(r => textWidth(format(r.value, visual.unit, true)) < band - 4);
    const drawn = rows.map((row, i) => {
      const readout = () => [{ value: exact(row.value, visual.unit), name: view.whole ? `${percent(row.value / view.whole * 100)} of all` : null }, ...(row.before === null || row.before === undefined ? [] : [{ value: exact(row.before, visual.unit), name: `${otherName(visual)}${row.before ? `, ${changeText(row.value, row.before, visual.unit)}` : ""}` }])];
      const group = s("g", { ...pickable(`${key}/${row.code}`, `${row.name}: ${exact(row.value, visual.unit)}`, isPicked(view.dim, row.code), () => togglePick(view.dim, row.code)), ...tooltipEvents(row.name, readout) },
        s("rect", { class: "hit", x: x(i) - band / 2, y: 0, width: band, height, rx: 4, fill: "transparent" }), s("path", { class: "mark", d: columnPath(x(i), y(0), y(row.value), thickness), fill: "var(--accent)" }),
        row.before === null || row.before === undefined ? null : s("line", { class: "earlier", x1: x(i) - thickness / 2 - 3, x2: x(i) + thickness / 2 + 3, y1: y(row.before), y2: y(row.before) }),
        fits ? s("text", { class: "number", x: x(i), y: row.value < 0 ? y(row.value) + 14 : Math.min(y(row.value), y(row.before ?? row.value)) - 6, "text-anchor": "middle" }, format(row.value, visual.unit, true)) : null,
        s("text", { class: "strong", x: x(i), y: plotTop + plotHeight + 18, "text-anchor": "middle" }, shorten(row.name, band - 4)));
      if (row.faded) group.classList.add("faded");
      return group;
    });
    const grid = ticks.map(tick => [s("line", { class: tick === 0 ? "axis" : "grid", x1: left, x2: width, y1: y(tick), y2: y(tick) }), s("text", { class: "number", x: left - 8, y: y(tick), "text-anchor": "end", "dominant-baseline": "central" }, format(tick, visual.unit, true))]);
    return [s("svg", { viewBox: `0 0 ${width} ${height}`, height }, grid, drawn, goal === null ? null : goalLine(goal, visual.unit, left, width, y(goal)))];
  }

  function drawDonut(view, visual, width, key) {
    const parts = view.parts.filter(p => p.value > 0).sort((a, b) => (a.code === null) - (b.code === null) || b.value - a.value), whole = parts.reduce((sum, p) => sum + p.value, 0), size = Math.min(200, width), r = size / 2, inner = r * 0.62;
    const at = (turn, radius) => `${r + radius * Math.sin(turn * 2 * Math.PI)},${r - radius * Math.cos(turn * 2 * Math.PI)}`;
    let turn = 0;
    const arcs = parts.map(part => {
      const from = turn, share = part.value / whole, to = turn += Math.min(share, 0.99999), big = share > 0.5 ? 1 : 0;
      const events = tooltipEvents(part.name, () => [{ color: color(part.slot), value: exact(part.value, visual.unit), name: `${percent(share * 100)} of all` }]), path = s("path", { class: "slice mark", fill: color(part.slot), d: `M${at(from, r)}A${r},${r} 0 ${big} 1 ${at(to, r)}L${at(to, inner)}A${inner},${inner} 0 ${big} 0 ${at(from, inner)}Z` });
      return part.code === null ? s("g", events, path) : s("g", { ...pickable(`${key}/${part.code}`, `${part.name}: ${percent(share * 100)}`, isPicked(view.dim, part.code), () => togglePick(view.dim, part.code)), ...events }, path);
    });
    const ring = s("svg", { class: "ring", viewBox: `0 0 ${size} ${size}`, width: size, height: size, style: { width: `${size}px` } }, arcs,
      s("text", { class: "strong middle", x: r, y: r - 2, "text-anchor": "middle" }, format(view.whole, visual.unit, true)), s("text", { x: r, y: r + 16, "text-anchor": "middle" }, "in all"));
    return [h("div", { class: width < 430 ? "ringed tight" : "ringed" }, ring, partsTable(view, parts, visual, key, view.whole))];
  }

  // Rectangles that are as big as their share, put together so that they stay as square as possible.
  function drawTreemap(view, visual, width, key) {
    const height = 270, groups = view.groups.filter(g => g.value > 0), rest = view.other && view.other.value > 0 ? [{ code: null, name: `${view.other.count} more`, value: view.other.value }] : [], items = [...groups].sort((a, b) => b.value - a.value).concat(rest), whole = items.reduce((sum, g) => sum + g.value, 0);
    const [accent, surface] = ["--accent", "--surface"].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim()), highest = items[0].value, boxes = [];
    let x = 0, y = 0, w = width, t = height, left = items.map(g => ({ ...g, area: g.value / whole * width * height }));
    const worst = (row, side) => { const sum = row.reduce((a, g) => a + g.area, 0); return Math.max(...row.map(g => Math.max(side * side * g.area / (sum * sum), sum * sum / (side * side * g.area)))); };
    while (left.length) {
      const side = Math.min(w, t), row = [left[0]];
      while (row.length < left.length && worst([...row, left[row.length]], side) <= worst(row, side)) row.push(left[row.length]);
      const deep = row.reduce((a, g) => a + g.area, 0) / side;
      let along = 0;
      for (const g of row) { const long = g.area / deep; boxes.push(w >= t ? { ...g, x, y: y + along, w: deep, h: long } : { ...g, x: x + along, y, w: long, h: deep }); along += long; }
      if (w >= t) { x += deep; w -= deep; } else { y += deep; t -= deep; }
      left = left.slice(row.length);
    }
    return [s("svg", { viewBox: `0 0 ${width} ${height}`, height }, boxes.map(g => {
      const background = g.code === null ? mix(accent, surface, 0.12) : mix(accent, surface, 0.32 + 0.68 * g.value / highest), ink = contrast(background, "#ffffff") > contrast(background, "#0b0b0b") ? "#ffffff" : "#0b0b0b", room = g.w - 14;
      const events = tooltipEvents(g.name, () => [{ value: exact(g.value, visual.unit), name: `${percent(g.value / whole * 100)} of all` }]);
      const content = [s("rect", { class: "hit mark", x: g.x + 1, y: g.y + 1, width: Math.max(0, g.w - 2), height: Math.max(0, g.h - 2), rx: 3, fill: background }), room > 26 && g.h > 24 ? s("text", { x: g.x + 8, y: g.y + 18, style: { fill: ink, fontWeight: 600 } }, shorten(g.name, room)) : null, room > 26 && g.h > 42 ? s("text", { class: "number", x: g.x + 8, y: g.y + 34, style: { fill: ink } }, shorten(format(g.value, visual.unit, true), room)) : null];
      if (g.code === null) return s("g", events, content);
      const group = s("g", { ...pickable(`${key}/${g.code}`, `${g.name}: ${exact(g.value, visual.unit)}`, isPicked(view.dim, g.code), () => togglePick(view.dim, g.code)), ...events }, content);
      if (g.faded) group.classList.add("faded");
      return group;
    }))];
  }

  // Steps that get smaller, such as visits, baskets and orders. Each one says how many are left of the first.
  function drawFunnel(view, visual, width, key) {
    const rows = view.groups.filter(g => g.value > 0), highest = Math.max(...rows.map(g => g.value)), first = rows[0]?.value, rowHeight = 46, thickness = 30, labelWidth = Math.min(width * 0.34, Math.max(...rows.map(g => textWidth(g.name)))) + 12, right = textWidth("100%") + 12, space = width - labelWidth - right, middle = labelWidth + space / 2, sizeOf = g => Math.max(3, g.value / highest * space);
    return [s("svg", { viewBox: `0 0 ${width} ${rows.length * rowHeight}`, height: rows.length * rowHeight }, rows.map((g, i) => {
      const y = i * rowHeight + 8, size = sizeOf(g), next = rows[i + 1], text = format(g.value, visual.unit, true), isInside = textWidth(text) < size - 12, steps = [{ value: exact(g.value, visual.unit), name: `${percent(g.value / first * 100)} of the first` }, ...(i ? [{ value: percent(g.value / rows[i - 1].value * 100), name: `of ${rows[i - 1].name}` }] : [])];
      const group = s("g", { ...pickable(`${key}/${g.code}`, `${g.name}: ${exact(g.value, visual.unit)}`, isPicked(view.dim, g.code), () => togglePick(view.dim, g.code)), ...tooltipEvents(g.name, () => steps) },
        s("rect", { class: "hit", x: 0, y: i * rowHeight, width, height: rowHeight, rx: 4, fill: "transparent" }), next ? s("path", { class: "link", d: `M${middle - size / 2},${y + thickness}L${middle - sizeOf(next) / 2},${y + rowHeight}H${middle + sizeOf(next) / 2}L${middle + size / 2},${y + thickness}Z` }) : null,
        s("rect", { class: "mark", x: middle - size / 2, y, width: size, height: thickness, rx: 4, fill: "var(--accent)" }), s("text", { class: "strong", x: 0, y: y + thickness / 2, "dominant-baseline": "central" }, shorten(g.name, labelWidth - 12)),
        s("text", { class: isInside ? "number on" : "number strong", x: isInside ? middle : middle + size / 2 + 6, y: y + thickness / 2, "text-anchor": isInside ? "middle" : "start", "dominant-baseline": "central" }, text), s("text", { class: "number", x: width, y: y + thickness / 2, "text-anchor": "end", "dominant-baseline": "central" }, percent(Math.round(g.value / first * 100))));
      if (g.faded) group.classList.add("faded");
      return group;
    }))];
  }

  function drawWaterfall(view, visual, width, key) {
    const steps = [...view.steps.map(step => ({ ...step, label: step.start === undefined ? step.name : periodText(step.start, view.unit), short: step.start === undefined ? step.name : axisText(step.start, view.unit)[0] || axisText(step.start, view.unit)[1] })), { label: "Total", short: "Total", value: view.whole, from: 0, to: view.whole, isTotal: true }];
    const ticks = niceTicks(Math.min(0, ...steps.map(p => p.to)), Math.max(0, ...steps.map(p => p.to))), bottom = ticks[0], top = ticks[ticks.length - 1], plotTop = 20, plotHeight = 200, height = plotTop + plotHeight + 26, left = Math.max(...ticks.map(t => textWidth(format(t, visual.unit, true)))) + 10, band = (width - left - 4) / steps.length, thickness = Math.min(40, Math.max(2, band * 0.7));
    const x = i => left + band * (i + 0.5), y = value => plotTop + (top - value) / (top - bottom) * plotHeight, every = Math.max(1, Math.ceil(Math.max(...steps.map(p => Math.min(70, textWidth(p.short)))) / Math.max(1, band - 4))), fits = steps.every(p => textWidth(format(p.value, visual.unit, true)) < band);
    const drawn = steps.map((step, i) => {
      const [a, b] = [y(step.from), y(step.to)], events = tooltipEvents(step.label, () => step.isTotal ? [{ value: exact(step.value, visual.unit) }] : [{ value: `${step.value > 0 ? "+" : ""}${exact(step.value, visual.unit)}` }, { value: exact(step.to, visual.unit), name: "so far" }]);
      const content = [s("rect", { class: "hit", x: x(i) - band / 2, y: 0, width: band, height, rx: 4, fill: "transparent" }), i < steps.length - 1 ? s("line", { class: "cross", x1: x(i), x2: x(i + 1), y1: b, y2: b }) : null, s("rect", { class: "mark", x: x(i) - thickness / 2, y: Math.min(a, b), width: thickness, height: Math.max(1, Math.abs(a - b)), rx: Math.min(3, thickness / 4), fill: step.isTotal ? "var(--ink-2)" : step.value < 0 ? "var(--series-2)" : "var(--accent)" }),
        fits ? s("text", { class: "number", x: x(i), y: Math.min(a, b) - 6, "text-anchor": "middle" }, format(step.value, visual.unit, true)) : null, i % every === 0 || step.isTotal ? s("text", { class: "strong", x: x(i), y: plotTop + plotHeight + 18, "text-anchor": "middle" }, shorten(step.short, Math.max(24, band * every - 4))) : null];
      if (step.code === undefined || step.code === null) return s("g", events, content);
      const group = s("g", { ...pickable(`${key}/${step.code}`, `${step.label}: ${exact(step.value, visual.unit)}`, isPicked(view.dim, step.code), () => togglePick(view.dim, step.code)), ...events }, content);
      if (step.faded) group.classList.add("faded");
      return group;
    });
    const grid = ticks.map(tick => [s("line", { class: tick === 0 ? "axis" : "grid", x1: left, x2: width, y1: y(tick), y2: y(tick) }), s("text", { class: "number", x: left - 8, y: y(tick), "text-anchor": "end", "dominant-baseline": "central" }, format(tick, visual.unit, true))]);
    const names = [["var(--accent)", "More"], ...(steps.some(p => !p.isTotal && p.value < 0) ? [["var(--series-2)", "Less"]] : []), ["var(--ink-2)", "Total"]];
    return [h("ul", { class: "legend" }, names.map(([background, name]) => h("li", {}, h("span", {}, h("i", { style: { background } }), name)))), s("svg", { viewBox: `0 0 ${width} ${height}`, height }, grid, drawn)];
  }

  function drawScatter(view, visual, width, key) {
    const names = visual.measures.map(m => measureLabel(data, m)), xs = view.points.map(p => p.x), ys = view.points.map(p => p.y), ticksOf = values => niceTicks(Math.min(...values) > 0 && Math.min(...values) < Math.max(...values) * 0.35 ? 0 : Math.min(...values), Math.max(...values));
    const across = ticksOf(xs), up = ticksOf(ys), left = Math.max(...up.map(t => textWidth(format(t, unitOf(visual, 1), true)))) + 10, plotTop = 24, plotHeight = 230, height = plotTop + plotHeight + 42, plotWidth = width - left - 14;
    const x = value => left + (value - across[0]) / (across[across.length - 1] - across[0]) * plotWidth, y = value => plotTop + (up[up.length - 1] - value) / (up[up.length - 1] - up[0]) * plotHeight, taken = [];
    const grid = [up.map(t => [s("line", { class: t === 0 ? "axis" : "grid", x1: left, x2: left + plotWidth, y1: y(t), y2: y(t) }), s("text", { class: "number", x: left - 8, y: y(t), "text-anchor": "end", "dominant-baseline": "central" }, format(t, unitOf(visual, 1), true))]), across.map(t => s("text", { class: "number", x: x(t), y: plotTop + plotHeight + 18, "text-anchor": "middle" }, format(t, unitOf(visual), true)))];
    const dots = [...view.points].reverse().map(p => {
      const group = s("g", { ...pickable(`${key}/${p.code}`, `${p.name}: ${exact(p.x, unitOf(visual))}, ${exact(p.y, unitOf(visual, 1))}`, isPicked(view.dim, p.code), () => togglePick(view.dim, p.code)), ...tooltipEvents(p.name, () => [{ value: exact(p.x, unitOf(visual)), name: names[0] }, { value: exact(p.y, unitOf(visual, 1)), name: names[1] }]) }, s("circle", { class: "hit", cx: x(p.x), cy: y(p.y), r: 12, fill: "transparent" }), s("circle", { class: "dot mark", cx: x(p.x), cy: y(p.y), r: 5.5, fill: "var(--accent)" }));
      if (p.faded) group.classList.add("faded");
      return group;
    });
    // The names of those that stand out, as long as they don't cover each other.
    for (const p of view.points) taken.push([x(p.x) - 5, y(p.y) - 5, x(p.x) + 5, y(p.y) + 5]);
    const farthest = [...view.points].sort((p, q) => Math.max(q.x / (Math.max(...xs) || 1), q.y / (Math.max(...ys) || 1)) - Math.max(p.x / (Math.max(...xs) || 1), p.y / (Math.max(...ys) || 1))).slice(0, 12);
    const labels = farthest.flatMap(p => { const name = shorten(p.name, 110), w = textWidth(name), isLeft = x(p.x) + 10 + w > left + plotWidth, from = isLeft ? x(p.x) - 10 - w : x(p.x) + 10, box = [from - 3, y(p.y) - 9, from + w + 3, y(p.y) + 9]; if (taken.some(o => box[0] < o[2] && o[0] < box[2] && box[1] < o[3] && o[1] < box[3])) return []; taken.push(box); return [s("text", { class: "strong", x: from, y: y(p.y), "dominant-baseline": "central", style: { pointerEvents: "none" } }, name)]; });
    return [s("svg", { viewBox: `0 0 ${width} ${height}`, height }, grid, s("text", { x: 0, y: 10 }, `${names[1]} ↑`), s("text", { x: left + plotWidth, y: height - 4, "text-anchor": "end" }, `${names[0]} →`), dots, labels)];
  }

  function drawSpread(view, visual, width) {
    const highest = Math.max(...view.bins.map(b => b.count)), ticks = niceTicks(0, highest).filter(Number.isInteger), top = ticks[ticks.length - 1], left = Math.max(...ticks.map(t => textWidth(format(t, null, true)))) + 10, plotTop = 26, plotHeight = 190, height = plotTop + plotHeight + 26, band = (width - left - 8) / view.bins.length;
    const y = count => plotTop + (top - count) / top * plotHeight, low = view.bins[0].from, high = view.bins[view.bins.length - 1].to, x = value => left + (value - low) / (high - low) * band * view.bins.length, edges = [...view.bins.map(b => b.from), high], every = Math.max(1, Math.ceil((Math.max(...edges.map(e => textWidth(format(e, null, true)))) + 14) / band));
    const bars = view.bins.map((bin, i) => s("g", tooltipEvents(`${exact(bin.from)} to ${exact(bin.to)}`, () => [{ value: bin.count.toLocaleString(), name: `rows, ${percent(bin.count / view.count * 100)}` }]), s("rect", { x: left + i * band, y: plotTop, width: band, height: plotHeight, fill: "transparent" }), bin.count ? s("path", { class: "mark", d: columnPath(left + (i + 0.5) * band, y(0), y(bin.count), Math.max(1, band - 2)), fill: "var(--accent)" }) : null));
    return [s("svg", { viewBox: `0 0 ${width} ${height}`, height }, ticks.map(t => [s("line", { class: t === 0 ? "axis" : "grid", x1: left, x2: width - 8, y1: y(t), y2: y(t) }), s("text", { class: "number", x: left - 8, y: y(t), "text-anchor": "end", "dominant-baseline": "central" }, format(t, null, true))]), bars, edges.map((edge, i) => i % every ? null : s("text", { class: "number", x: x(edge), y: plotTop + plotHeight + 18, "text-anchor": "middle" }, format(edge, null, true))),
      s("line", { class: "goal", x1: x(view.middle), x2: x(view.middle), y1: plotTop - 6, y2: plotTop + plotHeight }), s("text", { class: "strong", x: x(view.middle), y: plotTop - 12, "text-anchor": x(view.middle) > width * 0.8 ? "end" : x(view.middle) < width * 0.2 ? "start" : "middle" }, `Half are below ${format(view.middle, null, true)}`))];
  }

  function drawMatrix(view, visual, _width, key) {
    const cell = (value, isSum) => h("td", { class: isSum ? "sum" : null }, value === null ? "" : exact(value, visual.unit)), name = row => view.unit ? periodText(row.code, view.unit) : h("button", { type: "button", "data-key": `${key}/${row.code}`, "aria-pressed": String(isPicked(view.dim, row.code)), onclick: () => togglePick(view.dim, row.code) }, row.name);
    return [h("div", { class: "scroll" }, h("table", { class: "matrix" }, h("thead", {}, h("tr", {}, h("th", {}), view.columns.map(c => h("th", { scope: "col" }, c.name)), h("th", { scope: "col", class: "sum" }, "All"))),
      h("tbody", {}, view.rows.map(row => h("tr", {}, h("th", { scope: "row" }, name(row)), row.values.map(value => cell(value, false)), cell(row.total, true))), h("tr", { class: "sum" }, h("th", { scope: "row" }, "All"), view.columns.map(c => cell(c.total, true)), cell(view.whole, true)))))];
  }

  // ---------------------------------------------------------------- pivot tables

  const MOST_LINES = 1000, MOST_CELLS = 160, WEEKDAYS = [5, 6, 7, 8, 9, 10, 11]; // 1970-01-05 was a Monday
  function groupName(visual, position, code) {
    const d = visual.by[position], dim = data.dims[d.dim];
    if (dim.type !== "date") return dim.values[code];
    if (code === Infinity || code === null) return "(no date)";
    if (!isCyclic(visual.by, d)) return periodText(code, d.unit);
    return d.unit === "weekday" ? dateText(WEEKDAYS[code], { weekday: "long" }) : d.unit === "month" ? dateText(Date.UTC(2001, code, 1) / DAY, { month: "long" }) : d.unit === "quarter" ? `Q${code + 1}` : String(code);
  }

  // The heads above the columns, one line for each level. A group reaches over everything in it.
  function pivotHeads(view, visual, shown) {
    const levels = visual.across ?? 0, names = visual.measures.map(m => measureLabel(data, m)), several = names.length > 1 || !levels, lines = [];
    for (let level = 1; level <= levels; level++) {
      const line = [];
      for (const column of shown) {
        if (column.level < level - 1) continue;
        const last = line.at(-1);
        if (column.level === level - 1) line.push({ text: column.level ? "Total" : "All", down: levels - level + 1, wide: names.length, column, isSum: true });
        else if (last?.under && last.under === JSON.stringify(column.path.slice(0, level))) last.wide += names.length;
        else line.push({ text: groupName(visual, view.split + level - 1, column.path[level - 1]), under: JSON.stringify(column.path.slice(0, level)), wide: names.length, column: level === levels ? column : null });
      }
      lines.push(line);
    }
    if (several) lines.push(shown.flatMap(column => names.map((text, measure) => ({ text, wide: 1, column, measure, isSum: levels > 0 && column.level < levels }))));
    return { lines, several };
  }

  function foldsOf(view, key) {
    const folds = state.folds.get(key) ?? { open: view.rows.length <= 300, turned: new Set() };
    state.folds.set(key, folds);
    return folds;
  }
  const isOpen = (folds, row) => folds.open !== folds.turned.has(row.path.join("|"));

  function drawPivot(view, visual, _width, key) {
    const names = visual.measures.map(m => measureLabel(data, m)), sort = state.sorts.get(key), folds = foldsOf(view, key), all = [...view.columns, { id: 0, level: 0, path: [], isGroup: true }], shown = all.length * names.length > MOST_CELLS ? [...all.slice(0, Math.max(1, Math.floor(MOST_CELLS / names.length)) - 1), all.at(-1)] : all;
    const { lines, several } = pivotHeads(view, visual, shown), unitAt = m => visual.part && isAdditive(visual.measures[m]) ? "%" : unitOf(visual, m), groups = view.rows.some(row => row.isGroup);
    const sorted = (column, measure) => sort && sort.column === column.id && sort.measure === measure ? sort.direction : 0;
    const turn = (column, measure) => { state.sorts.set(key, { column: column.id, measure, direction: sorted(column, measure) ? -sorted(column, measure) : -1 }); render(); };
    const head = (cell, isLast) => {
      const sorts = cell.column && (cell.measure !== undefined || !several) && (isLast || cell.down), measure = cell.measure ?? 0, direction = sorts ? sorted(cell.column, measure) : 0;
      return h("th", { scope: "col", colspan: cell.wide > 1 ? cell.wide : null, rowspan: cell.down > 1 ? cell.down : null, class: [cell.isSum ? "sum" : "", cell.under && !isLast ? "over" : ""].join(" ").trim() || null, "aria-sort": direction ? direction > 0 ? "ascending" : "descending" : null },
        sorts ? h("button", { type: "button", "data-key": `${key}/sort/${cell.column.id}/${measure}`, onclick: () => turn(cell.column, measure) }, cell.text + (direction ? direction > 0 ? " ↑" : " ↓" : "")) : cell.text);
    };
    const visible = [];
    let closed = Infinity;
    for (const row of view.rows) {
      if (row.level > closed) continue;
      closed = row.isGroup && !isOpen(folds, row) ? row.level : Infinity;
      visible.push(row);
    }
    const corner = h("th", { scope: "col", rowspan: lines.length > 1 ? lines.length : null, class: "corner" }, h("span", {}, visual.by.slice(0, view.split).map(d => d.unit ?? data.dims[d.dim].label).map((text, i) => i ? inSentence(text) : text.charAt(0).toUpperCase() + text.slice(1)).join(", ")),
      groups ? h("button", { type: "button", class: "icon", title: folds.open ? "Close all groups" : "Open all groups", "aria-label": folds.open ? "Close all groups" : "Open all groups", onclick: () => { state.folds.set(key, { open: !folds.open, turned: new Set() }); render(); } }, sign(folds.open ? "less" : "plus")) : null);
    // Below each other, 1,262.30 and 727.95 are easier to compare than 1,262.3 and 727.95.
    const digits = names.map((_name, m) => unitAt(m) !== "%" && [...visible.slice(0, 200), { id: 0 }].some(row => shown.some(c => !Number.isInteger(+((view.value(row.id, c.id, m) ?? 0).toFixed(4))))) ? 2 : 0);
    const written = (value, m) => unitAt(m) === "%" || Math.abs(value) < 1 && digits[m] ? exact(value, unitAt(m)) : value.toLocaleString(undefined, { minimumFractionDigits: digits[m], maximumFractionDigits: digits[m] }) + (unitAt(m) ? `\u00a0${unitAt(m)}` : "");
    // In the app a number opens the rows behind it.
    const cell = (row, column, m) => {
      const value = view.value(row.id, column.id, m), text = value === null ? "" : written(value, m);
      const opens = data.pivot && value !== null;
      return h("td", { class: column.level < (visual.across ?? 0) || !row.level ? "sum" : null, onclick: opens ? () => behind(view, visual, row, column, m) : null }, opens ? h("button", { type: "button", class: "cell" }, text) : text);
    };
    const line = row => h("tr", { class: row.isGroup ? "group" : null }, h("th", { scope: "row", style: { "--level": row.level - 1 } }, row.isGroup ? h("button", { type: "button", class: "fold", "data-key": `${key}/fold/${row.path.join("|")}`, "aria-expanded": String(isOpen(folds, row)), onclick: () => { const at = row.path.join("|"); folds.turned.has(at) ? folds.turned.delete(at) : folds.turned.add(at); render(); } }, sign("open"), groupName(visual, row.level - 1, row.path.at(-1))) : h("span", { class: groups ? "leaf" : null }, groupName(visual, row.level - 1, row.path.at(-1)))),
      shown.flatMap(column => names.map((_name, m) => cell(row, column, m))));
    view.cut = [Math.max(0, visible.length - MOST_LINES), all.length - shown.length];
    return [h("div", { class: "scroll" }, h("table", { class: "pivot" }, h("thead", {}, lines.map((some, i) => h("tr", {}, i ? null : corner, some.map(c => head(c, i === lines.length - 1))))),
      h("tbody", {}, visible.slice(0, MOST_LINES).map(line), h("tr", { class: "sum" }, h("th", { scope: "row" }, "All"), shown.flatMap(column => names.map((_name, m) => cell({ id: 0, level: 0, path: [] }, column, m)))))))];
  }

  // What the app needs to find the rows that a number of the pivot table stands for.
  function behind(view, visual, row, column, m) {
    const conditions = [...row.path.map((code, i) => [i, code]), ...column.path.map((code, i) => [view.split + i, code])].map(([position, code]) => {
      const d = visual.by[position], dim = data.dims[d.dim];
      return { column: dim.name, name: groupName(visual, position, code), ...(dim.type !== "date" ? { values: [code === dim.blank ? null : dim.values[code]] } : code === Infinity ? { values: [null] } : isCyclic(visual.by, d) ? { part: d.unit, is: code } : { from: code, to: nextPeriod(code, d.unit) - 1 }) };
    });
    window.parent.postMessage({ pandexai: "behind", conditions: [...conditions, ...chosenFilters()], measure: measureText(data, visual.measures[m]), label: measureLabel(data, visual.measures[m]), value: exact(view.value(row.id, column.id, m), visual.part && isAdditive(visual.measures[m]) ? "%" : unitOf(visual, m)) }, "*");
  }
  const chosenFilters = () => [...(selection.range ? [{ column: data.dims[data.date].name, from: selection.range[0], to: selection.range[1] }] : []), ...[...selection.picks].filter(([, codes]) => codes.size).map(([dim, codes]) => ({ column: data.dims[dim].name, values: [...codes].map(code => code === data.dims[dim].blank ? null : data.dims[dim].values[code]) }))];

  // The app says what the pivot table should show, with the names of the columns. A formula without a name can
  // only stay what it was.
  const given = structuredClone(data.visuals[0]?.measures ?? []);
  function showPivot(wish) {
    const dimOf = f => { const dim = data.dims.findIndex(d => d.name === f.name); return dim < 0 ? null : { dim, ...(f.unit ? { unit: f.unit } : {}) }; };
    const measureOf = v => {
      if (v.own !== undefined) return structuredClone(given[v.own] ?? null);
      if (v.figure) return structuredClone(data.figures?.find(f => f.figure === v.figure) ?? null);
      if (v.kind === "rows") return { kind: "rows", ...(data.tables ? { table: Math.max(0, data.tables.findIndex(t => t.name === v.table)) } : {}) };
      const isDim = v.kind === "different", at = (isDim ? data.dims : data.amounts).findIndex(c => c.name === v.name);
      return at < 0 ? null : { kind: v.kind, [isDim ? "dim" : "amount"]: at, ...(data.tables ? { table: isDim ? data.dims[at].tables[0] : data.amounts[at].table } : {}) };
    };
    const by = [...wish.rows, ...wish.columns].map(dimOf), measures = wish.values.map(measureOf), filters = wish.filters.map(name => data.dims.findIndex(d => d.name === name));
    if ([...by, ...measures].includes(null) || filters.includes(-1)) return window.parent.postMessage({ pandexai: "missing" }, "*");
    data.visuals = [{ ...data.visuals[0], type: "pivot", title: null, measures, by, across: wish.columns.length, part: wish.part ?? null, order: wish.order ?? null, top: wish.top ?? null, unit: null }];
    data.filters = filters;
    for (const dim of [...selection.picks.keys()]) if (!filters.includes(dim)) selection.picks.delete(dim);
    state.sorts.clear();
    state.folds.clear();
    render();
    window.parent.postMessage({ pandexai: "shown", chosen: chosenFilters() }, "*");
  }

  // Countries and regions get darker the more there is, cities a bigger dot.
  function drawMap(view, visual, width, key) {
    const drawing = data.maps[view.dim], { width: W, height: H } = drawing, scale = Math.max(W / width, H / 460), values = view.groups.map(g => g.value), high = Math.max(...values), low = Math.min(...values), isPoints = drawing.kind === "cities";
    const [accent, surface] = ["--accent", "--surface"].map(name => getComputedStyle(document.documentElement).getPropertyValue(name).trim()), from = Math.min(0, low), shade = value => mix(accent, surface, high === from ? 0.7 : 0.14 + 0.86 * (value - from) / (high - from));
    const most = Math.min(30, width / 20) * scale, size = value => Math.max(3.5 * scale, Math.sqrt(Math.max(0, value) / (high || 1)) * most);
    const marks = [...view.groups].sort((a, b) => b.value - a.value).map(g => {
      const spot = drawing.places[g.code], mark = isPoints ? s("circle", { class: "mark point", cx: spot[0], cy: spot[1], r: size(g.value) }) : s("path", { class: "mark shape", d: spot, fill: shade(g.value) });
      const share = view.whole ? percent(g.value / view.whole * 100) : null, group = s("g", { ...pickable(`${key}/${g.code}`, `${g.name}: ${exact(g.value, visual.unit)}`, isPicked(view.dim, g.code), () => togglePick(view.dim, g.code)), ...tooltipEvents(g.name, () => [{ value: exact(g.value, visual.unit), name: share && `${share} of all` }]) }, mark);
      if (g.faded) group.classList.add("faded");
      return group;
    });
    // The names of the biggest cities, where they don't cover each other.
    const taken = [], names = !isPoints ? [] : [...view.groups].sort((a, b) => b.value - a.value).slice(0, 14).map(g => {
      const [x, y] = drawing.places[g.code], wide = textWidth(g.name) * scale, tall = 16 * scale, left = x + size(g.value) + 4 * scale, box = [left, y - tall / 2, left + wide, y + tall / 2];
      if (box[2] > W + 200 || taken.some(t => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])) return null;
      taken.push(box);
      return s("text", { class: "strong halo", x: left, y, "dominant-baseline": "central", style: { fontSize: `${12 * scale}px` } }, g.name);
    });
    const chart = s("svg", { class: "map", viewBox: `0 0 ${W} ${H}`, height: Math.round(H / scale) }, s("path", { class: "land", d: drawing.land }), drawing.empty ? s("path", { class: "land empty", d: drawing.empty }) : null, drawing.borders ? s("path", { class: "borders", d: drawing.borders }) : null, marks, names);
    const legendOf = isPoints ? null : h("div", { class: "ramp" }, h("span", {}, format(from, visual.unit, true)), h("i", { style: { background: `linear-gradient(to right, ${shade(from)}, ${shade((from + high) / 2)}, ${shade(high)})` } }), h("span", {}, format(high, visual.unit, true)));
    return [chart, legendOf].filter(Boolean);
  }

  // The numbers of any view as rows and columns, for "Show as table" and for the table visual.
  function gridOf(view, visual) {
    const names = visual.measures.map(m => measureLabel(data, m)), unit = visual.unit, own = names.map((_name, i) => unitOf(visual, i));
    if (view.kind === "spread") return { head: ["From", "To", "Rows"], rows: view.bins.map(b => ({ name: exact(b.from), key: b.from, values: [b.to, b.count], units: [null, null] })) };
    if (view.kind === "scatter") return { head: [data.dims[view.dim].label, ...names], dim: view.dim, rows: view.points.map(p => ({ name: p.name, code: p.code, faded: p.faded, values: [p.x, p.y], units: own })) };
    if (view.kind === "waterfall") return { head: [view.unit ? view.unit.charAt(0).toUpperCase() + view.unit.slice(1) : data.dims[view.dim].label, names[0], "So far"], rows: view.steps.map(p => ({ name: p.name ?? periodText(p.start, view.unit), key: p.start, code: p.code, values: [p.value, p.to] })), total: { name: "Total", values: [view.whole] }, dim: view.unit ? undefined : view.dim };
    if (view.kind === "pivot") {
      const columns = [...view.columns, { id: 0, path: [] }], nameOf = (path, from) => path.map((code, i) => groupName(visual, from + i, code)).join(" / "), all = { id: 0, path: [] };
      const valuesOf = row => columns.flatMap(c => names.map((_n, m) => view.value(row.id, c.id, m)));
      return { head: [nameOf([], 0), ...columns.flatMap(c => names.map(n => [nameOf(c.path, view.split) || (visual.across ? "All" : ""), names.length > 1 || !visual.across ? n : ""].filter(Boolean).join(", ")))], rows: view.rows.map(row => ({ name: nameOf(row.path, 0), values: valuesOf(row) })), total: { name: "All", values: valuesOf(all) } };
    }
    if (view.kind === "matrix") return { head: ["", ...view.columns.map(c => c.name), "All"], rows: view.rows.map(r => ({ name: r.name ?? periodText(r.code, view.unit), key: view.unit ? r.code : undefined, code: view.unit ? null : r.code, values: [...r.values, r.total] })), total: { name: "All", values: [...view.columns.map(c => c.total), view.whole] }, dim: view.unit ? undefined : view.dim };
    if (view.kind === "time" && view.before) {
      return { head: [view.unit.charAt(0).toUpperCase() + view.unit.slice(1), names[0], headOf(otherName(visual))], rows: view.periods.map((p, i) => ({ name: periodText(p.start, view.unit) + (p.complete ? "" : " (not complete)"), key: p.start, values: [view.series[0].values[i], view.before[i]] })) };
    }
    if (view.kind === "time" && view.forecast) {
      const { values, low, high } = view.forecast;
      return { head: [view.unit.charAt(0).toUpperCase() + view.unit.slice(1), names[0], "Forecast", "Low", "High"], rows: view.periods.map((p, i) => ({ name: periodText(p.start, view.unit) + (p.complete || p.future ? "" : " (not complete)"), key: p.start, values: [view.series[0].values[i] ?? undefined, ...[values, low, high].map(some => some[i] ?? undefined)] })) };
    }
    if (view.kind === "time") {
      const heads = view.series.map(l => l.name ?? names[0]);
      return { head: [view.unit.charAt(0).toUpperCase() + view.unit.slice(1), ...heads], rows: view.periods.map((p, i) => ({ name: periodText(p.start, view.unit) + (p.complete ? "" : " (not complete)"), key: p.start, values: view.series.map(l => l.values[i]) })) };
    }
    if (view.kind === "groups" || view.kind === "stacked" || view.kind === "map") {
      const label = data.dims[view.dim].label, rows = view.groups.map(g => ({ name: g.name, code: g.code, faded: g.faded, values: [g.value, ...(g.parts || []), ...(view.ranges || visual.against ? [g.before] : [])] }));
      if (view.other) rows.push({ name: `${view.other.count} more`, values: [view.other.value] });
      const total = view.whole === null ? null : { name: "Total", values: [view.whole] };
      return { head: [label, names[0], ...(view.series || []).map(x => x.name), ...(view.ranges || visual.against ? [headOf(otherName(visual))] : [])], rows, total, dim: view.dim };
    }
    if (view.kind === "share") return { head: [data.dims[view.dim].label, names[0], "Share"], dim: view.dim, rows: view.parts.map(p => ({ name: p.name, code: p.code, values: [p.value, p.value / view.whole], units: [unit, "%"] })), total: { name: "Total", values: [view.whole] } };
    if (view.kind === "heat") return { head: ["", ...view.columns], rows: view.rows.map((name, r) => ({ name, values: view.cells[r] })) };
    const isTime = view.unit !== null;
    if (view.columns) {
      const units = view.columns.map(c => c.shows === "change" ? "%" : own[c.measure]), heads = view.columns.map(c => c.shows === "before" ? "A year before" : c.shows === "change" && !visual.change ? "Change" : names[c.measure]);
      return {
        head: [isTime ? view.unit.charAt(0).toUpperCase() + view.unit.slice(1) : data.dims[view.dim].label, ...heads], changes: view.columns.map(c => c.shows === "change"), dim: isTime ? undefined : view.dim,
        rows: view.groups.map(g => ({ name: isTime ? periodText(g.code, view.unit) + (g.complete ? "" : " (not complete)") : g.name, key: g.code, code: isTime ? null : g.code, faded: g.faded, values: g.values, units })), total: view.totals ? { name: "All", values: view.totals, units } : null,
      };
    }
    return {
      head: [isTime ? view.unit.charAt(0).toUpperCase() + view.unit.slice(1) : data.dims[view.dim].label, ...names], dim: isTime ? undefined : view.dim, hidden: view.hidden,
      rows: view.groups.map(g => ({ name: isTime ? periodText(g.code, view.unit) : g.name, key: g.code, code: isTime ? null : g.code, faded: g.faded, values: g.values, units: own })),
      total: { name: "All", values: view.totals, units: own },
    };
  }

  function drawGrid(view, visual, _width, key) {
    const grid = gridOf(view, visual), sort = state.sorts.get(key);
    const rows = [...grid.rows];
    if (sort) rows.sort((a, b) => {
      const [p, q] = sort.column === 0 ? [a.key ?? a.name, b.key ?? b.name] : [a.values[sort.column - 1] ?? -Infinity, b.values[sort.column - 1] ?? -Infinity];
      return (typeof p === "string" ? p.localeCompare(q) : p - q) * sort.direction;
    });
    // A quiet bar behind the numbers of a table shows at a glance where the big ones are.
    const highest = grid.head.slice(1).map((_head, i) => visual.type === "table" && !grid.changes?.[i] && rows.length > 1 && rows.every(row => (row.values[i] ?? 0) >= 0) ? Math.max(...rows.map(row => row.values[i] ?? 0)) : 0);
    const written = (row, i) => { const value = row.values[i], unit = row.units ? row.units[i] : visual.unit; return grid.changes?.[i] && value ? `${value > 0 ? "▲" : "▼"} ${percent(Math.abs(value) * 100)}` : exact(value, unit); };
    const cells = row => grid.head.slice(1).map((_head, i) => h("td", { class: highest[i] && row !== grid.total ? "barred" : null, style: highest[i] && row !== grid.total ? { "--part": `${Math.round((row.values[i] ?? 0) / highest[i] * 100)}%` } : {} }, row.values[i] === undefined ? "" : written(row, i)));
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
    if (view.kind === "heat" || view.kind === "matrix") return !view.rows.length;
    if (view.kind === "scatter") return !view.points.length;
    if (view.kind === "pivot") return !view.count;
    if (view.kind === "spread") return !view.bins.length;
    if (view.kind === "waterfall") return !view.steps.length;
    return !view.groups.length;
  }

  const DRAWN_BY = { time: drawTime, groups: drawGroups, stacked: drawGroups, share: drawShare, map: drawMap, heat: drawHeat, matrix: drawMatrix, scatter: drawScatter, spread: drawSpread, waterfall: drawWaterfall, pivot: drawPivot };
  function drawVisual(chosen, key, width) {
    const visual = withUnit(chosen), view = viewOf(data, visual, selection, chosen.type === "pivot" ? state.sorts.get(key) : null), asTable = visual.type === "table" || state.tables.has(key);
    if (visual.type === "text") return { view, content: [h("p", { class: "words" }, visual.words)] };
    if (isEmpty(view)) return { view, content: [h("p", { class: "empty" }, "No data for this selection.")] };
    const special = view.kind === "time" ? visual.by.length === 2 && visual.type !== "line" ? drawStackedTime : null : { donut: drawDonut, treemap: drawTreemap, funnel: drawFunnel, columns: drawColumnGroups }[visual.type];
    return { view, content: (asTable ? drawGrid : special ?? DRAWN_BY[view.kind])(view, view.isChange ? { ...visual, unit: "%" } : visual, width, key) };
  }

  function rangeText([from, to]) {
    const sameYear = new Date(from * DAY).getUTCFullYear() === new Date(to * DAY).getUTCFullYear();
    return `${dateText(from, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) })} to ${dateText(to, { day: "numeric", month: "short", year: "numeric" })}`;
  }

  function drawCard(chosen, width) {
    const visual = withUnit(chosen), view = viewOf(data, visual, selection), change = view.change, goal = visual.goal ?? null;
    const parts = [h("p", { class: "label", title: meaningsOf(visual).map(([name, meaning]) => `${name}: ${meaning}`).join("\n") || null }, titleOf(data, visual)), h("p", { class: "value", title: exact(view.value, visual.unit) }, format(view.value, visual.unit, true))];
    if (goal) {
      const reached = view.value === null ? 0 : view.value / goal, box = h("div", { class: "progress" }, h("i", { style: { width: `${Math.min(100, Math.max(0, reached * 100))}%` } }));
      parts.push(box, h("p", { class: "change" }, h("b", {}, percent(reached * 100)), ` of the goal of ${format(goal, visual.unit, true)}`));
    }
    if (change) {
      const short = { day: "numeric", month: "short" };
      const when = visual.against ? `vs ${otherName(visual)}, ${format(change.valueBefore, visual.unit, true)}` : view.ranges ? `${rangeText(view.ranges.now)} vs the year before` : view.unit === "week" ? `week of ${dateText(change.start, short)} vs ${dateText(change.startBefore, short)}`
        : `${periodText(change.start, view.unit)} vs ${periodText(change.startBefore, view.unit)}`;
      parts.push(h("p", { class: "change" }, h("b", {}, changeText(change.value, change.valueBefore, visual.unit)), ` ${when}`));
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
    const dim = data.dims[index], picked = selection.picks.get(index) || new Set(), counted = { kind: "rows", ...(data.tables ? { table: dim.tables[0] } : {}) };
    const text = !picked.size ? "All" : picked.size === 1 ? dim.values[[...picked][0]] : `${picked.size} selected`;
    return choice(`d${index}`, [`${dim.label}: `, h("b", {}, text)], picked.size > 0, () => {
      const sizes = addUp(data, matchingLines(data, selection, index), counted, i => dim.codes[i]);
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
    const owner = ownerOf(data), rows = matchingLines(data, selection).filter(i => !owner || owner[i] === 0), shown = data.counts ? rows.reduce((sum, i) => sum + data.counts[i], 0) : rows.length;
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

  function usualSize(visual) {
    const isTime = visual.by[0]?.unit !== undefined, wide = isTime ? "wide" : "half";
    return { line: "wide", area: "wide", columns: wide, waterfall: wide, share: isTime ? "wide" : "narrow", stacked: "half", heatmap: "half", matrix: "wide", table: "wide", donut: "half", treemap: "half", funnel: "half", map: "wide", scatter: "half", spread: "half", pivot: "full", text: "full" }[visual.type] ?? "narrow";
  }
  const onPage = visual => (visual.page ?? 0) === state.page;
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
    visuals.forEach((visual, i) => {
      const free = 12 - row.reduce((sum, k) => sum + spans[k], 0);
      // Beside tiles that somebody gave a size, a smaller one fills the gap that would stay open otherwise.
      if (spans[i] > free && spans[i] <= 6 && free >= 4 && !visual.size && row.every(k => visuals[k].size)) spans[i] = free;
      if (spans[i] > free) fill();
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
    for (let i = index + step; i >= 0 && i < data.visuals.length; i += step) if (onPage(data.visuals[i]) && (data.visuals[i].type === "card") === isCard) return i;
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

  // What a chart shows, as a file for Excel. Numbers are written the way every program reads them.
  function saveNumbers(chosen) {
    const visual = withUnit(chosen), view = viewOf(data, visual, selection), grid = gridOf(view, visual), cell = value => { const text = value === null || value === undefined ? "" : String(value); return /[",;\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text; };
    const lines = [grid.head, ...[...grid.rows, ...(grid.total ? [grid.total] : [])].map(row => [row.name, ...row.values])];
    download(`${titleOf(data, visual, view.unit).replace(/[\\/:*?"<>|]+/g, " ").trim()}.csv`, `\ufeff${lines.map(line => line.map(cell).join(",")).join("\r\n")}\r\n`, "text/csv");
  }

  // What the columns and key figures of a chart mean, if somebody has written it down.
  function meaningsOf(visual) {
    const found = new Map();
    const look = m => {
      if (m.figure && m.note) return found.set(m.figure, m.note);
      if (PARTS_OF[m.kind]) return PARTS_OF[m.kind].forEach(part => look(m[part]));
      const column = m.kind === "different" ? data.dims[m.dim] : data.amounts[m.amount];
      if (column?.meaning) found.set(column.label, column.meaning);
    };
    [...visual.measures, ...(visual.against ? [visual.against] : [])].forEach(look);
    for (const d of visual.by) if (data.dims[d.dim].meaning) found.set(data.dims[d.dim].label, data.dims[d.dim].meaning);
    return [...found];
  }

  // The pages of a dashboard, like the sheets of a workbook.
  function renderPages() {
    const nav = page(".pages"), names = data.pages ?? [];
    state.page = Math.max(0, Math.min(state.page, names.length - 1));
    nav.hidden = !names.length && !state.editing;
    const turn = to => { state.page = to; state.tables.clear(); state.sorts.clear(); render(); };
    const add = () => { if (!names.length) { data.pages = ["Overview"]; for (const visual of data.visuals) visual.page = 0; } data.pages.push(`Page ${data.pages.length + 1}`); turn(data.pages.length - 1); page(".pages input")?.select(); };
    // What was on a page that is removed moves to the one before it.
    const remove = () => { const gone = state.page; data.pages.splice(gone, 1); for (const visual of data.visuals) if ((visual.page ?? 0) >= gone && (visual.page ?? 0) > 0) visual.page -= 1; if (data.pages.length < 2) { data.pages = []; for (const visual of data.visuals) visual.page = 0; } turn(Math.max(0, gone - 1)); };
    nav.replaceChildren(...names.map((name, i) => state.editing && i === state.page ? h("input", { type: "text", value: name, maxlength: 60, "aria-label": "Name of this page", onchange: event => { data.pages[i] = event.target.value.trim() || name; render(); } })
      : h("button", { type: "button", "aria-current": i === state.page ? "page" : null, "data-key": `page/${i}`, onclick: () => turn(i) }, name)),
    ...(state.editing ? [h("button", { type: "button", class: "more", onclick: add }, sign("plus"), " Add a page"), names.length ? h("button", { type: "button", class: "more", onclick: remove }, "Remove this page") : ""] : []));
  }

  function renderVisuals() {
    const cards = [], charts = [];
    data.visuals.forEach((visual, index) => {
      if (!onPage(visual)) return;
      const key = `v${index}`, tools = h("div", { class: "tools" });
      if (visual.type === "card") {
        cards.push([visual, h("div", { class: "tile card", ...dragging(index) }, state.editing ? tools : null, h("div", { class: "body" }))]);
      } else {
        const asTable = state.tables.has(key), isText = visual.type === "text", meanings = meaningsOf(visual), told = state.told.has(key);
        if (meanings.length && !data.everything) tools.append(h("button", { type: "button", class: "icon", "data-key": `${key}/meaning`, title: "What this is", "aria-label": `What this is: ${titleOf(data, visual)}`, "aria-expanded": String(told), onclick: () => { told ? state.told.delete(key) : state.told.add(key); render(); } }, sign("info")));
        if (!isText) tools.append(h("button", { type: "button", class: "icon", "data-key": `${key}/save`, title: "Save these numbers for Excel", "aria-label": `Save these numbers for Excel: ${titleOf(data, visual)}`, onclick: () => saveNumbers(visual) }, sign("save")));
        if (!["table", "matrix", "pivot"].includes(visual.type) && !isText) tools.append(h("button", {
          type: "button", class: "icon", "data-key": `${key}/table`, title: asTable ? "Show as chart" : "Show as table", "aria-label": `${asTable ? "Show as chart" : "Show as table"}: ${titleOf(data, visual)}`,
          onclick: () => { asTable ? state.tables.delete(key) : state.tables.add(key); render(); },
        }, sign(asTable ? "chart" : "table")));
        const tile = h("figure", { class: isText ? "tile text" : "tile", ...dragging(index) }, h("div", { class: "head" }, h("div", {}, h("h2", {}), h("p", { class: "note" })), tools), told ? h("dl", { class: "meanings" }, meanings.map(([name, meaning]) => h("div", {}, h("dt", {}, name), h("dd", {}, meaning)))) : null, h("div", { class: "body" }));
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
      if (visual.against && visual.type !== "card" && view.kind === "groups") notes.push(`the marks show ${otherName(visual)}`);
      if (data.tables) {
        const tables = tablesIn(visual), names = some => some.map(text => inSentence(text)).join(" and ");
        const others = tables.filter(t => t && data.tables[t].date && (selection.range || visual.by[0]?.dim === data.date)), unlinked = [...selection.picks.keys()].filter(dim => tables.length && !tables.every(t => data.dims[dim].tables.includes(t)));
        if (others.length) notes.push(names(others.map(t => `${data.tables[t].label} by ${inSentence(data.tables[t].date)}`)));
        if (unlinked.length) notes.push(`not filtered by ${names(unlinked.map(dim => data.dims[dim].label))}`);
      }
      if (view.ranges) notes.push(`${rangeText(view.ranges.now)}${visual.type === "table" ? "" : ", the marks show the same days a year before"}`);
      if (view.lost?.length) notes.push(`not found on the map: ${view.lost.slice(0, 5).join(", ")}${view.lost.length > 5 ? ` and ${view.lost.length - 5} more` : ""}`);
      if (visual.ahead && view.kind === "time") notes.push(view.forecast ? `the band shows where it should be in 8 of 10 cases${view.forecast.season ? "" : visual.by[0] && SEASON[view.unit] > 1 ? `, no usual course of a ${view.unit === "day" ? "week" : "year"} was found` : ""}` : "there are too few finished periods for a forecast");
      if (view.kind === "pivot") {
        if (view.hidden) notes.push(`${view.hidden} ${view.hidden === 1 ? "group isn't" : "groups aren't"} listed, the totals hold ${view.hidden === 1 ? "it" : "them"} too`);
        if (view.cut?.[0]) notes.push(`${view.cut[0].toLocaleString()} more lines aren't shown, choose something with fewer values or a filter`);
        if (view.cut?.[1]) notes.push(`${view.cut[1].toLocaleString()} more columns aren't shown`);
        view.hidden = 0;
      }
      if (view.other) notes.push(`${view.other.count} more not shown${isAdditive(visual.measures[0]) ? `, ${format(view.other.value, unitOf(visual), true)} together` : ""}`);
      if (view.hidden) notes.push(`${view.hidden} more not shown`);
      if (view.kind === "time" && view.canZoom && !state.editing && !data.everything) notes.push(`click a ${view.unit} to zoom in`);
      tile.querySelector(".note").textContent = notes.join(", ");
    }
  }

  // On paper all pages of a dashboard stand below each other.
  function renderEverything() {
    renderHeader();
    const holder = h("div", { class: "everything" });
    page(".visuals").after(holder);
    (data.pages?.length ? data.pages : [null]).forEach((name, i) => {
      state.page = i;
      renderVisuals();
      holder.append(h("section", {}, name ? h("h2", { class: "part-name" }, name) : null, h("div", { class: "cards" }, [...page(".cards").children]), h("div", { class: "visuals" }, [...page(".visuals").children])));
    });
    for (const gone of [".pages", ".filters", ".cards", ".visuals", "footer"]) page(gone).remove();
  }

  function render() {
    if (data.everything) return page(".everything") ? undefined : renderEverything();
    const key = document.activeElement?.dataset?.key;
    hideTooltip();
    document.body.classList.toggle("editing", state.editing);
    renderHeader();
    renderPages();
    renderFilters();
    renderVisuals();
    if (host) window.parent.postMessage({ pandexai: "titles", titles: data.visuals.filter(v => v.type !== "text").map(v => titleOf(data, v)) }, "*");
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

  // Entries are [value, label, group]. Groups are only shown if there are several.
  function options(entries, selected) {
    const option = ([value, label]) => h("option", { value, selected: String(value) === String(selected) }, label), groups = [...new Set(entries.map(([, , group]) => group).filter(Boolean))];
    if (groups.length < 2) return entries.map(option);
    return [...entries.filter(([, , group]) => !group).map(option), ...groups.map(group => h("optgroup", { label: group }, entries.filter(([, , own]) => own === group).map(option)))];
  }
  const tableName = i => i === undefined ? null : data.tables?.[i]?.label;

  const KINDS = [["rows", "Number of rows"], ["total", "Total of"], ["average", "Average of"], ["lowest", "Lowest"], ["highest", "Highest"], ["different", "Number of different"]];
  const TYPE_NAMES = {
    card: "Key figure", line: "Line", area: "Areas on top of each other", columns: "Columns", bars: "Bars", stacked: "Stacked bars", share: "Share of the whole", donut: "Donut", treemap: "Treemap", funnel: "Funnel", waterfall: "Waterfall",
    map: "Map", heatmap: "Heatmap", matrix: "Matrix with totals", table: "Table",
  };
  const FAMILIES = [["chart", "A number, chart or table"], ["pivot", "A pivot table"], ["scatter", "Two numbers against each other"], ["spread", "How the values of a column are spread"], ["text", "A note"]];
  const OVER_TIME = [["", "As it is"], ["all", "Added up"], ["year", "Added up within each year"], ["smooth", "The average of the last 3"], ["change", "Its growth"]];

  function openEditor(index, kind = "chart") {
    const dialog = page(".editor"), isNew = index === null;
    const close = () => { dialog.close(); dialog.replaceChildren(); };
    const category = data.dims.findIndex(d => d.type === "category" && d.values.length > 1), inTable = measure => !data.tables ? measure : { ...measure, table: measure.kind === "rows" ? measure.table ?? 0 : measure.kind === "different" ? data.dims[measure.dim].tables[0] : data.amounts[measure.amount].table }, usual = inTable(data.amounts.length ? { kind: data.amounts[0].usual, amount: 0 } : { kind: "rows" });
    const firstBy = category >= 0 ? [{ dim: category }] : data.date !== null ? [{ dim: data.date, unit: data.unit }] : [];
    const draft = structuredClone(isNew ? { type: kind === "card" ? "card" : null, title: null, measures: [usual], by: kind === "card" ? [] : firstBy, top: null, unit: null, size: null, page: state.page } : data.visuals[index]);

    // One measure: what is calculated, and from which column.
    function measureFields(measure, change) {
      const columns = measure.kind === "different" ? data.dims.map((d, i) => [i, d.label, d.of]) : data.amounts.map((a, i) => [i, a.label, tableName(a.table)]);
      const make = (kindOf, column) => inTable(kindOf === "rows" ? { kind: kindOf } : kindOf === "different" ? { kind: kindOf, dim: column } : { kind: kindOf, amount: column });
      const figures = data.figures ?? [], known = figures.findIndex(f => f.figure === measure.figure), chosen = measure.figure ? `figure/${known}` : measure.kind;
      const possible = [...KINDS.filter(([k]) => k === "rows" || (k === "different" ? data.dims.length : data.amounts.length)).map(entry => [...entry, "Calculated from a column"]), ...figures.map((f, i) => [`figure/${i}`, f.figure, "Your key figures"]), ...(measure.figure && known < 0 ? [[chosen, measure.figure, "Your key figures"]] : [])];
      return h("div", { class: "pair" },
        h("select", { "aria-label": "What to calculate", onchange: event => { const k = event.target.value; if (k.startsWith("figure/")) return change(structuredClone(figures[Number(k.slice(7))])); if (measure.figure) return change(make(k, 0)); const sameList = (k === "different") === (measure.kind === "different") && measure.kind !== "rows"; change(make(k, sameList ? measure.dim ?? measure.amount : 0)); } }, options(possible, chosen)),
        measure.figure ? null : measure.kind === "rows" ? data.tables?.length > 1 ? h("select", { "aria-label": "Of which table", onchange: event => change({ kind: "rows", table: Number(event.target.value) }) }, options(data.tables.map((t, i) => [i, t.label]), measure.table ?? 0)) : null : h("select", { "aria-label": "Column", onchange: event => change(make(measure.kind, Number(event.target.value))) }, options(columns, measure.dim ?? measure.amount)));
    }

    const familyOf = () => ["scatter", "spread", "text", "pivot"].includes(draft.type) ? draft.type : "chart";
    function choose(family) {
      const plain = { versus: null, against: null, run: null, change: false, smooth: null, goal: null, top: null, ahead: null, across: 0, part: null, order: null };
      if (family === "text") Object.assign(draft, plain, { type: "text", words: draft.words ?? "", measures: [], by: [], unit: null });
      else if (family === "spread") Object.assign(draft, plain, { type: "spread", measures: [inTable({ kind: "total", amount: 0 })], by: [], unit: null });
      else if (family === "pivot") { const other = data.date !== null ? { dim: data.date, unit: "year" } : data.dims.map((d, i) => ({ dim: i, d })).filter(({ dim, d }) => d.type === "category" && d.values.length > 1 && dim !== category).map(({ dim }) => ({ dim }))[0]; Object.assign(draft, plain, { type: "pivot", measures: [usual], by: [...(category >= 0 ? [{ dim: category }] : []), ...(other ? [other] : [])], across: other ? 1 : 0, unit: null }); }
      else if (family === "scatter") Object.assign(draft, plain, { type: "scatter", measures: [0, Math.min(1, data.amounts.length - 1)].map(amount => inTable({ kind: data.amounts[amount].usual, amount })), by: [{ dim: category }] });
      else Object.assign(draft, plain, { type: null, measures: [usual], by: firstBy });
      draw();
    }

    // Only what the tables of the chosen numbers know can be used to group them.
    const fits = dim => !data.tables || tablesIn(draft).every(t => data.dims[dim].tables.includes(t));

    function draw() {
      if (data.tables) { const split = draft.by.length - (draft.across ?? 0); draft.across = draft.type === "pivot" ? draft.by.slice(split).filter(d => fits(d.dim)).length : 0; draft.by = draft.by.filter(d => fits(d.dim)); }
      const family = familyOf(), field = (label, ...content) => h("div", { class: "field" }, h("span", {}, label), content), ready = family !== "text" || draft.words.trim();
      const possible = FAMILIES.filter(([name]) => ["chart", "text", "pivot"].includes(name) || data.amounts.length && (name === "spread" ? !data.counts : category >= 0));
      const start = [h("h2", {}, isNew ? "Add a visual" : "Edit this visual"), kind === "card" && isNew ? null : draft.type === "card" ? null : field("What kind", h("select", { "aria-label": "What kind", onchange: event => choose(event.target.value) }, options(possible, family)))];
      const pages = data.pages?.length > 1 ? field("On the page", h("select", { "aria-label": "On the page", onchange: event => { draft.page = Number(event.target.value); } }, options(data.pages.map((name, i) => [i, name]), draft.page ?? 0))) : null;
      const title = placeholder => field("Title", h("input", { type: "text", value: draft.title, placeholder, onchange: event => { draft.title = event.target.value.trim() || null; draw(); } }));
      const ends = h("div", { class: "ends" }, h("button", { type: "button", class: "button main", disabled: !ready, onclick: () => { isNew ? data.visuals.push(draft) : data.visuals.splice(index, 1, draft); close(); render(); if (data.bare) window.parent.postMessage({ pandexai: "chart", text: visualText(data, { ...draft, size: null }) }, "*"); } }, isNew ? "Add" : "Apply"), h("button", { type: "button", class: "button", onclick: close }, "Cancel"));
      if (family === "chart") return drawChartForm(start, field, [pages, ends]);
      if (family === "pivot") return drawPivotForm(start, field, title, [pages, ends]);

      const redraw = action => value => { action(value); draw(); }, categories = data.dims.map((d, i) => [d, i]).filter(([d, i]) => d.type === "category" && d.values.length > 1 && fits(i)).map(([d, i]) => [i, d.label, d.of]);
      const fields = family === "text" ? [field("The note", h("textarea", { rows: 5, maxlength: 600, "aria-label": "The note", oninput: event => { draft.words = event.target.value; ends.firstChild.disabled = !draft.words.trim(); body.firstChild.textContent = draft.words; } }, draft.words))]
        : family === "spread" ? [field("Of which column", h("select", { "aria-label": "Of which column", onchange: event => { draft.measures[0] = inTable({ kind: "total", amount: Number(event.target.value) }); draw(); } }, options(data.amounts.map((a, i) => [i, a.label, tableName(a.table)]), draft.measures[0].amount))), title(titleOf(data, { ...draft, title: null }))]
        : [field("To the right", measureFields(draft.measures[0], redraw(value => { draft.measures[0] = value; }))), field("Upwards", measureFields(draft.measures[1], redraw(value => { draft.measures[1] = value; }))), field("One dot for each", h("select", { "aria-label": "One dot for each", onchange: event => { draft.by = [{ dim: Number(event.target.value) }]; draw(); } }, options(categories, draft.by[0].dim))), title(titleOf(data, { ...draft, title: null }))];
      const body = h("div", { class: "body" });
      dialog.replaceChildren(h("form", { class: "form", method: "dialog", onsubmit: event => event.preventDefault() }, h("div", { class: "fields" }, start, fields, pages, ends),
        h("div", { class: "preview" }, h("div", { class: family === "text" ? "tile text" : "tile" }, h("div", { class: "head" }, h("h2", {}, titleOf(data, draft))), body))));
      body.replaceChildren(...drawVisual(draft, "preview", body.clientWidth).content);
    }

    const byValue = d => d ? `${d.dim}/${d.unit || ""}` : "";
    const byOf = value => { const [dim, unit] = value.split("/"); return value ? { dim: Number(dim), ...(unit ? { unit } : {}) } : null; };
    const removal = (label, action) => h("button", { type: "button", class: "icon", "aria-label": label, onclick: action }, sign("close"));

    function drawPivotForm(start, field, title, last) {
      const redraw = action => value => { action(value); draw(); }, split = draft.by.length - draft.across, times = [...UNITS.slice(UNITS.indexOf(data.step)), "weekday"];
      const choices = data.dims.map((d, i) => [d, i]).filter(([, i]) => fits(i)).flatMap(([d, i]) => d.type === "date" ? times.filter(unit => unit !== "weekday" || data.step === "day").map(unit => [`${i}/${unit}`, `${d.label}: ${unit}`, d.of]) : d.values.length > 1 ? [[`${i}/`, d.label, d.of]] : []);
      const side = (from, to, isColumn) => [...draft.by.slice(from, to).map((d, i) => h("div", { class: "pair" }, h("select", { "aria-label": isColumn ? "Next to each other" : "Below each other", onchange: event => { draft.by[from + i] = byOf(event.target.value); draw(); } }, options(choices.filter(([value]) => value === byValue(d) || !draft.by.some(o => byValue(o) === value)), byValue(d))), removal("Remove it", () => { draft.by.splice(from + i, 1); draft.across -= isColumn ? 1 : 0; draw(); }))),
        to - from < (isColumn ? 3 : 4) && choices.length > draft.by.length ? h("button", { type: "button", class: "button", onclick: () => { draft.by.splice(to, 0, byOf(choices.find(([value]) => !draft.by.some(o => byValue(o) === value))[0])); draft.across += isColumn ? 1 : 0; draw(); } }, sign("plus"), " Add one") : null];
      const adds = draft.measures.some(isAdditive);
      if (!adds) draft.part = null;
      const body = h("div", { class: "body" });
      dialog.replaceChildren(h("form", { class: "form", method: "dialog", onsubmit: event => event.preventDefault() }, h("div", { class: "fields" }, start,
        field("Below each other", side(0, split, false)), field("Next to each other", side(split, draft.by.length, true)),
        field("Numbers", draft.measures.map((m, i) => h("div", { class: "pair" }, measureFields(m, redraw(value => { draft.measures[i] = value; })), draft.measures.length > 1 ? removal("Remove this number", redraw(() => draft.measures.splice(i, 1))) : null)), draft.measures.length < 8 ? h("button", { type: "button", class: "button", onclick: redraw(() => draft.measures.push(inTable({ kind: "rows" }))) }, sign("plus"), " Add a number") : null),
        adds ? field("Shown as", h("select", { "aria-label": "Shown as", onchange: event => { draft.part = event.target.value || null; draw(); } }, options([["", "What they are"], ["all", "Share of everything"], ["row", "Share of the line"], ["column", "Share of the column"]], draft.part ?? ""))) : null,
        field("Order", h("select", { "aria-label": "Order", onchange: event => { draft.order = event.target.value || null; draw(); } }, options([["", "By name"], ["high", "Highest first"], ["low", "Lowest first"]], draft.order ?? ""))),
        field("How many at most", h("input", { type: "number", min: 1, max: 500, placeholder: "All", value: draft.top, onchange: event => { draft.top = Math.max(1, Math.round(Number(event.target.value))) || null; draw(); } })),
        title(titleOf(data, { ...draft, title: null })), last), h("div", { class: "preview" }, h("div", { class: "tile" }, h("div", { class: "head" }, h("h2", {}, titleOf(data, draft))), body))));
      body.replaceChildren(...drawVisual(draft, "preview", body.clientWidth).content);
    }

    function drawChartForm(start, field, last) {
      const dims = data.dims.map((d, i) => [d, i]).filter(([, i]) => fits(i)), text = event => event.target.value.trim() || null;
      const types = possibleTypes(data, draft.measures, draft.by);
      if (!types.includes(draft.type)) draft.type = types[0];
      if (draft.type !== "table") draft.measures.length = 1;
      // "a", "a - b", "a / c" and "(a - b) / c" can be put together here. Longer formulas are written in the layout.
      const only = draft.measures[0], isRatio = only.kind === "ratio" && !only.figure, above = isRatio ? only.top : only, below = isRatio ? only.bottom : null, isPair = !above.figure && ["plus", "minus", "times"].includes(above.kind), main = isPair ? above.a : above, second = isPair ? above.b : null;
      const isLong = [main, second, below].some(m => m && !m.figure && (PARTS_OF[m.kind] || m.kind === "number"));
      const put = (a, kind, b, bottom) => { const upper = b ? { kind, a, b } : a; draft.measures[0] = bottom ? { kind: "ratio", top: upper, bottom } : upper; };
      const isTime = draft.by.length === 1 && draft.by[0].unit !== undefined, adds = draft.measures.every(isAdditive), overTime = isTime && ["line", "columns", "table"].includes(draft.type), canCompare = data.date !== null && draft.by.length < 2 && ["card", "line", "columns", "bars", "table"].includes(draft.type), canAim = draft.by.length < 2 && ["card", "line", "columns", "bars"].includes(draft.type);
      if (!overTime || !adds && draft.run) Object.assign(draft, { run: null, change: overTime && draft.change, smooth: overTime ? draft.smooth : null });
      const canMeet = draft.by.length < 2 && ["card", "line", "columns", "bars"].includes(draft.type);
      if (draft.versus === "measure" ? !canMeet : !canCompare) Object.assign(draft, { versus: null, against: null });
      if (!canAim) draft.goal = null;
      const canGoOn = isTime && ["line", "columns"].includes(draft.type) && !draft.run && !draft.smooth && !draft.change && !draft.versus;
      if (!canGoOn) draft.ahead = null;
      const steps = { day: [7, 14, 30], week: [4, 8, 13, 26], month: [3, 6, 12], quarter: [2, 4, 8], year: [1, 2, 3] }[draft.by[0]?.unit] ?? [];
      const course = draft.change ? "change" : draft.smooth ? "smooth" : draft.run ?? "";
      const firstChoices = [["", "Nothing, one number"], ...dims.flatMap(([d, i]) => d.type === "date" ? UNITS.slice(UNITS.indexOf(data.step)).map(unit => [`${i}/${unit}`, `${d.label}: ${unit}`, d.of]) : d.values.length > 1 ? [[`${i}/`, d.label, d.of]] : [])];
      const secondChoices = [["", "Nothing"], ...dims.filter(([d, i]) => d.type === "category" && d.values.length > 1 && i !== draft.by[0]?.dim).map(([d, i]) => [`${i}/`, d.label, d.of])];
      const redraw = change => value => { change(value); draw(); };

      const preview = h("div", { class: "preview" }, h("div", { class: `tile${draft.type === "card" ? " card" : ""}` }, h("div", { class: "head" }, h("h2", {})), h("div", { class: "body" })));
      dialog.replaceChildren(h("form", { class: "form", method: "dialog", onsubmit: event => event.preventDefault() },
        h("div", { class: "fields" }, start,
          field(draft.type === "table" ? "Columns" : "What to show", draft.type !== "table" && isLong ? [h("p", { class: "formula" }, measureLabel(data, only)), h("button", { type: "button", class: "button", onclick: redraw(() => { draft.measures[0] = usual; }) }, "Choose something else")] : draft.type === "table"
            ? [...draft.measures.map((m, i) => h("div", { class: "pair" }, measureFields(m, redraw(value => { draft.measures[i] = value; })), draft.measures.length > 1 ? h("button", { type: "button", class: "icon", "aria-label": "Remove this column", onclick: redraw(() => draft.measures.splice(i, 1)) }, sign("close")) : null)),
              draft.measures.length < 6 ? h("button", { type: "button", class: "button", onclick: redraw(() => draft.measures.push({ kind: "rows" })) }, sign("plus"), " Add a column") : null]
            : [measureFields(main, redraw(value => put(value, above.kind, second, below))),
              h("select", { "aria-label": "Calculate with a second number", onchange: event => { put(main, event.target.value, event.target.value ? second ?? structuredClone(usual) : null, below); draw(); } }, options([["", "and nothing else"], ["minus", "minus"], ["plus", "plus"], ["times", "times"]], isPair ? above.kind : "")),
              second ? measureFields(second, redraw(value => put(main, above.kind, value, below))) : null]),
          draft.type === "table" || isLong ? null : field("Divided by", below ? [measureFields(below, redraw(value => put(main, above.kind, second, value))), h("button", { type: "button", class: "button", onclick: redraw(() => { put(main, above.kind, second, null); draft.unit = draft.unit === "%" ? null : draft.unit; }) }, "Don't divide")]
            : h("button", { type: "button", class: "button", onclick: redraw(() => put(main, above.kind, second, { kind: "rows" })) }, "Divide by something, for a rate or share")),
          field("For each", h("select", { "aria-label": "For each", onchange: event => { const by = byOf(event.target.value); draft.by = by ? [by, ...draft.by.slice(1).filter(d => d.dim !== by.dim)] : []; draw(); } }, options(firstChoices, byValue(draft.by[0])))),
          draft.by.length && draft.type !== "table" ? field("Split by", h("select", { "aria-label": "Split by", onchange: event => { const by = byOf(event.target.value); draft.by = by ? [draft.by[0], by] : [draft.by[0]]; draw(); } }, options(secondChoices, byValue(draft.by[1])))) : null,
          types.length > 1 ? field("Shown as", h("select", { "aria-label": "Shown as", onchange: event => { draft.type = event.target.value; draw(); } }, options(types.map(t => [t, TYPE_NAMES[t]]), draft.type))) : null,
          overTime ? field("Over time", h("select", { "aria-label": "Over time", onchange: event => { const chosen = event.target.value; Object.assign(draft, { run: ["all", "year"].includes(chosen) ? chosen : null, smooth: chosen === "smooth" ? 3 : null, change: chosen === "change" }); draw(); } }, options(OVER_TIME.filter(([name]) => adds || !["all", "year"].includes(name)), course))) : null,
          canGoOn ? field("Forecast", h("select", { "aria-label": "Forecast", onchange: event => { draft.ahead = Number(event.target.value) || null; draw(); } }, options([["", "None"], ...[...new Set([...steps, ...(draft.ahead ? [draft.ahead === "auto" ? USUAL_STEPS[draft.by[0].unit] : draft.ahead] : [])])].sort((a, b) => a - b).map(n => [n, n === 1 ? `The next ${draft.by[0].unit}` : `The next ${n} ${draft.by[0].unit}s`])], draft.ahead === "auto" ? USUAL_STEPS[draft.by[0].unit] : draft.ahead ?? ""))) : null,
          canCompare || canMeet ? field("Compared with", h("select", { "aria-label": "Compared with", onchange: event => { const versus = event.target.value || null; Object.assign(draft, { versus, against: versus === "measure" ? draft.against ?? inTable(data.amounts.length > 1 ? { kind: data.amounts[1].usual, amount: 1 } : { kind: "rows" }) : null }); draw(); } },
            options([["", "Nothing"], ...(canCompare ? [["year", "Last year"]] : []), ...(canMeet ? [["measure", "Another number, such as a target"]] : [])], draft.versus ?? "")), draft.against ? measureFields(draft.against, redraw(value => { draft.against = value; })) : null) : null,
          canAim ? field("Goal", h("input", { type: "number", step: "any", placeholder: "None", value: draft.goal === null || draft.goal === undefined ? null : unitOf(draft) === "%" ? draft.goal * 100 : draft.goal, onchange: event => { const goal = Number(event.target.value); draft.goal = event.target.value === "" || !Number.isFinite(goal) ? null : unitOf(draft) === "%" ? goal / 100 : goal; draw(); } })) : null,
          ["bars", "columns", "stacked", "treemap", "matrix", "table"].includes(draft.type) && data.dims[draft.by[0].dim].type === "category" ? field("How many at most", h("input", { type: "number", min: 1, max: 500, placeholder: "10", value: draft.top, onchange: event => { draft.top = Math.max(1, Math.round(Number(event.target.value))) || null; draw(); } })) : null,
          field("Unit, such as € or kg (% for shares)", h("input", { type: "text", maxlength: 6, value: draft.unit, placeholder: unitOf(draft), onchange: event => { draft.unit = text(event)?.replace(/\s/g, "") ?? null; draw(); } })),
          field("Title", h("input", { type: "text", value: draft.title, placeholder: titleOf(data, { ...draft, title: null }), onchange: event => { draft.title = text(event); draw(); } })),
          last),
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

  document.body.classList.toggle("bare", Boolean(data.bare));
  document.body.classList.toggle("with-filters", Boolean(data.pivot));
  if (!framed && page("footer")) page("footer").textContent = `Made with PandexAI from ${data.rowCount.toLocaleString()} rows of ${data.source}. Everything is in this file: it works without internet and sends nothing anywhere.`;
  render();
  // Once, when the width stands still again. While the window is being pulled, nobody reads the charts.
  let width = innerWidth, settling = 0;
  addEventListener("resize", () => { clearTimeout(settling); settling = setTimeout(() => { if (innerWidth !== width) { width = innerWidth; render(); } }, 110); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
})();
