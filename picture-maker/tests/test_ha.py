"""Brief test 2 (Home Assistant part). Runs against the FAKE Home Assistant only."""
import time
import unittest

from app import config
from app.ha import HomeAssistant
from tests.fake_ha import FakeHA, OUT, SUN, config_dict, normal_entities

TOKEN = "fake-test-token-0123456789"


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


class HATest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeHA(TOKEN)
        self.clock = Clock()
        self.cfg = config.parse(config_dict())
        self.ha = HomeAssistant(self.cfg, self.fake.url, TOKEN, now=self.clock)

    def tearDown(self):
        self.fake.close()

    def shown(self):
        self.ha.refresh()
        return {k: (None if v is None else round(float(v), 3)) for k, v in self.ha.values().items()}

    def later(self, seconds):
        self.clock.t += seconds


class StateVersusAttribute(HATest):
    def test_sunroom_state_and_outside_attribute(self):
        normal_entities(self.fake, self.clock.t)
        self.assertEqual(self.shown(), {"sunroom": 66.272, "outside": 47.0})
        self.assertTrue(self.ha.answered)

    def test_outside_state_is_a_word_so_attribute_is_used(self):
        normal_entities(self.fake, self.clock.t)
        self.assertEqual(self.fake.entities[OUT]["state"], "cloudy")
        self.assertEqual(self.shown()["outside"], 47.0)

    def test_switching_outside_to_a_sensor_needs_config_only(self):
        d = config_dict()
        d["readings"]["outside"] = {"entity_id": "sensor.porch_temperature",
                                    "source": "state", "max_age_minutes": 180}
        ha = HomeAssistant(config.parse(d), self.fake.url, TOKEN, now=self.clock)
        normal_entities(self.fake, self.clock.t)
        self.fake.set("sensor.porch_temperature", "39.6", {"unit_of_measurement": "°F"})
        ha.refresh()
        self.assertEqual(float(ha.values()["outside"]), 39.6)


class Celsius(HATest):
    def test_celsius_state_and_attribute_converted(self):
        self.fake.set(SUN, "20", {"unit_of_measurement": "°C"})
        self.fake.set(OUT, "sunny", {"temperature": -40, "temperature_unit": "°C"})
        self.assertEqual(self.shown(), {"sunroom": 68.0, "outside": -40.0})


class Unavailable(HATest):
    def test_unavailable_unknown_missing(self):
        for state in ("unavailable", "unknown"):
            self.fake.set(SUN, state, {"unit_of_measurement": "°F"})
            self.fake.set(OUT, state, {"temperature": 47, "temperature_unit": "°F"})
            self.later(21)
            self.assertEqual(self.shown(), {"sunroom": None, "outside": None}, state)

    def test_entity_missing_404(self):
        self.fake.set(OUT, "cloudy", {"temperature": 47, "temperature_unit": "°F"})
        self.assertEqual(self.shown()["sunroom"], None)       # SUN not defined: 404
        self.assertTrue(self.ha.answered)

    def test_attribute_missing(self):
        normal_entities(self.fake, self.clock.t)
        self.fake.set(OUT, "cloudy", {"temperature_unit": "°F"})
        self.assertEqual(self.shown()["outside"], None)

    def test_unavailable_after_good_clears_at_once(self):
        normal_entities(self.fake, self.clock.t)
        self.assertEqual(self.shown()["sunroom"], 66.272)
        self.fake.set(SUN, "unavailable", {})
        self.later(21)
        self.assertEqual(self.shown()["sunroom"], None)


class Freshness(HATest):
    def test_sunroom_60_minute_limit(self):
        normal_entities(self.fake, self.clock.t)
        self.fake.set(SUN, "66", {"unit_of_measurement": "°F"}, updated=self.clock.t - 59 * 60)
        self.assertEqual(self.shown()["sunroom"], 66.0)
        self.fake.set(SUN, "66", {"unit_of_measurement": "°F"}, updated=self.clock.t - 61 * 60)
        self.later(21)
        self.assertEqual(self.shown()["sunroom"], None)

    def test_outside_3_hour_limit(self):
        normal_entities(self.fake, self.clock.t)
        self.fake.set(OUT, "cloudy", {"temperature": 47, "temperature_unit": "°F"},
                      updated=self.clock.t - (3 * 60 - 1) * 60)
        self.assertEqual(self.shown()["outside"], 47.0)
        self.fake.set(OUT, "cloudy", {"temperature": 47, "temperature_unit": "°F"},
                      updated=self.clock.t - (3 * 60 + 1) * 60)
        self.later(21)
        self.assertEqual(self.shown()["outside"], None)

    def test_last_reported_counts_as_fresh(self):
        # Value unchanged for 2 hours (last_updated old) but reported 1 minute ago.
        self.fake.set(SUN, "66", {"unit_of_measurement": "°F"},
                      updated=self.clock.t - 7200, reported=self.clock.t - 60)
        self.assertEqual(self.shown()["sunroom"], 66.0)

    def test_thresholds_come_from_config(self):
        d = config_dict()
        d["readings"]["sunroom"]["max_age_minutes"] = 5
        ha = HomeAssistant(config.parse(d), self.fake.url, TOKEN, now=self.clock)
        self.fake.set(SUN, "66", {"unit_of_measurement": "°F"}, updated=self.clock.t - 6 * 60)
        ha.refresh()
        self.assertIsNone(ha.values()["sunroom"])


