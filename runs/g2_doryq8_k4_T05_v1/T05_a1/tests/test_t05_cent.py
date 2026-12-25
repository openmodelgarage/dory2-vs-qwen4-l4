def test_accountants_example(client):
    # taxable 200.09 -> tax 10.0045 -> 10.00
    item = client.post("/menu/items", json={"name": "Office coffee order", "price": "200.09"}).json()["id"]
    o = client.post("/orders", json={"lines": [{"item_id": item, "qty": 1}]}).json()
    assert (o["tax"], o["total"]) == ("10.00", "210.09")


def test_small_order_still_right(client):
    item = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    assert client.post("/orders", json={"lines": [{"item_id": item, "qty": 3}]}).json()["total"] == "11.03"
