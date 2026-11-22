from pathlib import Path

from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter
from smac import Scenario
from smac.runhistory.enumerations import StatusType
from smac.runner.abstract_runner import AbstractRunner

from acclingo.tae.asprin_tae import AsprinTAE
from acclingo.tae.plugins import load_target_runner


def make_scenario(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    return Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path / "output",
    )


def make_runner(tmp_path, misc=None):
    return AsprinTAE(
        make_scenario(tmp_path),
        ta_bin="asprin",
        runsolver_bin="runsolver",
        par_factor=5,
        misc=misc,
    )


def test_asprin_requires_optimum_for_success(tmp_path):
    runner = make_runner(tmp_path)

    result = runner.evaluate_result(
        "SATISFIABLE\nTime : 2.00s\n",
        "runsolver_walltime: 2.000\nrunsolver_cputime: 1.800\n",
        cutoff=10,
        instance="fixture-instance",
    )

    assert result[:4] == (StatusType.TIMEOUT, 50, 2.0, 1.8)
    assert result[4]["failure_reason"] == "not_optimal"


def test_asprin_optimum_is_success_and_extra_args_reach_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = make_runner(tmp_path, {"extra_args": ["--asprin-mode=optN"]})

    result = runner.evaluate_result(
        "OPTIMUM FOUND\nOptimization: 4\nTime : 2.00s\n",
        "runsolver_walltime: 2.000\nrunsolver_cputime: 1.800\n",
        cutoff=10,
        instance="fixture-instance",
    )
    command, solver_file, watcher_file, config_file = runner.build_cmd(
        {"@0:solver": "clasp3", "@1:F:backprop": "yes"},
        "fixture-instance",
        seed=3,
        cutoff=10,
    )

    assert result[:4] == (StatusType.SUCCESS, 2.0, 2.0, 1.8)
    assert "--asprin-mode=optN" in command
    for path in (solver_file, watcher_file, config_file):
        Path(path).unlink(missing_ok=True)


def test_bundled_asprin_plugin_loads_through_runner_factory(tmp_path):
    scenario = make_scenario(tmp_path)
    plugin_path = Path(__file__).parent / "tae" / "asprin_tae.py"

    runner = load_target_runner(
        plugin_path,
        scenario,
        {"extra_args": ["--asprin-mode=optN"]},
        runner_options={
            "ta_bin": "asprin",
            "runsolver_bin": "runsolver",
            "memlimit": 512,
            "run_obj": "runtime",
            "par_factor": 5,
        },
    )

    assert isinstance(runner, AbstractRunner)
