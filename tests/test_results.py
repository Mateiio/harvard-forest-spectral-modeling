"""The headline numbers in README.md and docs/recreating-the-results.md, checked against
the functions in results/. Skipped when the package outputs have not been built."""

import pytest

import results

needs_outputs = pytest.mark.skipif(
    not (results.S8_OUT / "pairs.csv").exists(),
    reason="run docs/recreating-the-results.md first: s8/out/pairs.csv is missing")


@needs_outputs
def test_main_scores_match_the_readme():
    s = results.main_scores().set_index(["evaluation", "version", "model", "target"])["r2"]
    model = "Satellite + date + plot offset (the model)"
    assert s["leave-campaign-out", "", model, "lai"] == 0.8999
    assert s["leave-year-out", "", model, "lai"] == 0.8889
    assert s["leave-plot-out", "A", "Satellite + date (no plot offset)", "lai"] == 0.8483
    assert s["leave-plot-out", "A", "Satellite + date (no plot offset)", "pai"] == 0.8077
    assert s["leave-campaign-out", "", "Date only (no satellite)", "lai"] == 0.7315
    assert s["leave-year-and-plot-out", "A", "Satellite + date (no plot offset)", "lai"] == 0.8366
    assert s["leave-year-and-plot-out", "B",
             model + ", held-out plot at average offset", "lai"] == 0.8506
    assert s["leave-year-and-plot-out", "A", "Date only (no satellite)", "lai"] == 0.72


@needs_outputs
def test_campaign_blocks_and_shared_pixels():
    b = results.campaign_block_check()
    assert list(b["rounds"]) == [92, 46, 31, 11]
    assert len(results.shared_pixels()) == 8


@needs_outputs
def test_pairs_and_satellite_record():
    p = results.matched_pairs()
    assert (p["pairs"], p["plots"], p["field_campaigns"]) == (2894, 37, 92)
    r = results.satellite_record()
    assert (r["usable_plot_passes"], r["passes_with_a_usable_plot"], r["passes"]) == (14406, 411, 1075)


@needs_outputs
def test_measurement_error():
    e = results.measurement_error()
    assert list(e["error_sd"]) == [0.7588, 0.0197, 1.1435]


def test_every_result_function_has_a_docstring():
    for n in results.names():
        assert (getattr(results, n).__doc__ or "").strip(), n


def test_scorecard_names_real_functions():
    for _, fn, _ in results.SCORECARD:
        assert fn in results.names()


@needs_outputs
def test_model_comparison_is_complete():
    c = results.model_comparison()
    assert len(c) == 48
    assert c["model"].nunique() == 4


@needs_outputs
def test_scores_by_year_and_sensor():
    p = results.skill_by_period().set_index("period")
    assert (p.loc["2015 to 2020", "rmse"], p.loc["2021 to 2025", "rmse"]) == (0.3761, 0.4338)
    assert (p.loc["2015 to 2020", "bias"], p.loc["2021 to 2025", "bias"]) == (-0.1161, 0.1191)
    assert results.skill_by_year()["pairs"].sum() == 2894
    assert results.skill_by_sensor()["pairs"].sum() == 2 * 2894
    d = results.ground_satellite_drift().set_index("quantity")["slope_per_year"]
    assert d["model error (prediction - ground), all seasons"] == 0.0414


@needs_outputs
def test_skill_over_calendar():
    t = results.skill_over_calendar().set_index(["evaluation", "version", "target"])
    row = t.loc[("leave-campaign-out", "", "lai")]
    assert (row["r2_day_of_year_only"], row["error_removed"]) == (0.7315, 0.627)


@needs_outputs
def test_days_apart_within_season_covers_every_pair():
    t = results.error_by_days_apart_within_season().set_index("season")
    assert sum(t.loc["seasons weighted equally", f"pairs_{d}d"] for d in range(4)) == 2894
