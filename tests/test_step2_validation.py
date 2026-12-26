"""Offline Step 2 validation tests (pytest, small in-memory fixtures, zero network)."""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

import pytest

from src.validation.checks import (
    check_disjoint_plot_uids,
    check_excluded_dates,
    check_plot_uid_uniqueness,
    epsg3395_to_wgs84,
    find_duplicate_refs,
    normalize_fip_image_path,
    parse_fip_filename_datetime,
    validate_bbox_bounds,
    validate_yield_values,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


# 1. plot_uid uniqueness
def test_plot_uid_uniqueness_valid():
    res = check_plot_uid_uniqueness(["FPWW0120001", "FPWW0120002", "FPWW0180001"])
    assert res["valid"] is True
    assert res["unique"] == 3
    assert res["null_or_empty"] == 0
    assert res["duplicates"] == []


def test_plot_uid_uniqueness_detects_duplicates_and_nulls():
    res = check_plot_uid_uniqueness(["FPWW0120001", "FPWW0120001", None, "", "FPWW0120002"])
    assert res["valid"] is False
    assert res["null_or_empty"] == 2
    assert res["duplicates"] == ["FPWW0120001"]


# 2. Date/time parsing from FIP filenames
def test_parse_fip_filename_datetime_from_url_and_path():
    url = (
        "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
        "data/inner_plot_image/WW012/0001/FPWW0120001_RGB1_20151109_155007.png"
    )
    dt_url = parse_fip_filename_datetime(url)
    dt_rel = parse_fip_filename_datetime("data/inner_plot_image/WW033/0023/FPWW0330023_RGB1_20220603_111056.png")
    assert dt_url == datetime(2015, 11, 9, 15, 50, 7)
    assert dt_rel == datetime(2022, 6, 3, 11, 10, 56)


def test_parse_fip_filename_datetime_invalid():
    with pytest.raises(ValueError):
        parse_fip_filename_datetime("data/inner_plot_image/bad_name.png")


# 3. Duplicate image references
def test_find_duplicate_refs_same_and_cross_plot():
    prefix = "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
    data = {
        "FPWW0240001": [
            f"{prefix}data/inner_plot_image/WW024/0001/img_a.png",
            "data/inner_plot_image/WW024/0001/img_a.png",  # same-plot dup (URL vs rel)
            "data/inner_plot_image/WW024/0001/img_shared.png",
        ],
        "FPWW0240002": [
            "data/inner_plot_image/WW024/0001/img_shared.png",  # cross-plot dup
            "data/inner_plot_image/WW024/0002/img_b.png",
        ],
    }
    res = find_duplicate_refs(data)
    assert res["unique_refs"] == 3
    assert res["same_plot_extra_refs"] == 1
    assert res["cross_plot_dup_paths"] == ["data/inner_plot_image/WW024/0001/img_shared.png"]
    assert normalize_fip_image_path(f"{prefix}data/x.png") == "data/x.png"


# 4. Coordinate conversion (swapped EPSG:3395 -> WGS84)
def test_epsg3395_to_wgs84_eschikon_centroid():
    # Measured FIP Parquet center: latitude(X)=966514.70053, longitude(Y)=5984450.0738
    lat, lon = epsg3395_to_wgs84(966514.70053, 5984450.0738)
    assert abs(lat - 47.450644) < 1e-4
    assert abs(lon - 8.682349) < 1e-4
    # Must be within ~250 m of paper-stated Lindau Eschikon (47.449 N, 8.682 E)
    assert abs(lat - 47.449) < 0.005
    assert abs(lon - 8.682) < 0.005


# 5. Yield range checks
def test_validate_yield_values_mixed():
    res = validate_yield_values([6.73, 8.84, 12.30, None, -0.5, float("nan"), 25.0], min_valid=0.0, max_valid=20.0)
    assert res["valid"] is False
    assert res["valid_count"] == 3
    assert res["nulls"] == 1
    assert res["non_finite"] == 1
    assert res["below_min"] == [-0.5]
    assert res["above_max"] == [25.0]


def test_validate_yield_values_clean():
    res = validate_yield_values([5.75, 6.76, 7.84, 8.84, None])
    assert res["valid"] is True
    assert res["valid_count"] == 4
    assert res["nulls"] == 1


# 6. Bounding box bounds validation
@pytest.mark.parametrize(
    "bbox,fmt,expected_ok",
    [
        ([10, 20, 100, 80], "xywh", True),
        ([0, 0, 1024, 1024], "xywh", True),
        ([-1, 20, 50, 50], "xywh", False),
        ([1000, 20, 50, 50], "xywh", False),  # exceeds width
        ([10, 20, 0, 50], "xywh", False),     # zero width
        ([10, 20, 110, 100], "xyxy", True),
        ([100, 20, 50, 100], "xyxy", False),  # x2 <= x1
        ([10, 20, 110, 1025], "xyxy", False), # exceeds height
        ([10, 20, float("nan"), 50], "xywh", False),
    ],
)
def test_validate_bbox_bounds(bbox, fmt, expected_ok):
    ok, err = validate_bbox_bounds(bbox, 1024, 1024, fmt=fmt)
    assert ok is expected_ok
    if expected_ok:
        assert err is None
    else:
        assert err is not None


# 7. Subset disjointness & excluded date checks
def test_disjoint_plot_uids_and_excluded_dates():
    ok = check_disjoint_plot_uids(["FPWW0120001", "FPWW0180002"], ["FPWW0220003", "FPWW0330004"])
    assert ok["disjoint"] is True
    assert ok["overlap_count"] == 0

    bad = check_disjoint_plot_uids(["FPWW0120001", "FPWW0220003"], ["FPWW0220003", "FPWW0330004"])
    assert bad["disjoint"] is False
    assert bad["overlap_uids"] == ["FPWW0220003"]

    assert check_excluded_dates([date(2018, 6, 5), date(2018, 6, 7)]) == []
    assert check_excluded_dates([date(2018, 6, 6), "2018-06-06", date(2021, 6, 6)]) == ["2018-06-06", "2018-06-06"]


# 8. Validate actual generated FIP Step 2 manifest if present locally (no network)
def test_fip_subset_v1_manifest_invariants():
    manifest_csv = REPO_ROOT / "manifests" / "fip_subset_v1.csv"
    if not manifest_csv.exists():
        pytest.skip("manifests/fip_subset_v1.csv not generated yet")

    rows = list(csv.DictReader(manifest_csv.open(encoding="utf-8")))
    assert 190 <= len(rows) <= 210
    assert check_plot_uid_uniqueness([r["plot_uid"] for r in rows])["valid"] is True

    dev = [r for r in rows if r["subset_role"] == "dev"]
    hold = [r for r in rows if r["subset_role"] == "holdout_annot"]
    assert 70 <= len(hold) <= 90
    assert check_disjoint_plot_uids([r["plot_uid"] for r in dev], [r["plot_uid"] for r in hold])["disjoint"] is True
    assert check_excluded_dates([r["capture_date"] for r in rows], {"2018-06-06"}) == []
    assert sum(1 for r in hold if r["is_check_genotype"] == "True") == 0
    assert len({r["sha256"] for r in rows}) == len(rows)
    assert sum(int(r["size_bytes"]) for r in rows) < 500_000_000
    assert len({r["harvest_year"] for r in rows}) == 6
    # Verify filename capture_date agrees with manifest capture_date
    for r in rows:
        dt = parse_fip_filename_datetime(r["hf_path"])
        assert dt.date().isoformat() == r["capture_date"]


# 9. Validate GWHD Step 2 manifest & report invariants if present locally (no network)
def test_gwhd_subset_v1_manifest_invariants():
    import json

    man_path = REPO_ROOT / "manifests" / "gwhd_manifest.jsonl"
    rep_path = REPO_ROOT / "manifests" / "gwhd_validation_report.json"
    if not man_path.exists() or not rep_path.exists():
        pytest.skip("GWHD Step 2 manifest/report not imported yet")

    entries = [json.loads(line) for line in man_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    assert rep["zip_md5"] == "22b4b542c9ae7e056d7fcdeae9ecaed5"
    assert rep["license_zenodo"] == "CC-BY-4.0"
    assert "ETHZ_1" in rep["ethz_domains_found"]
    assert "ETHZ_1" in rep["excluded_from_subset"]

    img_entries = [e for e in entries if e.get("local_rel_path")]
    assert len(img_entries) == rep["subset_image_count"] == 300
    assert all(e["domain"] != "ETHZ_1" for e in img_entries)
    assert len({e["sha256"] for e in img_entries}) == len(img_entries)

