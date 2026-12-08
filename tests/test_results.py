"""The headline numbers in README.md and docs/recreating-the-results.md, checked against
the functions in results/. Skipped when the package outputs have not been built."""

import pytest

import results

needs_outputs = pytest.mark.skipif(
    not (results.S8_OUT / "pairs.csv").exists(),
    reason="run docs/recreating-the-results.md first: s8/out/pairs.csv is missing")


@needs_outputs
def test_main_scores_match_the_readme():
    s = results.main_scores()
    assert list(s["target"]) == ["lai", "pai", "lai", "pai"]
    assert s.loc[1, "r2"] == 0.8972 and s.loc[1, "rmse"] == 0.4112
    assert s.loc[2, "r2"] == 0.8078
    assert s.loc[3, "r2"] == 0.7236
    assert s.loc[4, "r2"] == 0.9058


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
