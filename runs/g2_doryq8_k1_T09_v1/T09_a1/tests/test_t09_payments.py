def _paid_order(client):
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()   # 7.35
    return coffee, o


def test_split_payment(client):
    _, o = _paid_order(client)
    assert client.post(f"/orders/{o['id']}/payments", json={"method": "card", "amount": "5.00"}).status_code == 201
    assert client.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "2.35"}).status_code == 201
    got = client.get(f"/orders/{o['id']}").json()
    assert (got["paid"], got["due"], got["status"]) == ("7.35", "0.00", "paid")


def test_refund_one_coffee(client):
    coffee, o = _paid_order(client)
    client.post(f"/orders/{o['id']}/payments", json={"method": "card", "amount": "7.35"})
    r = client.post(f"/orders/{o['id']}/refunds", json={"method": "card", "lines": [{"item_id": coffee, "qty": 1}]})
    assert r.status_code == 201 and r.json()["amount"] == "3.67"   # paid 7.35, keeps one coffee = 3.68
