def test_add_and_list_items(client):
    r = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"})
    assert r.status_code == 201
    item = r.json()
    assert item["name"] == "Coffee" and item["price"] == "3.50" and item["available"] is True
    assert [i["name"] for i in client.get("/menu/items").json()] == ["Coffee"]


def test_change_price(client):
    item = client.post("/menu/items", json={"name": "Sandwich", "price": "6.00"}).json()
    r = client.patch(f"/menu/items/{item['id']}", json={"price": "6.50"})
    assert r.status_code == 200 and r.json()["price"] == "6.50"


def test_unknown_item(client):
    assert client.get("/menu/items/999").status_code == 404
