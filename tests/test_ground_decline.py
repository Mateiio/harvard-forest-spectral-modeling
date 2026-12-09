"""The numbers quoted in issues/ground_decline/README.md. Skipped without the extra inputs."""

import pytest

from issues.ground_decline import analysis, inputs

needs_inputs = pytest.mark.skipif(
    not all(p.exists() for p, _ in inputs.EXTRA.values()),
    reason="run `python -m issues.ground_decline fetch` first")


@needs_inputs
def test_leaf_and_wood_trend():
    t = analysis.leaf_and_wood_trend().set_index("part")["slope_per_year"]
    assert (t["winter"], t["peak"], t["leaf"]) == (-0.0244, -0.0452, -0.0325)


@needs_inputs
def test_hemlock_groups():
    assert len(analysis.plot_groups().query("group == 'hemlock-rich'")) == 8
    g = analysis.group_trends().set_index(["group", "season"])
    assert g.loc[("hemlock-rich", "winter"), "slope_per_year"] == -0.0879
    assert g.loc[("other", "winter"), "pai_2015_16"] == 1.40


@needs_inputs
def test_leafless_satellite_difference():
    t = analysis.leafless_satellite().set_index(["group", "scenes", "index"])
    assert t.loc[("hemlock-rich minus other", "leafless", "evi2"), "slope_per_year"] == -0.0032
