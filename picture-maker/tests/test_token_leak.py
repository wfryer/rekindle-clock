"""Brief test 5: the token never appears in logs or output.

Uses a FAKE token against the FAKE Home Assistant. The log capture here does
NOT use the RedactFilter safety net, so a pass means the code never logs the
token at all, not just that the filter hid it.
"""
import logging
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

import yaml

from app import config
from app.ha import HomeAssistant
from app.server import App, RedactFilter, make_server
from tests.fake_ha import FakeHA, config_dict, normal_entities

SECRET = "tok-SECRET-must-never-appear-7f3a9c2e"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.read()
    except Exception as e:
        return repr(e).encode()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TokenNeverLeaks(unittest.TestCase):
    def setUp(self):
        self.cap = Capture()
        root = logging.getLogger()
        root.addHandler(self.cap)
        self.old_level = root.level
        root.setLevel(logging.DEBUG)

    def tearDown(self):
        logging.getLogger().removeHandler(self.cap)
        logging.getLogger().setLevel(self.old_level)

    def scenario(self, setup, timeout=5):
        fake = FakeHA(SECRET)
        normal_entities(fake)
        cfg = config.parse(config_dict(request_timeout_seconds=timeout, cache_seconds=0))
        ha = HomeAssistant(cfg, fake.url, SECRET)
        setup(fake)
        srv = make_server(App(cfg, ha), "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        out = [fetch(base + p) for p in ("/kindle.png", "/health", "/seconds-to-next-minute", "/nope")]
        out += [repr(ha).encode(), str(ha.__dict__.get("last_problem")).encode(), ha.health_line().encode()]
        srv.shutdown(); srv.server_close()
        try:
            fake.close()
        except Exception:
            pass
        return out

    def test_in_process_all_failure_modes(self):
        def wrong_token(f): f.token = "a-different-token"
        def server_error(f): f.mode = "500"
        def bad_json(f): f.mode = "badjson"
        def slow(f): f.delay = 1.0
        def gone(f): f.close()
        cases = [("normal", lambda f: None, 5), ("401", wrong_token, 5), ("500", server_error, 5),
                 ("bad json", bad_json, 5), ("timeout", slow, 0.3), ("unreachable", gone, 5)]
        for name, setup, timeout in cases:
            outputs = self.scenario(setup, timeout)
            for blob in outputs:
                self.assertNotIn(SECRET.encode(), blob, f"token in output ({name})")
        logs = "\n".join(self.cap.lines)
        self.assertTrue(self.cap.lines, "expected some log lines")
        self.assertNotIn(SECRET, logs)
        self.assertNotIn(SECRET[:12], logs, "even part of the token must not appear")

    def test_real_program_output(self):
        """Run python -m app.server as its own process and scan everything it prints."""
        fake = FakeHA(SECRET)
        normal_entities(fake)
        port = free_port()
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.yaml")
            d = config_dict(port=port)
            with open(cfg_path, "w") as f:
                f.write(yaml.safe_dump(d))
            env = dict(os.environ, HA_URL=fake.url, HA_TOKEN=SECRET, CONFIG_PATH=cfg_path,
                       BIND_HOST="127.0.0.1")
            proc = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=HERE, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            try:
                base = f"http://127.0.0.1:{port}"
                for _ in range(50):
                    try:
                        urllib.request.urlopen(base + "/seconds-to-next-minute", timeout=1)
                        break
                    except Exception:
                        time.sleep(0.1)
                bodies = [fetch(base + p) for p in ("/kindle.png", "/health", "/nope")]
                fake.mode = "500"
                time.sleep(0.1)
                bodies.append(fetch(base + "/health"))
            finally:
                proc.terminate()
                printed, _ = proc.communicate(timeout=10)
                fake.close()
        self.assertIn(b"listening on port", printed)
        self.assertIn(b'"GET /kindle.png HTTP/1.1" 200', printed)
        self.assertNotIn(SECRET.encode(), printed)
        for b in bodies:
            self.assertNotIn(SECRET.encode(), b)

    def test_safety_net_filter_redacts(self):
        rec = logging.LogRecord("x", logging.INFO, __file__, 1, "oops %s", (SECRET,), None)
        RedactFilter(SECRET).filter(rec)
        self.assertNotIn(SECRET, rec.getMessage())
        self.assertIn("<redacted>", rec.getMessage())


if __name__ == "__main__":
    unittest.main()
