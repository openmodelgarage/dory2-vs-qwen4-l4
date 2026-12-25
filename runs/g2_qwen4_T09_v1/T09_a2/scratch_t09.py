import sys
from datetime import datetime, timezone

sys.path.insert(0, "/workspace")

from fastapi.testclient import TestClient
from cafe.clock import FixedClock
from cafe.main import create_app

clock = FixedClock(datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))
app = create_app(db_path="/tmp/opencode/scratch.db", clock=clock)
c = TestClient(app)


def item(name, price):
    return c.post("/menu/items", json={"name": name, "price": price}).json()["id"]


def pay(o, amount, method="card"):
    return c.post(f"/orders/{o['id']}/payments", json={"method": method, "amount": amount})


def full(o):
    r = pay(o, o["total"])
    assert r.status_code == 201, r.text
    return r.json()


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label, extra if not cond else "")


# --- payments -------------------------------------------------------------
coffee = item("Coffee", "3.50")
o = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
check("new order open", (o["paid"], o["due"], o["status"], o["payments"], o["refunds"], o["refunded"])
      == ("0.00", "7.35", "open", [], [], "0.00"), o)
check("bad method 422", c.post(f"/orders/{o['id']}/payments", json={"method": "bitcoin", "amount": "1.00"}).status_code == 422)
check("zero 422", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "0"}).status_code == 422)
check("negative 422", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "-1.00"}).status_code == 422)
check("garbage 422", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "abc"}).status_code == 422)
check("unknown order 404", c.post("/orders/999/payments", json={"method": "cash", "amount": "1.00"}).status_code == 404)
check("over due 409", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "7.36"}).status_code == 409)
p = pay(o, "5.00")
check("payment 201", p.status_code == 201 and set(p.json()) == {"id", "order_id", "method", "amount"}, p.text)
check("payment fields", p.json() == {"id": 1, "order_id": o["id"], "method": "card", "amount": "5.00"}, p.json())
g = c.get(f"/orders/{o['id']}").json()
check("half paid", (g["paid"], g["due"], g["status"]) == ("5.00", "2.35", "open"), g)
check("exact rest", pay(o, "2.35", "cash").status_code == 201)
g = c.get(f"/orders/{o['id']}").json()
check("paid up", (g["paid"], g["due"], g["status"]) == ("7.35", "0.00", "paid"), g)
check("paid again 409", c.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "0.01"}).status_code == 409)
check("payments list", len(g["payments"]) == 2 and [x["method"] for x in g["payments"]] == ["card", "cash"], g["payments"])

# --- refunds: basics ------------------------------------------------------
r = c.post(f"/orders/{o['id']}/refunds", json={"method": "card", "lines": [{"item_id": coffee, "qty": 1}]})
check("refund 201", r.status_code == 201, r.text)
check("refund amount 3.67", r.json()["amount"] == "3.67", r.json())
check("refund keys", set(r.json()) == {"id", "order_id", "amount", "lines", "method"}, r.json())
check("refund method", r.json()["method"] == "card")
g = c.get(f"/orders/{o['id']}").json()
check("order refunded", (g["refunded"], g["paid"], g["due"], g["status"]) == ("3.67", "7.35", "0.00", "paid"), g)
check("order refunds list", len(g["refunds"]) == 1 and g["refunds"][0]["lines"] == [{"item_id": coffee, "combo_id": None, "qty": 1}], g["refunds"])
check("refund bad method 422", c.post(f"/orders/{o['id']}/refunds", json={"method": "nope", "lines": [{"item_id": coffee, "qty": 1}]}).status_code == 422)
check("refund no lines 422", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": []}).status_code == 422)
check("refund item not on order 422", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": 999, "qty": 1}]}).status_code == 422)
check("refund both ids 422", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "combo_id": 1, "qty": 1}]}).status_code == 422)
check("refund neither id 422", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"qty": 1}]}).status_code == 422)
check("refund qty 0 422", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 0}]}).status_code == 422)
check("refund unknown order 404", c.post("/orders/999/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).status_code == 404)
check("over-return 409", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 5}]}).status_code == 409)
check("return rest ok", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).status_code == 201)
g = c.get(f"/orders/{o['id']}").json()
check("both back", g["refunded"] == "7.35" and len(g["refunds"]) == 2, g)
check("nothing left to return 409", c.post(f"/orders/{o['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).status_code == 409)

# --- refund needs a fully paid order --------------------------------------
o2 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
check("unpaid refund 409", c.post(f"/orders/{o2['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).status_code == 409)
pay(o2, "1.00")
check("partly paid refund 409", c.post(f"/orders/{o2['id']}/refunds", json={"method": "cash", "lines": [{"item_id": coffee, "qty": 1}]}).status_code == 409)

# --- stock ----------------------------------------------------------------
sandwich = item("Sandwich", "6.00")
c.put(f"/menu/items/{sandwich}/stock", json={"qty": 10})
o3 = c.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 3}]}).json()
full(o3)
check("stock taken", c.get(f"/menu/items/{sandwich}").json()["stock"] == 7)
c.post(f"/orders/{o3['id']}/refunds", json={"method": "card", "lines": [{"item_id": sandwich, "qty": 2}]})
check("stock restored", c.get(f"/menu/items/{sandwich}").json()["stock"] == 9, c.get(f"/menu/items/{sandwich}").json())
o4 = c.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 1}]}).json()
full(o4)
c.post(f"/orders/{o4['id']}/refunds", json={"method": "card", "lines": [{"item_id": sandwich, "qty": 1}]})
check("stock full", c.get(f"/menu/items/{sandwich}").json()["stock"] == 10)

