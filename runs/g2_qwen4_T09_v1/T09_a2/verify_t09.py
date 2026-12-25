import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

sys.path.insert(0, "/workspace")

from fastapi.testclient import TestClient
from cafe.clock import FixedClock
from cafe.main import create_app

DB = "/workspace/verify_t09.db"
if os.path.exists(DB):
    os.remove(DB)

clock = FixedClock(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))  # 10:00 New York
app = create_app(db_path=DB, clock=clock)
c = TestClient(app)

fails = []


def check(label, cond, extra=""):
    if not cond:
        fails.append(label)
        print("FAIL", label, extra)


def item(name, price, outlet=None):
    path = "/menu/items" if outlet is None else f"/outlets/{outlet}/menu/items"
    return c.post(path, json={"name": name, "price": price}).json()["id"]


def pay(o, amount=None, method="card"):
    amount = o["total"] if amount is None else amount
    r = c.post(f"/orders/{o['id']}/payments", json={"method": method, "amount": amount})
    assert r.status_code == 201, r.text
    return r.json()


def refund(o, lines, method="card"):
    return c.post(f"/orders/{o['id']}/refunds", json={"method": method, "lines": lines})


# ---------- payments ----------
coffee = item("Coffee", "3.50")
o = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
check("new order fields", (o["paid"], o["due"], o["status"], o["payments"], o["refunds"], o["refunded"])
      == ("0.00", "7.35", "open", [], [], "0.00"), o)
check("bad method", c.post(f"/orders/{o['id']}/payments", json={"method": "bitcoin", "amount": "1.00"}).status_code == 422)
check("missing method", c.post(f"/orders/{o['id']}/payments", json={"amount": "1.00"}).status_code == 422)
check("zero amount", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "0"}).status_code == 422)
check("negative", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "-1.00"}).status_code == 422)
check("garbage", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "abc"}).status_code == 422)
check("three decimals", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "1.005"}).status_code == 422)
check("unknown order", c.post("/orders/999/payments", json={"method": "cash", "amount": "1.00"}).status_code == 404)
check("over due", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "7.36"}).status_code == 409)
p = pay(o, "5.00")
check("payment shape", p == {"id": 1, "order_id": o["id"], "method": "card", "amount": "5.00"}, p)
g = c.get(f"/orders/{o['id']}").json()
check("half paid", (g["paid"], g["due"], g["status"]) == ("5.00", "2.35", "open"), g)
check("number amount ok", pay(o, 2.35, "cash")["method"] == "cash")
g = c.get(f"/orders/{o['id']}").json()
check("paid up", (g["paid"], g["due"], g["status"]) == ("7.35", "0.00", "paid"), g)
check("already paid", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "0.01"}).status_code == 409)
check("payments list", [x["method"] for x in g["payments"]] == ["card", "cash"], g["payments"])

# ---------- refunds: basics ----------
r = refund(o, [{"item_id": coffee, "qty": 1}])
check("refund 201", r.status_code == 201, r.text)
check("refund amount", r.json()["amount"] == "3.67", r.json())
check("refund shape", set(r.json()) == {"id", "order_id", "amount", "lines", "method"}, r.json())
check("refund line", r.json()["lines"] == [{"item_id": coffee, "combo_id": None, "qty": 1}], r.json())
g = c.get(f"/orders/{o['id']}").json()
check("order refunded", (g["refunded"], g["paid"], g["due"], g["status"]) == ("3.67", "7.35", "0.00", "paid"), g)
check("refunds list", len(g["refunds"]) == 1, g["refunds"])
check("bad method", refund(o, [{"item_id": coffee, "qty": 1}], "nope").status_code == 422)
check("no lines", refund(o, []).status_code == 422)
check("not on order", refund(o, [{"item_id": 999, "qty": 1}]).status_code == 422)
check("both ids", refund(o, [{"item_id": coffee, "combo_id": 1, "qty": 1}]).status_code == 422)
check("neither id", refund(o, [{"qty": 1}]).status_code == 422)
check("qty 0", refund(o, [{"item_id": coffee, "qty": 0}]).status_code == 422)
check("unknown order", refund({"id": 999}, [{"item_id": coffee, "qty": 1}]).status_code == 404)
check("over return", refund(o, [{"item_id": coffee, "qty": 5}]).status_code == 409)
r = refund(o, [{"item_id": coffee, "qty": 1}])
check("return rest", r.status_code == 201 and r.json()["amount"] == "3.68", r.text)
check("nothing more", refund(o, [{"item_id": coffee, "qty": 1}]).status_code == 409)
g = c.get(f"/orders/{o['id']}").json()
check("fully refunded", g["refunded"] == "7.35" and len(g["refunds"]) == 2, g)

