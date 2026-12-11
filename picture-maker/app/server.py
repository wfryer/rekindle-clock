"""picture-maker web server.

GET /kindle.png              the picture, drawn with the server clock right now
GET /health                  "ok" plus whether Home Assistant answered
GET /seconds-to-next-minute  whole seconds until the next minute, plus 2
"""
import logging
import math
import os
import sys
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import config as config_mod
from . import draw
from .fmt import format_date, format_temp, format_time
from .ha import HomeAssistant

log = logging.getLogger("picture-maker")


class RedactFilter(logging.Filter):
    """Safety net: if the token ever reaches a log line, replace it."""

    def __init__(self, secret: str):
        super().__init__()
        self.secret = secret

    def filter(self, record):
        if self.secret and len(self.secret) >= 8:
            msg = record.getMessage()
            if self.secret in msg:
                record.msg = msg.replace(self.secret, "<redacted>")
                record.args = ()
        return True


def seconds_to_next_minute(t: float) -> int:
    """Seconds until the next minute starts, rounded up, plus 2 (so 3..62)."""
    return math.ceil(60 - (t % 60)) + 2


class App:
    def __init__(self, cfg, ha: HomeAssistant, now=time.time):
        self.cfg = cfg
        self.ha = ha
        self.now = now
        self.tz = ZoneInfo(cfg.time_zone)

    def picture(self) -> bytes:
        self.ha.refresh()
        vals = self.ha.values()
        dt = datetime.fromtimestamp(self.now(), self.tz)
        time_txt, ampm = format_time(dt)
        img, _ = draw.render(time_txt, ampm, format_date(dt),
                             format_temp(vals["sunroom"]), format_temp(vals["outside"]))
        return draw.to_png(img)

    def health(self) -> str:
        self.ha.refresh()
        return f"ok\n{self.ha.health_line()}\n"


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "picture-maker"
        sys_version = ""

        def _send(self, code, body: bytes, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            try:
                if path == "/kindle.png":
                    self._send(200, app.picture(), "image/png")
                elif path == "/health":
                    self._send(200, app.health().encode(), "text/plain; charset=utf-8")
                elif path == "/seconds-to-next-minute":
                    body = f"{seconds_to_next_minute(app.now())}\n".encode()
                    self._send(200, body, "text/plain; charset=utf-8")
                else:
                    self._send(404, b"not found\n", "text/plain; charset=utf-8")
            except Exception as e:
                log.error("error serving %s: %s", path, type(e).__name__)
                self._send(500, b"error\n", "text/plain; charset=utf-8")

        def log_message(self, fmt, *args):  # request line and status only
            log.info("request %s", fmt % args)

    return Handler


def make_server(app: App, host: str, port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    srv.daemon_threads = True
    return srv


def main():
    token = os.environ.get("HA_TOKEN", "")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactFilter(token))
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    cfg = config_mod.load(os.environ.get("CONFIG_PATH", "/config/config.yaml"))
    ha = HomeAssistant(cfg, os.environ.get("HA_URL"), token)
    host = os.environ.get("BIND_HOST", "0.0.0.0")
    srv = make_server(App(cfg, ha), host, cfg.port)
    log.info("listening on port %d, time zone %s", cfg.port, cfg.time_zone)
    srv.serve_forever()


if __name__ == "__main__":
    main()
