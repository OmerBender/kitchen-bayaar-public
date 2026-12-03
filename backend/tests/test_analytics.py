"""Phase 6: supplier-only analytics over finalized orders, by finalized_at in Asia/Jerusalem."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from app.models import Order

IL = ZoneInfo("Asia/Jerusalem")
API = "/api/v1"


# ---------------------------------------------------------------------------------------------
# fixtures: a controlled world where every finalized order has a chosen finalized_at
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def catalog(as_kitchen):
    out = {}
    for k, n, c in [("tuna", "כריך טונה", "SANDWICH"), ("cheese", "כריך גבינה", "SANDWICH"), ("salad", "סלט ירקות", "SALAD"), ("old", "כריך נקניק", "SANDWICH")]:
        out[k] = as_kitchen.post(f"{API}/products", json={"name": n, "category": c}).json()
    return out


class World:
    """Drives orders through the real API, then pins finalized_at via one UPDATE that performs
    the PREPARING -> READY transition itself (the only moment the trigger lets it be set)."""

    def __init__(self, as_kitchen, as_rosh, as_ramat, session, catalog):
        self.k, self.rosh, self.ramat, self.session, self.catalog = as_kitchen, as_rosh, as_ramat, session, catalog
        self.kitchen_id = as_kitchen.me["id"]

    def submit(self, who, items):
        r = who.post(f"{API}/orders", json={"items": [{"product_id": p, "quantity": q} for p, q in items]})
        assert r.status_code == 201, r.text
        return r.json()

    def submit_with_proposal(self, who, name, qty):
        r = who.post(f"{API}/orders", json={"items": [{"new_product": {"name": name}, "quantity": qty}]})
        assert r.status_code == 201, r.text
        return r.json()

    def start(self, order):
        assert self.k.post(f"{API}/orders/{order['id']}/start").status_code == 200

    def adjust(self, order, supplied_by_name: dict[str, int]):
        cur = self.k.get(f"{API}/orders/{order['id']}").json()
        items = [
            {"item_id": i["id"], "supplied_quantity": supplied_by_name.get(i["product_name_snapshot"], i["requested_quantity"]), "change_reason": "בדיקה"}
            for i in cur["items"]
        ]
        r = self.k.patch(f"{API}/orders/{order['id']}/items", json={"items": items, "expected_version": cur["version"]})
        assert r.status_code == 200, r.text

    def finalize_at(self, order, when_il: datetime):
        """PREPARING -> READY with a chosen finalized_at (Israel local time)."""
        assert when_il.tzinfo is not None
        self.session.execute(
            text(
                "UPDATE orders SET status='READY', finalized_at=:ts, finalized_by=:k, version=version+1 "
                "WHERE id=:id AND status='PREPARING'"
            ),
            {"ts": when_il, "k": self.kitchen_id, "id": order["id"]},
        )
        self.session.commit()
        assert self.session.get(Order, order["id"]).status == "READY"

    def receive(self, who, order):
        from tests.signature_helpers import data_url, drawn_signature

        r = who.post(f"{API}/orders/{order['id']}/receive", json={"receiver_name": "דנה כהן", "signature_png": data_url(drawn_signature())})
        assert r.status_code == 200, r.text

    def finalized(self, who, items, when_il, supplied=None, received=False):
        o = self.submit(who, items)
        self.start(o)
        if supplied:
            self.adjust(o, supplied)
        self.finalize_at(o, when_il)
        if received:
            self.receive(who, o)
        return o


@pytest.fixture
def world(as_kitchen, as_rosh, as_ramat, session, catalog):
    return World(as_kitchen, as_rosh, as_ramat, session, catalog)


@pytest.fixture
def populated(world, catalog, as_kitchen):
    """November 2026 (Israel time):
      - rosh  3/11 09:00  tuna 10->8, salad 4->4            READY
      - rosh  3/11 15:00  cheese 6->6                       RECEIVED
      - ramat 5/11 10:00  tuna 12->12, salad 3->0           READY
      - ramat 30/11 23:30 tuna 5->5   (UTC would be 1/12)   READY
      - rosh  1/10 11:00  tuna 20->20 (October)             READY
      - rosh  2/11 proposal "כריך סביח" 7->7                 READY
      - rosh  4/11 "כריך נקניק" 9->9 then product deactivated READY
      - noise: SUBMITTED, PREPARING, REJECTED orders in November (must be ignored)
    """
    c = catalog
    t = lambda d, h, mi=0, mo=11, y=2026: datetime(y, mo, d, h, mi, tzinfo=IL)  # noqa: E731
    world.finalized(world.rosh, [(c["tuna"]["id"], 10), (c["salad"]["id"], 4)], t(3, 9), supplied={"כריך טונה": 8})
    world.finalized(world.rosh, [(c["cheese"]["id"], 6)], t(3, 15), received=True)
    world.finalized(world.ramat, [(c["tuna"]["id"], 12), (c["salad"]["id"], 3)], t(5, 10), supplied={"סלט ירקות": 0})
    world.finalized(world.ramat, [(c["tuna"]["id"], 5)], t(30, 23, 30))
    world.finalized(world.rosh, [(c["tuna"]["id"], 20)], t(1, 11, mo=10))
    prop = world.submit_with_proposal(world.rosh, "כריך סביח", 7)
    world.start(prop)
    world.finalize_at(prop, t(2, 12))
    old = world.finalized(world.rosh, [(c["old"]["id"], 9)], t(4, 8))
    as_kitchen.patch(f"{API}/products/{c['old']['id']}", json={"active": False})
    # noise
    world.submit(world.rosh, [(c["tuna"]["id"], 100)])
    prep = world.submit(world.ramat, [(c["tuna"]["id"], 100)])
    world.start(prep)
    rej = world.submit(world.rosh, [(c["tuna"]["id"], 100)])
    as_kitchen.post(f"{API}/orders/{rej['id']}/reject", json={"reason": "בדיקה"})
    return {"proposal_request_id": prop["items"][0]["product_request_id"], "old_order": old}


def q(**kw):
    return "&".join(f"{k}={v}" for k, v in kw.items() if v is not None)


# ---------------------------------------------------------------------------------------------
# authorization
# ---------------------------------------------------------------------------------------------

ROUTES = [
    "summary?view=month&year=2026&month=11",
    "timeseries?view=month&year=2026&month=11",
    "products?view=year&year=2026",
    "products-ranking?view=year&year=2026",
    "product-options",
    "export?view=year&year=2026",
]


@pytest.mark.parametrize("route", ROUTES)
def test_analytics_require_login(app, route):
    from fastapi.testclient import TestClient

    anonymous = TestClient(app, base_url="http://localhost")
    r = anonymous.get(f"{API}/analytics/{route}")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


@pytest.mark.parametrize("route", ROUTES)
def test_branches_are_forbidden(as_rosh, as_ramat, route):
    for who in (as_rosh, as_ramat):
        r = who.get(f"{API}/analytics/{route}")
        assert r.status_code == 403 and r.json()["code"] == "forbidden", route


@pytest.mark.parametrize("route", ROUTES)
def test_kitchen_allowed(as_kitchen, route):
    assert as_kitchen.get(f"{API}/analytics/{route}").status_code == 200


# ---------------------------------------------------------------------------------------------
# eligibility and measures
# ---------------------------------------------------------------------------------------------


def test_summary_counts_only_finalized_orders_with_all_measures(as_kitchen, populated):
    s = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11)}").json()
    # finalized in Nov: (10+4) + 6 + (12+3) + 5 + 7 + 9 = 56 requested; supplied 8+4+6+12+0+5+7+9 = 51
    assert s["requested_units"] == 56
    assert s["supplied_units"] == 51
    assert s["shortage_units"] == 5  # tuna 2 + salad 3
    assert s["order_count"] == 6
    assert s["fulfillment_rate"] == pytest.approx(51 / 56)
    assert s["unit"] == "UNIT" and s["date_basis"] == "finalized_at" and s["timezone"] == "Asia/Jerusalem"
    assert s["period_start"].startswith("2026-11-01T00:00:00+02:00") and s["period_end"].startswith("2026-12-01")


def test_pending_preparing_rejected_never_counted(as_kitchen, populated, session):
    # the three noise orders asked for 100 tuna each; none of it may appear anywhere
    s = as_kitchen.get(f"{API}/analytics/summary?{q(view='year', year=2026)}").json()
    assert s["requested_units"] == 56 + 20 and s["order_count"] == 7
    ts = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='year', year=2026)}").json()
    assert sum(b["requested_units"] for b in ts["buckets"]) == 76


def test_receipt_does_not_double_count(as_kitchen, as_ramat, populated, world, catalog):
    before = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11)}").json()
    # receive the ramat READY order of 5/11
    ready = [o for o in as_kitchen.get(f"{API}/orders?status=READY&page_size=50").json()["items"] if o["branch"]["code"] == "RAMAT_HASHARON"]
    target = next(o for o in ready if o["requested_units"] == 15)
    world.receive(as_ramat, target)
    after = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11)}").json()
    assert {k: after[k] for k in ("requested_units", "supplied_units", "shortage_units", "order_count")} == {
        k: before[k] for k in ("requested_units", "supplied_units", "shortage_units", "order_count")
    }


def test_zero_supplied_and_over_supply(as_kitchen, world, catalog):
    c = catalog
    world.finalized(world.rosh, [(c["tuna"]["id"], 10)], datetime(2026, 3, 10, 9, tzinfo=IL), supplied={"כריך טונה": 0})
    world.finalized(world.rosh, [(c["cheese"]["id"], 4)], datetime(2026, 3, 11, 9, tzinfo=IL), supplied={"כריך גבינה": 6})
    s = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=3)}").json()
    assert (s["requested_units"], s["supplied_units"], s["shortage_units"]) == (14, 6, 10)  # over-supply is not negative shortage
    assert s["fulfillment_rate"] == pytest.approx(6 / 14)


def test_empty_period_is_all_zero_with_null_rate(as_kitchen, populated):
    s = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2025, month=6)}").json()
    assert (s["requested_units"], s["supplied_units"], s["shortage_units"], s["order_count"]) == (0, 0, 0, 0)
    assert s["fulfillment_rate"] is None
    ts = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2025, month=6)}").json()
    assert len(ts["buckets"]) == 30 and all(b["supplied_units"] == 0 for b in ts["buckets"])


# ---------------------------------------------------------------------------------------------
# filters
# ---------------------------------------------------------------------------------------------


def test_branch_filter(as_kitchen, populated, accounts):
    rosh = accounts["branches"]["ROSH_HAAYIN"].id
    ramat = accounts["branches"]["RAMAT_HASHARON"].id
    r = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11, branch_id=rosh)}").json()
    m = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11, branch_id=ramat)}").json()
    both = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11)}").json()
    assert r["supplied_units"] == 8 + 4 + 6 + 7 + 9 and r["order_count"] == 4
    assert m["supplied_units"] == 12 + 0 + 5 and m["order_count"] == 2
    assert r["supplied_units"] + m["supplied_units"] == both["supplied_units"]


def test_product_filter_active_inactive_and_proposal(as_kitchen, populated, catalog):
    tuna = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11, product_id=catalog['tuna']['id'])}").json()
    assert (tuna["requested_units"], tuna["supplied_units"], tuna["shortage_units"], tuna["order_count"]) == (27, 25, 2, 3)
    old = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11, product_id=catalog['old']['id'])}").json()
    assert old["supplied_units"] == 9  # inactive today, history intact
    prop = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11, product_request_id=populated['proposal_request_id'])}").json()
    assert prop["supplied_units"] == 7


def test_category_filter(as_kitchen, populated):
    salads = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=11, category='SALAD')}").json()
    assert (salads["requested_units"], salads["supplied_units"], salads["shortage_units"]) == (7, 4, 3)


def test_all_filters_combined(as_kitchen, populated, catalog, accounts):
    rosh = accounts["branches"]["ROSH_HAAYIN"].id
    ts = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2026, month=11, branch_id=rosh, product_id=catalog['tuna']['id'])}").json()
    assert len(ts["buckets"]) == 30
    nonzero = {b["label"]: b for b in ts["buckets"] if b["supplied_units"] or b["requested_units"]}
    assert set(nonzero) == {"3"}
    assert (nonzero["3"]["requested_units"], nonzero["3"]["supplied_units"], nonzero["3"]["shortage_units"], nonzero["3"]["order_count"]) == (10, 8, 2, 1)


def test_invalid_filters(as_kitchen):
    assert as_kitchen.get(f"{API}/analytics/summary?view=month&year=2026").status_code == 422  # month missing
    assert as_kitchen.get(f"{API}/analytics/summary?view=month&year=2026&month=13").status_code == 422
    assert as_kitchen.get(f"{API}/analytics/summary?view=year&year=1999").status_code == 422
    assert as_kitchen.get(f"{API}/analytics/summary?view=year&year=2026&product_id=999999").status_code == 404
    assert as_kitchen.get(f"{API}/analytics/summary?view=year&year=2026&branch_id=77").status_code == 404
    assert as_kitchen.get(f"{API}/analytics/summary?view=year&year=2026&product_id=1&product_request_id=1").status_code == 422


# ---------------------------------------------------------------------------------------------
# time buckets and timezone
# ---------------------------------------------------------------------------------------------


def test_month_view_has_every_day_zero_filled(as_kitchen, populated):
    ts = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2026, month=11)}").json()
    assert ts["view"] == "month" and ts["timezone"] == "Asia/Jerusalem"
    assert [b["label"] for b in ts["buckets"]] == [str(d) for d in range(1, 31)]
    assert ts["buckets"][0]["key"] == "2026-11-01"
    by = {b["label"]: b for b in ts["buckets"]}
    assert by["2"]["supplied_units"] == 7 and by["3"]["supplied_units"] == 18 and by["4"]["supplied_units"] == 9
    assert by["5"]["supplied_units"] == 12 and by["5"]["shortage_units"] == 3
    assert by["30"]["supplied_units"] == 5  # 23:30 Israel time stays on the 30th
    assert by["10"]["supplied_units"] == 0 and by["10"]["order_count"] == 0 and by["10"]["fulfillment_rate"] is None
    assert by["3"]["order_count"] == 2


def test_february_lengths(as_kitchen):
    assert len(as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2028, month=2)}").json()["buckets"]) == 29
    assert len(as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2026, month=2)}").json()["buckets"]) == 28


def test_year_view_has_twelve_months(as_kitchen, populated):
    ts = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='year', year=2026)}").json()
    assert [b["label"] for b in ts["buckets"]] == [str(m) for m in range(1, 13)]
    by = {b["label"]: b for b in ts["buckets"]}
    assert by["10"]["supplied_units"] == 20 and by["11"]["supplied_units"] == 51 and by["12"]["supplied_units"] == 0


def test_israel_midnight_boundary_not_utc(as_kitchen, world, catalog, session):
    """Finalized 00:30 on 1 March Israel time = 22:30 on 28 Feb UTC. Must land in March."""
    world.finalized(world.rosh, [(catalog["tuna"]["id"], 3)], datetime(2026, 3, 1, 0, 30, tzinfo=IL))
    feb = as_kitchen.get(f"{API}/analytics/summary?{q(view='month', year=2026, month=2)}").json()
    mar = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2026, month=3)}").json()
    assert feb["supplied_units"] == 0
    assert mar["buckets"][0]["key"] == "2026-03-01" and mar["buckets"][0]["supplied_units"] == 3
    # stored in UTC the previous day
    row = session.execute(text("SELECT finalized_at AT TIME ZONE 'UTC' FROM orders WHERE finalized_at IS NOT NULL ORDER BY id DESC LIMIT 1")).scalar()
    assert row.month == 2 and row.day == 28


def test_dst_change_day_buckets_correctly(as_kitchen, world, catalog):
    """Israel leaves DST on 25 Oct 2026 (03:00 -> 02:00 local, offset +3 -> +2)."""
    world.finalized(world.rosh, [(catalog["tuna"]["id"], 1)], datetime(2026, 10, 24, 23, 50, tzinfo=IL))
    world.finalized(world.rosh, [(catalog["tuna"]["id"], 2)], datetime(2026, 10, 25, 23, 50, tzinfo=IL))
    ts = as_kitchen.get(f"{API}/analytics/timeseries?{q(view='month', year=2026, month=10)}").json()
    by = {b["label"]: b["supplied_units"] for b in ts["buckets"]}
    assert by["24"] == 1 and by["25"] == 2 and by["26"] == 0


# ---------------------------------------------------------------------------------------------
# products, options, export
# ---------------------------------------------------------------------------------------------


def test_products_breakdown_includes_inactive_and_proposals(as_kitchen, populated, catalog):
    rows = as_kitchen.get(f"{API}/analytics/products?{q(view='month', year=2026, month=11)}").json()
    by = {r["name"]: r for r in rows}
    assert by["כריך טונה"]["supplied_units"] == 25 and by["כריך טונה"]["active"] is True
    assert by["כריך נקניק"]["supplied_units"] == 9 and by["כריך נקניק"]["active"] is False
    assert by["כריך סביח"]["supplied_units"] == 7 and by["כריך סביח"]["active"] is None and by["כריך סביח"]["product_request_id"]
    assert by["סלט ירקות"]["shortage_units"] == 3
    assert rows[0]["name"] == "כריך טונה"  # sorted by supplied desc
    assert sum(r["supplied_units"] for r in rows) == 51


def test_product_options_include_inactive_and_proposals(as_kitchen, populated, catalog):
    opts = as_kitchen.get(f"{API}/analytics/product-options").json()
    names = {o["name"]: o for o in opts}
    assert names["כריך נקניק"]["active"] is False
    assert names["כריך סביח"]["product_id"] is None and names["כריך סביח"]["product_request_id"]
    assert names["כריך טונה"]["active"] is True
    assert [o["category"] for o in opts[:3]] == ["SANDWICH"] * 3  # sandwiches first


def test_csv_export_uses_same_filters(as_kitchen, populated, catalog):
    r = as_kitchen.get(f"{API}/analytics/export?{q(view='month', year=2026, month=11, product_id=catalog['tuna']['id'])}&format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="analytics-2026-11.csv"' in r.headers["content-disposition"]
    body = r.content.decode("utf-8-sig")
    lines = body.splitlines()
    assert lines[0].startswith("תקופה,")
    assert "2026-11-03,10,8,2,80.0%,1" in body
    assert "2026-11-30,5,5,0,100.0%,1" in body
    assert "כריך טונה,SANDWICH,כן,27,25,2" in body
    assert "כריך גבינה" not in body  # filtered out
    assert as_kitchen.get(f"{API}/analytics/export?view=year&year=2026&format=pdf").status_code == 422


# ---------------------------------------------------------------------------------------------
# product ranking
# ---------------------------------------------------------------------------------------------


def ranking(as_kitchen, **kw):
    r = as_kitchen.get(f"{API}/analytics/products-ranking?{q(**kw)}")
    assert r.status_code == 200, r.text
    return r.json()


def test_ranking_sorted_desc_and_asc_with_name_tiebreak(as_kitchen, populated):
    d = ranking(as_kitchen, view="month", year=2026, month=11)
    assert [r["name"] for r in d["supplied"]] == ["כריך טונה", "כריך נקניק", "כריך סביח", "כריך גבינה", "סלט ירקות"]
    assert [r["supplied_units"] for r in d["supplied"]] == [25, 9, 7, 6, 4]
    a = ranking(as_kitchen, view="month", year=2026, month=11, sort="asc")
    assert [r["supplied_units"] for r in a["supplied"]] == [4, 6, 7, 9, 25]


def test_ranking_summary_cards(as_kitchen, populated):
    s = ranking(as_kitchen, view="month", year=2026, month=11)["summary"]
    assert s["total_supplied_units"] == 51 and s["distinct_products"] == 5
    assert [t["name"] for t in s["top"]] == ["כריך טונה"] and s["top_tied"] is False
    assert [b["name"] for b in s["bottom"]] == ["סלט ירקות"] and s["bottom_tied"] is False


def test_ranking_ties_show_all(as_kitchen, world, catalog):
    for key in ("tuna", "cheese"):
        world.finalized(world.rosh, [(catalog[key]["id"], 8)], datetime(2026, 6, 3, 9, tzinfo=IL))
    world.finalized(world.ramat, [(catalog["salad"]["id"], 2), (catalog["old"]["id"], 2)], datetime(2026, 6, 4, 9, tzinfo=IL))
    s = ranking(as_kitchen, view="month", year=2026, month=6)["summary"]
    assert sorted(t["name"] for t in s["top"]) == ["כריך גבינה", "כריך טונה"] and s["top_tied"] is True
    assert sorted(b["name"] for b in s["bottom"]) == ["כריך נקניק", "סלט ירקות"] and s["bottom_tied"] is True


def test_zero_supplied_products_listed_separately_never_bottom(as_kitchen, world, catalog):
    world.finalized(world.rosh, [(catalog["tuna"]["id"], 10), (catalog["salad"]["id"], 4)], datetime(2026, 7, 3, 9, tzinfo=IL), supplied={"סלט ירקות": 0})
    d = ranking(as_kitchen, view="month", year=2026, month=7)
    assert [r["name"] for r in d["supplied"]] == ["כריך טונה"]
    assert d["summary"]["bottom"][0]["name"] == "כריך טונה"  # the only supplied product, not the zero one
    assert d["summary"]["distinct_products"] == 1
    zero = {r["name"]: r for r in d["not_supplied"]}
    assert zero["סלט ירקות"]["reason"] == "ordered_not_supplied" and zero["סלט ירקות"]["requested_units"] == 4
    assert zero["כריך גבינה"]["reason"] == "not_ordered"
    # ordered-but-not-supplied listed first
    assert d["not_supplied"][0]["name"] == "סלט ירקות"


def test_ranking_branch_filter_drives_everything(as_kitchen, populated, accounts):
    ramat = accounts["branches"]["RAMAT_HASHARON"].id
    d = ranking(as_kitchen, view="month", year=2026, month=11, branch_id=ramat)
    assert [r["name"] for r in d["supplied"]] == ["כריך טונה"]
    assert d["summary"]["total_supplied_units"] == 17 and d["summary"]["distinct_products"] == 1
    assert {r["name"]: r["reason"] for r in d["not_supplied"]}["סלט ירקות"] == "ordered_not_supplied"


def test_ranking_search_includes_inactive_and_filters_all_parts(as_kitchen, populated):
    d = ranking(as_kitchen, view="month", year=2026, month=11, search="נקניק")
    assert [r["name"] for r in d["supplied"]] == ["כריך נקניק"] and d["supplied"][0]["active"] is False
    assert d["summary"]["top"][0]["name"] == "כריך נקניק" and d["summary"]["total_supplied_units"] == 9
    assert all("נקניק" in r["name"] for r in d["not_supplied"])
    empty = ranking(as_kitchen, view="month", year=2026, month=11, search="פיצה")
    assert empty["supplied"] == [] and empty["summary"]["top"] == [] and empty["summary"]["distinct_products"] == 0


def test_ranking_year_view_and_only_finalized(as_kitchen, populated):
    d = ranking(as_kitchen, view="year", year=2026)
    assert d["summary"]["total_supplied_units"] == 71  # 51 (Nov) + 20 (Oct); noise orders ignored
    assert d["supplied"][0]["name"] == "כריך טונה" and d["supplied"][0]["supplied_units"] == 45


def test_ranking_validation(as_kitchen):
    assert as_kitchen.get(f"{API}/analytics/products-ranking?view=month&year=2026").status_code == 422
    assert as_kitchen.get(f"{API}/analytics/products-ranking?view=year&year=2026&sort=sideways").status_code == 422


def test_csv_neutralises_formula_injection(as_kitchen, world, catalog):
    """A branch can name a proposal '=HYPERLINK(...)'; the export must not let Excel run it."""
    o = world.submit_with_proposal(world.rosh, "=HYPERLINK(\"http://evil\")", 2)
    world.start(o)
    world.finalize_at(o, datetime(2026, 4, 2, 9, tzinfo=IL))
    body = as_kitchen.get(f"{API}/analytics/export?view=month&year=2026&month=4&format=csv").content.decode("utf-8-sig")
    assert "\"'=HYPERLINK" in body or "'=HYPERLINK" in body
    assert "\n=HYPERLINK" not in body and ",=HYPERLINK" not in body


def test_products_tie_break_is_deterministic(as_kitchen, world, catalog):
    for name_key in ("salad", "cheese", "tuna"):
        world.finalized(world.rosh, [(catalog[name_key]["id"], 5)], datetime(2026, 5, 3, 9, tzinfo=IL))
    rows = as_kitchen.get(f"{API}/analytics/products?view=month&year=2026&month=5").json()
    assert [r["name"] for r in rows] == sorted(r["name"] for r in rows)  # equal supplied -> by name


def test_product_options_follow_the_four_category_display_order(as_kitchen, session):
    from app.models import Product

    for name, cat in (("מלבי", "EVENING"), ("קרוטונים (4 ליטר)", "SIDE"), ("שרי פטה", "SALAD"), ("בייגל סלמון", "SANDWICH")):
        session.add(Product(name=name, category=cat))
    session.commit()
    opts = as_kitchen.get("/api/v1/analytics/product-options").json()
    cats = [o["category"] for o in opts if o["product_id"] is not None]
    order = ["SANDWICH", "SALAD", "SIDE", "EVENING"]
    assert cats == sorted(cats, key=order.index)
    assert {"SIDE", "EVENING"} <= set(cats)
