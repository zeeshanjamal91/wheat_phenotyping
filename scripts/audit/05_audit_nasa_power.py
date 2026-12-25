#!/usr/bin/env python3
"""Step 1.5: Fetch ONE small NASA POWER daily API test response & compare to FIP weather.

Uses verified FIP coordinates from manifests/audit_results_fip.json, fetches a single
growing-season window (2022-05-01 to 2022-07-31 — 92 daily records), logs SHA-256 in
manifests/audit_downloads.jsonl, and writes a side-by-side numeric comparison against
FIP's local weather station data for the exact same dates.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from manifest_utils import REPO_ROOT, stream_download

FIP_AUDIT_JSON = REPO_ROOT / "manifests" / "audit_results_fip.json"
PARQUET_DIR = REPO_ROOT / "data" / "raw" / "fip" / "data"
NASA_OUT = REPO_ROOT / "data" / "raw" / "nasa_power" / "fip_site_20220501_20220731.json"
OUT_JSON = REPO_ROOT / "manifests" / "audit_results_nasa_power.json"

START = "20220501"
END = "20220731"
PARAMS = "T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,ALLSKY_SFC_SW_DWN,RH2M"

HEADERS = {"User-Agent": "wheat-phenotyping-audit/1.0 (single test API request)"}


def pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 4)


def mae(xs: list[float], ys: list[float]) -> float | None:
    if not xs or len(xs) != len(ys):
        return None
    return round(sum(abs(x - y) for x, y in zip(xs, ys)) / len(xs), 4)


def bias(fip_vals: list[float], nasa_vals: list[float]) -> float | None:
    if not fip_vals or len(fip_vals) != len(nasa_vals):
        return None
    return round(sum(f - n for f, n in zip(fip_vals, nasa_vals)) / len(fip_vals), 4)


def epsg3395_to_wgs84(x_easting: float, y_northing: float) -> tuple[float, float]:
    """Inverse projection from EPSG:3395 (World Mercator, WGS84 ellipsoid) to (lat, lon)."""
    a = 6378137.0
    f = 1.0 / 298.257223563
    e = math.sqrt(2 * f - f * f)
    lon = math.degrees(x_easting / a)
    ts = math.exp(-y_northing / a)
    phi = math.pi / 2 - 2 * math.atan(ts)
    for _ in range(15):
        con = e * math.sin(phi)
        dphi = (math.pi / 2 - 2 * math.atan(ts * ((1 - con) / (1 + con)) ** (e / 2))) - phi
        phi += dphi
        if abs(dphi) < 1e-12:
            break
    return math.degrees(phi), lon


def main() -> int:
    fip_audit = json.loads(FIP_AUDIT_JSON.read_text(encoding="utf-8"))
    coords = fip_audit["coordinates"]
    # NOTE: Measured FIP Parquet `latitude` and `longitude` columns are SWAPPED and
    # stored in EPSG:3395 (World Mercator meters): `latitude` = Easting X, `longitude` = Northing Y.
    raw_x = (coords["lat_min"] + coords["lat_max"]) / 2.0
    raw_y = (coords["lon_min"] + coords["lon_max"]) / 2.0
    lat_calc, lon_calc = epsg3395_to_wgs84(raw_x, raw_y)
    lat = round(lat_calc, 5)
    lon = round(lon_calc, 5)

    url = (
        "https://power.larc.nasa.gov/api/temporal/daily/point"
        f"?parameters={PARAMS}&community=AG&longitude={lon}&latitude={lat}"
        f"&start={START}&end={END}&format=JSON"
    )
    print(f"NASA POWER test request: lat={lat}, lon={lon}, {START}..{END}")
    with httpx.Client(headers=HEADERS, timeout=60.0) as client:
        entry = stream_download(
            client,
            url=url,
            dest=NASA_OUT,
            source="nasa_power_daily",
            artifact_name=f"nasa_power_daily_{START}_{END}.json",
            version="POWER API v2 (daily, community=AG)",
            license_claimed="NASA Open Data / Public Domain (verify API terms)",
            max_single_bytes=5_000_000,
        )
    raw = json.loads(NASA_OUT.read_text(encoding="utf-8"))
    header = raw.get("header", {})
    param_meta = raw.get("parameters", {})
    prop_param = raw.get("properties", {}).get("parameter", {})
    fill_val = header.get("fill_value", -999.0)

    # Extract NASA daily dict by YYYY-MM-DD
    nasa_daily: dict[str, dict[str, float | None]] = {}
    missing_counts: dict[str, int] = {}
    for p, pmap in prop_param.items():
        miss = 0
        for ymd, val in pmap.items():
            iso = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
            if val is None or val == fill_val:
                nasa_daily.setdefault(iso, {})[p] = None
                miss += 1
            else:
                nasa_daily.setdefault(iso, {})[p] = float(val)
        missing_counts[p] = miss

    # Extract ONE 2022 plot's FIP weather series for overlapping dates
    fip_vars = [
        "temperature_air_200cm",
        "humidity_air_200cm",
        "precipitation_200cm",
        "irradiance_solar_200cm",
    ]
    fip_daily: dict[str, dict[str, float]] = {}
    chosen_plot = None
    for pf in sorted(PARQUET_DIR.glob("*.parquet")):
        df = pl.read_parquet(
            pf,
            columns=["plot_uid", "harvest_year"]
            + [f"{w}_values" for w in fip_vars]
            + [f"{w}_dates" for w in fip_vars],
        )
        sub = df.filter(pl.col("harvest_year") == 2022)
        if sub.height == 0:
            continue
        for row in sub.iter_rows(named=True):
            if not row["temperature_air_200cm_values"]:
                continue
            chosen_plot = row["plot_uid"]
            for w in fip_vars:
                agg: dict[str, list[float]] = defaultdict(list)
                for v, d in zip(row[f"{w}_values"] or [], row[f"{w}_dates"] or []):
                    if v is not None and d is not None:
                        iso = d.isoformat()
                        if "2022-05-01" <= iso <= "2022-07-31":
                            agg[iso].append(float(v))
                if w == "precipitation_200cm":
                    fip_daily[w] = {k: sum(vs) for k, vs in agg.items()}
                else:
                    fip_daily[w] = {k: sum(vs) / len(vs) for k, vs in agg.items()}
                # Also compute daily max/min for temperature_air_200cm
                if w == "temperature_air_200cm":
                    fip_daily["temperature_air_200cm_max"] = {k: max(vs) for k, vs in agg.items()}
                    fip_daily["temperature_air_200cm_min"] = {k: min(vs) for k, vs in agg.items()}
                    fip_daily["temperature_air_200cm_obs_per_day"] = {k: float(len(vs)) for k, vs in agg.items()}
            break
        if chosen_plot:
            break

    # Check FIP irradiance unit magnitude vs NASA ALLSKY_SFC_SW_DWN (MJ/m^2/day)
    # Note: 1 W/m^2 mean over 24h = 0.0864 MJ/m^2/day
    def compare_pair(fip_key: str, nasa_key: str, scale_fip: float = 1.0, note: str = "") -> dict[str, Any]:
        fd = fip_daily.get(fip_key, {})
        common = sorted(k for k in fd if k in nasa_daily and nasa_daily[k].get(nasa_key) is not None)
        xs = [fd[k] * scale_fip for k in common]
        ys = [float(nasa_daily[k][nasa_key]) for k in common]
        return {
            "fip_var": fip_key,
            "nasa_var": nasa_key,
            "fip_scale_applied": scale_fip,
            "note": note,
            "overlap_days": len(common),
            "fip_mean": round(sum(xs) / len(xs), 4) if xs else None,
            "nasa_mean": round(sum(ys) / len(ys), 4) if ys else None,
            "pearson_r": pearson(xs, ys),
            "mae": mae(xs, ys),
            "bias_fip_minus_nasa": bias(xs, ys),
            "sample_first_3": [
                {"date": k, "fip": round(fd[k] * scale_fip, 3), "nasa": nasa_daily[k][nasa_key]}
                for k in common[:3]
            ],
        }

    comparisons = [
        compare_pair("temperature_air_200cm", "T2M", 1.0, "daily mean °C vs °C"),
        compare_pair("temperature_air_200cm_max", "T2M_MAX", 1.0, "daily max °C vs °C"),
        compare_pair("temperature_air_200cm_min", "T2M_MIN", 1.0, "daily min °C vs °C"),
        compare_pair("humidity_air_200cm", "RH2M", 1.0, "daily mean % vs %"),
        compare_pair("precipitation_200cm", "PRECTOTCORR", 1.0, "daily sum mm vs mm/day"),
        compare_pair(
            "irradiance_solar_200cm",
            "ALLSKY_SFC_SW_DWN",
            0.0864,
            "if FIP daily mean is W/m^2, *0.0864 converts to MJ/m^2/day",
        ),
        compare_pair(
            "irradiance_solar_200cm",
            "ALLSKY_SFC_SW_DWN",
            1.0,
            "raw unscaled comparison (check units)",
        ),
    ]

    obs_per_day = fip_daily.get("temperature_air_200cm_obs_per_day", {})
    results = {
        "request_url": url,
        "download_manifest": entry,
        "requested_coords": {"latitude": lat, "longitude": lon},
        "returned_geometry": raw.get("geometry"),
        "header": header,
        "parameters_meta": param_meta,
        "nasa_days_returned": len(nasa_daily),
        "nasa_missing_counts": missing_counts,
        "fip_plot_used": chosen_plot,
        "fip_obs_per_day_stats": {
            "min": min(obs_per_day.values()) if obs_per_day else None,
            "max": max(obs_per_day.values()) if obs_per_day else None,
        },
        "comparisons": comparisons,
    }
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    for c in comparisons:
        print(
            f"  {c['fip_var']} vs {c['nasa_var']} (x{c['fip_scale_applied']}): "
            f"n={c['overlap_days']}, r={c['pearson_r']}, mae={c['mae']}, "
            f"fip_mean={c['fip_mean']}, nasa_mean={c['nasa_mean']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