# ---------- refunds need full payment ----------
o2 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
check("unpaid refund", refund(o2, [{"item_id": coffee, "qty": 1}]).status_code == 409)
pay(o2, "1.00")
check("partly paid refund", refund(o2, [{"item_id": coffee, "qty": 1}]).status_code == 409)

# ---------- stock ----------
sandwich = item("Sandwich", "6.00")
c.put(f"/menu/items/{sandwich}/stock", json={"qty": 10})
o3 = c.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 3}]}).json()
pay(o3)
check("stock taken", c.get(f"/menu/items/{sandwich}").json()["stock"] == 7)
refund(o3, [{"item_id": sandwich, "qty": 2}])
check("stock restored", c.get(f"/menu/items/{sandwich}").json()["stock"] == 9)
o4 = c.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 1}]}).json()
pay(o4)
refund(o4, [{"item_id": sandwich, "qty": 1}])
check("stock back to 9", c.get(f"/menu/items/{sandwich}").json()["stock"] == 9)

# untracked item (stock NULL)
tea = item("Tea", "2.00")
o5 = c.post("/orders", json={"lines": [{"item_id": tea, "qty": 1}]}).json()
pay(o5)
r = refund(o5, [{"item_id": tea, "qty": 1}])
check("untracked refund", r.status_code == 201 and r.json()["amount"] == "2.10", r.text)
check("untracked stays null", c.get(f"/menu/items/{tea}").json()["stock"] is None)

# ---------- combos ----------
c.post("/combos", json={"name": "Tea + Sandwich", "price": "7.00",
                        "items": [{"item_id": tea, "qty": 2}, {"item_id": sandwich, "qty": 1}]})
combo_id = c.get("/combos").json()[0]["id"]
c.put(f"/menu/items/{tea}/stock", json={"qty": 10})
c.put(f"/menu/items/{sandwich}/stock", json={"qty": 10})
o6 = c.post("/orders", json={"lines": [{"combo_id": combo_id, "qty": 2}]}).json()
check("combo order", o6["total"] == "14.70", o6)
pay(o6)
check("combo stock taken", [c.get(f"/menu/items/{i}").json()["stock"] for i in (tea, sandwich)] == [6, 8])
r = refund(o6, [{"combo_id": combo_id, "qty": 1}])
check("combo refund", r.json()["amount"] == "7.35", r.json())
check("combo stock back", [c.get(f"/menu/items/{i}").json()["stock"] for i in (tea, sandwich)] == [8, 9])
check("combo line shape", r.json()["lines"] == [{"item_id": None, "combo_id": combo_id, "qty": 1}], r.json())
check("item of combo 422", refund(o6, [{"item_id": tea, "qty": 1}]).status_code == 422)
r = refund(o6, [{"combo_id": combo_id, "qty": 1}])
check("second combo refund", r.json()["amount"] == "7.35", r.json())
check("combo fully refunded", refund(o6, [{"combo_id": combo_id, "qty": 1}]).status_code == 409)

# same item as plain line AND in a combo
o6b = c.post("/orders", json={"lines": [{"item_id": tea, "qty": 1}, {"combo_id": combo_id, "qty": 1}]}).json()
pay(o6b)
r = refund(o6b, [{"item_id": tea, "qty": 1}])
check("plain tea line refundable", r.status_code == 201 and r.json()["amount"] == "2.10", r.text)

# ---------- coupons ----------
c.post("/coupons", json={"code": "MIN10", "kind": "percent", "value": "10", "min_order": "10.00"})
o7 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 4}], "coupon": "MIN10"}).json()
check("coupon order", (o7["subtotal"], o7["discount"], o7["taxable"], o7["tax"], o7["total"])
      == ("14.00", "1.40", "12.60", "0.63", "13.23"), o7)
pay(o7)
r = refund(o7, [{"item_id": coffee, "qty": 2}])
# kept 2 coffees = 7.00 < min 10 -> no coupon: 7.00 + 0.35 = 7.35; refund 13.23 - 7.35 = 5.88
check("coupon dropped below min", r.json()["amount"] == "5.88", r.json())
r = refund(o7, [{"item_id": coffee, "qty": 2}])
check("kept nothing", r.json()["amount"] == "7.35", r.json())

