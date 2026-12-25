def test_report_shape(client):
    # the test clock is 2026-12-01 15:00 UTC = 10:00 in New York
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]})
    r = client.get("/reports/daily", params={"date": "2026-12-01"})
    assert r.status_code == 200
    rep = r.json()
    assert rep["orders"] == 1 and rep["sales"] == "7.35"
    assert len(rep["by_hour"]) == 24 and rep["by_hour"][10]["orders"] == 1
    assert rep["by_item"] == [{"item_id": coffee, "name": "Coffee", "qty": 2, "sales": "7.00"}]


def test_bad_date(client):
    assert client.get("/reports/daily", params={"date": "yesterday"}).status_code == 422
