from datetime import datetime

import pytest

from dunkelflaute.calendar_map import HOURS_PER_YEAR, hour_of_year


def test_first_and_last_hour():
    assert hour_of_year(datetime(1990, 1, 1, 0)) == 0
    assert hour_of_year(datetime(1990, 12, 31, 23)) == HOURS_PER_YEAR - 1


def test_leap_year_aligns_with_normal_year_after_february():
    assert hour_of_year(datetime(2000, 3, 1, 5)) == hour_of_year(datetime(2001, 3, 1, 5))
    assert hour_of_year(datetime(2024, 12, 31, 23)) == HOURS_PER_YEAR - 1


def test_leap_day_rejected():
    with pytest.raises(ValueError):
        hour_of_year(datetime(2024, 2, 29, 12))