c.post("/coupons", json={"code": "FLAT5", "kind": "flat", "value": "5.00"})
o8 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 4}], "coupon": "FLAT5"}).json()
check("flat order", (o8["subtotal"], o8["discount"], o8["total"]) == ("14.00", "5.00", "9.45"), o8)
pay(o8)
r = refund(o8, [{"item_id": coffee, "qty": 2}])
# kept 7.00, flat still applies (not split): 7.00 - 5.00 = 2.00 + 0.10 = 2.10; refund 9.45 - 2.10 = 7.35
check("flat not split", r.json()["amount"] == "7.35", r.json())
r = refund(o8, [{"item_id": coffee, "qty": 2}])
check("flat second refund", r.json()["amount"] == "2.10", r.json())

# coupon expired now but valid at the order's time; refund later
c.post("/coupons", json={"code": "SOON", "kind": "flat", "value": "2.00", "expires_at": "2026-12-01T16:00:00+00:00"})
check("expired on new order", c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}], "coupon": "SOON"}).status_code == 409)
clock.set(datetime(2026, 12, 1, 15, 30, tzinfo=timezone.utc))
o9 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}], "coupon": "SOON"}).json()
check("ordered in time", o9["total"] == "5.25", o9)
pay(o9)
clock.set(datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc))  # refund after expiry
r = refund(o9, [{"item_id": coffee, "qty": 1}])
# kept at order time: 3.50 - 2.00 = 1.50 + 0.08 = 1.58; refund 5.25 - 1.58 = 3.67
check("coupon at original time", r.json()["amount"] == "3.67", r.json())

# deleted coupon: kept priced without it
c.post("/coupons", json={"code": "TEMP", "kind": "percent", "value": "50"})
o10 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}], "coupon": "TEMP"}).json()
check("50pct order", o10["total"] == "3.68", o10)
pay(o10)
import sqlite3
conn = sqlite3.connect(DB)
conn.execute("DELETE FROM coupons WHERE code = 'TEMP'")
conn.commit()
conn.close()
r = refund(o10, [{"item_id": coffee, "qty": 1}])
check("deleted coupon", r.json()["amount"] == "0.00", r.json())  # kept 3.68 == total

# ---------- two lines of the same item / split refund lines ----------
o11 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}, {"item_id": coffee, "qty": 1}]}).json()
check("two lines", len(o11["lines"]) == 2 and o11["total"] == "7.35", o11)
pay(o11)
r = refund(o11, [{"item_id": coffee, "qty": 2}])
check("both lines at once", r.json()["amount"] == "7.35", r.json())
check("nothing more", refund(o11, [{"item_id": coffee, "qty": 1}]).status_code == 409)
o12 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
pay(o12)
r = refund(o12, [{"item_id": coffee, "qty": 1}, {"item_id": coffee, "qty": 1}])
check("duplicate request lines", r.json()["amount"] == "7.35", r.json())

# ---------- report ----------
clock.set(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))
rep = c.get("/reports/daily", params={"date": "2026-12-01"}).json()
print("report:", {k: v for k, v in rep.items() if k != "by_hour"})
# orders on 2026-12-01: o, o2, o3, o4, o5, o6, o6b, o7, o8, o9, o10, o11, o12 = 13
check("report orders", rep["orders"] == 13, rep["orders"])
by = {i["item_id"]: i for i in rep["by_item"]}
# coffee qty: o 2-1-1=0 (two refunds); o2 1; o7 4-2-2=0; o8 4-2-2=0; o9 2-1=1; o10 2-1=1; o11 2-2=0; o12 2-2=0
check("report coffee qty", by[coffee]["qty"] == 3, rep["by_item"])
# coffee sales: o 7.00-7.00=0; o2 3.50; o7 14.00-14.00=0; o8 14.00-14.00=0; o9 7.00-3.50=3.50;
# o10 7.00-3.50=3.50; o11 0; o12 0 -> 10.50
check("report coffee sales", by[coffee]["sales"] == "10.50", rep["by_item"])
# sandwich: o3 3-2=1 qty, 18.00-12.00=6.00; o4 1-1=0; o6b combo adds +1 qty (no sales) -> qty 2, sales 6.00
check("report sandwich", (by[sandwich]["qty"], by[sandwich]["sales"]) == (2, "6.00"), rep["by_item"])
# tea: o5 1-1=0; o6 combo +4, refunds -4 = 0; o6b plain 1-1=0 plus combo +2 -> qty 2, sales 2.00-2.00=0.00
check("report tea", (by[tea]["qty"], by[tea]["sales"]) == (2, "0.00"), rep["by_item"])
# combo: o6 2-1-1=0; o6b 1 (only plain tea refunded) -> qty 1, sales 7.00
check("report combo", rep["by_combo"] == [{"combo_id": combo_id, "name": "Tea + Sandwich", "qty": 1, "sales": "7.00"}], rep["by_combo"])
# sales: order totals minus refunds
# o 7.35-3.67-3.68=0; o2 3.68; o3 18.90-12.60=6.30; o4 6.30-6.30=0; o5 2.10-2.10=0; o6 14.70-7.35-7.35=0;
# o6b 9.45-2.10=7.35; o7 13.23-5.88-7.35=0; o8 9.45-7.35-2.10=0; o9 5.25-3.67=1.58; o10 3.68-0.00=3.68;
# o11 7.35-7.35=0; o12 7.35-7.35=0
parts = ["3.68", "6.30", "7.35", "1.58", "3.68"]
expected = sum(Decimal(x) for x in parts)
check("report sales", rep["sales"] == f"{expected:.2f}", (rep["sales"], expected))
check("hour 10 orders", rep["by_hour"][10]["orders"] == 13, rep["by_hour"][10])
check("hour 10 sales", rep["by_hour"][10]["sales"] == f"{expected:.2f}", rep["by_hour"][10])

