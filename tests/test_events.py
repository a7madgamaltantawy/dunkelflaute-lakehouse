import pytest

from dunkelflaute.events import detect_events, find_runs, rolling_mean


def test_find_runs_respects_min_length():
    flags = [False, True, True, False, True, True, True, True, False]
    assert find_runs(flags, 3) == [(4, 4)]
    assert find_runs(flags, 2) == [(1, 2), (4, 4)]


def test_run_at_end_of_series_is_kept():
    assert find_runs([False, True, True, True], 3) == [(1, 3)]


def test_rolling_mean_warm_up_and_window():
    assert rolling_mean([2, 4, 6, 8], 2) == [2, 3, 5, 7]


def test_synthetic_60_hour_event_is_found():
    # 10 days at index 0.30, with a 60-hour lull at 0.05 starting at hour 100
    series = [0.30] * 240
    for h in range(100, 160):
        series[h] = 0.05
    zone_mean = sum(series) / len(series)
    events = detect_events(series, zone_mean, window=24, threshold_share=0.5, min_hours=48)
    assert len(events) == 1
    ev = events[0]
    # the trailing 24 h mean drops below the threshold some hours after the lull starts
    # and recovers some hours after it ends, so the event spans about 60 hours
    assert 100 <= ev["start_hour"] <= 124
    assert 48 <= ev["hours"] <= 72
    assert ev["deficit_cap_hours"] > 0


def test_short_lull_is_not_an_event():
    series = [0.30] * 240
    for h in range(100, 130):  # 30 hours only
        series[h] = 0.05
    zone_mean = sum(series) / len(series)
    assert detect_events(series, zone_mean, min_hours=48) == []


@pytest.mark.parametrize("threshold,expected", [(0.2, 0), (0.5, 1)])
def test_threshold_sensitivity(threshold, expected):
    series = [0.30] * 240
    for h in range(100, 170):
        series[h] = 0.10
    zone_mean = sum(series) / len(series)
    assert len(detect_events(series, zone_mean, threshold_share=threshold)) == expected
