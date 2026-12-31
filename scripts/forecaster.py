"""How a number will probably go on. It follows the level and the direction of the newest periods, damps the
direction with every step, and repeats the usual course of a year (or week) if the past clearly has one. The
page of a dashboard calculates the same (forecastOf in dashboard_page.js), and tests compare the two."""
import math

import pandas as pd
from comparer import PERIODS, complete_periods

# How many periods it takes until the pattern comes back, how far a forecast usually goes, and at most.
SEASON = {"day": 7, "week": 52, "month": 12, "quarter": 4, "year": 1}
USUAL_STEPS = {"day": 14, "week": 8, "month": 3, "quarter": 2, "year": 1}
MOST_STEPS = 60
FEWEST = 6  # with fewer finished periods nobody can tell a direction from chance
LONGEST = 400
LEVELS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
SLOPES = (0.05, 0.1, 0.2, 0.4)
DAMPING = (0.85, 0.95, 0.98)
EIGHT_OF_TEN = 1.2816


def slow_part(values, season):
    """The slow movement without the season: an average over a whole one, or while there are only a few of them,
    a line that rises like each period against the same one a season before. None where it isn't known."""
    n, half = len(values), season // 2
    if n < 3 * season:
        slope = sum(values[i] - values[i - season] for i in range(season, n)) / ((n - season) * season)
        whole = range(n - n // season * season, n)
        start = sum(values[i] - slope * i for i in whole) / len(whole)
        return [start + slope * i for i in range(n)]
    ends = 1 if season % 2 else 0.5
    return [None if i < half or i >= n - half else (values[i - half] * ends + sum(values[i - half + 1:i + half]) + values[i + half] * ends) / season for i in range(n)]


def course(values, season, times):
    """What each position of the season adds, or with times, by how much it multiplies. None if that can't be."""
    sums, counts, slow = [0.0] * season, [0] * season, slow_part(values, season)
    if times and any(middle is not None and middle <= 0 for middle in slow):
        return None
    for i, middle in enumerate(slow):
        if middle is not None:
            sums[i % season] += values[i] / middle if times else values[i] - middle
            counts[i % season] += 1
    found = [s / c for s, c in zip(sums, counts)]
    if season > 12:  # one week in a few years says little, so its neighbors have a say too
        found = [sum(found[(j + k) % season] for k in (-2, -1, 0, 1, 2)) / 5 for j in range(season)]
    average = sum(found) / season
    return None if times and min(found) <= 0 else [f / average if times else f - average for f in found]


def follow(values, alpha, beta, damping):
    """Goes through the past and guesses each value from the ones before. Returns (level, slope, errors)."""
    first = min(len(values), 12)
    middle, mean = (first - 1) / 2, sum(values[:first]) / first
    slope = 0.0 if beta is None else sum((i - middle) * (v - mean) for i, v in enumerate(values[:first])) / sum((i - middle) ** 2 for i in range(first))
    level, errors = mean - slope * (middle + 1), []
    if beta is None:
        level, damping = sum(values[:4]) / 4, 0.0
    for value in values:
        guess = level + damping * slope
        error = value - guess
        errors.append(error)
        level = guess + alpha * error
        slope = 0.0 if beta is None else damping * slope + alpha * beta * error
    return level, slope, errors


def forecast(values, unit, steps):
    """values are the finished periods, the oldest first. Returns {"values", "low", "high", "season"}, with
    the range in which 8 of 10 results should lie, or None if there is too little to go by."""
    values = [float(v) for v in values][-LONGEST:]
    n, season = len(values), SEASON[unit]
    if n < FEWEST:
        return None
    ways = [(None, [0.0], 0)]
    if season > 1 and n >= season + max(2, season // 4):
        parts = 13 if season > 12 else season - 1
        ways += [(way, pattern, parts) for way, pattern in (("plus", course(values, season, False)), ("times", course(values, season, True) if min(values) > 0 else None)) if pattern]
    least = max(sum(v * v for v in values) / n * 1e-9, 1e-300)
    best = None
    for way, pattern, parts in ways:
        at = [pattern[i % len(pattern)] for i in range(n)]
        plain = [v / p if way == "times" else v - p for v, p in zip(values, at)]
        for beta, damping, used in [(None, 0.0, 2), *((b, d, 5) for b in SLOPES for d in DAMPING)]:
            for alpha in LEVELS:
                level, slope, errors = follow(plain, alpha, beta, damping)
                error = sum((e * p if way == "times" else e) ** 2 for e, p in zip(errors, at)) / n
                score = n * math.log(max(error, least)) + (used + parts) * math.log(n)
                if best is None or score < best[0]:
                    best = (score, way, pattern, alpha, beta, damping, level, slope, sum(e * e for e in errors), used + parts)
    _score, way, pattern, alpha, beta, damping, level, slope, squares, used = best
    left = max(n - used, n / 4)
    spread, width = squares / left, EIGHT_OF_TEN * (1 + 0.72 / left)
    result = {"values": [], "low": [], "high": [], "season": way is not None, "way": way, "pattern": pattern}
    # What the season adds is only known from so many of them, so it is unsure too.
    together, more = 0.0, 1.0 + (season / n if way else 0.0)
    for step in range(1, steps + 1):
        if step > 1:
            more += (alpha * (1 + (beta or 0.0) * together)) ** 2
        together += damping ** step
        part = pattern[(n + step - 1) % len(pattern)]
        middle, reach = level + slope * together, width * math.sqrt(spread * more)
        numbers = [(middle + r) * part if way == "times" else middle + r + part for r in (0.0, -reach, reach)]
        if min(values) >= 0:
            numbers = [max(0.0, v) for v in numbers]
        for name, number in zip(("values", "low", "high"), numbers):
            result[name].append(number)
    return result


def without_gaps(values):
    """An average that is missing for a period lies between the ones around it. None if too much is missing."""
    known = [i for i, v in enumerate(values) if v is not None]
    if len(known) < FEWEST or len(known) < len(values) * 2 / 3:
        return None
    filled = list(values)
    for a, b in zip(known, known[1:]):
        for i in range(a + 1, b):
            filled[i] = values[a] + (values[b] - values[a]) * (i - a) / (b - a)
    return filled[known[0]:known[-1] + 1]


def go_on(numbers, days, unit, steps=None, adds_up=True):
    """The forecast for a number per period. numbers is a series by period, days are all the dates of the
    table. Returns (the finished past as [(period, value)], the period that isn't over yet or None, forecast
    with its periods), or (past, open one, None) if there is too little data."""
    periods, complete = complete_periods(days, unit)
    if not complete:
        return [], None, None
    first, last = min(complete), max(complete)
    past = [(p, None if pd.isna(numbers.get(p)) else float(numbers.get(p))) for p in pd.period_range(first, last)]
    if adds_up:
        past = [(p, v or 0.0) for p, v in past]
    newest = max(periods)
    unfinished = newest if newest > last else None
    values = without_gaps([v for _p, v in past])
    ahead = (newest - last).n + min(steps or USUAL_STEPS[unit], MOST_STEPS)
    found = forecast(values, unit, ahead) if values and past[-1][1] is not None else None
    if found:
        found["periods"] = [str(last + i) for i in range(1, ahead + 1)]
    return [(str(p), v) for p, v in past], str(unfinished) if unfinished is not None else None, found


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def usual_course(found, past, unit):
    """By how many percent each month, quarter or weekday usually is above or below the average, the strongest
    first. Nothing without a season, and nothing for the 52 weeks."""
    if not found["season"] or unit == "week":
        return []
    values = [v for _p, v in past if v is not None]
    average, first, listed = sum(values) / len(values), pd.Period(past[0][0]), []
    for position, part in enumerate(found["pattern"]):
        period = first + position
        name = {"day": lambda p: WEEKDAYS[p.dayofweek], "month": lambda p: MONTHS[p.month - 1], "quarter": lambda p: f"Q{p.quarter}"}[unit](period)
        listed.append({"when": name, "percent": round(((part - 1) if found["way"] == "times" else part / average if average else 0.0) * 100, 1)})
    return sorted(listed, key=lambda e: -e["percent"])


def tried_out(values, unit, steps):
    """How far off it would have been: the last periods are hidden and forecast from the ones before, as often as
    there is enough data for that. Returns {"times", "steps", "off", "simple_off", "inside"}, in shares of the real
    numbers. simple_off is what guessing the same as a year before (or as the last one) gives."""
    season, steps, tests = SEASON[unit], min(steps, max(1, len(values) // 6)), []
    for end in range(len(values) - steps, max(FEWEST, len(values) - steps * 6) - 1, -steps):
        if end < FEWEST:
            break
        found, real = forecast(values[:end], unit, steps), values[end:end + steps]
        before = [values[end + i - season] if end + i >= season > 1 else values[end - 1] for i in range(steps)]
        tests.append((real, found, before))
    size = sum(abs(r) for real, _f, _b in tests for r in real)
    if not tests or not size:
        return None
    return {
        "times": len(tests), "steps": steps,
        "off": sum(abs(r - f) for real, found, _b in tests for r, f in zip(real, found["values"])) / size,
        "simple_off": sum(abs(r - b) for real, _f, before in tests for r, b in zip(real, before)) / size,
        "inside": sum(low <= r <= high for real, found, _b in tests for r, low, high in zip(real, found["low"], found["high"])) / (len(tests) * steps),
    }


def by_period(evaluate, table, dates, measure, column, unit):
    """The number of each period, as a series."""
    return evaluate(table, dates, measure, [dates[column].dt.to_period(PERIODS[unit])])
