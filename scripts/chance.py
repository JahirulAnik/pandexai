"""Whether a difference is more than chance: the usual tests of statistics, without a package for them. Tests
hold the numbers against published ones."""
import math

import numpy as np


def _fraction(a, b, x):
    """The continued fraction of the incomplete beta function (Lentz)."""
    tiny, c, d = 1e-300, 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        for factor in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)), -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d, c = 1 + factor * d, 1 + factor / c
            d, c = 1 / (d if abs(d) > tiny else tiny), c if abs(c) > tiny else tiny
            step = d * c
            h *= step
        if abs(step - 1) < 1e-15:
            break
    return h


def beta_part(a, b, x):
    """The regularized incomplete beta function."""
    if x <= 0 or x >= 1:
        return 0.0 if x <= 0 else 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    return front * _fraction(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - front * _fraction(b, a, 1 - x) / b


def gamma_above(a, x):
    """The regularized upper incomplete gamma function."""
    if x <= 0:
        return 1.0
    front = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        term = total = 1 / a
        for n in range(1, 2000):
            term *= x / (a + n)
            total += term
            if term < total * 1e-16:
                break
        return max(0.0, 1 - front * total)
    b, tiny = x + 1 - a, 1e-300
    c, d = 1 / tiny, 1 / b
    h = d
    for i in range(1, 2000):
        factor = -i * (i - a)
        b += 2
        d = 1 / (factor * d + b or tiny)
        c = b + factor / c or tiny
        h *= d * c
        if abs(d * c - 1) < 1e-16:
            break
    return front * h


def t_chance(t, freedom):
    """How often a t this far from 0 comes up by chance, in either direction."""
    return beta_part(freedom / 2, 0.5, freedom / (freedom + t * t)) if freedom > 0 and math.isfinite(t) else 0.0


def f_chance(f, above, below):
    return beta_part(below / 2, above / 2, below / (below + above * f)) if f > 0 and below > 0 else 1.0


def chi_chance(chi, freedom):
    return gamma_above(freedom / 2, chi / 2)


def t_reach(freedom, chance=0.05):
    """The t that is passed by chance in so many of all cases: 1.96 for a lot of data."""
    low, high = 0.0, 1000.0
    for _ in range(200):
        middle = (low + high) / 2
        low, high = (middle, high) if t_chance(middle, freedom) > chance else (low, middle)
    return high


# ---------------------------------------------------------------- averages


def averages(a, b):
    """Two groups of numbers with spreads of their own (Welch). Returns {"difference", "low", "high", "chance"}."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    (va, vb), (na, nb) = (x.var(ddof=1) / len(x) for x in (a, b)), (len(a), len(b))
    difference, both = a.mean() - b.mean(), va + vb
    if both == 0:
        return {"difference": difference, "low": difference, "high": difference, "chance": 0.0 if difference else 1.0}
    freedom = both**2 / (va**2 / (na - 1) + vb**2 / (nb - 1))
    reach = t_reach(freedom) * math.sqrt(both)
    return {"difference": difference, "low": difference - reach, "high": difference + reach, "chance": t_chance(difference / math.sqrt(both), freedom)}


def several_averages(groups):
    """Whether any of several groups is different at all (Welch's analysis of variance)."""
    groups = [np.asarray(g, float) for g in groups]
    spread = [g.var(ddof=1) for g in groups]
    if min(spread) == 0:
        return 1.0 if len({g.mean() for g in groups}) == 1 else plain_averages(groups)
    k, weights = len(groups), np.array([len(g) / v for g, v in zip(groups, spread)])
    middle = (weights * [g.mean() for g in groups]).sum() / weights.sum()
    above = sum(w * (g.mean() - middle) ** 2 for w, g in zip(weights, groups)) / (k - 1)
    unsure = sum((1 - w / weights.sum()) ** 2 / (len(g) - 1) for w, g in zip(weights, groups))
    f = above / (1 + 2 * (k - 2) / (k**2 - 1) * unsure)
    return f_chance(f, k - 1, (k**2 - 1) / (3 * unsure))


def plain_averages(groups):
    everything = np.concatenate(groups)
    inside = sum(((g - g.mean()) ** 2).sum() for g in groups)
    between = sum(len(g) * (g.mean() - everything.mean()) ** 2 for g in groups)
    if inside == 0:
        return 0.0 if between else 1.0
    above, below = len(groups) - 1, len(everything) - len(groups)
    return f_chance(between / above / (inside / below), above, below)


def ranks(values):
    """1 for the smallest. Equal ones share theirs."""
    values = np.asarray(values, float)
    order = values.argsort(kind="stable")
    places = np.empty(len(values))
    places[order] = np.arange(1, len(values) + 1)
    _unique, at, counts = np.unique(values, return_inverse=True, return_counts=True)
    return (np.bincount(at, weights=places) / counts)[at], counts


def by_rank(a, b):
    """Mann and Whitney's test. A few huge orders can't mislead it, because only the order counts."""
    places, counts = ranks(np.concatenate([a, b]))
    na, nb = len(a), len(b)
    n = na + nb
    u, middle = places[:na].sum() - na * (na + 1) / 2, na * nb / 2
    spread = math.sqrt(na * nb / 12 * (n + 1 - ((counts**3 - counts).sum()) / (n * (n - 1))))
    return 1.0 if spread == 0 else math.erfc(max(0.0, abs(u - middle) - 0.5) / spread / math.sqrt(2))


# ---------------------------------------------------------------- shares


def shares(yes_a, all_a, yes_b, all_b):
    """Two shares, such as the returned orders of two regions."""
    a, b = yes_a / all_a, yes_b / all_b
    z = 1.959964
    ranges = []
    for yes, n in ((yes_a, all_a), (yes_b, all_b)):  # Wilson
        p = yes / n
        middle, reach = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        ranges.append((middle - reach, middle + reach))
    (low_a, high_a), (low_b, high_b) = ranges
    d = a - b
    return {"difference": d, "low": d - math.hypot(a - low_a, high_b - b), "high": d + math.hypot(high_a - a, b - low_b), "chance": exactly(yes_a, all_a - yes_a, yes_b, all_b - yes_b) if min(expected([[yes_a, all_a - yes_a], [yes_b, all_b - yes_b]]).ravel()) < 5 else table_chance([[yes_a, all_a - yes_a], [yes_b, all_b - yes_b]])}


def share_range(yes, n):
    """Between which shares the real one lies in 95 of 100 cases (Wilson)."""
    z, p = 1.959964, yes / n
    middle, reach = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, middle - reach), min(1.0, middle + reach)


def expected(table):
    table = np.asarray(table, float)
    return np.outer(table.sum(axis=1), table.sum(axis=0)) / table.sum()


def table_chance(table):
    """Pearson's chi squared for counts in a table."""
    table = np.asarray(table, float)
    table = table[table.sum(axis=1) > 0][:, table.sum(axis=0) > 0]
    if min(table.shape) < 2:
        return 1.0
    usual = expected(table)
    return chi_chance(float(((table - usual) ** 2 / usual).sum()), (table.shape[0] - 1) * (table.shape[1] - 1))


def exactly(a, b, c, d):
    """Fisher's exact test for small numbers."""
    first, second, yes = a + b, c + d, a + c
    whole = math.lgamma(first + second + 1) - math.lgamma(yes + 1) - math.lgamma(first + second - yes + 1)

    def chance(k):
        def ways(n, r):
            return math.lgamma(n + 1) - math.lgamma(r + 1) - math.lgamma(n - r + 1)

        return math.exp(ways(first, k) + ways(second, yes - k) - whole)

    here = chance(a)
    return min(1.0, sum(p for p in (chance(k) for k in range(max(0, yes - second), min(first, yes) + 1)) if p <= here * (1 + 1e-7)))


def corrected(chances):
    """Whoever looks at ten pairs finds one that seems real by chance. Holm's correction takes that into account."""
    order, result, most = sorted(range(len(chances)), key=chances.__getitem__), [0.0] * len(chances), 0.0
    for place, i in enumerate(order):
        most = max(most, min(1.0, chances[i] * (len(chances) - place)))
        result[i] = most
    return result


def verdict(chance):
    """real, probably, open or chance: how much a test says."""
    return "real" if chance < 0.01 else "probably" if chance < 0.05 else "open" if chance < 0.2 else "chance"


def rows_needed(difference, spread):
    """So many rows in each group would show a difference like this in 8 of 10 cases."""
    return None if not difference or not spread else math.ceil(2 * ((1.96 + 0.8416) * spread / difference) ** 2)
