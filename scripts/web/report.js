"use strict";
// Turns a command's report into plain sentences and tables. No AI is involved: every sentence is
// chosen by rules, and every number comes from the report. The page only draws what this returns,
// so all of it can be tested without a browser.

const STEPS = { clean: "Cleaned", gather: "Combined", profile: "Quick look", analyze: "Analysis", calculate: "Calculation", validate: "Rule check", compare: "Comparison", anomalies: "Problem search", forecast: "Forecast", difference: "Test", influences: "Influences", customers: "Customers" };

const count = (n, one, many = `${one}s`) => `${fmt.number(n)} ${n === 1 ? one : many}`;
const quoted = name => `“${name}”`;
const joined = parts => parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
const capital = text => text.charAt(0).toUpperCase() + text.slice(1);
const fileName = path => path.split("/").pop();
const right = (...labels) => labels.map(label => ({ label, right: true }));
const sum = values => values.reduce((a, b) => a + b, 0);

// How numbers and dates are written. The page replaces this with the reader's own number format.
let fmt = formatter("en");

function formatter(language) {
  const day = (text, options) => new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(new Date(`${text}T00:00:00Z`));
  const number = (n, digits) => {
    if (n === null || n === undefined) return "";
    const size = Math.abs(n);
    return new Intl.NumberFormat(language, { maximumFractionDigits: digits ?? (size >= 1000 ? 0 : size >= 1 || size === 0 ? 2 : 4) }).format(n);
  };
  return {
    number,
    // Somebody who asks for one number wants all of it: 1,250.50 and not 1,251.
    exact: n => Number.isInteger(n) || Math.abs(n) < 1 ? number(n, 4) : new Intl.NumberFormat(language, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n),
    percent: (n, signed = false) => `${signed && n > 0 ? "+" : ""}${number(n, Math.abs(n) < 10 ? 1 : 0)}%`,
    signed: n => `${n > 0 ? "+" : ""}${number(n)}`,
    // Periods as pandas writes them: 2025, 2025Q1, 2025-03, 2025-03-01, 2025-03-03/2025-03-09.
    period: text => {
      text = String(text);
      if (/^\d{4}-\d\d$/.test(text)) return day(`${text}-01`, { month: "long", year: "numeric" });
      if (/^\d{4}Q\d$/.test(text)) return `quarter ${text[5]} of ${text.slice(0, 4)}`;
      if (/^\d{4}-\d\d-\d\d\/\d{4}-\d\d-\d\d$/.test(text)) return `the week of ${day(text.slice(0, 10), { day: "numeric", month: "long", year: "numeric" })}`;
      if (/^\d{4}-\d\d-\d\d/.test(text)) return day(text.slice(0, 10), { day: "numeric", month: "long", year: "numeric" });
      return text;
    },
  };
}

// What has to be said about the input file, whichever command read it.
function fileNotes(report, name = null) {
  const notes = [], where = name ? `${name}: ` : "";
  const add = (tone, text) => notes.push({ tone, text: where + text });
  if (report.header_note) add("bad", "The table doesn't start in the first row, so these results aren't usable. Open “Prepare” and choose “Use a row as the names”, or delete the rows above the column names in the file.");
  if (report.malformed_rows_skipped) {
    const rows = report.malformed_row_numbers || [], all = report.malformed_rows_skipped;
    add("warn", `${count(all, "line")} could not be read and ${all === 1 ? "is" : "are"} missing here, because of too many commas. ${rows.length < all ? "The first ones are lines" : rows.length === 1 ? "It is line" : "They are lines"} ${joined(rows.slice(0, 8).map(n => fmt.number(n)))} of the file.`);
  }
  if (report.sheet_note) add("info", "The workbook has more sheets. Only the first one was used.");
  if (report.records_note) add("info", "The rows were found inside a bigger document. What stands around them was left out.");
  if (report.encoding_note) add("info", "The file is saved in an older text format, so special letters may look wrong.");
  if ((report.duplicate_column_names || report.duplicate_column_names_found || []).length)
    add("info", `Some columns share a name: ${joined((report.duplicate_column_names || report.duplicate_column_names_found).map(quoted))}. They were numbered to tell them apart.`);
  if (report.file_notes) for (const [file, own] of Object.entries(report.file_notes)) notes.push(...fileNotes(own, file));
  return notes;
}

const FILLED = { median: "the median", mean: "the average", mode: "the most common value", zero: "", unknown: "", value: "" };

const LONG = { tone: "info", text: "It has more rows than Excel can show, so it is a CSV file. PandexAI works with all of them." };

function explainClean(report) {
  const columns = Object.entries(report.columns_cleaned || {}), rows = [], notes = [];
  let filled = 0, tidied = 0;
  for (const [name, did] of columns) {
    const done = [], has = key => did[key] > 0;
    if (has("missing_values_filled")) {
      const { strategy, value } = did.filled_with, how = FILLED[strategy];
      filled += did.missing_values_filled;
      done.push(`${count(did.missing_values_filled, "blank")} filled with ${how ? `${how}, ` : ""}${typeof value === "number" ? fmt.number(value) : quoted(value)}`);
    }
    if (has("missing_values_left_blank")) done.push(`${count(did.missing_values_left_blank, "blank")} left empty`);
    const tidy = [
      has("converted_to_numeric") && `${count(did.converted_to_numeric, "value")} turned from text into ${did.converted_to_numeric === 1 ? "a number" : "numbers"}`,
      has("dates_standardized") && `${count(did.dates_standardized, "date")} written the same way, like 2024-03-05`,
      has("casing_standardized") && `${count(did.casing_standardized, "value")} changed to the usual spelling`,
      has("categories_standardized") && `${count(did.categories_standardized, "value")} written the same way`,
      has("whitespace_trimmed") && `extra spaces removed from ${count(did.whitespace_trimmed, "value")}`,
    ].filter(Boolean);
    if (tidy.length) tidied += 1;
    done.push(...tidy);
    if (did.dates_left_alone) notes.push({ tone: "warn", text: `The dates in ${quoted(name)} were left as they are. ${did.dates_left_alone}` });
    if (done.length) rows.push([{ text: name, strong: true }, done.map(capital).join(". ")]);
  }
  const unclear = columns.filter(([, did]) => did.date_order_assumed).map(([name]) => quoted(name));
  if (unclear.length) notes.unshift({
    tone: "warn", text: `Dates like 05/06/2024 in ${joined(unclear)} can be read two ways. They were read as month first, so 5/6 is the 6th of May.`,
    action: { label: "Read them as day first", options: { day_first: true } },
  });
  if (report.conflicting_duplicate_rows) notes.push({ tone: "warn", text: `${count(report.conflicting_duplicate_rows, "row")} share an ID but say different things. All of them are still in the file. Decide which one is right in the list of conflicts.` });

  const parts = [
    report.duplicate_rows_removed && `${count(report.duplicate_rows_removed, "duplicate row")} removed`,
    report.empty_rows_removed && `${count(report.empty_rows_removed, "empty row")} removed`,
    filled && `${count(filled, "blank")} filled`, tidied && `${count(tidied, "column")} tidied`,
  ].filter(Boolean);
  if (report.too_long_for_excel) notes.push(LONG);
  const file = report.cleaned_file;
  return {
    headline: parts.length ? `${capital(joined(parts))}.` : "Nothing to fix. This file was already clean.",
    detail: report.original_row_count === report.final_row_count ? `All ${count(report.final_row_count, "row")} are kept.`
      : `${count(report.original_row_count, "row")} before, ${fmt.number(report.final_row_count)} now.`,
    notes, sections: rows.length ? [{ title: "What changed in each column", table: { head: [{ label: "Column" }, { label: "Change" }], rows } }] : [],
    files: [
      [file, "The clean file"], [report.duplicates_file, "The duplicate rows"], [report.conflicts_file, "Rows with the same ID that disagree"],
      [report.missing_values_file, "Rows that had blanks, before they were filled"], [report.empty_rows_file, "The empty rows"],
    ],
    next: [{ tool: "dashboard", file, label: "Make a dashboard from the clean file" }, { tool: "analyze", file, label: "Analyze the clean file" }],
  };
}

