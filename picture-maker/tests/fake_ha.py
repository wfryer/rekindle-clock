"""A fake Home Assistant for tests. Never talks to the real one."""
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


class FakeHA:
    def __init__(self, token: str):
        self.token = token
        self.entities = {}
        self.mode = "ok"        # ok | 500 | badjson
        self.delay = 0.0
        self.requests = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                fake.requests.append(self.path)
                if fake.delay:
                    time.sleep(fake.delay)
                if fake.mode == "500":
                    return self._send(500, b'{"message": "boom"}')
                if self.headers.get("Authorization") != f"Bearer {fake.token}":
                    return self._send(401, b"401: Unauthorized")
                if fake.mode == "badjson":
                    return self._send(200, b"this is not json")
                prefix = "/api/states/"
                if self.path.startswith(prefix):
                    eid = self.path[len(prefix):]
                    if eid in fake.entities:
                        return self._send(200, json.dumps(fake.entities[eid]).encode())
                    return self._send(404, b'{"message": "Entity not found."}')
                return self._send(404, b"not found")

            def _send(self, code, body):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def set(self, entity_id, state, attributes=None, updated=None, reported=None):
        now = time.time()
        obj = {"entity_id": entity_id, "state": state, "attributes": attributes or {},
               "last_updated": iso(updated if updated is not None else now)}
        if reported is not None:
            obj["last_reported"] = iso(reported)
        self.entities[entity_id] = obj

    def close(self):
        self.server.shutdown()
        self.server.server_close()


SUN = "sensor.lumi_weather_sensor_temperature"
OUT = "weather.outside_home"


def config_dict(**over):
    d = {
        "port": 8099, "time_zone": "America/New_York",
        "cache_seconds": 20, "request_timeout_seconds": 5,
        "readings": {
            "sunroom": {"entity_id": SUN, "source": "state", "max_age_minutes": 60},
            "outside": {"entity_id": OUT, "source": "attribute", "attribute": "temperature",
                        "unit_attribute": "temperature_unit", "max_age_minutes": 180},
        },
    }
    d.update(over)
    return d


def normal_entities(fake, now=None):
    now = now or time.time()
    fake.set(SUN, "66.272", {"unit_of_measurement": "°F", "device_class": "temperature"},
             updated=now - 60, reported=now - 30)
    fake.set(OUT, "cloudy", {"temperature": 47, "temperature_unit": "°F"}, updated=now - 600)
