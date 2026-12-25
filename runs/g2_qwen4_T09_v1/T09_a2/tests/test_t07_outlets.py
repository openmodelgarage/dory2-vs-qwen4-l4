def test_second_outlet_has_its_own_menu(client):
    client.post("/menu/items", json={"name": "Coffee", "price": "3.50"})
    airport = client.post("/outlets", json={"name": "Airport"}).json()["id"]
    r = client.post(f"/outlets/{airport}/menu/items", json={"name": "Coffee", "price": "4.00"})
    assert r.status_code == 201
    assert [i["price"] for i in client.get(f"/outlets/{airport}/menu/items").json()] == ["4.00"]
    assert [i["price"] for i in client.get("/menu/items").json()] == ["3.50"]


def test_main_outlet_exists(client):
    assert {"id": 1, "name": "Main"} in client.get("/outlets").json()
