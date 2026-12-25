import sys
from datetime import datetime, timezone

sys.path.insert(0, "/workspace")

from fastapi.testclient import TestClient
from cafe.clock import FixedClock
from cafe.main import create_app

clock = FixedClock(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))
app = create_app(db_path="/tmp/opencode/scratch2.db", clock=clock)
c = TestClient(app)


def item(name, price):
    return c.post("/menu/items", json={"name": name, "price": price}).json()["id"]


def pay(o, amount=None, method="card"):
    amount = amount if amount is not None else o["total"]
    r = c.post(f"/orders/{o['id']}/payments", json={"method": method, "amount": amount})
    assert r.status_code == 201, r.text


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label, extra if not cond else "")


coffee = item("Coffee", "3.50")
sandwich = item("Sandwich", "6.00")
tea = item("Tea", "2.00")
c.post("/combos", json={"name": "Tea + Sandwich", "price": "7.00", "items": [{"item_id": tea, "qty": 2}, {"item_id": sandwich, "qty": 1}]})
combo_id = c.get("/combos").json()[0]["id"]
for i in (coffee, sandwich, tea):
    c.put(f"/menu/items/{i}/stock", json={"qty": 10})

# stock: combo of 2 tea + 1 sandwich, two combos, then one combo back
o = c.post("/orders", json={"lines": [{"combo_id": combo_id, "qty": 2}]}).json()
check("combo order", (o["subtotal"], o["total"]) == ("14.00", "14.70"), o)
pay(o)
check("stock after order", [c.get(f"/menu/items/{i}").json()["stock"] for i in (tea, sandwich)] == [6, 8],
      [c.get(f"/menu/items/{i}").json()["stock"] for i in (tea, sandwich)])
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"combo_id": combo_id, "qty": 1}]}).json()
check("combo refund 7.35", r["amount"] == "7.35", r)
check("stock after combo refund", [c.get(f"/menu/items/{i}").json()["stock"] for i in (tea, sandwich)] == [8, 9],
      [c.get(f"/menu/items/{i}").json()["stock"] for i in (tea, sandwich)])
check("combo refund lines", r["lines"] == [{"item_id": None, "combo_id": combo_id, "qty": 1}], r)

# untracked item (stock NULL) refund does not crash
o2 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
pay(o2)
r = c.post(f"/orders/{o2['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).json()
check("full refund of one coffee = 3.68", r["amount"] == "3.68", r)
check("untracked stock still None", c.get(f"/menu/items/{coffee}").json()["stock"] is None)

# a refund that would go negative is floored at 0.00
o3 = c.post("/orders", json={"lines": [{"item_id": tea, "qty": 1}]}).json()
pay(o3)
r = c.post(f"/orders/{o3['id']}/refunds", json={"method": "cash", "lines": [{"item_id": tea, "qty": 1}]}).json()
check("full refund of 1 tea = 2.10", r["amount"] == "2.10", r)

# coupon deleted after the order: kept lines are priced without it
c.post("/coupons", json={"code": "TEMP", "kind": "percent", "value": "50"})
o4 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}], "coupon": "TEMP"}).json()
check("50% order", (o4["subtotal"], o4["discount"], o4["total"]) == ("7.00", "3.50", "3.68"), o4)
pay(o4)
import sqlite3
conn = sqlite3.connect("/tmp/opencode/scratch2.db")
conn.execute("DELETE FROM coupons WHERE code = 'TEMP'")
conn.commit()
conn.close()
r = c.post(f"/orders/{o4['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).json()
check("deleted coupon -> kept priced without it", r["amount"] == "0.00", r)   # keeps 3.68 == total

# expired coupon still counts at the original time
c.post("/coupons", json={"code": "SOON", "kind": "flat", "value": "2.00", "expires_at": "2026-12-01T16:00:00+00:00"})
clock.set(datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc))   # now past expiry
o5 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}], "coupon": "SOON"}).status_code
check("expired coupon refused on a new order", o5 == 409, o5)
clock.set(datetime(2026, 12, 1, 15, 30, tzinfo=timezone.utc))
o6 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}], "coupon": "SOON"}).json()
check("coupon ordered in time", (o6["discount"], o6["total"]) == ("2.00", "5.25"), o6)
pay(o6)
clock.set(datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc))   # refund after the coupon expired
r = c.post(f"/orders/{o6['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).json()
check("coupon still applies at the order's time", r["amount"] == "3.67", r)   # keeps 1.50 + 0.08 = 1.58; 5.25 - 1.58

# report: one order, one refund, on the order's day
rep = c.get("/reports/daily", params={"date": "2026-12-01"}).json()
print("by_item:", rep["by_item"])
print("by_combo:", rep["by_combo"], "orders:", rep["orders"], "sales:", rep["sales"])