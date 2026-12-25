def _item(client, name, price):
    return client.post("/menu/items", json={"name": name, "price": price}).json()["id"]


def test_simple_bill(client):
    coffee, sandwich = _item(client, "Coffee", "3.50"), _item(client, "Sandwich", "6.00")
    r = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}, {"item_id": sandwich, "qty": 1}]})
    assert r.status_code == 201
    o = r.json()
    assert (o["subtotal"], o["tax"], o["total"]) == ("13.00", "0.65", "13.65")
    assert client.get(f"/orders/{o['id']}").json()["total"] == "13.65"


def test_empty_order_rejected(client):
    assert client.post("/orders", json={"lines": []}).status_code == 422
