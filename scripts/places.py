"""Finds countries, regions and cities by their names, and draws the map that they are shown on. Everything
is on this computer: a map asks nobody on the internet for a picture."""
import gzip
import json
import math
import os
import re
import unicodedata
from functools import lru_cache

import pandas as pd

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps")
WIDE = 1600  # the drawing's own units
MOST_POINTS = 1500
HINTS = {
    "cities": {"city", "cities", "town", "place", "location", "stadt", "ort", "standort", "ville", "ciudad", "cidade", "citta", "branch", "store", "shop", "filiale"},
    "regions": {"state", "region", "province", "county", "bundesland", "kanton", "canton", "division", "district", "departement", "department", "provincia", "voivodeship", "gebiet"},
    "countries": {"country", "nation", "land", "staat", "pays", "pais", "paese", "market", "markt"},
}
LATITUDE, LONGITUDE = {"lat", "latitude", "breitengrad", "breite"}, {"lon", "lng", "long", "longitude", "laengengrad", "langengrad", "lange", "laenge"}
# Far away parts of a country are moved closer and made smaller: (where it is, how much of it, where it goes).
INSETS = {
    ("US", "AK"): ((-152, 63), 0.3, (-119, 26)), ("US", "HI"): ((-157.5, 20.7), 1.2, (-105.5, 26)),
    ("PT", "AC"): ((-28, 38.5), 0.45, (-11.8, 40.6)), ("PT", "MA"): ((-17, 32.7), 1, (-11.8, 38)), ("ES", "CN"): ((-15.6, 28.3), 0.8, (-9.5, 34.7)),
}
CODES = re.compile(r"[a-z]{2,3}")


def plain(text):
    """The same as in tools/build_maps.py: without accents, capitals and signs."""
    text = re.sub(r"[ßøØłŁæÆđĐœŒ]", lambda m: {"ß": "ss", "ø": "o", "ł": "l", "æ": "ae", "đ": "d", "œ": "oe"}[m[0].lower()], str(text))
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()).strip()


def _read(name):
    with gzip.open(os.path.join(FOLDER, name), "rt", encoding="utf-8") as f:
        return f.read()


@lru_cache(1)
def countries():
    return json.loads(_read("countries.json.gz"))


@lru_cache(1)
def regions():
    return json.loads(_read("regions.json.gz"))


@lru_cache(1)
def _country_names():
    return {name: i for i, (_iso, _name, names, _rings) in enumerate(countries()["places"]) for name in names.split("|") if name}


@lru_cache(1)
def _region_names():
    """{country: {name: numbers of its shapes}}. Some regions are made of several shapes."""
    found = {}
    for iso, country in regions().items():
        names = found[iso] = {}
        for i, (_code, _name, every, _rings) in enumerate(country["places"]):
            for name in every.split("|"):
                names.setdefault(name, []).append(i)
        for code, _name, every in country.get("groups", []):
            members = [i for i, place in enumerate(country["places"]) if place[0] == code]
            for name in every.split("|"):
                names.setdefault(name, members)
    return found


@lru_cache(1)
def _city_names():
    """{name: [(people, country, latitude, longitude)]}, the biggest first."""
    found, iso, lat, lon = {}, "", 0, 0
    for line in _read("cities.txt.gz").split("\n"):
        if "\t" not in line:
            iso, lat, lon = line, 0, 0
            continue
        down, right, people, name, *others = line.split("\t")
        lat, lon = lat + int(down), lon + int(right)
        for one in (plain(name), *(others[0].split("|") if others else ())):
            found.setdefault(one, []).append((int(people), iso, lat / 50, lon / 50))
    for places in found.values():
        places.sort(reverse=True)
    return found


# ---------------------------------------------------------------- what a list of names means


def hint_of(column):
    from gatherer import name_words

    words = {plain(w) for w in name_words(column)}
    return next((kind for kind, known in HINTS.items() if words & known), None)