function explainGather(report) {
  const files = Object.entries(report.row_counts_per_file), file = report.gathered_file, notes = report.too_long_for_excel ? [LONG] : [], sections = [];
  const unmatched = (name, n) => n ? { text: fmt.number(n), tone: "warn" } : { text: "0", tone: "quiet" };
  const doubled = "Some IDs appear more than once on both sides, which doubled rows. Clean those files first and combine them again.";
  let headline, detail = "Your original files are unchanged.";
  if (report.mode === "joined") {
    headline = `${files.length === 2 ? "Both files" : `${capital(count(files.length - (report.files_kept_separate || []).length, "file"))}`} are one table now, with ${count(report.final_row_count, "row")}.`;
    if (report.join_steps) {
      detail = `Everything was added to ${report.joined_starting_from}.`;
      sections.push({ title: "How the files were matched", table: {
        head: [{ label: "File" }, { label: "Added to" }, { label: "Matched by" }, ...right("Rows without a partner")],
        rows: report.join_steps.map(step => {
          const names = [...new Set(Object.values(step.columns))], alone = Object.entries(step.rows_without_a_match).filter(([, n]) => n);
          if (step.values_repeated_in_file) notes.push({ tone: "warn", text: `${step.file}: ${doubled}` });
          return [{ text: step.file, strong: true }, step.joined_to, names.join(" = "), alone.length ? { text: alone.map(([name, n]) => `${fmt.number(n)} in ${name}`).join(", "), tone: "warn" } : { text: "None", tone: "quiet" }];
        }),
      } });
    } else {
      const own = report.join_columns_per_file;
      detail = `They belong together through ${own ? joined([...new Set(Object.values(own))].map(quoted)) : quoted(report.join_column)}.`;
      sections.push({ title: "How the files were matched", table: {
        head: [{ label: "File" }, ...right("Rows", "Without a partner")],
        rows: files.map(([name, n]) => [{ text: name, strong: true }, fmt.number(n), unmatched(name, report.rows_without_a_match_per_file[name])]),
      }, text: sum(Object.values(report.rows_without_a_match_per_file)) ? "Rows without a partner are kept, with blanks in the columns of the other file." : null });
      if (report.values_repeated_in_several_files) notes.push({ tone: "warn", text: doubled });
    }
    for (const left of report.files_kept_separate || []) notes.push({ tone: "info", text: `${left.file} is on its own sheet. ${left.why}` });
  } else if (report.mode === "stacked") {
    headline = `${capital(count(files.length, "file"))} are one table now, with ${count(report.final_row_count, "row")}.`;
    detail = "They have the same columns, so their rows were put under each other. The column “source_file” says where each row is from.";
    sections.push({ title: "Where the rows are from", table: { head: [{ label: "File" }, ...right("Rows")], rows: files.map(([name, n]) => [{ text: name, strong: true }, fmt.number(n)]) } });
  } else {
    headline = "These files don't share a table, so each one has its own sheet.";
    detail = "No column connects them reliably. Joining them anyway would have given wrong numbers.";
    const tried = report.columns_considered || [];
    if (tried.length) sections.push({ title: "Columns that looked promising", text: "If one of these does belong together, choose it under “Combine” and run it again.", table: {
      head: [{ label: "Columns" }, { label: "Why it wasn't used" }],
      rows: tried.map(c => [{ text: [...new Set(Object.values(c.columns))].join(" = "), strong: true }, c.why_not]),
    } });
  }
  const twice = report.ids_in_more_than_one_file || [report.stacked_first || []].flat().map(s => s.ids_in_more_than_one_file).find(Boolean);
  if (twice) notes.push({ tone: "warn", text: `${count(twice.count, "ID")} in ${quoted(twice.column)} ${twice.count === 1 ? "is" : "are"} in more than one file. If these are two versions of the same data, use “Compare” instead.` });
  return {
    headline, detail, notes, sections, files: [[file, "The combined file"]],
    next: [{ tool: "clean", file, label: "Clean the combined file" }, { tool: "dashboard", file, label: "Make a dashboard from it" }],
  };
}

const IS_CODE = /(^|[_\s-])(id|no|nr|number|code|zip|postcode|year)$|[a-z](ID|Id|No|Nr)$/;
const LOOKS_LIKE_A_DATE = /^(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})/;

function holds(column) {
  if (/^(int|uint|float)/i.test(column.dtype)) return "Numbers";
  if (/^datetime/.test(column.dtype)) return "Dates";
  if (/^bool/.test(column.dtype)) return "Yes or no";
  const values = Object.keys(column.top_values || {});
  if (values.length && values.every(v => LOOKS_LIKE_A_DATE.test(v))) return "Dates";
  if (column.blank_like_count && values.filter(v => v.trim() && !isNaN(v)).length >= values.length / 2) return "Numbers, saved as text";
  return "Text";
}

function typical(name, column) {
  if (column.top_values) return Object.entries(column.top_values).slice(0, 3).map(([value, n]) => `${value} (${fmt.number(n)})`).join(", ");
  if (column.min === null || column.min === undefined) return "";
  if (IS_CODE.test(name)) return column.min === column.max ? String(column.min) : `${column.min} to ${column.max}`;
  return column.min === column.max ? fmt.number(column.min) : `${fmt.number(column.min)} to ${fmt.number(column.max)}, middle ${fmt.number(column.median)}`;
}

function columnTable(report) {
  return {
    head: [{ label: "Column" }, { label: "Holds" }, ...right("Filled in", "Different values"), { label: "Typical values" }],
    rows: Object.entries(report.columns).map(([name, column]) => {
      const missing = column.null_count + (column.blank_like_count || 0), share = report.row_count ? 1 - missing / report.row_count : 0;
      return [
        { text: name, strong: true }, holds(column),
        missing ? { text: `${fmt.number(Math.floor(share * 1000) / 10, 1)}%`, tone: "warn", bar: share } : { text: "All", tone: "quiet" }, fmt.number(column.unique_count), typical(name, column),
      ];
    }),
  };
}

function columnProblems(report) {
  const found = [];
  if (report.duplicate_rows?.count) found.push([{ text: "Whole rows", strong: true }, `${count(report.duplicate_rows.count, "row")} ${report.duplicate_rows.count === 1 ? "is an exact copy" : "are exact copies"} of another one`]);
  for (const [name, column] of Object.entries(report.columns)) {
    const missing = column.null_count + (column.blank_like_count || 0);
    if (column.all_values_null) found.push([{ text: name, strong: true }, "Completely empty"]);
    else if (missing) found.push([{ text: name, strong: true }, `${count(missing, "blank")}${column.blank_like_count ? `, ${column.blank_like_count === missing ? "" : `${fmt.number(column.blank_like_count)} of them `}written as “N/A”, “?” or similar` : ""}`]);
    if (column.inconsistent_casing_example) found.push([{ text: name, strong: true }, `The same thing in several spellings: ${joined(column.inconsistent_casing_example.slice(0, 3).map(quoted))}`]);
    const twice = column.duplicate_values;
    if (twice) found.push([{ text: name, strong: true }, `Looks like an ID, but ${count(twice.duplicate_value_count, "value")} ${twice.duplicate_value_count === 1 ? "is" : "are"} there more than once, such as ${Object.keys(twice.examples)[0]}`]);
  }
  return found;
}

// Cleaning a clean file again changes nothing. What is still odd in it needs a person.
const canBeCleaned = file => !/_cleaned_results\/cleaned\.xlsx/.test(file);

function explainProfile(report, entry) {
  const problems = columnProblems(report), file = entry.files[0];
  return {
    headline: `${capital(count(report.row_count, "row"))} and ${count(report.column_count, "column")}.`,
    detail: problems.length ? `${capital(count(problems.length, "thing"))} to look at before you use this file.` : "No blanks, copies or mixed spellings found.",
    notes: [], sections: [
      ...(problems.length ? [{ title: "Worth fixing", table: { head: [{ label: "Where" }, { label: "What" }], rows: problems } }] : []),
      { title: "The columns", table: columnTable(report) },
    ],
    files: [],
    next: [...(problems.length && canBeCleaned(file) ? [{ tool: "clean", file, label: "Clean this file" }] : []), { tool: "analyze", file, label: "Analyze it" }, { tool: "dashboard", file, label: "Make a dashboard" }],
  };
}

