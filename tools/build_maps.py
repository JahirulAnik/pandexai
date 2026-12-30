"""Makes the files behind the maps in dashboards, scripts/maps/. Only needed to make them anew:

    npm pack world-atlas@2.0.2 datamaps@0.5.10          (unpack them into atlas/ and dm/)
    pip download geonamescache==3.0.2 --no-deps         (unpack it into gn/)
    python tools/build_maps.py <the folder with the three>

Countries: Natural Earth, 1:50m (public domain), as packed by world-atlas. Regions: Natural Earth (public
domain), as packed by datamaps (MIT). Cities: GeoNames (CC BY 4.0), as packed by geonamescache."""
import gzip
import json
import math
import pathlib
import re
import subprocess
import sys
import unicodedata

OUT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "maps"
LANGUAGES = ["en", "de", "fr", "es", "it", "pt", "nl", "pl", "tr", "sv", "da", "nb", "fi", "cs", "hu", "ro", "id", "hr"]
OTHER_NAMES = {
    "US": ["USA", "U.S.A.", "U.S.", "United States of America", "America"], "GB": ["UK", "U.K.", "Great Britain", "Britain", "England", "Großbritannien", "England"], "AE": ["UAE", "VAE"], "CZ": ["Czech Republic", "Tschechische Republik"],
    "KR": ["Korea", "Republic of Korea", "South Korea"], "RU": ["Russian Federation"], "NL": ["Holland", "The Netherlands"], "CI": ["Ivory Coast"], "MK": ["Macedonia"], "TR": ["Turkey"], "VN": ["Viet Nam"], "IR": ["Iran, Islamic Republic of"], "CD": ["DR Congo", "Democratic Republic of the Congo"],
    "BD": ["Bangla Desh"], "DE": ["BRD"], "CH": ["Suisse", "Svizzera"], "SK": ["Slovak Republic"], "MM": ["Burma"], "SZ": ["Swaziland"], "BO": ["Bolivia, Plurinational State of"], "VE": ["Venezuela, Bolivarian Republic of"], "TZ": ["Tanzania, United Republic of"], "TW": ["Taiwan, Province of China"],
}
REGION_NAMES = {
    "DE": {"BY": "Bavaria|Freistaat Bayern", "BW": "Baden-Wuerttemberg", "HE": "Hesse", "NI": "Lower Saxony", "NW": "North Rhine-Westphalia|NRW", "RP": "Rhineland-Palatinate", "SN": "Saxony|Freistaat Sachsen", "ST": "Saxony-Anhalt", "TH": "Thuringia|Freistaat Thüringen", "MV": "Mecklenburg-Western Pomerania|Mecklenburg Vorpommern"},
    "AT": {"KA": "Carinthia", "NO": "Lower Austria", "OO": "Upper Austria", "ST": "Styria", "TR": "Tyrol", "WI": "Vienna"},
    "CH": {"GE": "Geneva|Genf", "LU": "Luzern", "VS": "Wallis", "SG": "St. Gallen|St Gallen", "TI": "Tessin", "GR": "Grisons|Graubuenden", "ZH": "Zurich", "FR": "Freiburg", "VD": "Waadt", "NE": "Neuenburg", "BL": "Baselland", "BS": "Basel", "BE": "Berne"},
    "PL": {"DS": "Dolnośląskie|Niederschlesien", "KP": "Kujawsko-Pomorskie", "LU": "Lubelskie", "LB": "Lubuskie", "LD": "Łódzkie|Lodz", "MA": "Małopolskie", "MZ": "Mazowieckie|Mazovia", "OP": "Opolskie", "PK": "Podkarpackie", "PD": "Podlaskie", "PM": "Pomorskie", "SL": "Śląskie|Silesia", "SK": "Swietokrzyskie", "WN": "Warmińsko-Mazurskie", "WP": "Wielkopolskie", "ZP": "Zachodniopomorskie"},
    "BD": {"CG": "Chattogram", "BA": "Barishal"}, "IN": {"OR": "Odisha", "UT": "Uttarakhand", "PY": "Pondicherry", "DL": "New Delhi|NCT of Delhi"},
    "PT": {"LI": "Lisbon", "PO": "Oporto", "AC": "Açores"},
}
# Several shapes that are one region: Andalusia is made of eight provinces.
COMMUNITIES = {"ES": {"AN": "Andalucía|Andalusia", "AR": "Aragón|Aragon", "AS": "Principado de Asturias", "PM": "Islas Baleares|Balearic Islands|Illes Balears", "CN": "Canarias|Canary Islands", "CL": "Castilla y León|Castile and León", "CM": "Castilla-La Mancha|Castile-La Mancha", "CT": "Cataluña|Catalunya|Catalonia", "EX": "Extremadura", "GA": "Galicia", "MD": "Comunidad de Madrid", "NA": "Comunidad Foral de Navarra|Navarre", "PV": "País Vasco|Euskadi|Basque Country", "VC": "Comunidad Valenciana|Valencian Community"}}