def locate(labels, column="", least=0.6):
    """What the names in a column are: {"kind", "places": {label: place}, "missing": [...]}. A place is the
    number of a country, (country, numbers of its regions) or (latitude, longitude). None if fewer than
    "least" of them are places of the same kind."""
    labels = [str(label) for label in labels if str(label).strip() and str(label) != "(blank)"]
    if not labels:
        return None
    tries = {"countries": _as_countries(labels), "regions": _as_regions(labels), "cities": {}}
    share = {kind: len(found) / len(labels) for kind, found in tries.items()}
    hint = hint_of(column)
    if max(share.values()) < 1 or hint == "cities":
        tries["cities"] = _as_cities(labels)
        share["cities"] = len(tries["cities"]) / len(labels)
    best = max(share, key=lambda kind: (round(share[kind] + (0.1 if kind == hint else 0), 3), ("cities", "regions", "countries").index(kind)))
    if not tries[best] or share[best] < least:
        return None
    return {"kind": best, "places": tries[best], "missing": [label for label in labels if label not in tries[best]]}


def _as_countries(labels):
    names = _country_names()
    return {label: names[plain(label)] for label in labels if plain(label) in names}


def _as_regions(labels):
    """The regions of the country that has the most of them. Others follow if they have several of the rest."""
    left, found = {label: plain(label) for label in labels}, {}
    for turn in range(5):
        hits = {iso: [label for label, name in left.items() if name in names] for iso, names in _region_names().items()}
        iso = max(hits, key=lambda i: (len(hits[i]), sum(len(regions()[i]["places"]) < 60 for _ in [0]), -len(regions()[i]["places"])))
        if len(hits[iso]) < (2 if turn or len(labels) > 2 else 1):
            break
        for label in hits[iso]:
            found[label] = (iso, _region_names()[iso][left.pop(label)])
    return found


def _as_cities(labels):
    names, options = _city_names(), {}
    for label in labels:
        found = names.get(plain(label))
        if not found and "," in label:  # "Springfield, Illinois" or "Berlin, Germany"
            first, _comma, rest = label.partition(",")
            found = names.get(plain(first))
            found = found and (_within(found, plain(rest.split(",")[-1])) or _within(found, plain(rest)) or found)
        if found:
            options[label] = found
    # Most lists are about one country. There a small Frankfurt comes before a big one somewhere else.
    votes = {}
    for places in options.values():
        for iso in {place[1] for place in places}:
            votes[iso] = votes.get(iso, 0) + 1
    home = max(votes, key=votes.get) if votes else None
    if not home or votes[home] < 0.6 * len(options):
        return {label: places[0][2:] for label, places in options.items()}
    at_home = {label: next((p for p in places if p[1] == home), None) for label, places in options.items()}
    known = [p for p in at_home.values() if p]
    middle = sum(p[2] for p in known) / len(known), sum(p[3] for p in known) / len(known)
    found = {}
    for label, places in options.items():
        # The others are abroad, as long as they are big or not far away. A small town with this name on another continent is chance.
        place = at_home[label] or next((p for p in places if p[0] >= 50 or math.hypot(p[2] - middle[0], (p[3] - middle[1]) * math.cos(math.radians(middle[0]))) < 14), None)
        if place:
            found[label] = place[2:]
    return found


def _within(cities, name):
    """The cities that are in a country or a region with this name."""
    country = _country_names().get(name)
    if country is not None:
        iso = countries()["places"][country][0]
        if inside := [city for city in cities if city[1] == iso]:
            return inside
    return [city for city in cities if any(_is_inside(city[3], city[2], ring) for i in _region_names().get(city[1], {}).get(name, []) for ring in _outlines(city[1])[i])]


def position_columns(columns):
    """The columns with a latitude and a longitude, if there are any."""
    from gatherer import name_words

    def like(known):
        return next((c for c in columns if (words := name_words(str(c).rpartition(".")[2])) and plain(words[-1]) in known and len(words) < 3), None)

    lat, lon = like(LATITUDE), like(LONGITUDE)
    return (lat, lon) if lat is not None and lon is not None else None


def from_positions(labels, keys, lat, lon):
    """Places that the file itself has the positions of: for every label the middle of its rows."""
    lat, lon = pd.to_numeric(lat, errors="coerce"), pd.to_numeric(lon, errors="coerce")
    good = lat.between(-90, 90) & lon.between(-180, 180) & ~((lat == 0) & (lon == 0))
    middle = pd.DataFrame({"lat": lat[good], "lon": lon[good]}).groupby(keys[good]).median()
    places = {str(label): (float(middle.at[label, "lat"]), float(middle.at[label, "lon"])) for label in labels if label in middle.index}
    return {"kind": "cities", "places": places, "missing": [str(label) for label in labels if label not in middle.index]} if places else None