# refund on a later day still reduces the original day
clock.set(datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc))  # 04:00 New York on Dec 2
o13 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
pay(o13)
rep_dec2 = c.get("/reports/daily", params={"date": "2026-12-02"}).json()
check("dec2 report", (rep_dec2["orders"], rep_dec2["sales"]) == (1, "3.68"), rep_dec2)
refund(o13, [{"item_id": coffee, "qty": 1}], "cash")
rep_dec1 = c.get("/reports/daily", params={"date": "2026-12-01"}).json()
by = {i["item_id"]: i for i in rep_dec1["by_item"]}
check("dec1 unchanged (o13 is dec2)", (by[coffee]["qty"], by[coffee]["sales"]) == (3, "10.50"), rep_dec1)
rep_dec2 = c.get("/reports/daily", params={"date": "2026-12-02"}).json()
check("dec2 refund lands on dec2", rep_dec2["orders"] == 1 and rep_dec2["sales"] == "0.00", rep_dec2)
check("dec2 hour 4", rep_dec2["by_hour"][4]["orders"] == 1 and rep_dec2["by_hour"][4]["sales"] == "0.00", rep_dec2["by_hour"][4])

# ---------- outlets ----------
outlet = c.post("/outlets", json={"name": "Airport"}).json()["id"]
ac = item("Coffee", "4.00", outlet)
ao = c.post(f"/outlets/{outlet}/orders", json={"lines": [{"item_id": ac, "qty": 1}]}).json()
check("outlet order open", ao["status"] == "open" and ao["due"] == "4.20", ao)
check("cross outlet payment", c.post(f"/orders/{ao['id']}/payments", json={"method": "cash", "amount": "1.00"}).status_code == 404)
check("outlet payment", c.post(f"/outlets/{outlet}/orders/{ao['id']}/payments", json={"method": "cash", "amount": "4.20"}).status_code == 201)
check("outlet refund", c.post(f"/outlets/{outlet}/orders/{ao['id']}/refunds", json={"method": "cash", "lines": [{"item_id": ac, "qty": 1}]}).status_code == 201)
rep_air = c.get(f"/outlets/{outlet}/reports/daily", params={"date": "2026-12-02"}).json()
check("airport report", (rep_air["orders"], rep_air["sales"]) == (1, "0.00"), rep_air)
check("airport item gone", rep_air["by_item"] == [], rep_air)
rep_main = c.get("/reports/daily", params={"date": "2026-12-02"}).json()
check("main report untouched", all(i["item_id"] != ac for i in rep_main["by_item"]), rep_main)

# ---------- reopening keeps data ----------
app2 = create_app(db_path=DB, clock=clock)
c2 = TestClient(app2)
g2 = c2.get(f"/orders/{o['id']}").json()
check("reopen keeps data", (g2["paid"], g2["refunded"], len(g2["payments"]), len(g2["refunds"]))
      == ("7.35", "7.35", 2, 2), g2)

os.remove(DB)
print()
print("FAILURES:", len(fails))
for f in fails:
    print(" -", f)