class Caching(HATest):
    def test_asks_at_most_every_20_seconds(self):
        normal_entities(self.fake, self.clock.t)
        self.shown()
        self.assertEqual(len(self.fake.requests), 2)            # one per entity
        for _ in range(5):
            self.later(3)                                       # 15 s in total
            self.shown()
        self.assertEqual(len(self.fake.requests), 2)
        self.later(6)                                           # now 21 s
        self.shown()
        self.assertEqual(len(self.fake.requests), 4)


class Outages(HATest):
    def test_unreachable_keeps_last_good_then_goes_stale(self):
        normal_entities(self.fake, self.clock.t)
        self.assertEqual(self.shown(), {"sunroom": 66.272, "outside": 47.0})
        self.fake.close()                                       # Home Assistant gone
        self.later(21)
        self.assertEqual(self.shown(), {"sunroom": 66.272, "outside": 47.0})
        self.assertFalse(self.ha.answered)
        self.later(61 * 60)                                     # sunroom now stale
        self.assertEqual(self.shown(), {"sunroom": None, "outside": 47.0})
        self.later(3 * 3600)                                    # outside stale too
        self.assertEqual(self.shown(), {"sunroom": None, "outside": None})
        self.fake = FakeHA(TOKEN)                               # for tearDown

    def test_server_error_keeps_last_good(self):
        normal_entities(self.fake, self.clock.t)
        self.shown()
        self.fake.mode = "500"
        self.later(21)
        self.assertEqual(self.shown()["sunroom"], 66.272)
        self.assertFalse(self.ha.answered)
        self.assertIn("HTTP 500", self.ha.health_line())

    def test_bad_json_keeps_last_good(self):
        normal_entities(self.fake, self.clock.t)
        self.shown()
        self.fake.mode = "badjson"
        self.later(21)
        self.assertEqual(self.shown()["outside"], 47.0)
        self.assertFalse(self.ha.answered)

    def test_wrong_token(self):
        normal_entities(self.fake, self.clock.t)
        ha = HomeAssistant(self.cfg, self.fake.url, "some-other-token-xyz", now=self.clock)
        ha.refresh()
        self.assertEqual(ha.values(), {"sunroom": None, "outside": None})
        self.assertIn("HTTP 401", ha.health_line())

    def test_timeout(self):
        d = config_dict(request_timeout_seconds=0.5)
        ha = HomeAssistant(config.parse(d), self.fake.url, TOKEN, now=self.clock)
        normal_entities(self.fake, self.clock.t)
        self.fake.delay = 1.5
        start = time.monotonic()
        ha.refresh()
        took = time.monotonic() - start
        self.assertLess(took, 1.4)                              # 2 requests x 0.5 s
        self.assertEqual(ha.values(), {"sunroom": None, "outside": None})
        self.assertIn("timed out", ha.health_line())

    def test_default_timeout_is_5_seconds(self):
        self.assertEqual(self.cfg.request_timeout_seconds, 5)
        self.assertEqual(self.cfg.cache_seconds, 20)

    def test_restart_shows_na_until_first_success(self):
        normal_entities(self.fake, self.clock.t)
        self.shown()
        self.fake.close()
        fresh = HomeAssistant(self.cfg, self.fake.url, TOKEN, now=self.clock)  # "restart"
        fresh.refresh()
        self.assertEqual(fresh.values(), {"sunroom": None, "outside": None})
        self.fake = FakeHA(TOKEN)

    def test_placeholder_token_never_sent(self):
        ha = HomeAssistant(self.cfg, self.fake.url, "PASTE_TOKEN_HERE", now=self.clock)
        ha.refresh()
        self.assertEqual(self.fake.requests, [])
        self.assertIn("placeholder", ha.health_line())


class ConfigChecks(unittest.TestCase):
    def test_example_file_loads(self):
        import os
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg = config.load(os.path.join(here, "config.example.yaml"))
        self.assertEqual(cfg.port, 8099)
        self.assertEqual(cfg.sunroom.source, "state")
        self.assertEqual((cfg.outside.source, cfg.outside.attribute), ("attribute", "temperature"))
        self.assertEqual((cfg.sunroom.max_age_minutes, cfg.outside.max_age_minutes), (180, 180))

    def test_bad_configs_rejected(self):
        bad = []
        d = config_dict(); d["readings"]["outside"].pop("attribute"); bad.append(d)
        d = config_dict(); d["readings"]["sunroom"]["source"] = "magic"; bad.append(d)
        d = config_dict(); d["readings"]["sunroom"]["max_age_minutes"] = 0; bad.append(d)
        d = config_dict(time_zone="America/Nowhere"); bad.append(d)
        for d in bad:
            with self.assertRaises(Exception):
                config.parse(d)


if __name__ == "__main__":
    unittest.main()