# ---------------------------------------------------------------- drawing


def _lines(source):
    """Every line as degrees."""
    unit = source["unit"]
    for numbers in source["arcs"]:
        x = y = 0
        points = []
        for i in range(0, len(numbers), 2):
            x, y = x + numbers[i], y + numbers[i + 1]
            points.append((x * unit, y * unit))
        yield points


@lru_cache(300)
def _outlines(iso=None):
    """The rings of every place of a country, or of every country, as degrees."""
    source = regions()[iso] if iso else countries()
    lines = list(_lines(source))

    def join(ring):
        points = []
        for i in ring:
            line = lines[i] if i >= 0 else lines[~i][::-1]
            points += line[1:] if points else line
        return points

    outlines = []
    for place in source["places"]:
        rings = [join(ring) for ring in place[3]]
        inset = INSETS.get((iso, place[0]))
        if inset:
            (lon0, lat0), size, (lon1, lat1) = inset
            rings = [[(lon1 + (x - lon0) * size * math.cos(math.radians(lat0)) / math.cos(math.radians(lat1)), lat1 + (y - lat0) * size) for x, y in ring if x < 0 or iso != "US"] for ring in rings]
        outlines.append([ring for ring in rings if len(ring) > 2])
    return outlines


def _size(ring):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2


def _main_parts(rings):
    """What a country is thought of as: France without its islands in other oceans."""
    most = max(map(_size, rings), default=0)
    return [ring for ring in rings if _size(ring) >= most * 0.12]


def _projection(box):
    """Turns degrees into a flat drawing. The whole world gets the shape people know, everything smaller is
    seen from right above its middle, so that areas are right."""
    west, south, east, north = box
    if east - west > 150:
        def world(lon, lat):  # the Natural Earth projection
            p = math.radians(lat)
            p2 = p * p
            p4 = p2 * p2
            return (math.radians(lon) * (0.8707 - 0.131979 * p2 + p4 * (-0.013791 + p4 * (0.003971 * p2 - 0.001529 * p4))),
                    -p * (1.007226 + p2 * (0.015085 + p4 * (-0.044475 + 0.028874 * p2 - 0.005916 * p4))))
        return world
    lon0, lat0 = math.radians((west + east) / 2), math.radians((south + north) / 2)
    sin0, cos0 = math.sin(lat0), math.cos(lat0)

    def near(lon, lat):  # Lambert's azimuthal equal-area projection
        lon, lat = math.radians(lon) - lon0, math.radians(lat)
        away = 1 + sin0 * math.sin(lat) + cos0 * math.cos(lat) * math.cos(lon)
        k = math.sqrt(2 / max(away, 0.08))
        return k * math.cos(lat) * math.sin(lon), -k * (cos0 * math.sin(lat) - sin0 * math.cos(lat) * math.cos(lon))
    return near


