def test_combo_order(client):
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    sandwich = client.post("/menu/items", json={"name": "Sandwich", "price": "6.00"}).json()["id"]
    r = client.post("/combos", json={"name": "Coffee + Sandwich", "price": "8.50",
                                     "items": [{"item_id": coffee, "qty": 1}, {"item_id": sandwich, "qty": 1}]})
    assert r.status_code == 201
    o = client.post("/orders", json={"lines": [{"combo_id": r.json()["id"], "qty": 2}]}).json()
    assert (o["subtotal"], o["total"]) == ("17.00", "17.85")
