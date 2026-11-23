import csv
import math
from pathlib import Path

import pytest
from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter
from smac import Scenario
from smac.runhistory.enumerations import StatusType
from smac.runner.abstract_runner import AbstractRunner

from acclingo.tae.clasp_opt_tae import ClaspOptTAE
from acclingo.tae.plugins import load_target_runner
from acclingo.tae.quality import calculate_quality_cost


def test_diverse_cost_scales_runtime_by_quality_difference():
    cost = calculate_quality_cost(
        cost_function="diverse",
        status=StatusType.SUCCESS,
        runtime=2,
        quality=110,
        cutoff=10,
        par_factor=10,
        best_known=100,
    )

    assert cost == 22


def test_deep_cost_combines_normalized_runtime_and_quality():
    cost = calculate_quality_cost(
        cost_function="deep",
        status=StatusType.SUCCESS,
        runtime=5,
        quality=100,
        cutoff=10,
        par_factor=10,
        best_known=200,
    )

    assert cost == 0.5


def test_deep_zero_quality_uses_legacy_fallback():
    cost = calculate_quality_cost(
        cost_function="deep",
        status=StatusType.SUCCESS,
        runtime=5,
        quality=0,
        cutoff=10,
        par_factor=10,
        best_known=200,
    )

    assert cost == 0.5 + 1 - math.log2(200 / 0.1)


def test_unsuccessful_quality_run_uses_formula_specific_penalty():
    diverse_cost = calculate_quality_cost(
        cost_function="diverse",
        status=StatusType.TIMEOUT,
        runtime=10,
        quality=None,
        cutoff=10,
        par_factor=10,
        best_known=100,
    )
    deep_cost = calculate_quality_cost(
        cost_function="deep",
        status=StatusType.CRASHED,
        runtime=10,
        quality=None,
        cutoff=10,
        par_factor=10,
        best_known=100,
    )

    assert diverse_cost == 100
    assert deep_cost == 10


def test_quality_runner_uses_instance_bound_and_legacy_formula(tmp_path):
    bounds_path = tmp_path / "bounds.csv"
    with bounds_path.open("w", encoding="utf-8", newline="") as bounds_file:
        csv.writer(bounds_file).writerow(["fixture.lp", "200"])
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture.lp"],
        objectives="quality",
        runtime_cutoff=10,
        output_directory=tmp_path / "output",
    )
    runner = ClaspOptTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        misc={"best_known": str(bounds_path), "cost_function": "deep"},
    )

    result = runner.evaluate_result(
        "OPTIMUM FOUND\nOptimization: 100\nTime : 5.00s\n",
        "runsolver_walltime: 5.000\nrunsolver_cputime: 4.500\n",
        cutoff=10,
        instance="fixture.lp",
    )

    assert result[:4] == (StatusType.SUCCESS, 0.5, 5.0, 4.5)


def test_quality_runner_requires_yaml_best_known(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture.lp"],
        objectives="quality",
        output_directory=tmp_path / "output",
    )

    with pytest.raises(ValueError, match=r"tae\.best_known"):
        ClaspOptTAE(
            scenario,
            ta_bin="clingo",
            runsolver_bin="runsolver",
        )


def test_quality_runner_rejects_missing_instance_bounds(tmp_path):
    bounds_path = tmp_path / "bounds.csv"
    bounds_path.write_text("other.lp,100\n", encoding="utf-8")
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture.lp"],
        objectives="quality",
        runtime_cutoff=10,
        output_directory=tmp_path / "output",
    )

    with pytest.raises(
        ValueError, match=r"Missing best-known quality bounds.*fixture\.lp"
    ):
        ClaspOptTAE(
            scenario,
            ta_bin="clingo",
            runsolver_bin="runsolver",
            misc={"best_known": str(bounds_path)},
        )


def test_quality_runner_accepts_bounds_without_instance_extension(tmp_path):
    bounds_path = tmp_path / "bounds.csv"
    bounds_path.write_text("fixture,100\n", encoding="utf-8")
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture.lp"],
        objectives="quality",
        runtime_cutoff=10,
        output_directory=tmp_path / "output",
    )

    runner = ClaspOptTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        misc={"best_known": str(bounds_path)},
    )

    assert runner.best_known["fixture"] == 100


def test_bundled_quality_plugin_loads_through_runner_factory(tmp_path):
    bounds_path = tmp_path / "bounds.csv"
    bounds_path.write_text("fixture.lp,100\n", encoding="utf-8")
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture.lp"],
        objectives="quality",
        runtime_cutoff=10,
        output_directory=tmp_path / "output",
    )
    plugin_path = Path(__file__).parent / "tae" / "clasp_opt_tae.py"

    runner = load_target_runner(
        plugin_path,
        scenario,
        {"best_known": str(bounds_path), "cost_function": "deep"},
        runner_options={
            "ta_bin": "clingo",
            "runsolver_bin": "runsolver",
            "memlimit": 512,
            "par_factor": 5,
        },
    )

    assert isinstance(runner, AbstractRunner)
