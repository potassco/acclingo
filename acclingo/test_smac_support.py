import os
from pathlib import Path

import pytest
from ConfigSpace import Configuration, ConfigurationSpace, UniformIntegerHyperparameter
from smac import AlgorithmConfigurationFacade, Scenario
from smac.runhistory.enumerations import StatusType

from acclingo.io.cmd_reader import CMDReader, RunConfiguration
from acclingo.smac_support import build_scenario
from acclingo.tae.clasp_tae import ClaspTAE


@pytest.fixture(autouse=True)
def fake_external_executables(tmp_path, monkeypatch):
    for name in ("clingo", "runsolver"):
        executable = tmp_path / name
        executable.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")


def test_command_reader_applies_yaml_and_cli_precedence(tmp_path):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instance-dir: instances\ncutoff: 12\nac-budget: 99\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(
        ["--config", str(config_path), "--cutoff", "7"]
    )

    assert isinstance(args, RunConfiguration)
    assert args.cutoff == 7
    assert args.ac_budget == 99
    assert args.memlimit == 2048
    assert instances == [str(instance_directory / "one.lp")]


def test_custom_plugin_tae_values_pass_through_unchanged(tmp_path):
    instance = tmp_path / "fixture.lp"
    instance.touch()
    plugin = tmp_path / "custom_plugin.py"
    plugin.write_text("def target_function(): pass\n", encoding="utf-8")
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    config = tmp_path / "run.yaml"
    config.write_text(
        "instance-dir: .\n"
        f"runsolver: {runsolver}\n"
        "tae-class: custom_plugin.py\n"
        "tae:\n"
        "  encoding: relative/plugin.lp\n"
        "  ta_bin: plugin-solver\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config)])

    assert args.tae_args == {
        "encoding": "relative/plugin.lp",
        "ta_bin": "plugin-solver",
    }
    assert str(instance.resolve()) in instances


def test_command_reader_rejects_unknown_and_abbreviated_options(tmp_path):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()

    with pytest.raises(SystemExit):
        CMDReader().read_cmd(["--inst", str(instance_directory)])
    with pytest.raises(SystemExit):
        CMDReader().read_cmd(["--unknown", "value"])


def test_command_reader_structured_builtin_tae_settings_resolve_relative_paths(tmp_path, monkeypatch):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    (tmp_path / "encoding.lp").touch()
    (tmp_path / "bounds.csv").write_text("one.lp,100\n", encoding="utf-8")
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instances: instances\n"
        "run-obj: quality\n"
        "tae-args:\n"
        "  encoding: encoding.lp\n"
        "  mode: clingo\n"
        "  extra_args: ['--heuristic=domain']\n"
        "  cost_function: deep\n"
        "  best_known: bounds.csv\n",
        encoding="utf-8",
    )

    args, _ = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.tae_args == {
        "encoding": str((tmp_path / "encoding.lp").resolve()),
        "mode": "clingo",
        "extra_args": ["--heuristic=domain"],
        "cost_function": "deep",
        "best_known": str((tmp_path / "bounds.csv").resolve()),
    }


def test_command_reader_rejects_invalid_builtin_tae_settings(tmp_path, monkeypatch):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instances: instances\n"
        "tae-args:\n"
        "  extra_args: --heuristic=domain\n",
        encoding="utf-8",
    )

    with pytest.raises(TypeError, match="extra_args must be a list of strings"):
        CMDReader().read_cmd(["--config", str(config_path)])


def test_command_reader_rejects_quality_settings_with_runtime_objective(tmp_path, monkeypatch):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    bounds = tmp_path / "bounds.csv"
    bounds.write_text("one.lp,100\n", encoding="utf-8")
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instances: instances\n"
        "run-obj: runtime\n"
        "tae-args:\n"
        "  best_known: bounds.csv\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Quality TAE settings require the 'quality' objective"):
        CMDReader().read_cmd(["--config", str(config_path)])


def test_command_reader_accepts_nested_quality_settings(tmp_path, monkeypatch):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    bounds = tmp_path / "bounds.csv"
    bounds.write_text("one.lp,100\n", encoding="utf-8")
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instances: instances\n"
        "run-obj: quality\n"
        "tae:\n"
        "  quality:\n"
        "    cost_function: deep\n"
        "    best_known: bounds.csv\n",
        encoding="utf-8",
    )

    args, _ = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.tae_args["quality"]["cost_function"] == "deep"
    assert args.tae_args["quality"]["best_known"] == str(bounds.resolve())


def test_command_reader_rejects_unknown_yaml_setting_and_invalid_type(tmp_path):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()

    unknown_config = tmp_path / "unknown.yaml"
    unknown_config.write_text(
        "instances: instances\nmispelled-cutoff: 1\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Unknown general setting"):
        CMDReader().read_cmd(["--config", str(unknown_config)])

    invalid_config = tmp_path / "invalid.yaml"
    invalid_config.write_text("instances: instances\ncutoff: lots\n", encoding="utf-8")
    with pytest.raises(TypeError, match="cutoff"):
        CMDReader().read_cmd(["--config", str(invalid_config)])


def test_command_reader_resolves_instance_list_entries_relative_to_list(tmp_path):
    instance_directory = tmp_path / "lists"
    instance_directory.mkdir()
    instance_path = instance_directory / "nested.lp"
    instance_path.touch()
    list_path = instance_directory / "instances.txt"
    list_path.write_text("nested.lp\n", encoding="utf-8")

    args, instances = CMDReader().read_cmd(["--instance-dir", str(list_path)])

    assert args.instance_dir == list_path.resolve()
    assert instances == [str(instance_path.resolve())]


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
            "--instance-dir",
            str(instance_directory),
            "--ac-budget",
            "42",
            "--cutoff",
            "7",
            "--output-dir",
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