def draw(located, labels):
    """The map for some places: {"width", "height", "land", "places": {number of the label: a path, or a
    point}, "missing"}. labels are the values of the column in their order."""
    kind, places = located["kind"], located["places"]
    if kind == "countries":
        focus = [ring for place in places.values() for ring in _main_parts(_outlines()[place])]
    elif kind == "regions":
        focus = [ring for iso, members in places.values() for i in members for ring in _main_parts(_outlines(iso)[i])]
        for iso in {iso for iso, _members in places.values()}:  # the whole country, also where nothing was sold
            focus += [max(_main_parts(rings), key=_size) for rings in _outlines(iso) if rings and any((iso, place[0]) not in INSETS for place in regions()[iso]["places"])]
        focus = _together(focus)
    else:
        focus = [[(lon, lat)] for lat, lon in places.values()]
    points = [point for ring in focus for point in ring]
    box = [min(x for x, _y in points), min(y for _x, y in points), max(x for x, _y in points), max(y for _x, y in points)]
    if kind == "cities":  # some land around them, also around a single one
        across, down = max(box[2] - box[0], 3.2), max(box[3] - box[1], 2.2)
        middle = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        box = [middle[0] - across * 0.6, middle[1] - down * 0.6, middle[0] + across * 0.6, middle[1] + down * 0.6]
        points = [(box[0] + (box[2] - box[0]) * i / 8, box[1] + (box[3] - box[1]) * j / 8) for i in range(9) for j in range(9)]
    is_world = box[2] - box[0] > 150
    if is_world:
        points = [(-168 + 28 * i, -55 + 15 * j) for i in range(13) for j in range(10)]
    flat = _projection(box)
    drawn = [flat(*point) for point in points]
    left, right, top, bottom = min(x for x, _y in drawn), max(x for x, _y in drawn), min(y for _x, y in drawn), max(y for _x, y in drawn)
    wide, high = max(right - left, 1e-6), max(bottom - top, 1e-6)
    shape = min(max(wide / high, 1.35), 2.1)  # neither a tower nor a ribbon
    wide, high = (wide, wide / shape) if wide / high > shape else (high * shape, high)
    margin = 1.0 if is_world else 1.06
    scale = WIDE / (wide * margin)
    middle_x, middle_y, height = (left + right) / 2, (top + bottom) / 2, round(WIDE / shape)

    def place(point):
        x, y = flat(*point)
        return (x - middle_x) * scale + WIDE / 2, (y - middle_y) * scale + height / 2

    def path(rings):
        parts = []
        for ring in rings:
            spots = [place(point) for point in ring]
            xs, ys = [x for x, _y in spots], [y for _x, y in spots]
            # A wide tile shows a little more on both sides.
            if max(xs) < -0.6 * WIDE or min(xs) > 1.6 * WIDE or max(ys) < 0 or min(ys) > height or not is_world and max(xs) - min(xs) > 40 * WIDE:
                continue
            at, steps = None, []
            for x, y in spots:
                spot = round(x), round(y)
                if at is None:
                    steps.append(f"M{spot[0]},{spot[1]}l")
                elif spot != at:
                    steps.append(f"{spot[0] - at[0]},{spot[1] - at[1]} ")
                else:
                    continue
                at = spot
            if len(steps) > 3:
                parts.append("".join(steps).rstrip() + "z")
        return "".join(parts)

    result = {"kind": kind, "width": WIDE, "height": height, "places": {}, "missing": [i for i, label in enumerate(labels) if label not in places and label != "(blank)"]}
    own = {iso for iso, _members in places.values()} if kind == "regions" else set()
    shown = [i for i, country in enumerate(countries()["places"]) if country[0] not in own | {"AQ"} and not (kind == "countries" and i in places.values())]
    result["land"] = path([ring for i in shown for ring in _outlines()[i]])
    for i, label in enumerate(labels):
        if label not in places:
            continue
        if kind == "cities":
            lat, lon = places[label]
            x, y = place((lon, lat))
            result["places"][i] = [round(x), round(y)]
        else:
            rings = _outlines()[places[label]] if kind == "countries" else [ring for n in places[label][1] for ring in _outlines(places[label][0])[n]]
            result["places"][i] = path(rings)
    if kind == "regions":  # the regions without a number, so that the country is whole
        taken = {(iso, i) for iso, members in places.values() for i in members}
        result["empty"] = path([ring for iso in own for i, rings in enumerate(_outlines(iso)) if (iso, i) not in taken for ring in rings])
    elif kind == "cities" and not is_world and box[2] - box[0] < 60:
        near = {countries()["places"][i][0] for i in _countries_with(places.values())}
        result["borders"] = path([ring for iso in near if iso in regions() and len(regions()[iso]["places"]) < 60 for rings in _outlines(iso) for ring in rings])
    return result


def _together(rings):
    """Without what is far away from everything else, such as islands on the other side of the world."""
    middles = [(sum(x for x, _y in ring) / len(ring), sum(y for _x, y in ring) / len(ring)) for ring in rings]
    order = sorted(middles)[len(middles) // 2][0], sorted(y for _x, y in middles)[len(middles) // 2]
    away = [math.hypot(x - order[0], y - order[1]) for x, y in middles]
    usual = sorted(away)[int(len(away) * 0.8)] or 1
    return [ring for ring, distance in zip(rings, away) if distance <= 3 * usual]


def _countries_with(points):
    """The countries that points are in."""
    found = set()
    for lat, lon in points:
        for i, rings in enumerate(_outlines()):
            if i not in found and any(_is_inside(lon, lat, ring) for ring in rings):
                found.add(i)
                break
    return found


def _is_inside(x, y, ring):
    inside, (x1, y1) = False, ring[-1]
    for x2, y2 in ring:
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
        x1, y1 = x2, y2
    return inside