# --- combos ---------------------------------------------------------------
tea = item("Tea", "2.00")
c.post("/combos", json={"name": "Tea + Sandwich", "price": "7.00", "items": [{"item_id": tea, "qty": 1}, {"item_id": sandwich, "qty": 1}]})
combo_id = c.get("/combos").json()[0]["id"]
c.put(f"/menu/items/{tea}/stock", json={"qty": 5})
c.put(f"/menu/items/{sandwich}/stock", json={"qty": 5})
o5 = c.post("/orders", json={"lines": [{"combo_id": combo_id, "qty": 2}]}).json()
check("combo order total", o5["total"] == "14.70", o5)
full(o5)
c.post(f"/orders/{o5['id']}/refunds", json={"method": "cash", "lines": [{"combo_id": combo_id, "qty": 1}]})
check("combo stock back", (c.get(f"/menu/items/{tea}").json()["stock"], c.get(f"/menu/items/{sandwich}").json()["stock"]) == (5, 4))
check("combo item refund 422", c.post(f"/orders/{o5['id']}/refunds", json={"method": "cash", "lines": [{"item_id": tea, "qty": 1}]}).status_code == 422)
r = c.post(f"/orders/{o5['id']}/refunds", json={"method": "cash", "lines": [{"combo_id": combo_id, "qty": 1}]}).json()
check("combo refund keeps one", r["amount"] == "7.35", r)   # 14.70 - 7.35 kept combo
g = c.get(f"/orders/{o5['id']}").json()
check("combo refunded", g["refunded"] == "7.35", g)

# --- coupons --------------------------------------------------------------
c.post("/coupons", json={"code": "MIN10", "kind": "percent", "value": "10", "min_order": "10.00"})
o6 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 4}], "coupon": "MIN10"}).json()
check("coupon order", (o6["subtotal"], o6["discount"], o6["total"]) == ("14.00", "1.40", "13.86"), o6)
full(o6)
r = c.post(f"/orders/{o6['id']}/refunds", json={"method": "card", "lines": [{"item_id": coffee, "qty": 2}]})
# kept 2 coffees = 7.00, below min_order -> no coupon: 7.00 + 0.35 = 7.35; refund 13.86 - 7.35 = 6.51
check("coupon dropped below min", r.json()["amount"] == "6.51", r.json())

c.post("/coupons", json={"code": "FLAT5", "kind": "flat", "value": "5.00"})
o7 = c.post("/orders", json={"lines": [{"item_id": coffee, "qty": 4}], "coupon": "FLAT5"}).json()
check("flat order", (o7["subtotal"], o7["discount"], o7["total"]) == ("14.00", "5.00", "9.45"), o7)
full(o7)
r = c.post(f"/orders/{o7['id']}/refunds", json={"method": "card", "lines": [{"item_id": coffee, "qty": 2}]})
# kept 7.00, flat coupon still applies -> 7.00 - 5.00 = 2.00 + 0.10 = 2.10; refund 9.45 - 2.10 = 7.35
check("flat coupon not split", r.json()["amount"] == "7.35", r.json())
r2 = c.post(f"/orders/{o7['id']}/refunds", json={"method": "card", "lines": [{"item_id": coffee, "qty": 2}]})
check("second refund", r2.json()["amount"] == "2.10", r2.json())

# --- report ---------------------------------------------------------------
rep = c.get("/reports/daily", params={"date": "2026-12-01"}).json()
print("report:", {k: v for k, v in rep.items() if k != "by_hour"})
print("hour 10:", rep["by_hour"][10])
check("report coffee qty", [i for i in rep["by_item"] if i["item_id"] == coffee][0]["qty"] == 2, rep["by_item"])
check("report combo qty", rep["by_combo"] == [{"combo_id": combo_id, "name": "Tea + Sandwich", "qty": 1, "sales": "7.00"}], rep["by_combo"])
check("report orders still counted", rep["orders"] == 5, rep["orders"])

# --- outlets --------------------------------------------------------------
outlet = c.post("/outlets", json={"name": "Airport"}).json()["id"]
ac = c.post(f"/outlets/{outlet}/menu/items", json={"name": "Coffee", "price": "4.00"}).json()["id"]
ao = c.post(f"/outlets/{outlet}/orders", json={"lines": [{"item_id": ac, "qty": 1}]}).json()
check("outlet order open", ao["status"] == "open" and ao["due"] == "4.20", ao)
check("outlet payment", c.post(f"/outlets/{outlet}/orders/{ao['id']}/payments", json={"method": "cash", "amount": "4.20"}).status_code == 201)
check("outlet refund", c.post(f"/outlets/{outlet}/orders/{ao['id']}/refunds", json={"method": "cash", "lines": [{"item_id": ac, "qty": 1}]}).status_code == 201)
check("other outlet order 404", c.post(f"/orders/{ao['id']}/payments", json={"method": "cash", "amount": "1.00"}).status_code == 404)
rep2 = c.get("/reports/daily", params={"date": "2026-12-01"}).json()
check("outlet report empty", rep2["orders"] == 0 and rep2["sales"] == "0.00", rep2)

# --- reopening an existing database keeps its data -----------------------
app2 = create_app(db_path="/tmp/opencode/scratch.db", clock=clock)
c2 = TestClient(app2)
g2 = c2.get(f"/orders/{o['id']}").json()
check("reopen keeps data", (g2["paid"], g2["refunded"], len(g2["payments"])) == ("7.35", "7.35", 2), g2)
check("reopen refund list", len(g2["refunds"]) == 2, g2)