function explainAnalyze(report, entry) {
  const sections = [], notes = [], findings = [], trends = report.trends;
  if (trends) {
    const at = date => fmt.period({ year: date.slice(0, 4), month: date.slice(0, 7) }[trends.period] || date);
    const [from, to] = [at(trends.date_range.start), at(trends.date_range.end)];
    const rows = Object.entries(trends.columns).sort((a, b) => Math.abs(b[1].percent_change ?? 0) - Math.abs(a[1].percent_change ?? 0));
    const [name, most] = rows[0];
    if (Math.abs(most.percent_change ?? 0) >= 5) findings.push(`The average ${quoted(name)} was ${fmt.percent(Math.abs(most.percent_change))} ${most.percent_change > 0 ? "higher" : "lower"} in ${to} than in ${from}.`);
    sections.push({ title: "Over time", text: `The average per row in the first and the last ${trends.period} of the data.`, table: {
      head: [{ label: "Column" }, ...right(capital(from), capital(to), "Change")],
      rows: rows.map(([column, t]) => [{ text: column, strong: true }, fmt.number(t.first_period_average), fmt.number(t.last_period_average), t.percent_change === null ? "" : { text: fmt.percent(t.percent_change, true), tone: "change" }]),
    } });
    if (trends.date_order_assumed) notes.push({ tone: "warn", text: `Dates like 05/06/2024 in ${quoted(trends.date_column)} were read as month first. If that is wrong, clean the file with “day first” and analyze the clean file.` });
  } else sections.push({ title: "Over time", text: "There is no date column with numbers next to it, so there is no trend to show." });

  const together = report.correlations.filter(c => Math.abs(c.correlation) >= 0.5);
  if (together.length) {
    const [c] = together;
    findings.push(`${capital(quoted(c.column_a))} and ${quoted(c.column_b)} ${c.correlation > 0 ? "rise and fall together" : "move in opposite directions"}.`);
  }
  sections.push({ title: "What moves together", text: together.length ? "1 means two columns always move together, 0 that they have nothing to do with each other. It doesn't say which one causes the other." : "No two number columns clearly move together.", table: together.length ? {
    head: [{ label: "Columns" }, { label: "How" }, ...right("Strength")],
    rows: together.slice(0, 8).map(c => [{ text: `${c.column_a} and ${c.column_b}`, strong: true }, c.correlation > 0 ? "Rise and fall together" : "One rises when the other falls", { text: fmt.number(Math.abs(c.correlation), 2), bar: Math.abs(c.correlation) }]),
  } : null });

  const gap = g => g.lowest.average > 0 ? g.highest.average / g.lowest.average : Math.abs(g.highest.average - g.lowest.average);
  const groups = report.group_comparisons.filter(g => g.highest.average !== g.lowest.average).sort((a, b) => gap(b) - gap(a)).slice(0, 8);
  if (groups.length) {
    const [g] = groups;
    findings.push(`${capital(quoted(g.highest.group))} has the highest average ${quoted(g.metric)}, ${fmt.number(g.highest.average)}, and ${quoted(g.lowest.group)} the lowest, ${fmt.number(g.lowest.average)}.`);
  }
  sections.push({ title: "Differences between groups", text: groups.length ? "Averages, with the biggest differences first." : "There is no column with a handful of groups to compare.", table: groups.length ? {
    head: [{ label: "Average" }, { label: "Highest" }, ...right(""), { label: "Lowest" }, ...right("")],
    rows: groups.map(g => [{ text: `${g.metric} by ${g.group_by}`, strong: true }, g.highest.group, fmt.number(g.highest.average), g.lowest.group, fmt.number(g.lowest.average)]),
  } : null });

  const outliers = Object.entries(report.outliers);
  sections.push({ title: "Unusual values", text: outliers.length ? "Values far away from most others. That can be a mistake, or simply a big order." : "No values lie far away from the others.", table: outliers.length ? {
    head: [{ label: "Column" }, ...right("How many", "Of all rows"), { label: "Usually between" }, { label: "Examples" }],
    rows: outliers.map(([name, o]) => [{ text: name, strong: true }, fmt.number(o.outlier_count), fmt.percent(o.outlier_percent), `${fmt.number(Math.max(o.normal_range.lower_bound, report.columns[name]?.min ?? -Infinity))} and ${fmt.number(o.normal_range.upper_bound)}`, o.example_values.slice(0, 3).map(v => fmt.number(v)).join(", ")]),
  } : null });
  sections.push({ title: "The columns", table: columnTable(report) });
  if (report.text_columns_read_as_numbers) notes.push({ tone: "info", text: `${joined(report.text_columns_read_as_numbers.map(quoted))} ${report.text_columns_read_as_numbers.length === 1 ? "mixes" : "mix"} numbers with marks like “?”. Those marks were left out here.` });

  const file = entry.files[0], problems = columnProblems(report).length;
  return {
    headline: findings[0] || "No strong patterns in this file.", detail: findings.slice(1).join(" "), notes, sections, files: [],
    next: [{ tool: "dashboard", file, label: "Make a dashboard" }, ...(problems && canBeCleaned(file) ? [{ tool: "clean", file, label: "Clean this file first" }] : [])],
  };
}

