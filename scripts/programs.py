"""Data from the programs a company works with, such as Shopify, Google Analytics or Salesforce, and from every
other one that gives out JSON on the web. Everything here only reads. The keys come from the person, are kept locked
(storage.py), and go to nobody but the program they belong to."""
import base64
import datetime
import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

import pandas as pd
from readers import find_records, flatten

PATIENCE = 60
MOST_PAGES = 20_000
TRIES = 6
SHOPIFY_VERSION, STRIPE_VERSION = "2026-10", "2026-12-16.endive"
# Tests put stand-ins in their place.
HOSTS = {"stripe": "https://api.stripe.com", "hubspot": "https://api.hubapi.com", "airtable": "https://api.airtable.com", "google": "https://analyticsdata.googleapis.com", "google sign-in": "https://oauth2.googleapis.com/token"}

PROGRAMS = {
    "shopify": "Shopify", "woocommerce": "WooCommerce", "analytics": "Google Analytics", "salesforce": "Salesforce", "hubspot": "HubSpot", "stripe": "Stripe", "airtable": "Airtable", "api": "Another program",
}


class Refused(ValueError):
    """The program has answered, but not with data. code is what it said, and told its own words."""

    def __init__(self, message, code=None, told=""):
        super().__init__(message)
        self.code, self.told = code, told


# ---------------------------------------------------------------- asking a program


class _SameHost(urllib.request.HTTPRedirectHandler):
    """A key must never travel to another server, only because an address has moved."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).netloc != urlsplit(req.full_url).netloc:
            raise Refused(f"{urlsplit(req.full_url).hostname} sends to another address, {urlsplit(newurl).hostname}. Use that one.", code)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(_SameHost)


def ask(name, address, headers=None, form=None, body=None, wait=time.sleep):
    """One question. Returns (JSON, headers). A program that is busy is asked again a few times."""
    parts = urlsplit(address)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("The address has to begin with https://, or everybody on the way could read the key.")
    data = urlencode(form).encode() if form is not None else json.dumps(body).encode() if body is not None else None
    usual = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; table reader)", **({"Content-Type": "application/json"} if body is not None else {})}
    for attempt in range(TRIES):
        request = urllib.request.Request(address, data=data, headers={**usual, **(headers or {})})
        try:
            with OPENER.open(request, timeout=PATIENCE) as answer:
                text = answer.read().decode("utf-8", "replace")
                try:
                    return json.loads(text) if text.strip() else {}, answer.headers
                except ValueError as e:
                    raise Refused(f"{name} doesn't answer with data (JSON) at this address. {'It is a web page.' if '<html' in text[:2000].lower() else ''}".strip()) from e
        except urllib.error.HTTPError as e:
            told = _own_words(e.read()[:20_000].decode("utf-8", "replace"))
            if e.code in (429, 500, 502, 503, 504) and attempt < TRIES - 1:
                pause = e.headers.get("Retry-After", "")
                wait(min(60, float(pause)) if re.fullmatch(r"\d+(\.\d+)?", pause) else 2**attempt)
                continue
            raise Refused(_in_words(name, e.code, told), e.code, told) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt < 2:
                wait(1 + attempt)
                continue
            raise Refused(f"{parts.hostname} can't be reached. Check the address and the internet connection.") from e
    raise Refused(f"{name} is too busy at the moment. Try again later.", 429)


def _own_words(text):
    """What the program itself says went wrong."""
    try:
        found = json.loads(text)
    except ValueError:
        return ""
    while isinstance(found, list) and found:
        found = found[0]
    if not isinstance(found, dict):
        return ""
    for key in ("error_description", "message", "error", "errors", "detail"):
        value = found.get(key)
        if isinstance(value, dict):
            value = value.get("message") or value.get("type") or json.dumps(value)
        if isinstance(value, list) and value:
            value = value[0].get("message") if isinstance(value[0], dict) else value[0]
        if value:
            return " ".join(str(value).split())[:300]
    return ""


def _in_words(name, code, told):
    own = f" ({told})" if told else ""
    if code in (401, 403):
        return f"{name} doesn't accept this key, or the key may not read this.{own}"
    if code == 404:
        return f"{name} has nothing at this address. Check the address.{own}"
    if code == 429:
        return f"{name} is too busy at the moment. Try again later.{own}"
    return f"{name} answered with an error ({code}).{own}"


def _site(host):
    """"my-shop.myshopify.com/admin" and "https://my-shop.myshopify.com" are the same place."""
    host = str(host or "").strip()
    parts = urlsplit(host if "://" in host else f"https://{host}")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}", parts


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _basic(user, password):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


def _since(days):
    return None if not days else (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=int(days))).replace(microsecond=0)


def _day(value):
    """2025-03-01T10:20:30Z and the seconds since 1970 as people read them. In the time of this computer."""
    if value in (None, ""):
        return None
    try:
        then = datetime.datetime.fromtimestamp(value, datetime.timezone.utc) if isinstance(value, (int, float)) else datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00").replace("+0000", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return value
    return (then.astimezone() if then.tzinfo else then).strftime("%Y-%m-%d %H:%M:%S")


def _amount(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() and "." not in str(value) else number


# ---------------------------------------------------------------- Shopify

_MONEY = "{ shopMoney { amount currencyCode } }"
_LINE = f"{{ title variantTitle sku quantity originalUnitPriceSet {_MONEY} discountedTotalSet {_MONEY} }}"
# What is asked for, and the column it becomes. If Shopify doesn't know a field any more, it is left out.
SHOPIFY = {
    "orders": ("Orders", "orders", "read_orders", 50, [
        ("name", "order"), ("createdAt", "created"), ("cancelledAt", "cancelled"), ("displayFinancialStatus", "payment"), ("displayFulfillmentStatus", "delivery"), (f"currentTotalPriceSet {_MONEY}", "total"), (f"totalPriceSet {_MONEY}", "total before returns"),
        (f"totalDiscountsSet {_MONEY}", "discounts"), (f"totalShippingPriceSet {_MONEY}", "shipping"), (f"totalTaxSet {_MONEY}", "tax"), (f"totalRefundedSet {_MONEY}", "refunded"), ("customer { id displayName }", "customer"), ("shippingAddress { city country }", "address"), ("sourceName", "channel")]),
    "order lines": ("What was ordered", "orders", "read_orders", 10, [
        ("id", "id"), ("name", "order"), ("createdAt", "created"), ("cancelledAt", "cancelled"), ("customer { id }", "customer"), (f"lineItems(first: 50) {{ pageInfo {{ hasNextPage endCursor }} nodes {_LINE} }}", "lines")]),
    "products": ("Products", "products", "read_products", 50, [
        ("title", "product"), ("vendor", "vendor"), ("productType", "type"), ("status", "status"), ("totalInventory", "in stock"), ("createdAt", "created"), ("priceRangeV2 { minVariantPrice { amount currencyCode } maxVariantPrice { amount } }", "price")]),
    "customers": ("Customers", "customers", "read_customers", 50, [
        ("id", "customer id"), ("displayName", "customer"), ("createdAt", "created"), ("numberOfOrders", "orders"), ("amountSpent { amount currencyCode }", "spent"), ("defaultAddress { city country }", "address")]),
}


def _shopify_token(connection, secret):
    """An app of one's own gets a token for a day with its client ID and secret. Older ones have a lasting one."""
    if str(secret).startswith("shpat_"):
        return secret
    site, _parts = _site(connection["host"])
    try:
        found, _headers = ask("Shopify", f"{site}/admin/oauth/access_token", form={"client_id": connection.get("user") or "", "client_secret": secret, "grant_type": "client_credentials"})
    except Refused as e:
        if e.code in (400, 401, 403):
            raise Refused(f"Shopify doesn't accept this client ID and secret for {urlsplit(site).hostname}. The app has to belong to the same organization as the shop, and it has to be installed there.{f' ({e.told})' if e.told else ''}", e.code) from e
        raise
    return found["access_token"]