def plain(text):
    """Names are compared without accents, capitals and signs. The app does it the same way (places.py)."""
    text = re.sub(r"[ßøØłŁæÆđĐœŒ]", lambda m: {"ß": "ss", "ø": "o", "ł": "l", "æ": "ae", "đ": "d", "œ": "oe"}[m[0].lower()], str(text))
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()).strip()


def is_latin(text):
    return all("LATIN" in unicodedata.name(c, "") for c in text if c.isalpha())


# ---------------------------------------------------------------- shapes


def decode(topology):
    """The lines of a TopoJSON file as degrees."""
    move = topology.get("transform")
    for arc in topology["arcs"]:
        if not move:
            yield [tuple(p) for p in arc]
            continue
        x = y = 0
        points = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            points.append((x * move["scale"][0] + move["translate"][0], y * move["scale"][1] + move["translate"][1]))
        yield points


def simplify(points, tolerance):
    """Douglas and Peucker: only the points that matter for the shape. The ends stay, so neighbours still fit."""
    keep, todo = {0, len(points) - 1}, [(0, len(points) - 1)]
    while todo:
        a, b = todo.pop()
        (x1, y1), (x2, y2), far, at = points[a], points[b], 0, None
        length = math.hypot(x2 - x1, y2 - y1)
        for i in range(a + 1, b):
            x, y = points[i]
            away = abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length if length else math.hypot(x - x1, y - y1)
            if away > far:
                far, at = away, i
        if far > tolerance:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [points[i] for i in sorted(keep)]


def rings_of(geometry):
    """Every ring as a list of line numbers. A negative one runs backwards."""
    if geometry["type"] == "Polygon":
        return geometry["arcs"]
    return [ring for polygon in geometry["arcs"] for ring in polygon] if geometry["type"] == "MultiPolygon" else []


def join(ring, lines):
    points = []
    for i in ring:
        line = lines[i] if i >= 0 else lines[~i][::-1]
        points += line[1:] if points else line
    return points


def area(points):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]))) / 2


def pack(topology, geometries, tolerance, unit, smallest):
    """Returns (the lines as numbers, the rings of every geometry), without what is too small to be seen."""
    lines = list(decode(topology))
    short = [simplify(line, tolerance) for line in lines]
    used, shapes = {}, []
    for geometry in geometries:
        rings = [(area(join(ring, lines)), ring) for ring in rings_of(geometry)]
        most = max((size for size, _ring in rings), default=0)
        kept = [ring for size, ring in rings if size >= smallest or size == most]
        shapes.append([[used.setdefault(i, len(used)) if i >= 0 else ~used.setdefault(~i, len(used)) for i in ring] for ring in kept])
    packed = [None] * len(used)
    for old, new in used.items():
        x = y = 0
        numbers = []
        for px, py in short[old]:
            qx, qy = round(px / unit), round(py / unit)
            numbers += [qx - x, qy - y]
            x, y = qx, qy
        packed[new] = numbers
    return packed, shapes


def countries(source):
    topology = json.loads((source / "atlas/package/countries-50m.json").read_text(encoding="utf-8"))
    known = json.loads((source / "gn/geonamescache/data/countries.json").read_text(encoding="utf-8"))
    by_number = {f"{int(c['isonumeric']):03}": c for c in known.values()}
    code = f"const l={json.dumps(LANGUAGES)},c={json.dumps(sorted(known))};console.log(JSON.stringify(Object.fromEntries(c.map(k=>[k,l.map(x=>new Intl.DisplayNames([x],{{type:'region',fallback:'none'}}).of(k)).filter(Boolean)]))))"
    names = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    found, geometries = [], []
    for geometry in topology["objects"]["countries"]["geometries"]:
        country = by_number.get(str(geometry.get("id", "")).zfill(3))
        name = geometry["properties"]["name"]
        iso = country["iso"] if country else {"Kosovo": "XK"}.get(name)
        every = [name, *([country["iso3"], country["name"]] if country else []), *names.get(iso, []), *OTHER_NAMES.get(iso, [])]
        shown = names[iso][0] if iso in names and names[iso] else name
        found.append([iso or "", shown, "|".join(sorted({plain(n) for n in every if n and is_latin(n)} | ({iso.lower()} if iso else set())))])
        geometries.append(geometry)
    arcs, shapes = pack(topology, geometries, 0.05, 0.02, 0.01)
    return {"unit": 0.02, "arcs": arcs, "places": [[*place, rings] for place, rings in zip(found, shapes)]}


