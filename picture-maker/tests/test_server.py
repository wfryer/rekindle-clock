"""Brief test 4: endpoints. Runs against the FAKE Home Assistant only."""
import io
import random
import threading
import time
import unittest
import urllib.error
import urllib.request

from PIL import Image

from app import config
from app.ha import HomeAssistant
from app.server import App, make_server, seconds_to_next_minute
from tests.fake_ha import FakeHA, config_dict, normal_entities
from tests.test_draw import ihdr

TOKEN = "fake-test-token-0123456789"


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, r.headers.get("Content-Type"), r.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.headers.get("Content-Type"), e.read()


class Endpoints(unittest.TestCase):
    def setUp(self):
        self.fake = FakeHA(TOKEN)
        normal_entities(self.fake)
        cfg = config.parse(config_dict())
        self.app = App(cfg, HomeAssistant(cfg, self.fake.url, TOKEN))
        self.srv = make_server(self.app, "127.0.0.1", 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.fake.close()

    def test_kindle_png(self):
        code, ctype, body = get(self.base + "/kindle.png")
        self.assertEqual((code, ctype), (200, "image/png"))
        self.assertEqual(ihdr(body), (758, 1024, 8, 0, 0))
        self.assertEqual(Image.open(io.BytesIO(body)).mode, "L")

    def test_health_when_answering(self):
        code, ctype, body = get(self.base + "/health")
        self.assertEqual(code, 200)
        self.assertTrue(ctype.startswith("text/plain"))
        self.assertEqual(body.decode(), "ok\nhome_assistant: answered\n")

    def test_health_when_home_assistant_down(self):
        self.fake.close()
        code, _, body = get(self.base + "/health")
        self.assertEqual(code, 200)
        text = body.decode()
        self.assertTrue(text.startswith("ok\n"))
        self.assertIn("home_assistant: not answering", text)
        # The picture still draws (with n/a) when Home Assistant is down.
        self.assertEqual(get(self.base + "/kindle.png")[0], 200)
        self.fake = FakeHA(TOKEN)

    def test_seconds_endpoint(self):
        for _ in range(5):
            code, ctype, body = get(self.base + "/seconds-to-next-minute")
            self.assertEqual(code, 200)
            self.assertTrue(ctype.startswith("text/plain"))
            n = int(body.decode().strip())
            self.assertTrue(3 <= n <= 62, n)

    def test_unknown_path(self):
        self.assertEqual(get(self.base + "/nope")[0], 404)


class SecondsMath(unittest.TestCase):
    def test_edges(self):
        base = 1_765_000_000 // 60 * 60          # exactly on a minute
        self.assertEqual(seconds_to_next_minute(base), 62)
        self.assertEqual(seconds_to_next_minute(base + 0.0001), 62)
        self.assertEqual(seconds_to_next_minute(base + 58), 4)
        self.assertEqual(seconds_to_next_minute(base + 59.999), 3)
        self.assertEqual(seconds_to_next_minute(base + 30.5), 32)

    def test_always_between_3_and_62(self):
        rnd = random.Random(1)
        base = time.time()
        for _ in range(100_000):
            n = seconds_to_next_minute(base + rnd.uniform(0, 86_400))
            self.assertTrue(3 <= n <= 62, n)
            self.assertIsInstance(n, int)


if __name__ == "__main__":
    unittest.main()
