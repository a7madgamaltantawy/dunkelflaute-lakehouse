"""Parse ENTSO-E Transparency Platform XML responses into flat records.

Pure Python (no Spark), so it is unit-tested locally and reused inside a Spark UDF
or a `mapInPandas` step in the silver notebook.

ENTSO-E documents contain one or more <TimeSeries>, each with one or more <Period>.
A Period has a <timeInterval><start>, a <resolution> (PT15M, PT30M, PT60M, P1Y ...)
and <Point>s with a 1-based <position> and a value (<quantity> or <price.amount>).
Positions may be skipped: a missing position repeats the previous value
("curve type A03"), which this parser fills forward.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Iterator

_RES = {"PT15M": timedelta(minutes=15), "PT30M": timedelta(minutes=30), "PT60M": timedelta(hours=1)}


def _strip_ns(root: ET.Element) -> None:
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]


def _parse_ts(text: str) -> datetime:
    # ENTSO-E uses e.g. 2025-01-01T23:00Z
    return datetime.strptime(text.strip(), "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def _step(resolution: str, start: datetime, n: int) -> datetime:
    if resolution in _RES:
        return start + _RES[resolution] * n
    if resolution == "P1Y":
        return start.replace(year=start.year + n)
    m = re.fullmatch(r"P(\d+)D", resolution)
    if m:
        return start + timedelta(days=int(m.group(1)) * n)
    raise ValueError(f"Unsupported resolution {resolution}")


def parse_document(xml_text: str) -> Iterator[dict]:
    """Yield one dict per point: ts_utc, value, resolution, psr_type, doc_type.

    Raises ValueError if the document is an ENTSO-E acknowledgement (error / no data).
    """
    root = ET.fromstring(xml_text)
    _strip_ns(root)

    if root.tag == "Acknowledgement_MarketDocument":
        reason = root.findtext(".//Reason/text") or "unknown"
        raise ValueError(f"ENTSO-E returned no data: {reason}")

    doc_type = root.findtext("type")
    for ts in root.findall("TimeSeries"):
        psr = ts.findtext("MktPSRType/psrType")
        for period in ts.findall("Period"):
            start = _parse_ts(period.findtext("timeInterval/start"))
            end = _parse_ts(period.findtext("timeInterval/end"))
            res = period.findtext("resolution")
            points = {}
            for p in period.findall("Point"):
                pos = int(p.findtext("position"))
                val = p.findtext("quantity")
                if val is None:
                    val = p.findtext("price.amount")
                points[pos] = float(val)
            if not points:
                continue
            # number of slots in the period, then forward-fill skipped positions (A03)
            n_slots, t = 0, start
            while t < end:
                n_slots += 1
                t = _step(res, start, n_slots)
            last = None
            for pos in range(1, n_slots + 1):
                if pos in points:
                    last = points[pos]
                if last is None:
                    continue
                yield {
                    "ts_utc": _step(res, start, pos - 1),
                    "value": last,
                    "resolution": res,
                    "psr_type": psr,
                    "doc_type": doc_type,
                }
