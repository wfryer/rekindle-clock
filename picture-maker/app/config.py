"""Load and check config.yaml. The token is NOT in here; it comes from .env."""
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import yaml


@dataclass(frozen=True)
class ReadingConfig:
    name: str
    entity_id: str
    source: str               # "state" or "attribute"
    attribute: str | None     # used when source is "attribute"
    unit_attribute: str       # where the unit lives when source is "attribute"
    max_age_minutes: float


@dataclass(frozen=True)
class Config:
    port: int
    time_zone: str
    cache_seconds: float
    request_timeout_seconds: float
    sunroom: ReadingConfig
    outside: ReadingConfig


def _reading(name: str, raw: dict) -> ReadingConfig:
    if not isinstance(raw, dict):
        raise ValueError(f"readings.{name} must be a section")
    entity_id = raw.get("entity_id")
    if not entity_id or "." not in str(entity_id):
        raise ValueError(f"readings.{name}.entity_id must look like domain.name")
    source = raw.get("source", "state")
    if source not in ("state", "attribute"):
        raise ValueError(f'readings.{name}.source must be "state" or "attribute"')
    attribute = raw.get("attribute")
    if source == "attribute" and not attribute:
        raise ValueError(f"readings.{name}.attribute is required when source is attribute")
    max_age = raw.get("max_age_minutes")
    if not isinstance(max_age, (int, float)) or max_age <= 0:
        raise ValueError(f"readings.{name}.max_age_minutes must be a positive number")
    return ReadingConfig(
        name=name,
        entity_id=str(entity_id),
        source=source,
        attribute=str(attribute) if attribute else None,
        unit_attribute=str(raw.get("unit_attribute", "temperature_unit")),
        max_age_minutes=float(max_age),
    )


def parse(data: dict) -> Config:
    if not isinstance(data, dict):
        raise ValueError("config.yaml is empty or not a mapping")
    readings = data.get("readings") or {}
    tz = str(data.get("time_zone", "America/New_York"))
    ZoneInfo(tz)  # fails early on a misspelled zone
    cfg = Config(
        port=int(data.get("port", 8099)),
        time_zone=tz,
        cache_seconds=float(data.get("cache_seconds", 20)),
        request_timeout_seconds=float(data.get("request_timeout_seconds", 5)),
        sunroom=_reading("sunroom", readings.get("sunroom")),
        outside=_reading("outside", readings.get("outside")),
    )
    if not 1 <= cfg.port <= 65535:
        raise ValueError("port must be between 1 and 65535")
    return cfg


def load(path: str) -> Config:
    with open(path, encoding="utf-8") as f:
        return parse(yaml.safe_load(f))
