def test_flat_coupon(client):
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    assert client.post("/coupons", json={"code": "COFFEE1", "kind": "flat", "value": "1.00"}).status_code == 201
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 4}], "coupon": "COFFEE1"}).json()
    assert (o["subtotal"], o["discount"], o["taxable"], o["tax"], o["total"]) == ("14.00", "1.00", "13.00", "0.65", "13.65")


def test_unknown_coupon(client):
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    r = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}], "coupon": "NOPE"})
    assert r.status_code == 409
