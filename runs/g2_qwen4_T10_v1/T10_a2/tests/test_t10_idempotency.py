import threading


def _coffee(client):
    return client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]


def _run_together(fn, n):
    barrier = threading.Barrier(n)
    out, lock = [], threading.Lock()

    def run(i):
        barrier.wait()
        result = fn(i)
        with lock:
            out.append(result)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def test_retry_with_same_key_pays_once(client):
    coffee = client.post("/menu/items", json={"name": "Coffee", "price": "3.50"}).json()["id"]
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
    body = {"method": "card", "amount": "7.35"}
    first = client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "abc-1"})
    again = client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "abc-1"})
    assert first.status_code == again.status_code == 201
    assert first.json()["id"] == again.json()["id"]
    assert len(client.get(f"/orders/{o['id']}").json()["payments"]) == 1


def test_same_key_with_another_body_is_conflict(client):
    coffee = _coffee(client)
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
    body = {"method": "card", "amount": "7.35"}
    assert client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "k"}).status_code == 201
    other = client.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "7.35"},
                        headers={"Idempotency-Key": "k"})
    assert other.status_code == 409
    assert len(client.get(f"/orders/{o['id']}").json()["payments"]) == 1


def test_same_key_on_another_order_is_conflict(client):
    coffee = _coffee(client)
    body = {"method": "card", "amount": "3.68"}
    o1 = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
    o2 = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
    assert client.post(f"/orders/{o1['id']}/payments", json=body, headers={"Idempotency-Key": "k"}).status_code == 201
    assert client.post(f"/orders/{o2['id']}/payments", json=body, headers={"Idempotency-Key": "k"}).status_code == 409
    assert client.get(f"/orders/{o2['id']}").json()["payments"] == []


def test_failed_request_with_a_key_is_replayed_as_it_was(client):
    coffee = _coffee(client)
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 1}]}).json()
    body = {"method": "bitcoin", "amount": "3.68"}
    first = client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "k"})
    again = client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "k"})
    assert first.status_code == again.status_code == 422
    assert client.get(f"/orders/{o['id']}").json()["payments"] == []


def test_without_header_behaves_as_before(client):
    coffee = _coffee(client)
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
    assert client.post(f"/orders/{o['id']}/payments", json={"method": "card", "amount": "5.00"}).status_code == 201
    assert client.post(f"/orders/{o['id']}/payments", json={"method": "cash", "amount": "2.35"}).status_code == 201
    got = client.get(f"/orders/{o['id']}").json()
    assert (got["paid"], got["due"], got["status"]) == ("7.35", "0.00", "paid")


def test_concurrent_retry_with_the_same_key_charges_once(client):
    coffee = _coffee(client)
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
    body = {"method": "card", "amount": "7.35"}
    responses = _run_together(
        lambda i: client.post(f"/orders/{o['id']}/payments", json=body, headers={"Idempotency-Key": "race"}), 8)
    assert [r.status_code for r in responses] == [201] * 8
    assert len({r.json()["id"] for r in responses}) == 1
    assert len(client.get(f"/orders/{o['id']}").json()["payments"]) == 1
    got = client.get(f"/orders/{o['id']}").json()
    assert (got["paid"], got["due"], got["status"]) == ("7.35", "0.00", "paid")


def test_concurrent_payments_never_overpay(client):
    coffee = _coffee(client)
    o = client.post("/orders", json={"lines": [{"item_id": coffee, "qty": 2}]}).json()
    responses = _run_together(
        lambda i: client.post(f"/orders/{o['id']}/payments", json={"method": "card", "amount": "7.35"},
                              headers={"Idempotency-Key": f"k{i}"}), 4)
    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]
    got = client.get(f"/orders/{o['id']}").json()
    assert (got["paid"], got["due"], len(got["payments"])) == ("7.35", "0.00", 1)


def test_concurrent_orders_never_sell_the_last_one_twice(client):
    sandwich = client.post("/menu/items", json={"name": "Sandwich", "price": "6.00"}).json()["id"]
    client.put(f"/menu/items/{sandwich}/stock", json={"qty": 2})
    responses = _run_together(lambda i: client.post("/orders", json={"lines": [{"item_id": sandwich, "qty": 1}]}), 6)
    assert sorted(r.status_code for r in responses) == [201, 201, 409, 409, 409, 409]
    assert client.get(f"/menu/items/{sandwich}").json()["stock"] == 0
    rep = client.get("/reports/daily", params={"date": "2026-12-01"}).json()
    assert rep["orders"] == 2 and rep["sales"] == "12.60"
    assert rep["by_item"] == [{"item_id": sandwich, "name": "Sandwich", "qty": 2, "sales": "12.00"}]
