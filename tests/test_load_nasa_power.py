"""Offline unit tests for src.ingestion.load_nasa_power (zero network calls)."""
import hashlib
import json
from datetime import date

import httpx
import pytest

from src.ingestion.load_nasa_power import (
    PARAMETERS,
    fetch_or_load_window,
    load_manifest,
    parse_nasa_rows,
)


def _sample_payload(*, lat=47.451, lon=8.682, start="20210901", end="20210902", time_standard="LST", fill=-999.0):
    return {
        "geometry": {"type": "Point", "coordinates": [lon, lat, 566.56]},
        "header": {
            "fill_value": fill,
            "time_standard": time_standard,
            "start": start,
            "end": end,
        },
        "properties": {
            "parameter": {
                "T2M": {start: 15.2, end: fill},
                "T2M_MAX": {start: 20.1, end: 21.0},
                "T2M_MIN": {start: 10.0, end: 11.0},
                "RH2M": {start: 75.0, end: 80.0},
                "PRECTOTCORR": {start: 0.0, end: 3.4},
                "ALLSKY_SFC_SW_DWN": {start: 18.5, end: fill},
            }
        },
    }


def test_fetch_retries_with_backoff_and_writes_single_manifest_entry(tmp_path):
    calls = {"n": 0}
    sleeps = []
    payload = _sample_payload()

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json=payload)

    manifest_path = tmp_path / "nasa.jsonl"
    cache_dir = tmp_path / "cache"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        got1, sha1, hit1 = fetch_or_load_window(
            client,
            lat=47.45064,
            lon=8.68235,
            start_ymd="20210901",
            end_ymd="20210902",
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            sleep_fn=sleeps.append,
        )
        assert calls["n"] == 3
        assert sleeps == [1.0, 2.0]
        assert hit1 is False
        assert got1 == payload

        # Second call MUST hit cache with zero HTTP calls and zero duplicate manifest entries
        got2, sha2, hit2 = fetch_or_load_window(
            client,
            lat=47.45064,
            lon=8.68235,
            start_ymd="20210901",
            end_ymd="20210902",
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            sleep_fn=sleeps.append,
        )
        assert calls["n"] == 3
        assert hit2 is True
        assert sha2 == sha1
        assert got2 == payload
        assert len(manifest_path.read_text().splitlines()) == 1
        assert len(load_manifest(manifest_path)) == 1


def test_fetch_raises_after_max_retries(tmp_path):
    def handler(request):
        return httpx.Response(429, text="rate limit")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match="failed after 3 attempts"):
            fetch_or_load_window(
                client,
                lat=47.45064,
                lon=8.68235,
                start_ymd="20210901",
                end_ymd="20210902",
                cache_dir=tmp_path / "cache",
                manifest_path=tmp_path / "nasa.jsonl",
                sleep_fn=lambda _: None,
            )


def test_cached_sha_or_metadata_mismatch_stops_with_error(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    manifest_path = tmp_path / "nasa.jsonl"
    cached_file = cache_dir / "eschikon_20210901_20210902.json"
    cached_file.write_text(json.dumps(_sample_payload()), encoding="utf-8")

    # Wrong SHA-256 in manifest must raise instead of silently re-downloading
    manifest_path.write_text(
        json.dumps({"local_path": str(cached_file), "sha256": "0" * 64}) + "\n",
        encoding="utf-8",
    )
    called = False

    def handler(request):
        nonlocal called
        called = True
        return httpx.Response(200, json=_sample_payload())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
            fetch_or_load_window(
                client,
                lat=47.45064,
                lon=8.68235,
                start_ymd="20210901",
                end_ymd="20210902",
                cache_dir=cache_dir,
                manifest_path=manifest_path,
            )
        assert not called

        # Fix SHA-256, but corrupt time_standard -> must also fail validation
        bad_tz_bytes = json.dumps(_sample_payload(time_standard="UTC")).encode("utf-8")
        cached_file.write_bytes(bad_tz_bytes)
        manifest_path.write_text(
            json.dumps({"local_path": str(cached_file), "sha256": hashlib.sha256(bad_tz_bytes).hexdigest()}) + "\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="time_standard mismatch"):
            fetch_or_load_window(
                client,
                lat=47.45064,
                lon=8.68235,
                start_ymd="20210901",
                end_ymd="20210902",
                cache_dir=cache_dir,
                manifest_path=manifest_path,
            )
        assert not called


def test_parse_nasa_rows_converts_fill_values_to_null():
    payload = _sample_payload()
    rows, missing = parse_nasa_rows(payload, "nasa_power_47.451_8.682")
    assert len(rows) == 2 * len(PARAMETERS)
    assert missing == 2

    by_key = {(r[3], r[4]): r for r in rows}
    # Valid day
    assert by_key[(date(2021, 9, 1), "air_temp_200cm_mean")][5] == 15.2
    assert by_key[(date(2021, 9, 1), "air_temp_200cm_mean")][7] == 1
    assert by_key[(date(2021, 9, 1), "air_temp_200cm_mean")][8] is True
    # Fill value -999 -> NULL, n_obs=0, is_complete=False
    assert by_key[(date(2021, 9, 2), "air_temp_200cm_mean")][5] is None
    assert by_key[(date(2021, 9, 2), "air_temp_200cm_mean")][7] == 0
    assert by_key[(date(2021, 9, 2), "air_temp_200cm_mean")][8] is False
    assert by_key[(date(2021, 9, 2), "solar_irradiance_mj_m2_day")][5] is None
