"""Dunkelflaute event detection.

Rule (project definition, see config/zones.yml `event_rule`):
  an event is a run of >= `min_hours` consecutive hours in which the `window_hours`
  rolling mean of the capacity-weighted renewable index stays below
  `threshold_share` x the zone's mean index over all climate years.

Two implementations with identical logic:
  * `find_runs`  - pure Python, used in unit tests and as the readable reference
  * `detect_events_spark` - PySpark window functions (gaps-and-islands), used in gold
"""

from __future__ import annotations

from typing import Sequence


# ---------- pure Python reference ----------

def rolling_mean(values: Sequence[float], window: int) -> list[float]:
    """Trailing rolling mean; the first window-1 values use the available history."""
    out, acc = [], 0.0
    for i, v in enumerate(values):
        acc += v
        if i >= window:
            acc -= values[i - window]
        out.append(acc / min(i + 1, window))
    return out


def find_runs(flags: Sequence[bool], min_len: int) -> list[tuple[int, int]]:
    """Return (start_index, length) for every run of True of at least min_len."""
    runs, start = [], None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if i - start >= min_len:
                runs.append((start, i - start))
            start = None
    return runs


def detect_events(index: Sequence[float], zone_mean: float, window: int = 24,
                  threshold_share: float = 0.5, min_hours: int = 48) -> list[dict]:
    roll = rolling_mean(index, window)
    flags = [r < threshold_share * zone_mean for r in roll]
    events = []
    for start, length in find_runs(flags, min_hours):
        seg = index[start:start + length]
        events.append({
            "start_hour": start,
            "hours": length,
            "mean_index": sum(seg) / length,
            # deficit in capacity-hours; multiply by installed MW / 1000 for GWh
            "deficit_cap_hours": sum(zone_mean - v for v in seg),
        })
    return events


# ---------- PySpark ----------

def detect_events_spark(df, window: int = 24, threshold_share: float = 0.5, min_hours: int = 48):
    """df columns: zone, climate_year, hour_of_year, res_index, res_cap_mw.

    Returns one row per event: zone, climate_year, start_hour, end_hour, hours,
    mean_index, deficit_gwh.
    """
    from pyspark.sql import Window
    from pyspark.sql import functions as F

    w_zone = Window.partitionBy("zone")
    w_roll = (Window.partitionBy("zone", "climate_year").orderBy("hour_of_year")
              .rowsBetween(-(window - 1), 0))
    w_seq = Window.partitionBy("zone", "climate_year").orderBy("hour_of_year")
    w_flag = Window.partitionBy("zone", "climate_year", "low").orderBy("hour_of_year")

    flagged = (
        df.withColumn("zone_mean", F.avg("res_index").over(w_zone))
          .withColumn("roll", F.avg("res_index").over(w_roll))
          .withColumn("low", F.col("roll") < F.lit(threshold_share) * F.col("zone_mean"))
          # gaps-and-islands: consecutive low hours share the same island id
          .withColumn("island", F.row_number().over(w_seq) - F.row_number().over(w_flag))
          .filter("low")
    )

    return (
        flagged.groupBy("zone", "climate_year", "island")
        .agg(
            F.min("hour_of_year").alias("start_hour"),
            F.max("hour_of_year").alias("end_hour"),
            F.count("*").alias("hours"),
            F.avg("res_index").alias("mean_index"),
            (F.sum((F.col("zone_mean") - F.col("res_index")) * F.col("res_cap_mw")) / 1000)
            .alias("deficit_gwh"),
        )
        .filter(F.col("hours") >= min_hours)
        .drop("island")
    )
