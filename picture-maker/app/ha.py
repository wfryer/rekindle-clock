"""Read the two temperatures from Home Assistant's REST API.

Rules (from the brief):
- Ask at most once every cache_seconds (20), with a request timeout (5 s).
- Unavailable, unknown or missing -> "n/a".
- Older than max_age_minutes -> "n/a"; otherwise the last good value.
- Last good values live in memory only, so after a restart it shows "n/a"
  until the first success.
- The token is only ever put in the Authorization header. It is never
  logged or put in an error message.
"""
import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from .config import Config, ReadingConfig
from .fmt import to_fahrenheit

log = logging.getLogger("picture-maker.ha")

BAD_STATES = {"unavailable", "unknown", "none", ""}


@dataclass
class Good:
    value: Decimal      # degrees F, not yet rounded
    ha_time: float      # when Home Assistant last heard from the sensor (epoch s)


def describe_error(e: BaseException) -> str:
    """A short, token-free description of a failed request."""
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    if isinstance(e, urllib.error.URLError):
        reason = e.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return "timed out"
        return f"cannot connect ({type(reason).__name__})"
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "timed out"
    if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)):
        return "reply was not valid JSON"
    return type(e).__name__


def _ha_time(obj: dict) -> float | None:
    """Latest of last_reported and last_updated, as epoch seconds."""
    best = None
    for key in ("last_reported", "last_updated"):
        raw = obj.get(key)
        if not raw:
            continue
        try:
            t = datetime.fromisoformat(str(raw)).timestamp()
        except ValueError:
            continue
        best = t if best is None else max(best, t)
    return best


def extract(rc: ReadingConfig, obj: dict) -> tuple[Decimal | None, float | None]:
    """Pull (degrees F or None, Home Assistant time) out of one entity."""
    state = obj.get("state")
    attrs = obj.get("attributes") or {}
    if state is None or str(state).strip().lower() in BAD_STATES:
        return None, None
    if rc.source == "state":
        raw, unit = state, attrs.get("unit_of_measurement")
    else:
        raw = attrs.get(rc.attribute)
        unit = attrs.get(rc.unit_attribute, attrs.get("unit_of_measurement"))
    if isinstance(raw, str) and raw.strip().lower() in BAD_STATES:
        return None, None
    return to_fahrenheit(raw, unit), _ha_time(obj)


class HomeAssistant:
    def __init__(self, cfg: Config, url: str | None, token: str | None,
                 now=time.time):
        self.cfg = cfg
        self.url = (url or "").rstrip("/")
        self._token = token or ""
        self.now = now
        self._lock = threading.Lock()
        self._last_attempt = None
        self._good: dict[str, Good | None] = {}
        self.answered = False
        self.last_problem = "not asked yet"
        if not self.url:
            self.last_problem = "HA_URL is not set"
        elif not self._token or self._token == "PASTE_TOKEN_HERE":
            self.last_problem = "HA_TOKEN is missing or still the placeholder"

    def __repr__(self):  # never show the token, even in a debugger
        return f"<HomeAssistant url={self.url!r} token=<hidden>>"

    def _configured(self) -> bool:
        return bool(self.url) and bool(self._token) and self._token != "PASTE_TOKEN_HERE"

    def _get_entity(self, entity_id: str) -> dict | None:
        """One entity's state. None means Home Assistant says it does not exist."""
        url = f"{self.url}/api/states/{urllib.parse.quote(entity_id)}"
        req = urllib.request.Request(url, headers={
            "Authorization": "Bearer " + self._token,
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.request_timeout_seconds) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            e.close()
            if e.code == 404:
                return None
            raise

    def refresh(self) -> None:
        """Ask Home Assistant, unless we asked within the last cache_seconds."""
        with self._lock:
            now = self.now()
            if self._last_attempt is not None and now - self._last_attempt < self.cfg.cache_seconds:
                return
            self._last_attempt = now
            if not self._configured():
                self.answered = False
                log.warning("Home Assistant not asked: %s", self.last_problem)
                return
            ok = True
            for rc in (self.cfg.sunroom, self.cfg.outside):
                try:
                    obj = self._get_entity(rc.entity_id)
                except Exception as e:  # keep the last good value
                    ok = False
                    self.last_problem = f"{rc.name}: {describe_error(e)}"
                    log.warning("Home Assistant request for %s failed: %s",
                                rc.entity_id, describe_error(e))
                    continue
                if obj is None:
                    self._good[rc.name] = None
                    log.warning("%s: entity %s not found", rc.name, rc.entity_id)
                    continue
                value, ha_time = extract(rc, obj)
                if value is None:
                    self._good[rc.name] = None
                    log.info("%s: no usable value (state %r)", rc.name, obj.get("state"))
                else:
                    self._good[rc.name] = Good(value, ha_time if ha_time is not None else now)
            if ok and not self.answered:
                log.info("Home Assistant answered")
            self.answered = ok
            if ok:
                self.last_problem = ""

    def values(self) -> dict[str, Decimal | None]:
        """Current display values in degrees F, with the freshness rules applied."""
        with self._lock:
            now = self.now()
            out = {}
            for rc in (self.cfg.sunroom, self.cfg.outside):
                g = self._good.get(rc.name)
                if g is None or now - g.ha_time > rc.max_age_minutes * 60:
                    out[rc.name] = None
                else:
                    out[rc.name] = g.value
            return out

    def health_line(self) -> str:
        if self.answered:
            return "home_assistant: answered"
        return f"home_assistant: not answering ({self.last_problem or 'unknown'})"