function explainCalculate(report, entry) {
  const { conditions = [], rows_used: used, row_count: all, overall, groups, rows, grouped_by: names = [], measures = [], units = {} } = report;
  // A key figure can have a unit of its own. Its name says what it is, so it isn't changed.
  const exact = (label, n) => units[label] === "%" && n !== null ? fmt.percent(n * 100) : `${fmt.exact(n)}${units[label] && n !== null ? `\u00a0${units[label]}` : ""}`;
  const file = entry.files[0], options = entry.options || {}, notes = [], sections = [], where = conditions.map(c => c.condition);
  const isLowest = /lowest first$/.test(report.order || ""), isRanked = /(highest|lowest) first$/.test(report.order || "");
  // "with a total amount of 12", but "with 12 rows".
  const amounts = (label, n) => label === "number of rows" ? count(n, "row") : `${/^[aeiou]/i.test(label) ? "an" : "a"} ${label} of ${exact(label, n)}`;
  const isPeriod = name => report.period && (name === report.period || name.startsWith(`${report.period} of `));
  const called = (name, value) => isPeriod(name) ? fmt.period(value) : value === "(blank)" ? value : quoted(value);
  const result = {
    headline: "", notes, sections, files: [[report.saved_file, "The complete result"]],
    detail: where.length ? `Only rows where ${joined(where)}. ${used === 1 ? "That is 1" : `Those are ${fmt.number(used)}`} of ${fmt.number(all)}.` : `From all ${count(all, "row")}.`,
    next: [{ tool: "dashboard", file, label: "Follow this in a dashboard" }],
  };
  for (const c of conditions) if (c.rows_left_out_because_blank) {
    const n = c.rows_left_out_because_blank;
    notes.push({ tone: "info", text: `${count(n, "row")} ${n === 1 ? "has" : "have"} no value for ${quoted(c.condition)} and ${n === 1 ? "was" : "were"} left out.` });
  }
  if (!used) {
    result.headline = where.length > 1 ? "No row meets all of these conditions." : "No row meets this condition.";
    if (where.length > 1) sections.push({ title: "One by one", table: { head: [{ label: "Condition" }, ...right("Rows that meet it")], rows: conditions.map(c => [{ text: c.condition, strong: true }, fmt.number(c.rows_that_meet_it)]) } });
    return result;
  }

  if (rows) {
    const columns = Object.keys(rows[0]).slice(0, 13), total = rows.length + (report.rows_not_listed || 0), ends = options.sort && (options.top || options.bottom);
    result.headline = ends ? `The ${total === 1 ? "row" : count(total, "row")} with the ${isLowest ? "lowest" : "highest"} ${quoted(options.sort)}.`
      : where.length ? `${capital(count(used, "row"))} ${used === 1 ? "meets" : "meet"} ${where.length > 1 ? "all conditions" : "the condition"}.` : `The file has ${count(all, "row")}.`;
    sections.push({ title: "The rows", text: `${report.rows_not_listed ? `The first ${rows.length} of ${fmt.number(total)}. ` : ""}Row numbers are the ones you see in Excel.`, table: {
      head: columns.map(label => ({ label: label === "row" ? "Row" : label, right: rows.every(r => typeof r[label] === "number") })),
      rows: rows.map(r => columns.map((c, i) => r[c] === null || r[c] === "" ? { text: "blank", tone: "quiet" } : { text: String(r[c]), strong: i === 1 })),
    } });
    return result;
  }

  const [label, value] = Object.entries(overall)[0];
  if (!groups) {
    result.headline = value === null ? `There is no ${label}, because all the values are missing.`
      : label !== "number of rows" ? `The ${label} is ${exact(label, value)}.` : where.length ? `${capital(count(value, "row"))} ${value === 1 ? "meets" : "meet"} ${where.length > 1 ? "all conditions" : "the condition"}.` : `The file has ${count(value, "row")}.`;
    if (Object.keys(overall).length > 1) sections.push({ title: "The result", table: { head: [{ label: "What" }, ...right("Value")], rows: Object.entries(overall).map(([name, n]) => [{ text: capital(name), strong: true }, exact(name, n)]) } });
    return result;
  }

  const first = measures[0], known = groups.filter(g => g[first] !== null);
  const best = isRanked ? known[0] : known.reduce((a, b) => b[first] > a[first] ? b : a, known[0]);
  if (best) {
    const whole = names.map(name => called(name, best[name])).sort((a, b) => names.length > 1 && report.period ? a.startsWith("“") ? -1 : 1 : 0);
    result.headline = `${capital(whole.join(report.period ? " in " : " and "))} ${names.length > 1 && !report.period ? "together are" : "is"} at the ${isLowest ? "bottom" : "top"} with ${amounts(first, best[first])}.`;
  } else result.headline = `There is no ${first}, because all the values are missing.`;
  const latest = report.latest_complete;
  if (latest) {
    const change = latest.percent_change;
    result.detail += ` ${capital(fmt.period(latest.period))} had ${amounts(first, latest.value)}${change === null ? `, after ${exact(first, latest.value_before)} in ${fmt.period(latest.period_before)}` : change ? `, ${fmt.percent(Math.abs(change))} ${change > 0 ? "more" : "less"} than ${fmt.period(latest.period_before)}` : `, the same as ${fmt.period(latest.period_before)}`}.`;
  }
  if (report.incomplete_periods) notes.push({ tone: "warn", text: `${capital(joined(report.incomplete_periods.map(fmt.period)))} ${report.incomplete_periods.length === 1 ? "is" : "are"} only partly in the file, so the numbers there are too low.` });
  if (report.rows_without_a_date) notes.push({ tone: "warn", text: `${count(report.rows_without_a_date, "row")} without a date ${report.rows_without_a_date === 1 ? "is" : "are"} left out.` });
  for (const blank of report.blank_groups_left_out || []) notes.push({ tone: "info", text: `Rows without ${quoted(names.find(n => blank[n] === "(blank)"))} are not in the ranking. Together they have ${amounts(first, blank[first])}.` });

  const title = capital(`${joined(measures)} by ${joined(names)}`), across = [...new Set(groups.map(g => g[names[1]]))];
  if (names.length === 2 && measures.length === 1 && !isRanked && across.length <= 8) {
    // Months down and regions across is easier to read than a long list of pairs.
    const down = [...new Set(groups.map(g => g[names[0]]))], at = new Map(groups.map(g => [JSON.stringify([g[names[0]], g[names[1]]]), g[first]]));
    sections.push({ title, table: {
      head: [{ label: capital(names[0]) }, ...right(...across.map(v => isPeriod(names[1]) ? capital(fmt.period(v)) : v))],
      rows: down.map(d => [{ text: isPeriod(names[0]) ? capital(fmt.period(d)) : d, strong: true }, ...across.map(a => { const n = at.get(JSON.stringify([d, a])); return n === undefined || n === null ? { text: "", tone: "quiet" } : exact(first, n); })]),
    } });
  } else {
    const share = "percent of all" in groups[0], listed = groups.length + (report.groups_not_listed || 0);
    sections.push({ title, text: report.groups_not_listed ? `${isRanked ? "The first" : "The newest"} ${groups.length} of ${fmt.number(listed)}.` : null, table: {
      head: [...names.map(name => ({ label: capital(name) })), ...right(...measures.map(capital), ...(share ? ["Share"] : []))],
      rows: groups.map(g => [...names.map((name, i) => ({ text: isPeriod(name) ? capital(fmt.period(g[name])) : g[name], strong: i === 0 })), ...measures.map(m => exact(m, g[m])),
        ...(share ? [{ text: fmt.percent(g["percent of all"] ?? 0), bar: (g["percent of all"] ?? 0) / 100 }] : [])]),
    } });
  }
  return result;
}

