"""Map every climate year onto one 8,760-hour reference calendar.

Adequacy-style analysis pairs hour h of climate year y with hour h of the reference
year's load. Leap days (29 Feb) are dropped so every year has exactly 8,760 hours.
`hour_of_year` is 0-based and identical across years for the same month/day/hour.
"""

from __future__ import annotations

from datetime import datetime

HOURS_PER_YEAR = 8760
_CUM_DAYS = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]  # non-leap


def is_leap_day(ts: datetime) -> bool:
    return ts.month == 2 and ts.day == 29


def hour_of_year(ts: datetime) -> int:
    """0..8759 on a non-leap calendar. Raises ValueError on 29 Feb."""
    if is_leap_day(ts):
        raise ValueError("29 Feb has no slot on the reference calendar; drop it first")
    return (_CUM_DAYS[ts.month - 1] + ts.day - 1) * 24 + ts.hour


# Spark SQL expression with the same logic, used in the silver/gold notebooks:
#   (dayofyear(ts) - 1 - CASE WHEN month(ts) > 2 AND is_leap THEN 1 ELSE 0 END) * 24 + hour(ts)
SPARK_HOUR_OF_YEAR = (
    "(dayofyear({c}) - 1 - CASE WHEN month({c}) > 2 AND "
    "((year({c}) % 4 = 0 AND year({c}) % 100 != 0) OR year({c}) % 400 = 0) "
    "THEN 1 ELSE 0 END) * 24 + hour({c})"
)


def spark_hour_of_year(col: str) -> str:
    return SPARK_HOUR_OF_YEAR.format(c=col)
