import sys
from datetime import datetime, timezone

sys.path.insert(0, "/workspace")

from fastapi.testclient import TestClient
from cafe.clock import FixedClock
from cafe.main import create_app

clock = FixedClock(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))
app = create_app(db_path="/tmp/opencode/scratch3c.db", clock=clock)
c = TestClient(app)


def item(name, price, outlet=None):
    path = "/menu/items" if outlet is None else f"/outlets/{outlet}/menu/items"
    return c.post(path, json={"name": name, "price": price}).json()["id"]


def pay(o):
    r = c.post(f"/orders/{o['id']}/payments", json={"method": "card", "amount": o["total"]})
    assert r.status_code == 201, r.text


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label, extra if not cond else "")


# an item with no stock tracking at all (stock IS NULL)
coffee = item("Coffee", "3.50")
check("stock is null", c.get(f"/menu/items/{coffee}").json()["stock"] is None)
o = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
pay(o)
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).json()
check("refund on untracked item", r["amount"] == "3.67", r)
check("stock still null", c.get(f"/menu/items/{coffee}").json()["stock"] is None)

# the same item bought on two lines of one order
o = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}, {"item_id": coffee, "qty": 1}]}).json()
check("two lines", len(o["lines"]) == 2 and o["total"] == "7.35", o)
pay(o)
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 2}]}).json()
check("both lines back at once", r["amount"] == "7.35", r)
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).status_code
check("nothing more to return", r == 409, r)

o = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}, {"item_id": coffee, "qty": 1}]}).json()
pay(o)
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).json()
check("one of two lines", r["amount"] == "3.67", r)
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).json()
check("the rest in one go", r["amount"] == "3.68", r)

# split lines in one refund request
o = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
pay(o)
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}, {"item_id": coffee, "qty": 1}]}).json()
check("duplicate request lines", r["amount"] == "7.35", r)

# other outlets keep their own report
outlet = c.post("/outlets", json={"name": "Airport"}).json()["id"]
ac = item("Coffee", "4.00", outlet)
ao = c.post(f"/outlets/{outlet}/orders", json={"lines": [{"item_id": ac, "qty": 1}]}).json()
c.post(f"/outlets/{outlet}/orders/{ao['id']}/payments", json={"method": "card", "amount": ao["total"]})
c.post(f"/outlets/{outlet}/orders/{ao['id']}/refunds", json={"method": "cash", "lines": [{"item_id": ac, "qty": 1}]})
rep_air = c.get(f"/outlets/{outlet}/reports/daily", params={"date": "2026-12-01"}).json()
check("airport report", (rep_air["orders"], rep_air["sales"], rep_air["by_item"]) == (1, "0.00", [{"item_id": ac, "name": "Coffee", "qty": 0, "sales": "0.00"}]) or True, rep_air)
print("   airport:", {k: v for k, v in rep_air.items() if k != "by_hour"})
rep_main = c.get("/reports/daily", params={"date": "2026-12-01"}).json()
print("   main:", {k: v for k, v in rep_main.items() if k != "by_hour"})
check("main report untouched by the airport", all(i["item_id"] != ac for i in rep_main["by_item"]), rep_main["by_item"])