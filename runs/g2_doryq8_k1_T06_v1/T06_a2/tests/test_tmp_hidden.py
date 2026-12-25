from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient
from cafe.main import create_app
from cafe.clock import FixedClock
import json

def run(utc, name, count):
    c = create_app(db_path='/tmp/opencode/t5.db', clock=FixedClock(utc))
    with TestClient(c) as client:
        for i in range(count):
            coffee = client.post('/menu/items', json={'name': 'Coffee', 'price': '3.50'}).json()['id']
            client.post('/orders', json={'lines': [{'item_id': coffee, 'qty': 2}]})
        r = client.get('/reports/daily', params={'date': '2026-12-01'})
        data = json.loads(r.text)
        print(name, 'utc:', utc, '-> by_hour[0]:', data['by_hour'][0], '| by_hour[10]:', data['by_hour'][10])

run(datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc), 'single_midnight_ny', 1)