// A guess is written with as many digits as it deserves.
function explainForecast(report, entry) {
  const { what, per, forecast, together, steps, tried_out: tried, usual_course: course } = report, file = entry.files[0], notes = [], where = (report.conditions ?? []).map(c => c.condition);
  const rough = n => { const size = 10 ** Math.max(0, Math.floor(Math.log10(Math.abs(n) || 1)) - 2); return Math.abs(n) < 100 ? Number(n.toPrecision(3)) : Math.round(n / size) * size; };
  const say = n => report.unit === "%" ? fmt.percent(n * 100) : `${fmt.exact(rough(n))}${report.unit ? `\u00a0${report.unit}` : ""}`, span = steps === 1 ? `the next ${per}` : `the next ${count(steps, per)}`, change = together?.percent_change;
  const headline = !together ? `${capital(what)} for ${span}.` : `${capital(together.is === "total" ? what : `${/^average/.test(what) ? "" : "average "}${what}`)}: about ${say(together.value)} in ${span}${change === null || Math.abs(change) < 1 ? "" : `, ${fmt.percent(Math.abs(change))} ${change > 0 ? "more" : "less"} than ${together.compared_with}`}.`;
  if (tried) {
    const off = tried.percent_off, simple = tried.percent_off_if_simply_the_same_as_before;
    notes.push({ tone: off > 30 || off > simple ? "warn" : "info", text: `Tried out on the past: with ${tried.times === 1 ? "one hidden stretch" : `${tried.times} hidden stretches`} of ${count(tried.periods_each, per)}, the guess was off by ${fmt.percent(off)}. ${off <= simple ? `Simply taking the same as before would have been off by ${fmt.percent(simple)}.` : `Simply taking the same as before would have been better, off by ${fmt.percent(simple)}, so don't rely on this forecast.`}` });
  }
  if (report.too_short_for_a_season) notes.push({ tone: "warn", text: `There are only ${count(report.finished_periods, `finished ${per}`)}. Whether some times of the year are always stronger can't be seen from that yet.` });
  if (report.rows_without_a_date) notes.push({ tone: "warn", text: `${count(report.rows_without_a_date, "row")} without a date ${report.rows_without_a_date === 1 ? "is" : "are"} left out.` });
  const at = p => capital(fmt.period(p));
  return {
    headline, detail: `${where.length ? `Only rows where ${joined(where)}. ` : ""}From ${count(report.finished_periods, `finished ${per}`)}. ${report.season_found ? `The usual course of the ${per === "day" ? "week" : "year"} is part of it.` : `No usual course of a ${per === "day" ? "week" : "year"} was found.`} It goes on the way it went until now, and knows nothing of what you plan.`,
    notes, sections: [
      ...(report.page_file ? [{ title: "How it goes on", page: report.page_file }] : []),
      { title: "The coming periods", text: "In about 8 of 10 cases the real number lies between low and high.", table: { head: [{ label: capital(per) }, ...right("Forecast", "Low", "High")], rows: forecast.map(f => [{ text: `${at(f.period)}${f.period === report.unfinished ? ", which isn't over yet" : ""}`, strong: true }, say(f.value), { text: say(f.low), tone: "quiet" }, { text: say(f.high), tone: "quiet" }]) } },
      ...(course.length ? [{ title: per === "day" ? "The usual week" : "The usual year", text: "How far each one usually is above or below the average.", table: { head: [{ label: per === "day" ? "Weekday" : capital(per) }, ...right("Compared with the average")], rows: course.map(c => [{ text: c.when, strong: true }, { text: fmt.percent(c.percent, true), tone: "change" }]) } }] : []),
    ],
    files: [[report.forecast_file, "The numbers and a chart you can change in Excel"], [report.page_file, "The chart as a page, to filter and to pass on"]],
    next: [{ tool: "dashboard", file, label: "Follow it in a dashboard" }],
  };
}

const onlyWhere = report => report.conditions?.length ? `Only rows where ${joined(report.conditions.map(c => c.condition))}. ` : "";
// A chance of 0.0013 says little to most people. "In 1 of 770 cases" does.
const byChance = chance => chance < 0.001 ? "in less than 1 of 1,000 cases" : chance < 0.15 ? `in about 1 of ${fmt.number(Math.round(1 / chance))} cases` : `in ${fmt.percent(chance * 100)} of all cases`;
const VERDICTS = { real: { text: "Real", tone: "good" }, probably: { text: "Probably real", tone: "good" }, open: { text: "Not clear yet", tone: "quiet" }, chance: { text: "Looks like chance", tone: "quiet" } };

function explainDifference(report, entry) {
  const { what, between, compares, groups, pairs, overall, value } = report, file = entry.files[0], notes = [], isShare = compares === "shares";
  const name = isShare ? `share of ${quoted(value === "1" || /^(yes|true)$/i.test(value) ? what : value)}` : `average ${quoted(what)}`, say = n => isShare ? fmt.percent(n * 100) : fmt.number(n), more = n => isShare ? `${fmt.number(Math.abs(n) * 100, 1)} points` : fmt.number(Math.abs(n));
  const next = [{ tool: "influences", file, label: "Find out what influences it" }, { tool: "dashboard", file, label: "Make a dashboard" }], files = [[report.difference_file, "All groups and pairs"]];
  if (report.groups_too_small) notes.push({ tone: "info", text: `${joined(report.groups_too_small.slice(0, 6).map(quoted))} ${report.groups_too_small.length === 1 ? "has" : "have"} too few rows to say anything and ${report.groups_too_small.length === 1 ? "is" : "are"} left out.` });
  if (report.groups_not_compared) notes.push({ tone: "info", text: `Only the 12 biggest groups are compared. ${fmt.number(report.groups_not_compared)} more are left out.` });
  if (report.rows_without_a_group) notes.push({ tone: "info", text: `${count(report.rows_without_a_group, "row")} without ${quoted(between)} ${report.rows_without_a_group === 1 ? "is" : "are"} left out.` });
  if (compares === "mix") {
    const real = ["real", "probably"].includes(overall.says);
    if (report.too_few_rows) notes.push({ tone: "warn", text: "Some of the numbers are very small, so take this with care." });
    return {
      headline: real ? `${capital(quoted(what))} is different in the groups of ${quoted(between)}.` : `${capital(quoted(what))} is about the same in all groups of ${quoted(between)}.`, detail: `${onlyWhere(report)}Differences like these come up by chance ${byChance(overall.chance)}${real ? "." : ", so they don't say much."}`, notes, files, next,
      sections: [{ title: `${capital(what)} in each group`, text: "How big the share of each value is.", table: { head: [{ label: capital(between) }, ...right("Rows", ...report.values)], rows: groups.map(g => [{ text: g.group, strong: true }, fmt.number(g.rows), ...report.values.map(v => ({ text: fmt.percent(g[v] * 100), heat: g[v] }))]) } }],
    };
  }
  // Of several groups, the highest one against the one that is furthest below it.
  const best = groups[0], real = pairs.filter(p => ["real", "probably"].includes(p.says)), all = groups.length, top = real.filter(p => p.higher === best.group).sort((a, b) => b.difference - a.difference)[0] ?? pairs[0];
  const headline = !real.length ? overall.says === "chance" || overall.says === "open" ? `${overall.says === "open" ? "It isn't clear yet whether the groups differ" : "The groups don't really differ"}: the ${name} is about the same everywhere.` : `The groups differ, but no two of them clearly.`
    : all === 2 ? `The ${name} is higher for ${quoted(top.higher)} than for ${quoted(top.lower)}, and that is ${top.says === "real" ? "" : "probably "}real.` : `The ${name} differs between the groups. ${capital(quoted(best.group))} has the highest.`;
  if (top.by_rank_says) notes.push({ tone: "warn", text: `${["real", "probably"].includes(top.says) ? "A few very big or small values decide this. Going only by which values are higher, it looks more like chance" : "A few very big or small values hide something here. Going only by which values are higher, the groups do differ"}. Look at the highest values before you rely on it.` });
  const open = pairs.find(p => p.rows_needed_in_each);
  if (!real.length && open) notes.push({ tone: "info", text: `If the difference between ${quoted(open.higher)} and ${quoted(open.lower)} is as big as it looks, it would take about ${fmt.number(open.rows_needed_in_each)} rows in each group to see it.` });
  const ends = groups.flatMap(g => [g.low, g.high]), low = Math.min(...ends), wide = Math.max(...ends) - low || 1;
  return {
    headline, notes, files, next,
    detail: `${onlyWhere(report)}${capital(quoted(top.higher))} has ${say(groups.find(g => g.group === top.higher)[isShare ? "share" : "average"])} and ${quoted(top.lower)} ${say(groups.find(g => g.group === top.lower)[isShare ? "share" : "average"])}, a difference of ${more(top.difference)}. One this big comes up by chance ${byChance(top.chance)}. The real one is most likely between ${more(Math.max(top.low, 0))} and ${more(top.high)}.`,
    sections: [
      { title: "The groups", text: "The dot is what the file says. The bar shows where the real number lies in 95 of 100 cases: the more rows, the shorter it is.", table: { head: [{ label: capital(between) }, ...right("Rows", isShare ? "Share" : "Average", "Most likely between"), ...(isShare ? [] : right("The middle value"))],
        rows: groups.map(g => { const at = isShare ? g.share : g.average; return [{ text: g.group, strong: true }, fmt.number(g.rows), { text: say(at), strong: true }, { text: `${say(g.low)} and ${say(g.high)}`, range: [(g.low - low) / wide, (at - low) / wide, (g.high - low) / wide] }, ...(isShare ? [] : [fmt.number(g.middle)])]; }) } },
      { title: all === 2 ? "The difference" : "Each against each", text: all > 3 ? "Whoever compares many pairs finds one that differs by chance. That is taken into account here." : null, table: { head: [{ label: "Higher" }, { label: "Lower" }, ...right("Difference"), { label: "By chance" }, { label: "What it means" }],
        rows: pairs.slice(0, 30).map(p => [{ text: p.higher, strong: true }, p.lower, `${more(p.difference)}${p.percent ? ` (${fmt.percent(p.percent)})` : ""}`, byChance(p.chance).replace(/^in /, ""), VERDICTS[p.says]]) } },
    ],
  };
}

function explainInfluences(report, entry) {
  const { what, explained_percent: whole, tried_out_percent: tried, influences, segments } = report, file = entry.files[0], isShare = report.is === "share", notes = [], [top] = influences;
  const name = isShare ? report.value === "1" || /^(yes|true)$/i.test(report.value) ? quoted(what) : quoted(report.value) : quoted(what), say = n => isShare ? fmt.percent(n * 100) : fmt.number(n), step = n => isShare ? `${n > 0 ? "+" : ""}${fmt.number(n * 100, 1)} points` : fmt.signed(n);
  const how = e => {
    if (e.kind === "category") { const [high, low] = [e.values[0], e.values.at(-1)]; return `Highest with ${quoted(high.value)} (${step(high.effect)}), lowest with ${quoted(low.value)} (${step(low.effect)})`; }
    if (/middle/.test(e.direction)) return `${e.direction === "best in the middle" ? "Highest" : "Lowest"} around ${fmt.number(e.turns_at)}`;
    return `${e.direction === "up" ? "Rises" : "Falls"} with it: ${step(e.effect)} from ${fmt.number(e.from)} to ${fmt.number(e.to)}`;
  };
  if (tried < whole - 12) notes.push({ tone: "warn", text: `On rows that it hadn't seen, it only explained ${fmt.percent(tried)}. A part of what you see here is probably chance, so more rows would help.` });
  const twins = (report.columns_left_out ?? []).filter(c => /nearly the same/.test(c.why)), rest = (report.columns_left_out ?? []).filter(c => !twins.includes(c));
  if (twins.length) notes.push({ tone: "info", text: `${joined(twins.map(c => quoted(c.column)))} ${twins.length === 1 ? "is" : "are"} left out, because ${twins.length === 1 ? "it goes" : "they go"} hand in hand with ${quoted(what)}. Probably one is calculated from the other.` });
  notes.push({ tone: "info", text: "This shows what goes together. Whether one thing causes the other, numbers alone can't say." });
  const where = s => s.conditions.map(c => c.is !== undefined ? `${quoted(c.column)} is ${c.not ? "not " : ""}${c.is}` : `${quoted(c.column)} is ${c.not ? "at most" : "above"} ${fmt.number(c.above)}`), clear = influences.filter(e => ["real", "probably"].includes(e.says));
  const groups = segments.length > 1 ? segments.length > 5 ? [...segments.slice(0, 3), ...segments.slice(-2)] : segments : [];
  return {
    headline: whole < 5 || !clear.length ? `Nothing in this file really explains ${name}.` : `${capital(quoted(top.column))} has the biggest influence on ${name}${clear[1] && clear[1].percent > top.percent * 0.5 && clear[1] !== top ? `, then ${quoted(clear[1].column)}` : ""}.`,
    detail: `${onlyWhere(report)}All columns together explain ${fmt.percent(whole)} of the differences. ${whole > 90 ? "Nearly everything is in this file." : `The other ${fmt.percent(100 - whole)} come from things that aren't in it.`} On average it is ${say(report.average)}.`, notes,
    sections: [
      { title: "How much each one explains", text: "Two columns that say the same share what they explain. So these parts add up.", table: { head: [{ label: "Column" }, ...right("Explains", "On its own"), { label: "How" }],
        rows: influences.map(e => [{ text: e.column, strong: true }, { text: fmt.percent(e.percent), bar: Math.min(1, e.percent / Math.max(whole, 1)) }, { text: fmt.percent(e.alone_percent), tone: "quiet" }, clear.includes(e) ? how(e) : { text: "Can't be told from chance", tone: "quiet" }]) } },
      ...(groups.length ? [{ title: "Where it is highest and lowest", table: { head: [{ label: "Rows where" }, ...right("Rows", isShare ? "Share" : "Average")], rows: groups.map(s => [{ text: capital(joined(where(s))), strong: true }, fmt.number(s.rows), { text: say(s.average), bar: isShare ? s.average : Math.max(0, s.average) / Math.max(...groups.map(g => Math.abs(g.average)), 1e-9) }]) } }] : []),
      ...clear.filter(e => e.kind === "category").slice(0, 3).map(e => ({ title: capital(e.column), text: "The last column is what is left if everything else were the same.", table: { head: [{ label: capital(e.column) }, ...right("Rows", isShare ? "Share" : "Average", "Its own effect")], rows: e.values.map(v => [{ text: v.value, strong: true }, fmt.number(v.rows), say(v.average), { text: step(v.effect), tone: "change" }]) } })),
      ...(rest.length ? [{ title: "Not looked at", table: { head: [{ label: "Column" }, { label: "Why" }], rows: rest.map(c => [{ text: c.column, strong: true }, capital(c.why)]) } }] : []),
    ],
    files: [[report.influences_file, "Everything as a workbook"]], next: [...(clear.find(e => e.kind === "category") ? [{ tool: "difference", file, label: "Test a difference" }] : []), { tool: "dashboard", file, label: "Make a dashboard" }],
  };
}

function explainCustomers(report, entry) {
  const { came_back: back, groups, silent_after_days: limit, best_customers: best, silent_best: silent, cohorts, customers_80: few, products_80: products } = report, file = entry.files[0], notes = [], sales = Boolean(report.amount_column), worth = sales ? "sales" : "purchases";
  const NAMES = {
    best: ["Best customers", `The fifth with the most ${worth}, and they bought in the last ${limit} days`], "best but silent": ["Best, but silent", `As good, but nothing for more than ${limit} days`], regular: ["Regulars", "Three purchases or more, and still coming"], "regular but silent": ["Regulars, but silent", `Three purchases or more, but nothing for more than ${limit} days`],
    new: ["New", `The first purchase was in the last ${limit} days`], occasional: ["Now and then", "Two purchases"], once: ["Bought once", `One purchase, more than ${limit} days ago`],
  };
  if (report.rows_without_customer_or_date) notes.push({ tone: "warn", text: `${count(report.rows_without_customer_or_date, "row")} without a customer or a date ${report.rows_without_customer_or_date === 1 ? "is" : "are"} left out.` });
  if (silent.length) notes.push({ tone: "warn", text: `${count(silent.length, "good customer")} ${silent.length === 1 ? "has" : "have"} become silent. They are worth a call.` });
  const listed = some => some.map(c => [{ text: c.customer, strong: true }, { text: fmt.number(c.sales), bar: c.percent / Math.max(...some.map(o => o.percent ?? 0), 0.1) }, fmt.number(c.purchases), fmt.period(c.last), fmt.number(c.days_silent)]), heads = [{ label: "Customer" }, ...right(capital(worth), "Purchases"), { label: "Last purchase" }, ...right("Days ago")];
  const unit = cohorts?.unit, later = cohorts ? Math.max(...cohorts.rows.map(r => r.percent_later.filter(p => p !== null).length)) : 0, highest = cohorts ? Math.max(...cohorts.rows.flatMap(r => r.percent_later.map(p => p ?? 0)), 1) : 1;
  const eighty = (f, one) => `${f.few} of ${count(f.all, one)} (${fmt.percent(f.percent)})`;
  return {
    headline: `${fmt.percent(back.percent)} of your customers came back${back.percent_of_sales !== null && back.percent < 100 ? `, and they bring ${fmt.percent(back.percent_of_sales)} of the ${worth}` : ""}.`,
    detail: `${onlyWhere(report)}${capital(count(report.customers, "customer"))} with ${count(report.purchases, "purchase")} until ${fmt.period(report.until)}.${back.usual_days_between ? ` Usually ${count(back.usual_days_between, "day")} lie between two purchases, so whoever is silent for more than ${fmt.number(limit)} days stands out.` : ""}`, notes,
    sections: [
      { title: "Your customers in groups", table: { head: [{ label: "Group" }, ...right("Customers", `Share of the ${worth}`), { label: "Who that is" }], rows: groups.map(g => [{ text: NAMES[g.group][0], strong: true }, fmt.number(g.customers), { text: fmt.percent(g.percent_of_sales ?? 0), bar: (g.percent_of_sales ?? 0) / 100 }, NAMES[g.group][1]]) } },
      ...(silent.length ? [{ title: "Good customers who have become silent", table: { head: heads, rows: listed(silent.slice(0, 15)) } }] : []),
      { title: "The best customers", table: { head: heads, rows: listed(best.slice(0, 10)) } },
      ...(cohorts ? [{ title: "Who comes back", text: `Everybody who bought for the first time in the same ${unit}, and how many of them bought again later. The darker, the more.`, table: { head: [{ label: "First purchase" }, ...right("Customers", ...Array.from({ length: later }, (_, i) => i ? String(i + 1) : `1 ${unit} later`))], rows: cohorts.rows.map(r => [{ text: capital(fmt.period(r.first)), strong: true }, fmt.number(r.customers), ...Array.from({ length: later }, (_, i) => r.percent_later[i] === null || r.percent_later[i] === undefined ? { text: "" } : { text: fmt.percent(r.percent_later[i]), heat: r.percent_later[i] / highest })]) } }] : []),
      ...(few || products ? [{ title: `What brings 80% of the ${worth}`, text: `${few ? `${eighty(few, "customer")}${products ? `, and ${eighty(products, "product")}` : ""} bring 80%.` : ""} A brings the first 80%, B the next 15%, and C the rest.`, table: products ? { head: [{ label: capital(report.product_column) }, ...right(capital(worth), "Share", "Together"), { label: "Class" }], rows: report.products.slice(0, 20).map(p => [{ text: p.product, strong: true }, fmt.number(p.sales), { text: fmt.percent(p.percent), bar: p.percent / Math.max(report.products[0].percent, 0.1) }, { text: fmt.percent(p.percent_so_far), tone: "quiet" }, p.class]) } : null }] : []),
    ],
    files: [[report.customers_file, "Every customer with their group, for calling or writing to them"]], next: [{ tool: "forecast", file, label: "See how it goes on" }, { tool: "dashboard", file, label: "Make a dashboard" }],
  };
}

function explainValidate(report) {
  const { rules_failed: failed, rules_passed: passed, rules_not_checked: skipped } = report, all = failed + passed + skipped;
  const notes = [];
  if (report.rules_source === "automatic") notes.push({ tone: "info", text: "These are general checks, picked from the names of your columns. Something they find is worth a look, but not always wrong. Add your own rules for what matters to you." });
  const result = r => r.status === "passed" ? { text: "Holds", tone: "good" } : r.status === "failed" ? { text: `${count(r.rows_failed, "row")} (${fmt.percent(r.percent_failed)})`, tone: "bad" } : { text: "Not checked", tone: "quiet" };
  const example = e => typeof e === "object" && e !== null ? `${e.value ?? Object.values(e).find(v => v !== e.row) ?? "blank"} in row ${fmt.number(e.row)}` : String(e);
  return {
    headline: failed && all === 1 ? `The rule is broken in ${count(report.rows_with_a_failure, "row")}.` : failed ? `${capital(count(failed, "rule"))} of ${fmt.number(all)} ${failed === 1 ? "is" : "are"} broken, in ${count(report.rows_with_a_failure, "row")}.` : skipped === all ? "No rule could be checked on this file." : `All ${count(passed, "rule")} hold.`,
    detail: `${capital(count(report.row_count, "row"))} checked.`, notes,
    sections: [{ title: "The rules", text: failed ? "Row numbers are the ones you see in Excel." : null, table: {
      head: [{ label: "Rule" }, { label: "Result" }, { label: "For example" }],
      rows: report.results.map(r => [{ text: r.rule, strong: true }, result(r), r.status === "failed" ? (r.examples || []).slice(0, 2).map(example).join(", ") : r.why || ""]),
    } }],
    files: [[report.failed_rows_file, "Every row that breaks a rule, with the reason"]], next: [],
  };
}

function numberTable(report, before, after) {
  const usual = report.usually || {};
  return {
    head: [{ label: "Column" }, ...right(capital(before), capital(after), "Change")],
    rows: report.numbers.map(n => {
      const kind = usual[n.column] || "total", value = n[kind];
      return [{ text: `${capital(kind)} ${n.column}`, strong: true }, fmt.number(value.before), fmt.number(value.after), value.percent_change === null ? "" : { text: fmt.percent(value.percent_change, true), tone: "change" }];
    }),
  };
}

function groupSection(report) {
  const usual = report.usually || {}, rows = [];
  for (const group of report.groups || []) for (const mover of group.movers) {
    const isTotal = mover.metric === "row count" || (usual[mover.metric.replace(/^total /, "")] || "total") === "total";
    for (const change of [mover.biggest_increase, mover.biggest_decrease]) if (change && isTotal)
      rows.push({ size: Math.abs(change.percent_change ?? 100), cells: [{ text: `${change.group}`, strong: true }, group.group_by, mover.metric === "row count" ? "rows" : mover.metric, fmt.signed(change.change), change.percent_change === null ? "" : { text: fmt.percent(change.percent_change, true), tone: "change" }], amount: Math.abs(change.change), metric: mover.metric });
  }
  // Within one measure the biggest change in units counts, not a tiny group that doubled.
  const best = [...new Set(rows.map(r => r.metric))].flatMap(metric => rows.filter(r => r.metric === metric).sort((a, b) => b.amount - a.amount).slice(0, 4));
  return best.length ? [{ title: "Where it comes from", table: { head: [{ label: "Group" }, { label: "Column" }, { label: "Measured in" }, ...right("Change", "")], rows: best.slice(0, 12).map(r => r.cells) } }] : [];
}

function explainCompare(report, entry) {
  const notes = [], sections = [];
  if (report.mode === "periods") {
    const [before, after] = [report.before.period, report.after.period].map(fmt.period), change = report.row_count_change;
    const share = report.before.row_count ? ` (${fmt.percent(change / report.before.row_count * 100, true)})` : "";
    const usual = report.usually || {}, value = n => n[usual[n.column] || "total"];
    const most = report.numbers.filter(n => value(n).percent_change !== null).sort((a, b) => Math.abs(value(b).percent_change) - Math.abs(value(a).percent_change))[0];
    const left = report.incomplete_periods_left_out, used = report.incomplete_periods_compared;
    if (left) notes.push({ tone: "info", text: `${capital(joined(left.map(fmt.period)))} ${left.length === 1 ? "isn't" : "aren't"} complete yet, so ${left.length === 1 ? "it was" : "they were"} left out.` });
    if (used) notes.push({ tone: "warn", text: `${capital(joined(used.map(fmt.period)))} ${used.length === 1 ? "is" : "are"} only partly in the data, so the totals can't really be compared.` });
    if (report.rows_without_a_date) notes.push({ tone: "warn", text: `${count(report.rows_without_a_date, "row")} without a date ${report.rows_without_a_date === 1 ? "is" : "are"} in neither side.` });
    sections.push({ title: "The numbers", table: numberTable(report, before, after) }, ...groupSection(report));
    return {
      headline: change ? `${capital(after)} had ${count(Math.abs(change), change > 0 ? "more row" : "fewer row")} than ${before}${share}.` : `${capital(after)} had as many rows as ${before}.`,
      detail: most ? `The ${usual[most.column] || "total"} ${quoted(most.column)} went ${value(most).percent_change > 0 ? "up" : "down"} by ${fmt.percent(Math.abs(value(most).percent_change))}.` : "", notes, sections, files: [],
      next: [{ tool: "dashboard", file: entry.files[0], label: "Follow this in a dashboard" }],
    };
  }
  const [before, after] = [report.before.file, report.after.file].map(fileName), key = report.matched_rows_by;
  let headline;
  if (key) {
    const { rows_added: added, rows_removed: removed, rows_changed: changed } = report;
    const parts = [[changed, "changed", "changed"], [added, "is new", "are new"], [removed, "is gone", "are gone"]].filter(([n]) => n);
    headline = parts.length ? `${joined(parts.map(([n, one, many], i) => `${i ? fmt.number(n) : count(n, "row")} ${n === 1 ? one : many}`))}.` : "Nothing changed between the two files.";
    const cells = Object.entries(report.changed_cells_by_column);
    if (cells.length) sections.push({ title: "Changed columns", table: { head: [{ label: "Column" }, ...right("Changed cells")], rows: cells.map(([name, n]) => [{ text: name, strong: true }, fmt.number(n)]) } });
    if (report.changed_examples.length) sections.push({ title: "Some of the changes", table: {
      head: [{ label: key.join(" + ") }, { label: "Column" }, { label: "Before" }, { label: "Now" }],
      rows: report.changed_examples.slice(0, 8).map(e => [{ text: key.map(k => e[k]).join(", "), strong: true }, e.column, { text: e.before === null ? "blank" : String(e.before), tone: "old" }, { text: e.after === null ? "blank" : String(e.after), tone: "new" }]),
    } });
    if (report.rows_repeating_an_id) notes.push({ tone: "warn", text: "Some IDs appear more than once in a file. The first one was compared with the first one, the second with the second." });
    if (report.rows_without_a_key) notes.push({ tone: "warn", text: `${count(report.rows_without_a_key, "row")} without ${quoted(key.join(" + "))} could not be compared.` });
  } else {
    const { rows_identical: same, rows_only_in_before: old, rows_only_in_after: fresh } = report;
    headline = same ? `${capital(count(same, "row"))} ${same === 1 ? "is" : "are"} in both files, ${fmt.number(old)} only in ${before} and ${fmt.number(fresh)} only in ${after}.` : "The files hold different rows, so only their totals are compared.";
    notes.push({ tone: "info", text: "There is no ID that tells the rows apart, so complete rows were compared." });
  }
  for (const [names, word] of [[report.columns_added, "New columns"], [report.columns_removed, "Columns that are gone"]]) if (names?.length) notes.push({ tone: "info", text: `${word}: ${joined(names.map(quoted))}.` });
  if (report.numbers.length) sections.push({ title: "The numbers", table: numberTable(report, before, after) });
  sections.push(...groupSection(report));
  if (report.file_cut_short) notes.push({ tone: "warn", text: report.file_cut_short });
  return {
    headline, detail: `${before} is the old version, ${after} the new one.${key ? ` Rows were matched by ${joined(key.map(quoted))}.` : ""}`, notes, sections,
    files: [[report.comparison_file, "Every new, gone and changed row"]], next: [],
  };
}

function explainAnomalies(report, entry) {
  const sections = [], findings = [], notes = [];
  for (const link of report.relationships || []) {
    const { from, to } = link, rows = [], lost = link.rows_without_a_match, add = (n, what, example = "", tone = "warn") => n && rows.push([{ text: fmt.number(n), tone, strong: true }, what, example]);
    if (lost) findings.push(`${capital(count(lost, "row"))} in ${from.file} ${lost === 1 ? "points" : "point"} to a ${quoted(from.column)} that isn't in ${to.file}.`);
    add(lost, `rows in ${from.file} point to something that isn't in ${to.file}`, link.examples.slice(0, 3).map(e => `${e.value} in row ${fmt.number(e.row)}`).join(", "));
    add(link.rows_with_a_blank_link, `rows in ${from.file} have no ${quoted(from.column)}`);
    add(link.repeated_in_the_list, `values are more than once in ${to.file}, where each should be once`);
    for (const other of link.disagreements || []) {
      findings.push(`The files contradict each other about ${quoted(other.column)}.`);
      add(other.rows, `rows say something else about ${quoted(other.column)} than ${to.file}`, other.examples.slice(0, 2).map(e => `${e[from.file]} instead of ${e[to.file]} in row ${fmt.number(e.row)}`).join(", "));
    }
    add(link.never_referred_to, `entries in ${to.file} are never used in ${from.file}`, (link.never_referred_to_examples || []).slice(0, 3).join(", "), "quiet");
    sections.push({ title: `${from.file} and ${to.file}`, text: rows.length ? null : `Every ${quoted(from.column)} has its partner. Nothing is missing.`, table: rows.length ? { head: [...right("How many"), { label: "What" }, { label: "For example" }], rows } : null });
  }
  for (const pair of report.files_without_a_link || []) notes.push({ tone: "info", text: `No column connects ${joined(pair)}, so they were checked one by one.` });

  const several = Object.keys(report.per_file).length > 1;
  for (const [name, found] of Object.entries(report.per_file)) {
    const where = several ? ` in ${name}` : "", timeline = found.timeline;
    if (found.warning) { notes.push({ tone: "warn", text: `${name} has no rows.` }); continue; }
    if (timeline?.spikes.length) {
      const spikes = [...timeline.spikes].sort((a, b) => Math.abs(b.percent_difference) - Math.abs(a.percent_difference)), [top] = spikes;
      const what = m => m === "row count" ? "rows" : quoted(m.replace(/^total /, ""));
      findings.push(`${capital(fmt.period(top.period))} had ${fmt.percent(Math.abs(top.percent_difference))} ${top.percent_difference > 0 ? "more" : "less"} ${what(top.metric)} than usual${where}.`);
      sections.push({ title: `Sudden jumps${where}`, table: {
        head: [{ label: "When" }, { label: "What" }, ...right("Value", "Usually", "Difference")],
        rows: spikes.slice(0, 10).map(s => [{ text: capital(fmt.period(s.period)), strong: true }, s.metric === "row count" ? "Number of rows" : capital(s.metric), fmt.number(s.value), fmt.number(s.usual), { text: fmt.percent(s.percent_difference, true), tone: "change" }]),
      } });
    }
    if (timeline?.missing_periods.count) {
      const missing = timeline.missing_periods;
      findings.push(`${capital(count(missing.count, timeline.period))} without any rows${where}.`);
      notes.push({ tone: "warn", text: `There are no rows for ${joined(missing.examples.slice(0, 6).map(p => fmt.period(p)))}${missing.count > 6 ? ` and ${fmt.number(missing.count - 6)} more` : ""}${where}.` });
    }
    if (timeline?.spikes_note) notes.push({ tone: "info", text: `${several ? `${name}: ` : ""}${timeline.spikes_note}` });
    if (found.extreme_values.length) {
      const spread = found.extreme_values.filter(e => e.percent > 5).map(e => quoted(e.column));
      const most = [...found.extreme_values].sort((a, b) => a.percent - b.percent)[0];
      findings.push(`${capital(count(most.count, "value"))} in ${quoted(most.column)} ${most.count === 1 ? "is" : "are"} far away from the rest${where}.`);
      sections.push({ title: `Values far from the rest${where}`, text: spread.length ? `${joined(spread)} simply ${spread.length === 1 ? "has" : "have"} a wide spread, so many of these are normal.` : null, table: {
        head: [{ label: "Column" }, ...right("How many"), { label: "Usually between" }, { label: "Most extreme" }],
        rows: found.extreme_values.map(e => [{ text: e.column, strong: true }, fmt.number(e.count), `${fmt.number(e.normal_range.lower_bound)} and ${fmt.number(e.normal_range.upper_bound)}`, e.examples.slice(0, 3).map(x => `${fmt.number(x.value)} in row ${fmt.number(x.row)}`).join(", ")]),
      } });
    }
  }
  const checked = report.files.map(f => fileName(f.file));
  return {
    headline: findings[0] || `Nothing unusual in ${joined(checked)}.`,
    detail: findings.slice(1, 3).join(" ") || (findings.length ? "" : "References between files, sudden jumps, gaps in time and extreme values were checked."), notes, sections,
    files: [[report.anomalies_file, "Every row that stands out, with the reason"]],
    next: entry.files.length === 1 ? [{ tool: "validate", file: entry.files[0], label: "Set up rules for this file" }] : [],
  };
}

const EXPLAIN = { clean: explainClean, gather: explainGather, profile: explainProfile, analyze: explainAnalyze, calculate: explainCalculate, validate: explainValidate, compare: explainCompare, anomalies: explainAnomalies, forecast: explainForecast, difference: explainDifference, influences: explainInfluences, customers: explainCustomers };

function explain(entry, language = "en") {
  fmt = formatter(language);
  const { report } = entry, names = entry.files.map(fileName);
  const base = { step: STEPS[entry.command], about: joined(names.slice(0, 3)) + (names.length > 3 ? ` and ${names.length - 3} more` : ""), notes: [], sections: [], files: [], next: [], detail: "" };
  if (report.warning) return { ...base, headline: "This file has column names but no rows.", detail: "There is nothing to work with yet. Add rows to it and try again." };
  const result = { ...base, ...EXPLAIN[entry.command](report, entry) };
  result.notes = [...fileNotes(report), ...result.notes].sort((a, b) => (b.tone === "bad") - (a.tone === "bad"));
  result.files = result.files.filter(([id]) => id).map(([id, what]) => ({ id, name: fileName(id), what }));
  result.next = result.next.filter(step => step.file);
  return result;
}

if (typeof module !== "undefined") module.exports = { explain, formatter, count, joined };
