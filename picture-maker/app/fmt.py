"""Text formatting for the display: time, date and temperatures.

Kept separate from drawing so each rule can be tested on its own.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
            "Saturday", "Sunday"]
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

FAHRENHEIT_UNITS = {"°F", "F", "℉", "degF"}
CELSIUS_UNITS = {"°C", "C", "℃", "degC"}

NA = "n/a"


def format_time(dt: datetime) -> tuple[str, str]:
    """12 hour time with no leading zero, and AM or PM. 00:05 -> ("12:05", "AM")."""
    hour12 = dt.hour % 12 or 12
    return f"{hour12}:{dt.minute:02d}", ("AM" if dt.hour < 12 else "PM")


def format_date(dt: datetime) -> str:
    """For example "Wednesday, December 9" (no leading zero)."""
    return f"{WEEKDAYS[dt.weekday()]}, {MONTHS[dt.month]} {dt.day}"


def to_fahrenheit(value, unit) -> Decimal | None:
    """Turn a Home Assistant value and unit into degrees F.

    Returns None (shown as "n/a") when the value is not a finite number or
    the unit is neither Fahrenheit nor Celsius. A missing unit is taken as
    Fahrenheit, because this Home Assistant reports Fahrenheit.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    u = "°F" if unit in (None, "") else str(unit).strip()
    if u in CELSIUS_UNITS:
        return d * 9 / 5 + 32
    if u in FAHRENHEIT_UNITS:
        return d
    return None


def round_half_up(d: Decimal) -> int:
    """Round to a whole number, halves going up (toward plus infinity).

    66.5 -> 67, 67.5 -> 68 (not banker's rounding), -10.5 -> -10.
    The result is an int, so "-0" can never appear.
    """
    return int((d + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR))


def format_temp(d: Decimal | None) -> str:
    return NA if d is None else f"{round_half_up(d)}°F"
