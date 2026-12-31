"""Numbers and findings in words, for reports, mails and alerts."""


def written(number, unit=""):
    if number is None:
        return "nothing"
    if unit == "%":
        return f"{number * 100:,.1f}".rstrip("0").rstrip(".") + "%"
    size = abs(number)
    text = f"{number:,.0f}" if size >= 1000 or float(number).is_integer() else f"{number:,.2f}"
    return f"{text} {unit or ''}".strip()


def percent(number):
    """12.34 is 12%, and 0.04 is 0.04%: as many digits as mean something."""
    size = abs(number)
    return f"{number:,.0f}%" if size >= 10 else f"{number:.1f}%".replace(".0%", "%") if size >= 0.05 or not size else f"{number:.2g}%"


def small(text):
    """A name in the middle of a sentence. IDs and names in capitals stay as they are."""
    return text if text[1:2].isupper() else text[:1].lower() + text[1:]


def capital(text):
    return text[:1].upper() + text[1:]


def listed(names):
    names = list(names)
    return f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else "".join(names)


def change(value, before):
    """"12% more than", or None if there is nothing to compare."""
    if value is None or not before:
        return None
    by = (value - before) / abs(before) * 100
    return "the same as" if abs(by) < 0.05 else f"{percent(abs(by))} {'more' if by > 0 else 'less'} than"


def card_line(title, view):
    """A key figure as one line of a mail: "Orders: 1,500 (October 2025: 48, 12% less than September 2025)"."""
    says = _about_card(view).rstrip(".")
    return f"{title}: {written(view['value'], view.get('unit'))}" + (f" ({says})" if says else "")


def finding(visual, view):
    """What a chart shows, in one or two sentences. Every number is one that the chart holds."""
    kind = view["kind"]
    if kind == "text":
        return ""
    if kind == "card":
        return _about_card(view)
    if kind == "time":
        return _about_time(visual, view)
    if kind == "groups":
        return _about_groups(view)
    if kind == "scatter":
        return _about_dots(view)
    if kind == "spread" and view["bins"]:
        most = max(view["bins"], key=lambda b: b[2])
        return f"Most often it is between {written(most[0])} and {written(most[1])}, in {most[2]:,} rows."
    if kind == "grid" and view["rows"] and not visual["type"] == "pivot":
        first = next((r for r in view["rows"] if r[1:2] and r[1] is not None), None)
        if first and not view.get("heat"):
            best = max((r for r in view["rows"] if r[1] is not None), key=lambda r: r[1])
            return f"{best[0]} has the highest {small(view['head'][1])}, {written(best[1], view['units'][0])}." if len(view["rows"]) > 1 and view["head"][1] != "All" else ""
    return ""


def _about_card(view):
    unit = view.get("unit") or ""
    said = change(view.get("latest", view["value"]) if view.get("period") else view["value"], view.get("before"))
    if not said:
        return ""
    if view.get("period"):
        return f"{capital(view['period'])}: {written(view['latest'], unit)}, {said} {view['compared_with']}."
    return f"That is {said} {view['compared_with']}."


def _about_time(visual, view):
    unit, names = view.get("unit") or "", view["names"]
    main = view["series"][0]
    if visual["change"]:
        known = [(n, v) for n, v, done in zip(names, main["values"], view["complete"]) if done and v is not None]
        return f"{capital(known[-1][0])}: {percent(known[-1][1] * 100)}." if known else ""
    if len([s for s in view["series"] if s.get("role") != "rest"]) > 1 and view.get("split"):
        sums = sorted(((sum(v or 0 for v in s["values"]), s["name"]) for s in view["series"] if s["name"] != "Other"), reverse=True)
        whole = sum(sum(v or 0 for v in s["values"]) for s in view["series"])
        return f"{sums[0][1]} is the biggest part, with {percent(sums[0][0] / whole * 100)} of all." if whole > 0 and visual["type"] != "line" else ""
    known = [(n, v) for n, v, done in zip(names, main["values"], view["complete"]) if done and v is not None]
    if not known:
        return ""
    sentences, before = [], next((s for s in view["series"] if s.get("role") == "before"), None)
    ahead = next((s for s in view["series"] if s.get("role") == "forecast"), None)
    if ahead:
        coming = [(n, v) for n, v in zip(names, ahead["values"]) if v is not None]
        sentences.append(f"It will probably go on with about {written(_rough(coming[-1][1]), unit)} in {coming[-1][0]}.")
    latest, value = known[-1]
    if before:
        old = dict(zip(names, before["values"])).get(latest)
        said = change(value, old)
        sentences.append(f"{capital(latest)} had {written(value, unit)}" + (f", {said} {'a year before' if visual['versus'] == 'year' else small(before['name'])}." if said else "."))
    elif len(known) > 1:
        said = change(value, known[-2][1])
        sentences.append(f"{capital(latest)} had {written(value, unit)}" + (f", {said} {known[-2][0]}." if said else "."))
        best = max(known, key=lambda k: k[1])
        if best[0] != latest and not visual["run"]:
            sentences.append(f"The highest was {best[0]} with {written(best[1], unit)}.")
        elif not visual["run"]:
            sentences.append("That is the highest of all.")
    return " ".join(sentences)


def _rough(value):
    import math

    if not value:
        return value
    step = 10 ** (math.floor(math.log10(abs(value))) - 1)
    return round(value / step) * step


def _about_groups(view):
    unit, values = view.get("unit") or "", view["series"][0]["values"] if not view.get("split") else [sum(s["values"][i] for s in view["series"]) for i in range(len(view["names"]))]
    # Rows without a customer aren't a customer, so they can't come first.
    ranked = sorted((r for r in zip(values, range(len(values)), view["names"]) if r[2] not in ("(blank)", "Other")), key=lambda r: (-r[0], r[1]))
    if not ranked:
        return ""
    whole, (value, at, name) = view.get("whole"), ranked[0]
    share = f", {percent(value / whole * 100)} of all" if whole and whole > 0 and min(values) >= 0 else ""
    before = next((s for s in view["series"] if s.get("role") == "before"), None)
    said = change(value, before["values"][at]) if before else None
    text = f"{name} comes first with {written(value, unit)}{share}" + (f", {said} {'a year before' if before['name'] == 'A year before' else small(before['name'])}." if said else ".")
    if len(ranked) > 1 and ranked[1][2] != name:
        text += f" {ranked[1][2]} follows with {written(ranked[1][0], unit)}."
    if whole and "(blank)" in view["names"] and (nameless := values[view["names"].index("(blank)")]) > value:
        text += f" Rows without a value there come to {written(nameless, unit)}."
    return text


def _about_dots(view):
    if not view["points"]:
        return ""
    across, up = max(view["points"], key=lambda p: p[1]), max(view["points"], key=lambda p: p[2])
    if across[0] == up[0]:
        return f"{across[0]} has the most of both."
    return f"{across[0]} has the highest {small(view['heads'][0])}, {written(across[1], view['units'][0])}, and {up[0]} the highest {small(view['heads'][1])}, {written(up[2], view['units'][1])}."
