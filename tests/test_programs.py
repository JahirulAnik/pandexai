"""Business programs. None of them is asked for real here: a server on this computer answers the way their
documentation says they do."""
import base64
import http.server
import json
import threading
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import programs
import pytest
from app_sources import Connections
from app_workspace import Problem
from programs import Refused, ask, list_of, read_program


@pytest.fixture
def world(monkeypatch):
    """A server that answers with whatever a test puts into it: {(method, path): answer or function}."""
    asked, answers = [], {}

    class Room(http.server.BaseHTTPRequestHandler):
        def answer(self):
            parts, length = urlsplit(self.path), int(self.headers.get("Content-Length") or 0)
            sent = self.rfile.read(length).decode()
            seen = {"path": parts.path, "query": {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}, "body": sent, "headers": dict(self.headers.items())}
            asked.append(seen)
            found = answers.get((self.command, parts.path), (404, {}, {"message": "nothing here"}))
            found = found(seen) if callable(found) else found
            status, headers, content = found if isinstance(found, tuple) else (200, {}, found)
            data = content if isinstance(content, bytes) else json.dumps(content).encode()
            self.send_response(status)
            for name, value in {"Content-Length": str(len(data)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = answer

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Room)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(programs, "HOSTS", {**{k: here for k in programs.HOSTS}, "google sign-in": f"{here}/token"})
    monkeypatch.setattr(programs.time, "sleep", lambda _seconds: None)
    yield type("World", (), {"here": here, "asked": asked, "answers": answers})
    server.shutdown()
    server.server_close()


def money(amount):
    return {"shopMoney": {"amount": amount, "currencyCode": "EUR"}}


def test_shopify(world):
    shop = {"engine": "shopify", "host": world.here, "user": "my-id"}
    world.answers["POST", "/admin/oauth/access_token"] = lambda asked: {"access_token": "shpat_day", "scope": "read_orders", "expires_in": 86399} if parse_qs(asked["body"]) == {"client_id": ["my-id"], "client_secret": ["my-secret"], "grant_type": ["client_credentials"]} else (400, {}, {"error_description": "shop_not_permitted"})

    def orders(asked):
        sent = json.loads(asked["body"])
        if asked["headers"]["X-Shopify-Access-Token"] not in ("shpat_day", "shpat_old"):
            return 401, {}, {"errors": "Invalid API key"}
        if "sourceName" in sent["query"]:  # a field that this version doesn't know
            return {"errors": [{"message": "Field 'sourceName' doesn't exist on type 'Order'", "extensions": {"code": "undefinedField", "typeName": "Order", "fieldName": "sourceName"}}]}
        if "first: 50, after" in sent["query"]:
            return {"errors": [{"message": "Query cost is 1500", "extensions": {"code": "MAX_COST_EXCEEDED"}}]}
        second = sent["variables"]["after"] == "c1"
        node = {"name": "#1002" if second else "#1001", "createdAt": "2025-03-01T10:00:00Z", "cancelledAt": None, "displayFinancialStatus": "PAID", "displayFulfillmentStatus": "FULFILLED", "currentTotalPriceSet": money("12.50"), "totalPriceSet": money("20.00"), "customer": None if second else {"id": "gid://shopify/Customer/77", "displayName": "Anna"}, "shippingAddress": {"city": "Bonn", "country": "Germany"}}
        return {"data": {"orders": {"pageInfo": {"hasNextPage": not second, "endCursor": "c2" if second else "c1"}, "nodes": [node]}}}

    world.answers["POST", f"/admin/api/{programs.SHOPIFY_VERSION}/graphql.json"] = orders
    df, is_cut = read_program(shop, "my-secret", "orders", days=30)
    assert df["order"].tolist() == ["#1001", "#1002"] and df["total"].tolist() == [12.5, 12.5] and df["currency"].tolist() == ["EUR", "EUR"] and df["customer id"].fillna("").tolist() == ["77", ""] and df["city"].tolist() == ["Bonn", "Bonn"] and not is_cut and "channel" not in df
    assert "created_at:>=" in json.loads(world.asked[-1]["body"])["variables"]["only"]
    assert len(read_program({**shop, "user": ""}, "shpat_old", "orders")[0]) == 2  # an older app has a token that lasts
    assert read_program(shop, "my-secret", "orders", limit=1)[1] is True
    assert [t["name"] for t in list_of(shop, "my-secret")] == ["orders", "order lines", "products", "customers"]
    with pytest.raises(Refused, match="same organization"):
        read_program(shop, "wrong", "orders")


def test_shopify_what_was_ordered_and_missing_permissions(world):
    shop = {"engine": "shopify", "host": world.here}
    line = lambda n: {"title": f"Thing {n}", "variantTitle": None, "sku": f"s{n}", "quantity": n, "originalUnitPriceSet": money("2.00"), "discountedTotalSet": money(f"{2 * n}.00")}  # noqa: E731

    def answer(asked):
        query = json.loads(asked["body"])["query"]
        if "order(id" in query:
            return {"data": {"order": {"lineItems": {"pageInfo": {"hasNextPage": False}, "nodes": [line(3)]}}}}
        if "products(" in query:
            return {"errors": [{"message": "Access denied for products field.", "extensions": {"code": "ACCESS_DENIED"}}], "data": None}
        return {"data": {"orders": {"pageInfo": {"hasNextPage": False, "endCursor": "x"}, "nodes": [{"id": "gid://shopify/Order/1", "name": "#1", "createdAt": "2025-03-01T10:00:00Z", "cancelledAt": None, "customer": None, "lineItems": {"pageInfo": {"hasNextPage": True, "endCursor": "l"}, "nodes": [line(1), line(2)]}}]}}}

    world.answers["POST", f"/admin/api/{programs.SHOPIFY_VERSION}/graphql.json"] = answer
    df = read_program(shop, "shpat_x", "order lines")[0]
    assert df["product"].tolist() == ["Thing 1", "Thing 2", "Thing 3"] and df["amount"].sum() == 12 and "id" not in df
    with pytest.raises(Refused, match="permission read_products"):
        read_program(shop, "shpat_x", "products")


def test_woocommerce(world):
    shop = {"engine": "woocommerce", "host": f"{world.here}/wp-admin", "user": "ck_1"}

    def orders(asked):
        if asked["headers"]["Authorization"] != "Basic " + base64.b64encode(b"ck_1:cs_1").decode():
            return 401, {}, {"code": "woocommerce_rest_cannot_view", "message": "Sorry, you cannot list resources."}
        page = int(asked["query"]["page"])
        found = [{"id": n, "number": str(n), "status": "completed", "date_created": "2025-01-02T03:04:05", "total": "10.00", "total_tax": "1.60", "currency": "EUR", "customer_id": 0, "billing": {"first_name": "Ben", "last_name": "B", "city": "Ulm", "country": "DE"}, "line_items": [{"name": "Lamp", "sku": "", "quantity": 2, "price": 5, "total": "10.00"}]} for n in range((page - 1) * 100, min(page * 100, 130))]
        return 200, {"X-WP-Total": "130", "X-WP-TotalPages": "2"}, found

    world.answers["GET", "/wp-json/wc/v3/orders"] = orders
    df = read_program(shop, "cs_1", "orders", days=10)[0]
    assert len(df) == 130 and df["total"].sum() == 1300 and df["customer"][0] == "Ben B" and df["created"][0] == "2025-01-02 03:04:05" and df["customer id"].isna().all() and "after" in world.asked[0]["query"]
    lines = read_program(shop, "cs_1", "order lines")[0]
    assert lines["amount"].sum() == 1300 and lines["product"].unique().tolist() == ["Lamp"]
    with pytest.raises(Refused, match=r"doesn't accept this key.*Sorry, you cannot list"):
        read_program(shop, "wrong", "orders")


def test_google_analytics(world):
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    key = json.dumps({"type": "service_account", "client_email": "reader@project.example", "private_key": pem, "private_key_id": "k1"})

    def token(asked):
        form = {k: v[0] for k, v in parse_qs(asked["body"]).items()}
        head, claims, signature = form["assertion"].split(".")
        read = lambda part: base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))  # noqa: E731
        private.public_key().verify(read(signature), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
        claims = json.loads(read(claims))
        assert form["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer" and json.loads(read(head)) == {"alg": "RS256", "typ": "JWT", "kid": "k1"}
        assert claims["iss"] == "reader@project.example" and claims["scope"].endswith("analytics.readonly") and claims["exp"] - claims["iat"] == 3600
        return {"access_token": "t", "expires_in": 3600, "token_type": "Bearer"}

    def report(asked):
        body = json.loads(asked["body"])
        names = [m["name"] for m in body["metrics"]]
        if "keyEvents" in names:
            return 400, {}, {"error": {"code": 400, "message": "Field keyEvents is not a valid metric.", "status": "INVALID_ARGUMENT"}}
        assert asked["headers"]["Authorization"] == "Bearer t" and body["dateRanges"][0]["endDate"] == "yesterday"
        return {"dimensionHeaders": [], "rows": [{"dimensionValues": [{"value": v} for v in ("20250301", "Organic Search", "mobile", "Germany")], "metricValues": [{"value": str(10 + i)} for i in range(len(names))]}], "rowCount": 1}

    world.answers["POST", "/token"], world.answers["POST", "/v1beta/properties/123:runReport"] = token, report
    connection = {"engine": "analytics", "host": "properties/123"}
    df = read_program(connection, key, "visits")[0]
    assert df.to_dict("records") == [{"date": "2025-03-01", "channel": "Organic Search", "device": "mobile", "country": "Germany", "visits": 10, "engaged visits": 11, "new visitors": 12, "page views": 13, "revenue": 14}]
    assert "visits" in [t["name"] for t in list_of(connection, key)]
    world.answers["POST", "/v1beta/properties/123:runReport"] = (403, {}, {"error": {"message": "User does not have sufficient permissions"}})
    with pytest.raises(Refused, match="add reader@project.example as a viewer"):
        read_program(connection, key, "visits")
    with pytest.raises(ValueError, match="key file of a service account"):
        read_program(connection, "not a key", "visits")


def test_salesforce(world):
    connection = {"engine": "salesforce", "host": world.here, "user": "ck"}
    base = "/services/data/v62.0"
    world.answers["POST", "/services/oauth2/token"] = lambda asked: {"access_token": "sf", "instance_url": world.here} if parse_qs(asked["body"])["client_secret"] == ["cs"] else (400, {}, {"error": "invalid_client", "error_description": "invalid client credentials"})
    world.answers["GET", "/services/data/"] = [{"label": "Winter", "url": "/services/data/v61.0", "version": "61.0"}, {"label": "Spring", "url": base, "version": "62.0"}]
    world.answers["GET", f"{base}/sobjects/"] = {"sobjects": [{"name": "Account", "labelPlural": "Accounts", "queryable": True, "custom": False}, {"name": "Visit__c", "labelPlural": "Visits", "queryable": True, "custom": True}, {"name": "ApexLog", "queryable": True, "custom": False}]}
    world.answers["GET", f"{base}/sobjects/Account/describe"] = {"fields": [{"name": "Id", "type": "id"}, {"name": "Name", "type": "string"}, {"name": "BillingAddress", "type": "address"}, {"name": "CreatedDate", "type": "datetime"}]}

    def query(asked):
        assert asked["query"]["q"].startswith("SELECT Id, Name, CreatedDate FROM Account WHERE CreatedDate >= ") and asked["headers"]["Authorization"] == "Bearer sf"
        return {"totalSize": 2, "done": False, "nextRecordsUrl": f"{base}/query/01g-2000", "records": [{"attributes": {"type": "Account"}, "Id": "1", "Name": "Acme", "CreatedDate": "2025-01-01T10:00:00.000+0000"}]}

    world.answers["GET", f"{base}/query"] = query
    world.answers["GET", f"{base}/query/01g-2000"] = {"totalSize": 2, "done": True, "records": [{"attributes": {}, "Id": "2", "Name": "Bolt", "CreatedDate": "2025-01-02T10:00:00.000+0000"}]}
    assert list_of(connection, "cs") == [{"name": "Account", "label": "Accounts"}, {"name": "Visit__c", "label": "Visits"}]
    df = read_program(connection, "cs", "Account", days=90)[0]
    assert df["Name"].tolist() == ["Acme", "Bolt"] and "attributes" not in df and df["CreatedDate"][0].startswith("2025-01-01")
    with pytest.raises(Refused, match="client credentials flow"):
        list_of(connection, "wrong")
    with pytest.raises(ValueError, match="can't be the name"):
        read_program(connection, "cs", "Account WHERE Id != null")


def test_hubspot(world):
    world.answers["GET", "/crm/v3/properties/deals"] = {"results": [{"name": "amount", "type": "number", "hubspotDefined": True}, {"name": "branch", "label": "Branch", "type": "string", "hubspotDefined": False}]}

    def deals(asked):
        assert asked["headers"]["Authorization"] == "Bearer key" and "branch" in asked["query"]["properties"].split(",")
        second = asked["query"].get("after") == "5"
        return {"results": [{"id": "2" if second else "1", "properties": {"dealname": "Big" if second else "Small", "amount": "1500.5", "createdate": "2025-05-01T00:00:00.000Z", "branch": "Bonn", "hs_is_closed_won": "true"}}], **({} if second else {"paging": {"next": {"after": "5"}}})}

    world.answers["GET", "/crm/v3/objects/deals"] = deals
    df = read_program({"engine": "hubspot"}, "key", "deals")[0]
    assert df["dealname"].tolist() == ["Small", "Big"] and df["amount"].sum() == 3001 and df["Branch"].tolist() == ["Bonn", "Bonn"]
    world.answers["GET", "/crm/v3/objects/contacts"] = (403, {}, {"message": "This app hasn't been granted all required scopes"})
    assert "deals" in [t["name"] for t in list_of({"engine": "hubspot"}, "key")]


def test_stripe(world):
    def charges(asked):
        assert asked["headers"]["Authorization"] == "Basic " + base64.b64encode(b"rk_test:").decode() and asked["headers"]["Stripe-Version"] == programs.STRIPE_VERSION
        second = "starting_after" in asked["query"]
        return {"object": "list", "has_more": not second, "data": [{"id": "ch_2" if second else "ch_1", "created": 1735732800, "status": "succeeded", "paid": True, "refunded": False, "amount": 1099, "amount_refunded": 0, "currency": "jpy" if second else "eur"}]}

    world.answers["GET", "/v1/charges"] = charges
    df = read_program({"engine": "stripe"}, "rk_test", "charges", days=5)[0]
    assert df["amount"].tolist() == [10.99, 1099] and df["currency"].tolist() == ["EUR", "JPY"] and df["created"][0].startswith(("2025-01-01", "2024-12-31")) and "created[gte]" in world.asked[0]["query"]
    world.answers["GET", "/v1/subscriptions"] = {"has_more": False, "data": [{"id": "sub", "created": 1735732800, "status": "active", "currency": "eur", "items": {"data": [{"quantity": 3, "price": {"unit_amount": 500, "recurring": {"interval": "month"}}}]}}]}
    assert read_program({"engine": "stripe"}, "rk_test", "subscriptions")[0].iloc[0][["plan amount", "plan interval", "quantity"]].tolist() == [5, "month", 3]


def test_airtable(world):
    world.answers["GET", "/v0/meta/bases"] = {"bases": [{"id": "appA", "name": "CRM"}]}
    world.answers["GET", "/v0/meta/bases/appA/tables"] = {"tables": [{"id": "tblB", "name": "Leads"}]}
    assert list_of({"engine": "airtable"}, "pat") == [{"name": "appA/tblB", "label": "Leads", "schema": "CRM"}]
    world.answers["GET", "/v0/appA/tblB"] = lambda asked: {"records": [{"id": "r2", "createdTime": "2025-01-01T00:00:00.000Z", "fields": {"Name": "Ben", "Tags": ["a", "b"]}}]} if asked["query"].get("offset") else {"records": [{"id": "r1", "createdTime": "2025-01-01T00:00:00.000Z", "fields": {"Name": "Anna", "Owner": {"id": "u", "name": "Tom"}}}], "offset": "next"}
    df = read_program({"engine": "airtable"}, "pat", "appA/tblB")[0]
    assert df["Name"].tolist() == ["Anna", "Ben"] and df["Owner"][0] == "Tom" and df["Tags"][1] == "a, b"


@pytest.mark.parametrize(("sign_in", "user", "check"), [
    ("token", "", lambda a: a["headers"]["Authorization"] == "Bearer s3"), ("header", "X-Key", lambda a: a["headers"]["X-Key"] == "s3"), ("password", "me", lambda a: a["headers"]["Authorization"] == "Basic " + base64.b64encode(b"me:s3").decode()), ("address", "key", lambda a: a["query"]["key"] == "s3"), ("none", "", lambda a: "Authorization" not in a["headers"]),
])
def test_another_program_and_its_ways_to_sign_in(world, sign_in, user, check):
    def items(asked):
        assert check(asked)
        page = int(asked["query"].get("page", 1))
        return {"meta": {"total": 3}, "data": {"items": [{"id": page, "buyer": {"city": "Rome"}}] if page < 4 else []}}

    world.answers["GET", "/v1/items"] = items
    df = read_program({"engine": "api", "host": f"{world.here}/v1/items?page=1", "sign_in": sign_in, "user": user}, "s3")[0]
    assert df["id"].tolist() == [1, 2, 3] and df["buyer.city"].tolist() == ["Rome"] * 3


def test_the_ways_in_which_lists_go_on(world):
    here = world.here

    def by(first, more, option=None):
        def answer(asked):
            return {"items": [{"n": 2}]} if (asked["query"].get(option) if option else asked["path"] == "/two") else first
        world.answers["GET", "/one"] = answer
        world.answers["GET", "/two"] = {"items": [{"n": 2}]}
        return read_program({"engine": "api", "host": f"{here}/one"}, None)[0]["n"].tolist()

    assert by({"items": [{"n": 1}], "next": f"{here}/two"}, None) == [1, 2]
    assert by({"items": [{"n": 1}], "links": {"next": "/two"}}, None) == [1, 2]
    assert by({"items": [{"n": 1}], "paging": {"next": {"link": f"{here}/two"}}}, None) == [1, 2]
    assert by({"items": [{"n": 1}], "@odata.nextLink": f"{here}/two"}, None) == [1, 2]
    assert by({"items": [{"n": 1}], "meta": {"next_cursor": "abc"}}, None, "cursor") == [1, 2]
    assert by({"items": [{"n": 1}], "pageInfo": {"hasNextPage": False, "endCursor": "abc"}}, None, "after") == [1]
    assert by({"items": [{"n": 1}], "next": "https://elsewhere.example/two"}, None) == [1]  # never to another server
    world.answers["GET", "/one"] = (200, {"Link": f'<{here}/two>; rel="next"'}, [{"n": 1}])
    assert read_program({"engine": "api", "host": f"{here}/one"}, None)[0]["n"].tolist() == [1, 2]


def test_a_key_never_travels_to_another_server(world):
    world.answers["GET", "/moved"] = (302, {"Location": "http://localhost:9/other"}, {})
    with pytest.raises(Refused, match="sends to another address, localhost"):
        ask("It", f"{world.here}/moved", {"Authorization": "Bearer s3"})
    with pytest.raises(ValueError, match="has to begin with https"):
        ask("It", "http://example.com/x", {"Authorization": "Bearer s3"})


def test_a_busy_program_is_asked_again(world):
    tries, waits = [], []

    def busy(_asked):
        tries.append(1)
        return (429, {"Retry-After": "3"}, {}) if len(tries) == 1 else (503, {}, {}) if len(tries) == 2 else {"fine": True}

    world.answers["GET", "/x"] = busy
    assert ask("It", f"{world.here}/x", wait=waits.append)[0] == {"fine": True} and waits == [3, 2]
    world.answers["GET", "/x"] = (429, {}, {"message": "slow down"})
    with pytest.raises(Refused, match=r"too busy at the moment.*slow down"):
        ask("It", f"{world.here}/x", wait=waits.append)
    world.answers["GET", "/x"] = (200, {}, b"<html>hello</html>")
    with pytest.raises(Refused, match="It is a web page"):
        ask("It", f"{world.here}/x")


# ---------------------------------------------------------------- in the app


@pytest.mark.parametrize(("form", "why"), [
    ({"engine": "shopify", "secret": "x"}, "address of your shop"), ({"engine": "stripe"}, "Paste the key"), ({"engine": "analytics", "host": "1"}, "key file"), ({"engine": "salesforce", "host": "a.my.salesforce.com", "secret": "x"}, "both parts"), ({"engine": "api"}, "address first"), ({"engine": "api", "host": "https://a.b", "sign_in": "token"}, "Paste the key"),
])
def test_forms_that_are_not_complete(form, why):
    with pytest.raises(Problem, match=why):
        Connections.read_form(form)


def test_connecting_and_fetching_in_the_app(world, tmp_path):
    from app_sources import Sources
    from app_workspace import Workspace

    world.answers["GET", "/v1/orders"] = {"orders": [{"id": 1, "total": 5}, {"id": 2, "total": 7}]}
    workspace = Workspace(tmp_path)
    try:
        sources = Sources(workspace, home=str(tmp_path / "home"))
        made = sources.connect({"engine": "api", "host": f"{world.here}/v1/orders", "sign_in": "token", "secret": "s3", "name": "Our shop"})
        assert made["tables"] == [{"name": "list", "label": "The list at this address"}] and "s3" not in json.dumps(made) and made["connections"][0]["name"] == "Our shop"
        source = {"kind": "program", "connection": made["id"], "table": "list", "label": "Orders"}
        assert sources.look({"source": source})["tables"][0]["columns"] == ["id", "total"]
        added = sources.add({"source": source, "name": "Orders", "every": 60})
        assert pd.read_csv(tmp_path / added["id"])["total"].sum() == 12 and sources.public()["Orders.csv"]["from"] == "Orders in Our shop"
        world.answers["GET", "/v1/orders"] = {"orders": [{"id": 1, "total": 50}]}
        assert sources.refresh("Orders.csv")["row_count"] == 1
        world.answers["GET", "/v1/orders"] = (401, {}, {"message": "expired"})
        with pytest.raises(Problem, match="doesn't accept this key"):
            sources.refresh("Orders.csv")
        assert "expired" in sources.public()["Orders.csv"]["problem"] and len(pd.read_csv(tmp_path / "Orders.csv")) == 1
    finally:
        workspace.rest(everything=True)
