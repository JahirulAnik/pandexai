"""Maps: whether names are found, and whether what is drawn is where it belongs."""
import re

import pandas as pd
import places
import pytest
from clean import json_safe
from dashboard import dashboard_file
from test_dashboard import run_engine
from visuals import pack, parse_visual, places_of, prepare, suggest_dashboard, visual_facts


@pytest.mark.parametrize("column, labels, kind, missing", [
    ("country", ["Germany", "Frankreich", "Italia", "POL", "at", "USA", "Türkiye", "Côte d'Ivoire", "Atlantis"], "countries", ["Atlantis"]),
    ("state", ["Bayern", "Lower Saxony", "Hessen", "NRW", "Berlin", "Baden-Württemberg"], "regions", []),
    ("us_state", ["CA", "NY", "TX", "Florida", "IN", "DE"], "regions", []),  # not Canada, India and Germany
    ("division", ["Dhaka", "Chattogram", "Khulna", "Sylhet"], "regions", []),
    ("city", ["Leipzig", "München", "Köln", "Frankfurt", "Wien", "Paris"], "cities", []),
    ("city", ["Dhaka", "New York", "Tokyo", "São Paulo", "Nowhere at all"], "cities", ["Nowhere at all"]),
    ("comunidad", ["Andalucía", "Cataluña", "Madrid", "Galicia"], "regions", []),
])
def test_names_become_places(column, labels, kind, missing):
    found = places.locate(labels, column)
    assert found["kind"] == kind and found["missing"] == missing


def test_other_words_are_no_places():
    assert places.locate(["North", "South", "East", "West"], "region") is None
    assert places.locate(["Tea", "Coffee", "Machines"], "product") is None and places.locate([], "city") is None and places.locate(["(blank)", " "], "city") is None


def test_a_small_town_belongs_to_the_country_of_the_others():
    found = places.locate(["Hamburg", "Bremen", "Kiel", "Halle", "Frankfurt", "Weimar", "Atlantis"], "city")
    lat, lon = found["places"]["Frankfurt"]
    assert (lat, lon) == (pytest.approx(50.1, abs=0.3), pytest.approx(8.7, abs=0.3)) and found["missing"] == ["Atlantis"]  # there is one in South Africa
    assert places.locate(["Springfield, Illinois", "Berlin, Germany"], "city")["places"]["Springfield, Illinois"][0] == pytest.approx(39.8, abs=0.3)


def spots(path):
    """The points of a drawn shape."""
    found = []
    for x, y, steps in re.findall(r"M(-?\d+),(-?\d+)l([^z]*)z", path):
        x, y = int(x), int(y)
        found.append((x, y))
        for dx, dy in re.findall(r"(-?\d+),(-?\d+)", steps):
            x, y = x + int(dx), y + int(dy)
            found.append((x, y))
    return found


def middle(path):
    points = spots(path)
    return sum(x for x, _y in points) / len(points), sum(y for _x, y in points) / len(points)


def test_places_are_drawn_where_they_belong():
    labels = ["Germany", "Portugal", "Poland", "Italy", "Sweden"]
    drawn = places.draw(places.locate(labels, "country"), labels)
    (de, pt, pl, it, se) = (middle(drawn["places"][i]) for i in range(5))
    assert pt[0] < de[0] < pl[0] and se[1] < de[1] < it[1] and drawn["missing"] == []
    assert all(0 <= x <= drawn["width"] and 0 <= y <= drawn["height"] for i in range(5) for x, y in [middle(drawn["places"][i])])
    labels = ["Hamburg", "München", "Köln", "Berlin", "(blank)"]
    drawn = places.draw(places.locate(labels, "city"), labels)
    hamburg, munich, cologne, berlin = (drawn["places"][i] for i in range(4))
    assert hamburg[1] < berlin[1] < cologne[1] < munich[1] and cologne[0] < hamburg[0] < munich[0] < berlin[0] and drawn["borders"]
    world = places.draw(places.locate(["Brazil", "Japan", "Canada"], "country"), ["Brazil", "Japan", "Canada"])
    assert world["height"] < 800 and middle(world["places"][2])[0] < middle(world["places"][0])[0] < middle(world["places"][1])[0]
    # Alaska is next to the others, and one single place has land around it too.
    states = places.draw(places.locate(["Alaska", "Texas", "Maine"], "state"), ["Alaska", "Texas", "Maine"])
    assert middle(states["places"][0])[0] < middle(states["places"][1])[0] and states["empty"]
    assert places.draw(places.locate(["Kiel"], "city"), ["Kiel"])["land"]


SALES = pd.DataFrame({"country": ["Germany", "France", "Spain", "Germany", "Atlantis", None] * 10, "store": [f"S{i % 5}" for i in range(60)], "sales": range(60)})


def test_the_numbers_on_a_map():
    table, dates = prepare(SALES)
    visual = parse_visual("map of total sales by country in €", table, dates)
    assert visual["type"] == "map" and parse_visual("total sales by country as map", table, dates)["type"] == "map"
    data = json_safe({"rowCount": 60, "title": "t", "color": None, "logo": None, **pack(table, dates, [visual], [])})
    result = run_engine(data, [{"visual": data["visuals"][0], "range": None, "picks": {}}])
    view, wanted = result["views"][0], SALES.groupby("country")["sales"].sum()
    assert {g["name"]: g["value"] for g in view["groups"]} == wanted.drop("Atlantis").to_dict() and set(view["lost"]) == {"Atlantis", "(blank)"}
    assert "map" in result["types"][0] and "total sales by country as map in €" in result["layout"]
    assert visual_facts(visual, table, dates)["places_not_found"] == ["Atlantis"]
    # The editor offers a map for the country, although no chart shows one yet.
    other = parse_visual("total sales by store", table, dates)
    assert "maps" in pack(table, dates, [other], []) and "maps" not in pack(table, dates, [other], [], only_shown=True)


def test_positions_in_the_file():
    stores = pd.DataFrame({"store": ["A", "B", "C", "A"], "lat": [52.5, 48.1, 53.5, 52.6], "lng": [13.4, 11.6, 10.0, 13.4], "visits": [1, 2, 3, 4]})
    table, _dates = prepare(stores)
    found = places_of("store", table)
    assert found["kind"] == "cities" and found["places"]["A"] == (pytest.approx(52.55), pytest.approx(13.4)) and found["missing"] == []


@pytest.mark.parametrize("text, words", [
    ("map of total sales by store", "None of the values in 'store' is a country"), ("map of total sales", "needs one thing after 'by'"), ("map of total sales by country and store", "needs one thing after 'by'"),
])
def test_what_is_no_map(text, words):
    with pytest.raises(ValueError, match=re.escape(words)):
        parse_visual(text, *prepare(SALES))


def test_a_map_suggests_itself(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert "map of total sales by country" in suggest_dashboard(*prepare(SALES))[0]
    SALES.to_csv("sales.csv", index=False)
    report = dashboard_file("sales.csv", locked=True)
    assert any(v["shown_as"] == "map" for v in report["visuals"])
