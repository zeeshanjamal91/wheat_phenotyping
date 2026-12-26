"""Offline unit tests for src.ingestion.load_traits (no DB, no network)."""
from datetime import date

from src.ingestion.load_traits import normalize_unit, transform_trait_rows


def test_normalize_unit_forces_fraction_for_canopy_cover():
    assert normalize_unit("canopy_cover", "%") == "fraction"
    assert normalize_unit("yield_adjusted", "t ha^{-1}") == "t ha^{-1}"
    assert normalize_unit("height", "m") == "m"


def test_time_series_obs_seq_sorted_and_null_counted():
    rows = [
        {
            "plot_uid": "P1",
            "canopy_cover_values": [0.75, 0.25, None, 0.50],
            "canopy_cover_dates": [date(2021, 5, 1), date(2021, 5, 1), date(2021, 5, 2), date(2021, 5, 1)],
            "canopy_cover_method_id": 323,
            "canopy_cover_method_name": "Zenkel CNN",
            "canopy_cover_si_unit": "%",
        }
    ]
    good, bad, st = transform_trait_rows("canopy_cover", rows, {"P1": 10}, is_time_series=True)
    assert not bad
    assert st["rows_read"] == 4
    assert st["null_values"] == 1
    assert st["null_dates"] == 0
    assert [(r[4], r[5], r[6]) for r in good] == [
        (1, 0.25, "fraction"),
        (2, 0.50, "fraction"),
        (3, 0.75, "fraction"),
    ]


def test_time_series_quarantines_invalid_values():
    rows = [
        {
            "plot_uid": "P1",
            "canopy_cover_values": [1.2, float("nan"), -0.1, 0.4],
            "canopy_cover_dates": [date(2021, 5, 1)] * 4,
            "canopy_cover_method_id": 323,
            "canopy_cover_method_name": "Zenkel CNN",
            "canopy_cover_si_unit": "%",
        }
    ]
    good, bad, _ = transform_trait_rows("canopy_cover", rows, {"P1": 10}, is_time_series=True)
    assert len(good) == 1 and good[0][4] == 1 and good[0][5] == 0.4
    reasons = [r[1] for r in bad]
    assert "canopy_cover out of [0, 1]" in reasons
    assert "non-finite value" in reasons
    assert len(reasons) == 3


def test_negative_height_kept_and_negative_yield_quarantined():
    h_rows = [
        {
            "plot_uid": "P1",
            "height_values": [-0.05, 0.8],
            "height_dates": [date(2021, 3, 1), date(2021, 6, 1)],
            "height_method_id": 302,
            "height_method_name": "TLS",
            "height_si_unit": "m",
        }
    ]
    h_good, h_bad, _ = transform_trait_rows("height", h_rows, {"P1": 10}, is_time_series=True)
    assert len(h_good) == 2 and not h_bad

    y_rows = [
        {
            "plot_uid": "P1",
            "yield_adjusted_value": -1.0,
            "yield_adjusted_date": date(2021, 7, 29),
            "yield_adjusted_method_id": 381,
            "yield_adjusted_method_name": "Adjusted",
            "yield_adjusted_si_unit": "t ha^{-1}",
        },
        {
            "plot_uid": "P2",
            "yield_adjusted_value": None,
            "yield_adjusted_date": None,
            "yield_adjusted_method_id": 381,
            "yield_adjusted_method_name": "Adjusted",
            "yield_adjusted_si_unit": "t ha^{-1}",
        },
        {
            "plot_uid": "P3",
            "yield_adjusted_value": 7.5,
            "yield_adjusted_date": date(2021, 7, 29),
            "yield_adjusted_method_id": 381,
            "yield_adjusted_method_name": "Adjusted",
            "yield_adjusted_si_unit": "t ha^{-1}",
        },
    ]
    y_good, y_bad, st = transform_trait_rows(
        "yield_adjusted", y_rows, {"P1": 10, "P2": 11, "P3": 12}, is_time_series=False
    )
    assert st["rows_read"] == 2
    assert len(y_good) == 1 and y_good[0][5] == 7.5 and y_good[0][6] == "t ha^{-1}"
    assert len(y_bad) == 1 and y_bad[0][1] == "negative yield_adjusted value"


def test_blue_trait_disallowed():
    rows = [
        {
            "plot_uid": "P1",
            "yield_blue_value": 7.0,
            "yield_blue_date": date(2021, 7, 29),
            "yield_blue_method_id": 381,
            "yield_blue_method_name": "BLUE",
            "yield_blue_si_unit": "t ha^{-1}",
        }
    ]
    good, bad, _ = transform_trait_rows("yield_blue", rows, {"P1": 10}, is_time_series=False)
    assert not good
    assert bad[0][1] == "_blue trait disallowed"