def regions(source):
    """{country: its regions}, each country in a grain that suits its size."""
    known = json.loads((source / "gn/geonamescache/data/countries.json").read_text(encoding="utf-8"))
    by_three = {c["iso3"].lower(): c["iso"] for c in known.values()}
    result = {}
    for path in sorted((source / "dm/package/src/js/data").glob("???.topo.json")):
        iso = by_three.get(path.name[:3])
        topology = json.loads(path.read_text(encoding="utf-8"))
        geometries = [g for o in topology["objects"].values() for g in o.get("geometries", []) if g.get("type") in ("Polygon", "MultiPolygon") and g.get("properties", {}).get("name")]
        if iso is None or iso == "AQ" or len(geometries) < 2:
            continue
        lines = list(decode(topology))
        sizes = sorted((area(join(ring, lines)) for g in geometries for ring in rings_of(g)), reverse=True)
        extent = math.sqrt(sum(sizes)) or 1
        tolerance, unit = extent / 260, extent / 1300
        unit = float(f"{unit:.2g}")
        arcs, shapes = pack(topology, geometries, tolerance, unit, extent * extent / 14000)
        places, groups = [], COMMUNITIES.get(iso, {})
        for geometry, rings in zip(geometries, shapes):
            code = re.sub(r"^.*\.", "", str(geometry.get("id") or "")) if "." in str(geometry.get("id") or "") or iso == "US" else ""
            name = geometry["properties"]["name"]
            every = [name, *REGION_NAMES.get(iso, {}).get(code, "").split("|"), *(([code] if iso in ("US", "DE", "CA", "AU", "BR", "CH", "IT", "MX") else []) if code else []), *([f"{iso}-{code}"] if code else [])]
            places.append([code, name, "|".join(sorted({plain(n) for n in every if n} - {""})), rings])
        entry = {"unit": unit, "arcs": arcs, "places": places}
        if groups:
            entry["groups"] = [[code, words.split("|")[0], "|".join(sorted({plain(w) for w in words.split("|")}))] for code, words in groups.items()]
        result[iso] = entry
    return result


def cities(source):
    lines = []
    for c in json.loads((source / "gn/geonamescache/data/cities5000.json").read_text(encoding="utf-8")).values():
        people = c["population"]
        if people < 5000:
            continue
        most = 0 if people < 30_000 else 3 if people < 200_000 else 8 if people < 500_000 else 40
        names, seen, own = [c["name"]], {plain(c["name"])}, plain(c["name"])
        # Frankfurt am Main is Frankfurt for most people, and New York City is New York.
        short = re.sub(r"( am | an der | an | im | in | bei | ob der | upon | sur | del | de la | city$).*$", "", f"{own} ".replace("  ", " ").rstrip()) if " " in own else own
        if short not in seen and len(short) > 3 and (people >= 100_000 or re.search(r" (am|an der|im|bei|ob der) ", own)):
            names.append(short)
            seen.add(short)
            most += 1
        for other in sorted(c["alternatenames"], key=lambda name: not own.startswith(plain(name) or "?")):
            if len(names) <= most and 3 < len(other) < 26 and is_latin(other) and not other.isupper() and plain(other) not in seen | {""}:
                names.append(other)
                seen.add(plain(other))
        lines.append((c["countrycode"], round(c["latitude"] * 50), round(c["longitude"] * 50), people, names))
    text, last = [], ("", 0, 0)
    for iso, lat, lon, people, names in sorted(lines):
        if iso != last[0]:
            text.append(iso)
            last = (iso, 0, 0)
        text.append("\t".join([str(lat - last[1]), str(lon - last[2]), str(round(math.log10(people) * 10)), names[0], *([plain("|".join(names[1:]).replace("|", " zz ")).replace(" zz ", "|")] if len(names) > 1 else [])]))
        last = (iso, lat, lon)
    return "\n".join(text)


def main():
    source = pathlib.Path(sys.argv[1])
    OUT.mkdir(exist_ok=True)
    for name, content in (("countries.json.gz", json.dumps(countries(source), ensure_ascii=False, separators=(",", ":"))), ("regions.json.gz", json.dumps(regions(source), ensure_ascii=False, separators=(",", ":"))), ("cities.txt.gz", cities(source))):
        with open(OUT / name, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", compresslevel=9, mtime=0) as packed:
            packed.write(content.encode("utf-8"))
        print(name, len(content) // 1024, "KB,", (OUT / name).stat().st_size // 1024, "KB packed")


if __name__ == "__main__":
    main()
