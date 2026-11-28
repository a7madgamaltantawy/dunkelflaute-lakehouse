from datetime import datetime, timezone
from pathlib import Path

import pytest

from dunkelflaute.entsoe_xml import parse_document

FIX = Path(__file__).parent / "fixtures"
UTC = timezone.utc


def read(name):
    return (FIX / name).read_text()


def test_load_quarter_hourly_points():
    pts = list(parse_document(read("load_pt15m.xml")))
    assert [p["value"] for p in pts] == [10000, 10200, 10400, 10600]
    assert pts[0]["ts_utc"] == datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    assert pts[3]["ts_utc"] == datetime(2025, 1, 1, 0, 45, tzinfo=UTC)
    assert pts[0]["doc_type"] == "A65"


def test_price_skipped_positions_are_forward_filled():
    pts = list(parse_document(read("price_a03.xml")))
    # 4 hourly slots; positions 2 and 4 missing -> repeat previous value
    assert [p["value"] for p in pts] == [80.5, 80.5, 95.0, 95.0]
    assert pts[-1]["ts_utc"] == datetime(2025, 1, 2, 2, 0, tzinfo=UTC)


def test_yearly_capacity_with_psr_type():
    pts = list(parse_document(read("capacity_a68.xml")))
    assert {p["psr_type"]: p["value"] for p in pts} == {"B19": 7400, "B16": 27000}
    assert all(p["resolution"] == "P1Y" for p in pts)


def test_acknowledgement_raises():
    with pytest.raises(ValueError, match="No matching data"):
        list(parse_document(read("no_data.xml")))
