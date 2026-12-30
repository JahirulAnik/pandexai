"""Linked tables in the app: what belongs together, and dashboards that use all of it."""
import pandas as pd
import pytest
from app_workspace import Problem, Workspace
from test_model import shop


@pytest.fixture
def workspace(tmp_path):
    for name, table in shop(120).items():
        table.to_csv(tmp_path / f"{name}.csv", index=False)
    space = Workspace(tmp_path)
    yield space
    space.rest(everything=True)


def test_links_are_found_and_kept(workspace):
    seen = workspace.links.look()
    assert {t["id"] for t in seen["tables"]} == {"orders.csv", "customers.csv", "products.csv", "returns.csv", "targets.csv"} and seen["links"] == []
    orders = next(t for t in seen["tables"] if t["id"] == "orders.csv")
    assert orders["rows"] == 120 and {"name": "order_id", "kind": "ID", "unique": True} in orders["columns"] and {"name": "product_id", "kind": "ID", "unique": False} in orders["columns"]
    first = next(s for s in seen["suggestions"] if {s["table"], s["to"]} == {"orders.csv", "customers.csv"})
    assert (first["column"], first["to_column"], first["to_unique"]) == ("customer_id", "id", True) and 0 < first["matched"] < first["filled"] and first["without"]
    seen = workspace.links.add({"links": seen["suggestions"]})
    assert len(seen["links"]) == 6 and seen["suggestions"] == []
    assert Workspace(workspace.folder).links.around("orders.csv")["links"]  # it is written down
    assert set(workspace.links.groups()["orders.csv"]) == {"customers", "products", "returns", "targets"}
    # Two tables have one link. A new one takes the place of the old one.
    seen = workspace.links.add({"table": "customers.csv", "column": "id", "to": "returns.csv", "to_column": "customer_id"})
    assert len(seen["links"]) == 6
    assert len(workspace.links.remove({"table": "returns.csv", "to": "customers.csv"})["links"]) == 5


@pytest.mark.parametrize("link, words", [
    ({"table": "orders.csv", "column": "amount", "to": "customers.csv", "to_column": "name"}, "No value of “amount” is also in “name”"),
    ({"table": "orders.csv", "column": "x", "to": "customers.csv", "to_column": "name"}, "No value"),
    ({"table": "orders.csv", "column": "order_id", "to": "orders.csv", "to_column": "order_id"}, "with another one"),
    ({"table": "orders.csv", "column": "order_id", "to": "../secret.csv", "to_column": "order_id"}, "isn't in the folder"),
])
def test_links_that_make_no_sense(workspace, link, words):
    with pytest.raises(Problem, match=words):
        workspace.links.add(link)
    assert workspace.links.around("orders.csv") is None


def test_a_dashboard_uses_the_linked_tables(workspace, tmp_path):
    lonely = workspace.make_dashboard("orders.csv", "Alone")
    assert "model" not in lonely and "region" not in lonely["columns"]
    workspace.links.add({"links": [{"table": "orders.csv", "column": "customer_id", "to": "customers.csv", "to_column": "id"}, {"table": "targets.csv", "column": "region", "to": "customers.csv", "to_column": "region"}]})
    info, report = workspace.build_dashboard("orders.csv", "Shop", charts=["total amount vs total target by region", "number of customers"])
    assert [t["name"] for t in info["model"]["tables"]] == ["customers", "targets"] and report["visuals"][0]["compared_with"] == "total target"
    # A dashboard from before gets the new columns too.
    assert "region" in workspace.refresh_dashboard(lonely["id"])["columns"]
    built = workspace.refresh_dashboard(info["id"])["built"]
    assert workspace.refresh_dashboard(info["id"])["built"] == built  # nothing has changed since
    customers = pd.read_csv(tmp_path / "customers.csv")
    pd.concat([customers, customers.tail(1).assign(id="C999")]).to_csv(tmp_path / "customers.csv", index=False)
    workspace.refresh_dashboard(info["id"])
    assert workspace.dashboard_facts(info["id"])["visuals"][1]["value"] == 31
    # Without the link the chart can't be drawn any more, and says so.
    workspace.links.remove({"table": "targets.csv", "to": "customers.csv"})
    assert workspace.refresh_dashboard(info["id"])["left_out"] == ["total amount vs total target by region"]


def test_the_clean_version_of_a_linked_table_is_used(workspace):
    workspace.links.add({"table": "orders.csv", "column": "customer_id", "to": "customers.csv", "to_column": "id"})
    clean = workspace.run("clean", ["customers.csv"])["report"]["cleaned_file"]
    assert workspace.links.around("orders.csv")["tables"] == [{"name": "customers", "file": clean}]
    seen = next(t for t in workspace.links.look()["tables"] if t["id"] == "customers.csv")
    assert seen["use"] == clean and seen["versions"] == ["customers.csv", clean]
    workspace.links.use({"table": "customers.csv", "file": "customers.csv"})
    assert workspace.links.around("orders.csv")["tables"][0]["file"] == "customers.csv"
    # A dashboard about the clean orders has the same links.
    clean = workspace.run("clean", ["orders.csv"])["report"]["cleaned_file"]
    assert workspace.links.around(clean)["name"] == "orders" and workspace.links.around(clean)["links"] == [["orders", "customer_id", "customers", "id"]]
    with pytest.raises(Problem, match="isn't in the folder"):
        workspace.links.use({"table": "customers.csv", "file": "orders.csv"})


def test_a_link_goes_on_with_the_clean_version_when_the_original_is_removed(workspace, tmp_path):
    workspace.links.add({"table": "orders.csv", "column": "customer_id", "to": "customers.csv", "to_column": "id"})
    clean = workspace.run("clean", ["customers.csv"])["report"]["cleaned_file"]
    prepared = workspace.run("prepare", [clean], {"steps": ["sort by name"]})["report"]["prepared_file"]
    (tmp_path / "customers.csv").unlink()
    seen = workspace.links.look()
    assert [t["versions"] for t in seen["tables"] if t["id"] == "customers.csv"] == [[clean, prepared]] and len(seen["links"]) == 1 and seen["links"][0]["matched"]
    assert workspace.links.around("orders.csv")["tables"] == [{"name": "customers", "file": prepared}] and workspace.links.around(clean)["tables"] == [{"name": "orders", "file": "orders.csv"}]
    # Without a link, two versions of the same table are still one table, and aren't offered to be linked.
    workspace.links.remove({"table": "orders.csv", "to": "customers.csv"})
    seen = workspace.links.look()
    assert [t["id"] for t in seen["tables"] if t["versions"] == [clean, prepared]] == [clean] and not any({s["table"], s["to"]} <= {clean, prepared} for s in seen["suggestions"])


def test_the_sheets_of_a_workbook_are_tables(tmp_path):
    tables = shop(60)
    with pd.ExcelWriter(tmp_path / "shop.xlsx") as book:
        for name in ("orders", "customers", "products"):
            tables[name].to_excel(book, sheet_name=name.capitalize(), index=False)
    space = Workspace(tmp_path)
    try:
        seen = space.links.look()
        assert [t["id"] for t in seen["tables"]] == ["shop.xlsx::Orders", "shop.xlsx::Customers", "shop.xlsx::Products"] and len(seen["suggestions"]) == 2
        space.links.add({"links": seen["suggestions"]})
        info, _report = space.build_dashboard("shop.xlsx", "Shop", charts=["total amount by region", "number of rows in Products"])
        assert [t["name"] for t in info["model"]["tables"]] == [s["to"].partition("::")[2] for s in seen["suggestions"]]
    finally:
        space.rest(everything=True)
