"""Offline unit tests for src.ingestion.load_images (no DB, no network)."""
import hashlib
import json
from datetime import date, datetime, time

import pytest

from src.ingestion.load_images import (
    load_local_manifest,
    parse_filename_timestamp,
    sanitize_json,
    transform_shard_rows,
    verify_local_file,
)


def test_parse_filename_timestamp_valid_and_invalid():
    uri = "https://example.org/data/inner_plot_image/WW012/0001/FPWW0120001_RGB1_20160609_151240.png"
    assert parse_filename_timestamp(uri) == datetime(2016, 6, 9, 15, 12, 40)
    with pytest.raises(ValueError):
        parse_filename_timestamp("https://example.org/bad_name.png")


def test_sanitize_json_replaces_nan_and_inf():
    payload = {
        "nan": float("nan"),
        "pos_inf": float("inf"),
        "neg_inf": float("-inf"),
        "ok": 1.5,
        "dt": date(2018, 6, 6),
        "nested": [float("nan"), 2.0],
    }
    assert sanitize_json(payload) == {
        "nan": None,
        "pos_inf": None,
        "neg_inf": None,
        "ok": 1.5,
        "dt": "2018-06-06",
        "nested": [None, 2.0],
    }


def test_verify_local_file_matches_and_flags_mismatch(tmp_path):
    img = tmp_path / "img.png"
    img.write_bytes(b"fake-png-bytes")
    real_sha = hashlib.sha256(b"fake-png-bytes").hexdigest()

    lp, sha, err = verify_local_file({"local_path": str(img), "sha256": real_sha})
    assert (lp, sha, err) == (str(img), real_sha, None)

    bad_sha = "0" * 64
    lp2, sha2, err2 = verify_local_file({"local_path": str(img), "sha256": bad_sha})
    assert lp2 is None and sha2 is None
    assert "checksum mismatch" in err2

    lp3, sha3, err3 = verify_local_file({"local_path": str(tmp_path / "missing.png"), "sha256": real_sha})
    assert (lp3, sha3, err3) == (None, None, None)


def test_load_local_manifest_prefers_later_manifest(tmp_path):
    url = "https://example.org/FPWW0120001_RGB1_20160609_151240.png"
    m1 = tmp_path / "m1.jsonl"
    m2 = tmp_path / "m2.jsonl"
    m1.write_text(json.dumps({"source": "hf_fip1", "url": url, "local_path": "a.png", "sha256": "1" * 64}) + "\n")
    m2.write_text(json.dumps({"source": "hf_fip1", "url": url, "local_path": "b.png", "sha256": "2" * 64}) + "\n")
    idx = load_local_manifest((m1, m2))
    assert idx[url] == {"local_path": "b.png", "sha256": "2" * 64}


def test_transform_shard_rows_dedup_mismatch_and_local_hash(tmp_path):
    good_uri = "https://example.org/FPWW0120001_RGB1_20160609_151240.png"
    bad_date_uri = "https://example.org/FPWW0120001_RGB1_20160610_151240.png"
    bad_time_uri = "https://example.org/FPWW0120001_RGB1_20160611_151240.png"
    bad_chk_uri = "https://example.org/FPWW0120001_RGB1_20160612_151240.png"

    good_file = tmp_path / "good.png"
    good_file.write_bytes(b"good")
    good_sha = hashlib.sha256(b"good").hexdigest()

    bad_file = tmp_path / "bad.png"
    bad_file.write_bytes(b"tampered")

    local_manifest = {
        good_uri: {"local_path": str(good_file), "sha256": good_sha},
        bad_chk_uri: {"local_path": str(bad_file), "sha256": "a" * 64},
    }
    rows = [
        {
            "plot_uid": "FPWW0120001",
            "inner_plot_images": [good_uri, good_uri, bad_date_uri, bad_time_uri, bad_chk_uri],
            "alignment_dates": [date(2016, 6, 9), date(2016, 6, 9), date(2016, 6, 9), date(2016, 6, 11), date(2016, 6, 12)],
            "alignment_times": [time(15, 12, 40), time(15, 12, 40), time(15, 12, 40), time(9, 0, 0), time(15, 12, 40)],
        },
        {
            "plot_uid": "FPWW0120002",
            "inner_plot_images": ["https://example.org/x.png"],
            "alignment_dates": [],
            "alignment_times": [],
        },
    ]
    good, bad, collapsed, n_read = transform_shard_rows(rows, {"FPWW0120001": 1, "FPWW0120002": 2}, local_manifest)

    assert n_read == 6
    assert collapsed == 1
    assert len(good) == 2
    assert good[0][4] == str(good_file) and good[0][5] == good_sha
    assert good[1][4] is None and good[1][5] is None  # bad checksum not stored

    reasons = [r[1] for r in bad]
    assert any("filename date disagrees" in r for r in reasons)
    assert any("filename time disagrees" in r for r in reasons)
    assert any("checksum mismatch" in r for r in reasons)
    assert any("length mismatch" in r for r in reasons)
