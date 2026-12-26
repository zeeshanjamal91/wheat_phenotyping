from datetime import date

from src.ingestion.load_plots import transform


def row(uid, genotype="g1", spatial=0, **extra):
    base = {"plot_uid": uid, "yearsite_uid": "FPWW012", "harvest_year": 2016,
            "sowing_date": date(2015, 10, 13), "harvest_date": date(2016, 7, 27),
            "genotype_id": genotype, "spatial_check": spatial,
            "latitude": 966500.0, "longitude": 5984450.0}
    return base | extra


def test_coordinates_are_converted():
    good, _ = transform([row("a")])
    assert abs(good[0]["lat"] - 47.45) < 0.01
    assert abs(good[0]["lon"] - 8.68) < 0.01


def test_check_genotype_flags_unflagged_plots_too():
    good, _ = transform([row("a", spatial=1), row("b"), row("c", genotype="g2")])
    assert [p["is_check"] for p in good] == [True, True, False]


def test_bad_rows_are_rejected_with_reasons():
    _, bad = transform([row("a"), row("a"), row("b", latitude=float("nan")),
                        row("c", harvest_date=date(2015, 1, 1))])
    assert [reason for _, reason, _ in bad] == [
        "duplicate plot_uid", "missing latitude", "harvest_date not after sowing_date"]