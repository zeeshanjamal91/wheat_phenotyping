"""Pure, offline validation and parsing helpers shared by Step 2 scripts and pytest."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date, datetime
from typing import Iterable, Sequence

HF_FIP_PREFIX = "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
FIP_FILENAME_DT_RE = re.compile(r"_(\d{8})_(\d{6})\.png$")


def normalize_fip_image_path(path_or_url: str) -> str:
    """Strip the Hugging Face resolve URL prefix and leading slash if present."""
    p = path_or_url.strip()
    if p.startswith(HF_FIP_PREFIX):
        p = p[len(HF_FIP_PREFIX):]
    return p.lstrip("/")


def parse_fip_filename_datetime(path_or_url: str) -> datetime:
    """Parse capture datetime from FIP PNG filenames like FPWW0120001_RGB1_20151109_155007.png."""
    name = normalize_fip_image_path(path_or_url).rsplit("/", 1)[-1]
    m = FIP_FILENAME_DT_RE.search(name)
    if not m:
        raise ValueError(f"Cannot parse capture datetime from FIP filename: {name!r}")
    return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")


def check_plot_uid_uniqueness(uids: Sequence[str | None]) -> dict[str, object]:
    """Validate that plot_uid values are non-null, non-empty, and unique."""
    null_count = sum(1 for u in uids if u is None or str(u).strip() == "")
    clean = [str(u) for u in uids if u is not None and str(u).strip() != ""]
    counts = Counter(clean)
    dups = sorted(k for k, v in counts.items() if v > 1)
    return {
        "valid": null_count == 0 and len(dups) == 0,
        "total": len(uids),
        "unique": len(counts),
        "null_or_empty": null_count,
        "duplicates": dups,
    }


def find_duplicate_refs(plot_to_refs: dict[str, Sequence[str]]) -> dict[str, object]:
    """Detect same-plot and cross-plot duplicate image references after URL normalization."""
    global_plots: dict[str, set[str]] = {}
    same_plot_extra = 0
    same_plot_dups: list[tuple[str, str]] = []
    for plot_uid, refs in plot_to_refs.items():
        seen: set[str] = set()
        for ref in refs:
            norm = normalize_fip_image_path(ref)
            global_plots.setdefault(norm, set()).add(plot_uid)
            if norm in seen:
                same_plot_extra += 1
                same_plot_dups.append((plot_uid, norm))
            else:
                seen.add(norm)
    cross_plot_dups = sorted(p for p, ps in global_plots.items() if len(ps) > 1)
    return {
        "unique_refs": len(global_plots),
        "same_plot_extra_refs": same_plot_extra,
        "same_plot_dup_examples": same_plot_dups[:10],
        "cross_plot_dup_paths": cross_plot_dups,
    }


def epsg3395_to_wgs84(x_easting: float, y_northing: float) -> tuple[float, float]:
    """Inverse-project EPSG:3395 (World Mercator, WGS84 ellipsoid meters) to (lat, lon).

    Note: In FIP 1.0 Parquet files, the `latitude` column stores Easting X and
    `longitude` stores Northing Y — pass `(row['latitude'], row['longitude'])`.
    """
    a = 6378137.0
    f = 1.0 / 298.257223563
    e = math.sqrt(2 * f - f * f)
    lon = math.degrees(x_easting / a)
    ts = math.exp(-y_northing / a)
    phi = math.pi / 2.0 - 2.0 * math.atan(ts)
    for _ in range(15):
        con = e * math.sin(phi)
        phi_new = math.pi / 2.0 - 2.0 * math.atan(ts * ((1.0 - con) / (1.0 + con)) ** (e / 2.0))
        if abs(phi_new - phi) < 1e-12:
            break
        phi = phi_new
    return math.degrees(phi), lon


def validate_yield_values(
    values: Sequence[float | None],
    *,
    min_valid: float = 0.0,
    max_valid: float = 20.0,
) -> dict[str, object]:
    """Check yield values for nulls, NaN/Inf, negatives, and out-of-range outliers."""
    nulls = 0
    non_finite = 0
    below_min: list[float] = []
    above_max: list[float] = []
    valid_count = 0
    for v in values:
        if v is None:
            nulls += 1
            continue
        fv = float(v)
        if not math.isfinite(fv):
            non_finite += 1
            continue
        if fv < min_valid:
            below_min.append(fv)
        elif fv > max_valid:
            above_max.append(fv)
        else:
            valid_count += 1
    return {
        "valid": non_finite == 0 and len(below_min) == 0 and len(above_max) == 0,
        "total": len(values),
        "valid_count": valid_count,
        "nulls": nulls,
        "non_finite": non_finite,
        "below_min": below_min,
        "above_max": above_max,
    }


def validate_bbox_bounds(
    bbox: Sequence[float],
    img_w: int,
    img_h: int,
    *,
    fmt: str = "xywh",
) -> tuple[bool, str | None]:
    """Validate a single bounding box against image dimensions (img_w, img_h).

    Supports fmt='xywh' ([x, y, w, h]) and fmt='xyxy' ([x1, y1, x2, y2]).
    """
    if len(bbox) != 4:
        return False, "expected 4 coordinates"
    vals = [float(x) for x in bbox]
    if any(not math.isfinite(v) for v in vals):
        return False, "non-finite coordinate"
    if fmt == "xywh":
        x, y, w, h = vals
        if w <= 0 or h <= 0:
            return False, "non-positive width or height"
        if x < 0 or y < 0:
            return False, "negative origin"
        if x + w > img_w or y + h > img_h:
            return False, "exceeds image bounds"
    elif fmt == "xyxy":
        x1, y1, x2, y2 = vals
        if x2 <= x1 or y2 <= y1:
            return False, "non-positive box area"
        if x1 < 0 or y1 < 0:
            return False, "negative origin"
        if x2 > img_w or y2 > img_h:
            return False, "exceeds image bounds"
    else:
        raise ValueError(f"Unsupported bbox format: {fmt!r}")
    return True, None


def check_disjoint_plot_uids(dev_uids: Iterable[str], holdout_uids: Iterable[str]) -> dict[str, object]:
    """Ensure dev and holdout annotation subsets share zero plot_uids."""
    s_dev = set(dev_uids)
    s_hold = set(holdout_uids)
    overlap = sorted(s_dev & s_hold)
    return {
        "disjoint": len(overlap) == 0,
        "dev_unique": len(s_dev),
        "holdout_unique": len(s_hold),
        "overlap_count": len(overlap),
        "overlap_uids": overlap,
    }


def check_excluded_dates(dates: Iterable[str | date], excluded: set[str] | None = None) -> list[str]:
    """Return any dates matching the excluded set (default: {'2018-06-06'} for GWHD ETHZ_1)."""
    excl = excluded if excluded is not None else {"2018-06-06"}
    bad: list[str] = []
    for d in dates:
        iso = d.isoformat() if isinstance(d, date) else str(d)[:10]
        if iso in excl:
            bad.append(iso)
    return bad
