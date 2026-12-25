def test_retry_with_same_key_pays_once(client):
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
    body = {"method": "card", "amount": "7.35"}
    first = client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "abc-1"})
    again = client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "abc-1"})
    assert first.status_code == again.status_code == 201
    assert first.json()["id"] == again.json()["id"]
    assert len(client.get(f"/orders/{o['id']}").json()["payments"]) == 1
