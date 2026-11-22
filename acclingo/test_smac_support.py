from pathlib import Path

from ConfigSpace import Configuration, ConfigurationSpace, UniformIntegerHyperparameter
from smac import AlgorithmConfigurationFacade, Scenario
from smac.runhistory.enumerations import StatusType

from acclingo.io.cmd_reader import CMDReader
from acclingo.smac_support import build_scenario
from acclingo.tae.clasp_tae import ClaspTAE


def test_build_scenario_maps_modern_smac_settings(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    output_directory = tmp_path / "smac-output"
    instances = ["instance-1.lp", "instance-2.lp"]

    scenario = build_scenario(
        parameter_space,
        instances,
        objective="quality",
        seed=17,
        wallclock_limit=91,
        runtime_cutoff=13,
        output_directory=output_directory,
    )

    assert scenario.configspace is parameter_space
    assert scenario.instances == instances
    assert scenario.objectives == "quality"
    assert scenario.seed == 17
    assert scenario.walltime_limit == 91
    assert scenario.runtime_cutoff == 13
    assert scenario.output_directory == output_directory


def test_algorithm_configuration_facade_returns_incumbent(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    output_directory = tmp_path / "smac-output"
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="quality",
        seed=17,
        walltime_limit=10,
        n_trials=1,
        output_directory=output_directory,
    )

    def target_function(config, seed, instance):
        return float(config["x"])

    facade = AlgorithmConfigurationFacade(
        scenario,
        target_function=target_function,
        overwrite=True,
    )

    incumbent = facade.optimize()

    assert isinstance(incumbent, Configuration)
    assert output_directory.is_dir()


def test_command_reader_returns_flat_instances_and_modern_scenario_inputs(
    monkeypatch,
    tmp_path,
):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    instance_path = instance_directory / "one.lp"
    instance_path.touch()
    monkeypatch.setattr(
        "sys.argv",
        [
            "acclingo",
            "--instance_dir",
            str(instance_directory),
            "--ac_budget",
            "42",
            "--cutoff",
            "7",
            "--output_dir",
            str(tmp_path / "smac-output"),
        ],
    )

    args, instances = CMDReader().read_cmd()

    assert instances == [str(instance_path)]
    assert args.ac_budget == 42
    assert args.cutoff == 7
    assert args.output_dir == tmp_path / "smac-output"
    assert args.runsolver == "runsolver"


def test_facade_runs_clasp_abstract_runner_and_returns_incumbent(monkeypatch, tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    output_directory = tmp_path / "smac-output"
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        seed=17,
        walltime_limit=10,
        n_trials=1,
        output_directory=output_directory,
    )
    runner = ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")
    monkeypatch.setattr(
        runner,
        "run",
        lambda config, instance=None, budget=None, seed=None, additional_info=None: (
            StatusType.SUCCESS,
            1.0,
            0.1,
            0.1,
            {},
        ),
    )

    facade = AlgorithmConfigurationFacade(
        scenario,
        target_function=runner,
        overwrite=True,
    )
    incumbent = facade.optimize()

    assert isinstance(incumbent, Configuration)
    assert output_directory.is_dir()