def _shopify(connection, secret, table, days, limit):
    label, root, scope, size, fields = SHOPIFY[table]
    site, headers = _site(connection["host"])[0], {"X-Shopify-Access-Token": _shopify_token(connection, secret)}
    address, fields, after, count = f"{site}/admin/api/{SHOPIFY_VERSION}/graphql.json", list(fields), None, 0
    since = _since(days)
    while True:
        size_now = min(size, max(1, limit - count)) if table != "order lines" else size
        query = f"query($after: String, $only: String) {{ {root}(first: {size_now}, after: $after, query: $only) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {' '.join(f for f, _name in fields)} }} }} }}"
        body = {"query": query, "variables": {"after": after, "only": f"created_at:>='{since:%Y-%m-%dT%H:%M:%SZ}'" if since else None}}
        answer, _headers = ask("Shopify", address, headers, body=body)
        errors = answer.get("errors") or []
        code = next((str((e.get("extensions") or {}).get("code") or "") for e in errors if isinstance(e, dict)), "") if isinstance(errors, list) else ""
        if errors and not (answer.get("data") or {}).get(root):
            unknown = next(((e.get("extensions") or {}).get("fieldName") for e in errors if isinstance(e, dict) and (e.get("extensions") or {}).get("fieldName")), None)
            if unknown and any(f.startswith(unknown) for f, _n in fields):
                fields = [(f, n) for f, n in fields if not f.startswith(unknown)]
                continue
            if code == "MAX_COST_EXCEEDED" and size > 1:
                size = max(1, size // 2)
                continue
            if code == "THROTTLED":
                time.sleep(2)
                continue
            told = errors[0].get("message", "") if isinstance(errors, list) and isinstance(errors[0], dict) else str(errors)
            raise Refused(f"The app in Shopify may not read this. Give it the permission {scope}, and install it again. ({told[:200]})" if code == "ACCESS_DENIED" else f"Shopify couldn't answer. ({told[:300]})")
        found = answer["data"][root]
        for node in found["nodes"]:
            inside = (node.get("lineItems") or {}).get("pageInfo") or {}
            while inside.get("hasNextPage"):  # an order with more than 50 different things
                more, _headers = ask("Shopify", address, headers, body={"query": f"query($id: ID!, $after: String) {{ order(id: $id) {{ lineItems(first: 100, after: $after) {{ pageInfo {{ hasNextPage endCursor }} nodes {_LINE} }} }} }}", "variables": {"id": node["id"], "after": inside["endCursor"]}})
                rest = more["data"]["order"]["lineItems"]
                node["lineItems"]["nodes"] += rest["nodes"]
                inside = rest["pageInfo"]
            for row in _shopify_rows(table, node, fields):
                yield row
                count += 1
        after = found["pageInfo"]["endCursor"]
        if not found["pageInfo"]["hasNextPage"] or count >= limit:
            return


def _shopify_rows(table, node, fields):
    row = {}
    for field, name in fields:
        key = re.match(r"\w+", field)[0]
        value = node.get(key)
        if key.endswith("Set") or key == "amountSpent":
            money = (value or {}).get("shopMoney", value) or {}
            row[name] = _amount(money.get("amount"))
            row.setdefault("currency", money.get("currencyCode"))
        elif key == "customer":
            row["customer id"] = str((value or {}).get("id") or "").rpartition("/")[2] or None
            if "displayName" in field:
                row["customer"] = (value or {}).get("displayName")
        elif key in ("shippingAddress", "defaultAddress"):
            row.update(city=(value or {}).get("city"), country=(value or {}).get("country"))
        elif key == "priceRangeV2":
            low, high = ((value or {}).get(k) or {} for k in ("minVariantPrice", "maxVariantPrice"))
            row.update({"price": _amount(low.get("amount")), "highest price": _amount(high.get("amount")), "currency": low.get("currencyCode")})
        elif key == "id" and table == "order lines":
            continue
        elif key == "id":
            row[name] = str(value or "").rpartition("/")[2] or None
        elif key != "lineItems":
            row[name] = _day(value) if key.endswith("At") else _amount(value) if key == "numberOfOrders" else value
    if table != "order lines":
        yield row
        return
    for line in (node.get("lineItems") or {}).get("nodes") or []:
        prices = {name: ((line.get(key) or {}).get("shopMoney") or {}) for key, name in (("originalUnitPriceSet", "price"), ("discountedTotalSet", "amount"))}
        yield {**row, "product": line.get("title"), "variant": line.get("variantTitle"), "sku": line.get("sku"), "quantity": line.get("quantity"), **{n: _amount(m.get("amount")) for n, m in prices.items()}, "currency": prices["amount"].get("currencyCode")}


# ---------------------------------------------------------------- WooCommerce


def _woo_order(o):
    billing = o.get("billing") or {}
    return {"order": o.get("number") or o.get("id"), "status": o.get("status"), "created": _day(o.get("date_created")), "total": _amount(o.get("total")), "discounts": _amount(o.get("discount_total")), "shipping": _amount(o.get("shipping_total")), "tax": _amount(o.get("total_tax")), "currency": o.get("currency"),
            "customer id": o.get("customer_id") or None, "customer": " ".join(filter(None, (billing.get("first_name"), billing.get("last_name")))) or None, "city": billing.get("city") or None, "country": billing.get("country") or None, "paid with": o.get("payment_method_title") or None}


def _woo_lines(o):
    first = {k: v for k, v in _woo_order(o).items() if k in ("order", "status", "created", "customer id", "country", "currency")}
    return [{**first, "product": i.get("name"), "sku": i.get("sku") or None, "quantity": i.get("quantity"), "price": _amount(i.get("price")), "amount": _amount(i.get("total"))} for i in o.get("line_items") or []]


WOO = {
    "orders": ("Orders", "orders", lambda o: [_woo_order(o)]), "order lines": ("What was ordered", "orders", _woo_lines),
    "products": ("Products", "products", lambda p: [{"product id": p.get("id"), "product": p.get("name"), "sku": p.get("sku") or None, "status": p.get("status"), "categories": ", ".join(c.get("name", "") for c in p.get("categories") or []) or None, "price": _amount(p.get("price")), "usual price": _amount(p.get("regular_price")), "in stock": p.get("stock_quantity"), "sold": _amount(p.get("total_sales")), "created": _day(p.get("date_created"))}]),
    "customers": ("Customers", "customers", lambda c: [{"customer id": c.get("id"), "customer": " ".join(filter(None, (c.get("first_name"), c.get("last_name")))) or c.get("username"), "email": c.get("email") or None, "created": _day(c.get("date_created")), "has bought": c.get("is_paying_customer"), "city": (c.get("billing") or {}).get("city") or None, "country": (c.get("billing") or {}).get("country") or None}]),
}


def _woocommerce(connection, secret, table, days, limit):
    _label, path, rows_of = WOO[table]
    site, since, count = _site(connection["host"])[0], _since(days), 0
    base = re.sub(r"/wp-json.*$|/wp-admin.*$", "", site)
    options = {"per_page": 100, "orderby": "registered_date" if path == "customers" else "date", "order": "asc", **({"after": since.strftime("%Y-%m-%dT%H:%M:%S")} if since and path == "orders" else {})}
    for page in range(1, MOST_PAGES):
        found, headers = ask("WooCommerce", f"{base}/wp-json/wc/v3/{path}?{urlencode({**options, 'page': page})}", _basic(connection.get("user") or "", secret))
        if not isinstance(found, list):
            raise Refused("There is no WooCommerce at this address.")
        for record in found:
            for row in rows_of(record):
                yield row
                count += 1
        if len(found) < 100 or count >= limit or page >= int(headers.get("X-WP-TotalPages") or MOST_PAGES):
            return


# ---------------------------------------------------------------- Google Analytics

ANALYTICS = {
    "visits": ("Visits per day, channel, device and country", ["date", "sessionDefaultChannelGroup", "deviceCategory", "country"], ["sessions", "engagedSessions", "newUsers", "screenPageViews", "keyEvents", "totalRevenue"]),
    "sources": ("Where visitors come from", ["date", "sessionSource", "sessionMedium", "sessionCampaignName"], ["sessions", "engagedSessions", "newUsers", "keyEvents", "totalRevenue"]),
    "pages": ("Pages per day", ["date", "pagePath"], ["screenPageViews", "eventCount", "userEngagementDuration"]),
    "landing pages": ("Pages on which visits begin", ["date", "landingPage"], ["sessions", "engagedSessions", "keyEvents", "totalRevenue"]),
    "events": ("Events per day", ["date", "eventName"], ["eventCount", "totalRevenue"]),
    "sold products": ("Products sold in the shop", ["date", "itemName", "itemCategory"], ["itemsViewed", "itemsAddedToCart", "itemsPurchased", "itemRevenue"]),
}
ANALYTICS_NAMES = {
    "sessionDefaultChannelGroup": "channel", "deviceCategory": "device", "sessionSource": "source", "sessionMedium": "medium", "sessionCampaignName": "campaign", "pagePath": "page", "landingPage": "landing page", "eventName": "event", "itemName": "product", "itemCategory": "category", "sessions": "visits", "engagedSessions": "engaged visits",
    "newUsers": "new visitors", "screenPageViews": "page views", "keyEvents": "key events", "totalRevenue": "revenue", "eventCount": "events", "userEngagementDuration": "seconds of attention", "itemsViewed": "viewed", "itemsAddedToCart": "added to cart", "itemsPurchased": "purchased", "itemRevenue": "revenue",
}


def _google_token(secret):
    """A service account signs a note with its own key, and gets a token for an hour for it."""
    from extras import need

    need("cryptography.hazmat.primitives.ciphers.aead")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        key = json.loads(secret)
        signer = serialization.load_pem_private_key(key["private_key"].encode(), password=None)
        email = key["client_email"]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError("This isn't the key file of a service account. In Google Cloud it is made under “Service accounts”, “Keys”, “Add key”, as JSON.") from e
    now = int(time.time())
    note = [{"alg": "RS256", "typ": "JWT", **({"kid": key["private_key_id"]} if key.get("private_key_id") else {})}, {"iss": email, "scope": "https://www.googleapis.com/auth/analytics.readonly", "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600}]
    text = b".".join(base64.urlsafe_b64encode(json.dumps(part, separators=(",", ":")).encode()).rstrip(b"=") for part in note)
    signed = text + b"." + base64.urlsafe_b64encode(signer.sign(text, padding.PKCS1v15(), hashes.SHA256())).rstrip(b"=")
    return ask("Google", HOSTS["google sign-in"], form={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": signed.decode()})[0]["access_token"], email


def _analytics(connection, secret, table, days, limit):
    _label, dimensions, metrics = ANALYTICS[table]
    dimensions, metrics, number = list(dimensions), list(metrics), re.sub(r"\D", "", str(connection["host"]))
    token, email = _google_token(secret)
    offset, page = 0, min(limit, 100_000)
    while True:
        body = {"dateRanges": [{"startDate": f"{int(days or 730)}daysAgo", "endDate": "yesterday"}], "dimensions": [{"name": d} for d in dimensions], "metrics": [{"name": m} for m in metrics], "limit": str(page), "offset": str(offset), "orderBys": [{"dimension": {"dimensionName": "date"}}]}
        try:
            found, _headers = ask("Google Analytics", f"{HOSTS['google']}/v1beta/properties/{number}:runReport", _bearer(token), body=body)
        except Refused as e:
            unknown = next((m for m in (*metrics, *dimensions) if e.code == 400 and re.search(rf"\b{m}\b", e.told)), None)
            if unknown and len(metrics) > 1 and unknown != "date":  # a name that Google has changed
                metrics, dimensions = [m for m in metrics if m != unknown], [d for d in dimensions if d != unknown]
                continue
            if e.code == 403:
                raise Refused(f"Google doesn't let this key read the property {number}. In Google Analytics, under Admin, “Property access management”, add {email} as a viewer. ({e.told})", 403) from e
            raise
        rows = found.get("rows") or []
        for row in rows:
            values = [v.get("value") for v in row.get("dimensionValues") or []], [_amount(v.get("value")) for v in row.get("metricValues") or []]
            line = {ANALYTICS_NAMES.get(d, d): v for d, v in zip(dimensions, values[0])} | {ANALYTICS_NAMES.get(m, m): v for m, v in zip(metrics, values[1])}
            line["date"] = f"{line['date'][:4]}-{line['date'][4:6]}-{line['date'][6:]}" if re.fullmatch(r"\d{8}", str(line.get("date"))) else line.get("date")
            yield line
        offset += len(rows)
        if len(rows) < page or offset >= min(limit, int(found.get("rowCount") or 0)):
            return


# ---------------------------------------------------------------- Salesforce

SALESFORCE = ("Account", "Contact", "Lead", "Opportunity", "OpportunityLineItem", "Case", "Order", "OrderItem", "Product2", "Campaign", "Task", "User")


def _salesforce_door(connection, secret):
    site = re.sub(r"\.lightning\.force\.com$", ".my.salesforce.com", _site(connection["host"])[0].split("/lightning")[0])
    try:
        found, _headers = ask("Salesforce", f"{site}/services/oauth2/token", form={"grant_type": "client_credentials", "client_id": connection.get("user") or "", "client_secret": secret})
    except Refused as e:
        if e.code in (400, 401, 403):
            raise Refused(f"Salesforce doesn't accept this key. The app there needs the client credentials flow turned on, with a user it runs as.{f' ({e.told})' if e.told else ''}", e.code) from e
        raise
    place, headers = str(found.get("instance_url") or site), _bearer(found["access_token"])
    versions, _headers = ask("Salesforce", f"{place}/services/data/", headers)
    return place, f"{place}{versions[-1]['url']}", headers


def _salesforce(connection, secret, table, days, limit):
    place, base, headers = _salesforce_door(connection, secret)
    if not re.fullmatch(r"\w+", table):
        raise ValueError(f"'{table}' can't be the name of an object in Salesforce.")
    about, _headers = ask("Salesforce", f"{base}/sobjects/{table}/describe", headers)
    fields = [f["name"] for f in about["fields"] if f.get("type") not in ("address", "location", "base64", "complexvalue") and not f.get("deprecatedAndHidden")][:180]
    since = _since(days)
    query = f"SELECT {', '.join(fields)} FROM {table}" + (f" WHERE CreatedDate >= {since:%Y-%m-%dT%H:%M:%SZ}" if since and "CreatedDate" in fields else "") + f" LIMIT {limit}"
    address, times = f"{base}/query?q={quote(query)}", {f["name"] for f in about["fields"] if f.get("type") == "datetime"}
    while address:
        found, _headers = ask("Salesforce", address, headers)
        for record in found["records"]:
            yield {k: _day(v) if k in times else v for k, v in record.items() if k != "attributes"}
        address = urljoin(place, found["nextRecordsUrl"]) if found.get("nextRecordsUrl") and not found.get("done") else None


# ---------------------------------------------------------------- HubSpot

HUBSPOT = {
    "deals": ("Deals", ["dealname", "amount", "dealstage", "pipeline", "createdate", "closedate", "hs_is_closed_won", "hs_is_closed", "dealtype", "hubspot_owner_id"]),
    "contacts": ("Contacts", ["firstname", "lastname", "email", "company", "lifecyclestage", "hs_lead_status", "createdate", "city", "country", "hubspot_owner_id"]),
    "companies": ("Companies", ["name", "domain", "industry", "city", "country", "numberofemployees", "annualrevenue", "lifecyclestage", "createdate", "hubspot_owner_id"]),
    "tickets": ("Tickets", ["subject", "hs_pipeline", "hs_pipeline_stage", "hs_ticket_priority", "source_type", "createdate", "closed_date", "hubspot_owner_id"]),
    "products": ("Products", ["name", "price", "hs_sku", "description", "createdate"]),
    "line_items": ("What was offered", ["name", "quantity", "price", "amount", "hs_sku", "createdate"]),
}


def _hubspot(connection, secret, table, days, limit):
    headers, usual, count, after, since = _bearer(secret), HUBSPOT[table][1], 0, None, _since(days)
    try:  # what the company has added itself belongs to it too
        known, _headers = ask("HubSpot", f"{HOSTS['hubspot']}/crm/v3/properties/{table}", headers)
        own = [p for p in known.get("results") or [] if p.get("hubspotDefined") is False and not p.get("hidden")][:60]
        kinds = {p["name"]: p.get("type") for p in known.get("results") or []}
        labels = {p["name"]: p.get("label") or p["name"] for p in own}
    except Refused:
        own, kinds, labels = [], {}, {}
    names = [*usual, *(p["name"] for p in own if p["name"] not in usual)]
    while True:
        found, _headers = ask("HubSpot", f"{HOSTS['hubspot']}/crm/v3/objects/{table}?{urlencode({'limit': 100, 'properties': ','.join(names), **({'after': after} if after else {})})}", headers)
        for record in found.get("results") or []:
            values = record.get("properties") or {}
            created = str(values.get("createdate") or record.get("createdAt") or "")
            if since and created and created[:19] < since.strftime("%Y-%m-%dT%H:%M:%S"):
                continue
            yield {"id": record.get("id"), **{labels.get(n, n): _day(values.get(n)) if kinds.get(n) == "datetime" or n in ("createdate", "closedate", "closed_date") else _amount(values.get(n)) if kinds.get(n) == "number" or n in ("amount", "price", "quantity", "annualrevenue", "numberofemployees") else values.get(n) or None for n in names}}
            count += 1
        after = ((found.get("paging") or {}).get("next") or {}).get("after")
        if not after or count >= limit:
            return


# ---------------------------------------------------------------- Stripe

WITHOUT_CENTS = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF"}
WITH_THOUSANDTHS = {"BHD", "JOD", "KWD", "OMR", "TND"}
STRIPE = {
    "charges": ("Payments", ["id", "created", "status", "paid", "refunded", "amount", "amount_refunded", "currency", "customer", "description", "receipt_email", "invoice"]),
    "invoices": ("Invoices", ["id", "number", "created", "status", "total", "subtotal", "amount_paid", "amount_due", "currency", "customer", "customer_name", "due_date"]),
    "customers": ("Customers", ["id", "created", "name", "email", "currency", "balance", "delinquent", "description"]),
    "subscriptions": ("Subscriptions", ["id", "created", "status", "customer", "currency", "start_date", "ended_at", "cancel_at", "canceled_at", "plan amount", "plan interval", "quantity"]),
    "refunds": ("Refunds", ["id", "created", "status", "amount", "currency", "charge", "reason"]),
    "payouts": ("Payouts to your bank", ["id", "created", "arrival_date", "status", "amount", "currency"]),
    "balance_transactions": ("Every movement, with fees", ["id", "created", "available_on", "type", "amount", "fee", "net", "currency", "description"]),
    "products": ("Products", ["id", "created", "name", "active", "description"]),
}
STRIPE_MONEY = {"amount", "amount_refunded", "total", "subtotal", "amount_paid", "amount_due", "balance", "fee", "net", "plan amount"}
STRIPE_TIMES = {"created", "due_date", "start_date", "ended_at", "cancel_at", "canceled_at", "arrival_date", "available_on"}


def _stripe(connection, secret, table, days, limit):
    fields, headers, since, last, count = STRIPE[table][1], {**_basic(secret, ""), "Stripe-Version": STRIPE_VERSION}, _since(days), None, 0
    while True:
        options = {"limit": min(100, max(1, limit - count)), **({"starting_after": last} if last else {}), **({"created[gte]": int(since.timestamp())} if since and table != "products" else {}), **({"status": "all"} if table == "subscriptions" else {})}
        found, _headers = ask("Stripe", f"{HOSTS['stripe']}/v1/{table}?{urlencode(options)}", headers)
        for record in found.get("data") or []:
            item = next(iter(((record.get("items") or {}).get("data")) or []), {}) if table == "subscriptions" else {}
            price = item.get("price") or {}
            record = {**record, "plan amount": price.get("unit_amount"), "plan interval": (price.get("recurring") or {}).get("interval"), "quantity": item.get("quantity")}
            currency = str(record.get("currency") or "").upper()
            parts = 1 if currency in WITHOUT_CENTS else 1000 if currency in WITH_THOUSANDTHS else 100
            yield {f: _day(record.get(f)) if f in STRIPE_TIMES else record[f] / parts if f in STRIPE_MONEY and isinstance(record.get(f), (int, float)) else currency or None if f == "currency" else record.get(f) for f in fields}
            count += 1
        if not found.get("has_more") or count >= limit or not found.get("data"):
            return
        last = found["data"][-1]["id"]


# ---------------------------------------------------------------- Airtable


def _airtable_tables(secret):
    tables, offset = [], None
    while True:
        found, _headers = ask("Airtable", f"{HOSTS['airtable']}/v0/meta/bases{f'?offset={quote(offset)}' if offset else ''}", _bearer(secret))
        for base in found.get("bases") or []:
            inside, _headers = ask("Airtable", f"{HOSTS['airtable']}/v0/meta/bases/{base['id']}/tables", _bearer(secret))
            tables += [{"name": f"{base['id']}/{t['id']}", "label": t["name"], "schema": base["name"]} for t in inside.get("tables") or []]
        offset = found.get("offset")
        if not offset:
            return tables


def _airtable(connection, secret, table, days, limit):
    base, _slash, name = str(table).partition("/")
    if not re.fullmatch(r"app\w+", base) or not name:
        raise ValueError("Choose a table of Airtable first.")
    offset, count, since = None, 0, _since(days)
    options = {"pageSize": 100, **({"filterByFormula": f"IS_AFTER(CREATED_TIME(), '{since:%Y-%m-%dT%H:%M:%SZ}')"} if since else {})}
    while True:
        found, _headers = ask("Airtable", f"{HOSTS['airtable']}/v0/{base}/{quote(name, safe='')}?{urlencode({**options, **({'offset': offset} if offset else {})})}", _bearer(secret))
        for record in found.get("records") or []:
            yield {**{k: _plain(v) for k, v in (record.get("fields") or {}).items()}, "created in Airtable": _day(record.get("createdTime"))}
            count += 1
        offset = found.get("offset")
        if not offset or count >= limit:
            return
        time.sleep(0.21)  # five questions a second are allowed


def _plain(value):
    """A list of links or people as words."""
    if isinstance(value, dict):
        return value.get("name") or value.get("email") or value.get("url") or value.get("text") or json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return ", ".join(str(_plain(v)) for v in value) or None
    return value


# ---------------------------------------------------------------- every other program

# How programs say where the next part is: as an address, or as a mark that has to be sent back under a name.
NEXT_ADDRESS = ("next", "next_url", "nextUrl", "next_page_url", "nextPageUrl", "nextLink", "@odata.nextLink", "nextRecordsUrl")
NEXT_MARK = {"next_cursor": "cursor", "nextCursor": "cursor", "nextPageToken": "pageToken", "next_page_token": "page_token", "endCursor": "after", "after": "after", "next_token": "next_token", "nextToken": "nextToken", "offset": "offset"}


def _another(connection, secret, _table, _days, limit):
    """Pages of a list are followed as far as they can be recognized, but never to another server."""
    address, sign_in = str(connection["host"]).strip(), connection.get("sign_in") or "none"
    address = address if "://" in address else f"https://{address}"
    headers = _bearer(secret) if sign_in == "token" else _basic(connection.get("user") or "", secret or "") if sign_in == "password" else {str(connection.get("user") or "X-Api-Key"): secret} if sign_in == "header" else {}
    if sign_in == "address":
        address = _with_option(address, connection.get("user") or "api_key", secret)
    name, count, seen, before = urlsplit(address).hostname or "This program", 0, set(), None
    while address and address not in seen and len(seen) < MOST_PAGES:
        seen.add(address)
        found, told = ask(name, address, headers)
        records, _place = find_records(found) if isinstance(found, (list, dict)) else (None, None)
        if not records:
            if len(seen) == 1:
                raise Refused(f"There is no list of records in what {name} answers.")
            return
        if records == before:  # it doesn't know pages, and gives the same again
            return
        before = records
        for record in records:
            yield record
            count += 1
        if count >= limit:
            return
        address = _next_address(address, found, told)


def _with_option(address, name, value):
    parts = urlsplit(address)
    options = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != name]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode([*options, (name, value)]), ""))


def _next_address(address, found, headers):
    link = re.search(r'<([^>]+)>\s*;\s*rel="?next"?', headers.get("Link") or "")
    if link:
        return _on_the_same_server(address, link[1])
    places = [found] if isinstance(found, dict) else []
    places += [found[k] for k in ("links", "_links", "paging", "pagination", "meta", "pageInfo", "page_info", "response_metadata", "cursor") if places and isinstance(found.get(k), dict)]
    for place in places:
        for key in NEXT_ADDRESS:
            value = place.get(key)
            value = (value.get("href") or value.get("url") or value.get("link")) if isinstance(value, dict) else value
            if isinstance(value, str) and (value.startswith(("http", "/")) or "?" in value):
                return _on_the_same_server(address, value)
        for key, option in NEXT_MARK.items():
            value = place.get(key)
            if value not in (None, "", False) and not isinstance(value, (dict, list)) and not (key == "offset" and isinstance(value, int)) and place.get("hasNextPage") is not False and place.get("has_more") is not False:
                return _with_option(address, option, value)
    numbered = next(((k, v) for k, v in parse_qsl(urlsplit(address).query) if k.lower() in ("page", "p", "page_number", "pagenumber") and v.isdigit()), None)
    return _with_option(address, numbered[0], int(numbered[1]) + 1) if numbered else None


def _on_the_same_server(address, other):
    joined = urljoin(address, other)
    return joined if urlsplit(joined).netloc == urlsplit(address).netloc else None


# ---------------------------------------------------------------- one door for all of them

READERS = {"shopify": _shopify, "woocommerce": _woocommerce, "analytics": _analytics, "salesforce": _salesforce, "hubspot": _hubspot, "stripe": _stripe, "airtable": _airtable, "api": _another}


def list_of(connection, secret):
    """What can be read there: [{"name", "label"}]. Asking for it also shows whether the key works."""
    engine = connection["engine"]
    if engine == "airtable":
        return _airtable_tables(secret)
    if engine == "salesforce":
        _place, base, headers = _salesforce_door(connection, secret)
        found, _headers = ask("Salesforce", f"{base}/sobjects/", headers)
        known = {o["name"]: o for o in found.get("sobjects") or [] if o.get("queryable")}
        usual = [n for n in SALESFORCE if n in known]
        return [{"name": n, "label": known[n].get("labelPlural") or n} for n in [*usual, *sorted(n for n, o in known.items() if o.get("custom") and n not in usual)]]
    if engine == "api":
        first_rows(connection, secret, None, 1)
        return [{"name": "list", "label": "The list at this address"}]
    tables = {"shopify": SHOPIFY, "woocommerce": WOO, "analytics": ANALYTICS, "hubspot": HUBSPOT, "stripe": STRIPE}[engine]
    if engine == "analytics":
        next(iter(_analytics(connection, secret, "visits", 7, 1)), None)
    elif engine == "shopify":
        _shopify_token(connection, secret)
    else:  # one of them has to work. A key may be allowed to read only some
        problem = None
        for name in tables:
            try:
                next(iter(READERS[engine](connection, secret, name, None, 1)), None)
                break
            except Refused as e:
                problem = problem or e
                if e.code not in (401, 403):
                    raise
        else:
            raise problem
    return [{"name": name, "label": about[0]} for name, about in tables.items()]


def read_program(connection, secret, table=None, days=None, limit=1_000_000):
    """Everything of one table, as a dataframe. Returns (table, whether there would be more)."""
    engine = connection["engine"]
    if engine not in READERS:
        raise ValueError(f"PandexAI doesn't know the program '{engine}'. It knows: {', '.join(PROGRAMS)}.")
    known = {"shopify": SHOPIFY, "woocommerce": WOO, "analytics": ANALYTICS, "hubspot": HUBSPOT, "stripe": STRIPE}.get(engine)
    if known is not None and table not in known:
        raise ValueError(f"There is no '{table}' in {PROGRAMS[engine]}. There are: {', '.join(known)}.")
    rows = []
    for row in READERS[engine](connection, secret, table, days, limit + 1):
        rows.append(row)
        if len(rows) > limit:
            break
    is_cut, rows = len(rows) > limit, rows[:limit]
    if not rows:
        raise ValueError(f"{PROGRAMS[engine] if engine != 'api' else 'The program'} has nothing there{f' from the last {int(days)} days' if days else ' yet'}.")
    return (flatten(rows) if engine == "api" else pd.DataFrame(rows)), is_cut


def first_rows(connection, secret, table, count=20):
    return read_program(connection, secret, table, None if connection["engine"] != "analytics" else 30, count)[0]
