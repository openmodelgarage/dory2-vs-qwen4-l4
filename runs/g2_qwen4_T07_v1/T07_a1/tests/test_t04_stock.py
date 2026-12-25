def test_order_takes_stock(client):
    sandwich = client.post("/menu/items", json={"name": "Sandwich", "price": "6.00"}).json()["id"]
    assert client.put(f"/menu/items/{sandwich}/stock", json={"qty": 4}).json()["stock"] == 4
    assert client.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 3}]}).status_code == 201
    assert client.get(f"/menu/items/{sandwich}").json()["stock"] == 1


def test_out_of_stock_refused(client):
    sandwich = client.post("/menu/items", json={"name": "Sandwich", "price": "6.00"}).json()["id"]
    client.put(f"/menu/items/{sandwich}/stock", json={"qty": 4})
    assert client.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 6}]}).status_code == 409
