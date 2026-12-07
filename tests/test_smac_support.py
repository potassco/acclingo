import logging
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from ConfigSpace import Configuration, ConfigurationSpace, UniformIntegerHyperparameter
from smac import AlgorithmConfigurationFacade, Scenario
from smac.runhistory.enumerations import StatusType

from acclingo.io.cmd_reader import CMDReader, RunConfiguration
from acclingo.tae.asprin_tae import AsprinTAE
from acclingo.tae.clasp_opt_tae import ClaspOptTAE
from acclingo.tae.clasp_tae import ClaspTAE
from acclingo.tae.errors import FatalTAEError

TAE_DIRECTORY = Path(__file__).resolve().parents[1] / "acclingo" / "tae"
RUNTIME_TAE = TAE_DIRECTORY / "clasp_tae.py"
QUALITY_TAE = TAE_DIRECTORY / "clasp_opt_tae.py"


@pytest.fixture(autouse=True)
def fake_external_executables(tmp_path, monkeypatch):
    for name in ("clingo", "runsolver"):
        executable = tmp_path / name
        executable.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")


def test_command_reader_applies_yaml_and_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instance-dir: instances\n"
        "pcs-file: params.yaml\n"
        "scenario:\n"
        "  runtime_cutoff: 12\n"
        "  walltime_limit: 99\n"
        f"tae:\n  class: {RUNTIME_TAE}\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])

    assert isinstance(args, RunConfiguration)
    assert args.scenario["runtime_cutoff"] == 12
    assert args.scenario["walltime_limit"] == 99
    assert args.memlimit == 2048
    assert args.fn_suffix == ".*"
    assert args.par_factor == 10
    assert args.binary == "clingo"
    assert args.pcs_file == tmp_path / "params.yaml"
    assert args.scenario["output_directory"] == (tmp_path / "smac_output").resolve()
    assert args.runsolver == "runsolver"
    assert args.tae_class == str(RUNTIME_TAE)
    assert args.tae_args == {}
    assert args.intensifier is None
    assert args.scenario["seed"] == 12345
    assert args.verbose_level == logging.INFO
    assert instances == [str(instance_directory / "one.lp")]


def test_command_reader_uses_yaml_instance_and_tae(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    yaml_instances = tmp_path / "yaml-instances"
    yaml_instances.mkdir()
    (yaml_instances / "one.lp").touch()
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    config_path = config_directory / "run.yaml"
    config_path.write_text(
        "instance-dir: yaml-instances\npcs-file: params.yaml\n"
        "tae:\n  class: custom.py\n  mode: clasp\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.instance_dir == yaml_instances
    assert instances == [str(yaml_instances / "one.lp")]
    assert args.tae_class == str(tmp_path / "custom.py")
    assert args.tae_args == {"mode": "clasp"}


def test_custom_runner_with_builtin_filename_keeps_options_unchanged(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instance-dir: [instance.lp]\npcs-file: params.yaml\n"
        "tae:\n  class: clasp_tae.py\n"
        "  encoding: relative/plugin.lp\n",
        encoding="utf-8",
    )

    args, _ = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.tae_class == str(tmp_path / "clasp_tae.py")
    assert args.tae_args == {"encoding": "relative/plugin.lp"}


@pytest.mark.parametrize(
    "option",
    [
        "--instance-dir",
        "--fn-suffix",
        "--cutoff",
        "--memlimit",
        "--ac-budget",
        "--objective",
        "--par-factor",
        "--binary",
        "--pcs-file",
        "--output-dir",
        "--runsolver",
        "--tae-class",
        "--seed",
        "--verbose-level",
        "--tae-args",
    ],
)
def test_command_reader_rejects_removed_options(tmp_path, option, capsys):
    config_path = tmp_path / "run.yaml"
    config_path.write_text("instance-dir: instances\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exit_info:
        CMDReader().read_cmd(["--config", str(config_path), option, "value"])

    assert exit_info.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_command_reader_requires_config(capsys):
    with pytest.raises(SystemExit) as exit_info:
        CMDReader().read_cmd([])

    assert exit_info.value.code == 2
    assert "--config" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("tae_yaml", "error_type", "message"),
    [
        ("", ValueError, "Missing required setting: tae"),
        ("tae: null\n", ValueError, "Missing required setting: tae"),
        ("tae: []\n", TypeError, "Setting 'tae' must be a mapping"),
        ("tae: {}\n", ValueError, "Missing required setting: tae.class"),
        ("tae:\n  class: null\n", ValueError, "Missing required setting: tae.class"),
        ("tae:\n  class: ''\n", ValueError, "must not be empty"),
        ("tae:\n  class: '  '\n", ValueError, "must not be empty"),
        ("tae:\n  class: 123\n", TypeError, "must be a string"),
    ],
)
def test_command_reader_requires_tae_class(tmp_path, tae_yaml, error_type, message):
    config_path = tmp_path / "run.yaml"
    config_path.write_text("instance-dir: [instance.lp]\n" + tae_yaml, encoding="utf-8")

    with pytest.raises(error_type, match=message):
        CMDReader().read_cmd(["--config", str(config_path)])


def test_command_reader_requires_pcs_file(tmp_path):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: [instance.lp]\ntae:\n  class: {RUNTIME_TAE}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Missing required setting: pcs-file"):
        CMDReader().read_cmd(["--config", str(config_path)])


def test_command_reader_allows_class_without_tae_arguments(tmp_path):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: [instance.lp]\npcs-file: params.yaml\n"
        f"tae:\n  class: {RUNTIME_TAE}\n",
        encoding="utf-8",
    )

    args, _ = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.tae_class == str(RUNTIME_TAE)
    assert args.tae_args == {}


@pytest.mark.parametrize(
    ("contents", "error_type", "message"),
    [
        ("", TypeError, "YAML mapping"),
        ("# comment\n", TypeError, "YAML mapping"),
        ("null\n", TypeError, "YAML mapping"),
        ("{}\n", ValueError, "Missing required setting: instance-dir"),
        ("runtime_cutoff: 5\n", ValueError, "Unknown general setting"),
        ("- instance.lp\n", TypeError, "YAML mapping"),
        ("instance-dir: [\n", ValueError, "Invalid YAML"),
    ],
)
def test_command_reader_rejects_invalid_config(tmp_path, contents, error_type, message):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(contents, encoding="utf-8")
    with pytest.raises(error_type, match=message):
        CMDReader().read_cmd(["--config", str(config_path)])


@pytest.mark.parametrize("legacy_key", ["seed", "ac-budget", "cutoff", "output-dir"])
def test_command_reader_rejects_legacy_scenario_keys(tmp_path, legacy_key):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: [fixture.lp]\n{legacy_key}: value\ntae:\n  class: runtime\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"Unknown general setting\(s\):"):
        CMDReader().read_cmd(["--config", str(config_path)])


def test_command_reader_rejects_unsupported_intensifier(tmp_path):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instance-dir: [fixture.lp]\npcs-file: params.yaml\n"
        "intensifier: Hyperband\ntae:\n  class: runtime\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"intensifier.*SuccessiveHalving"):
        CMDReader().read_cmd(["--config", str(config_path)])


def test_command_reader_rejects_missing_config_file(tmp_path):
    with pytest.raises(ValueError, match="Configuration file does not exist"):
        CMDReader().read_cmd(["--config", str(tmp_path / "missing.yaml")])


def test_command_reader_reads_ordinary_yaml_settings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    config_path = config_directory / "run.yaml"
    config_path.write_text(
        "instance-dir: instances\n"
        "fn-suffix: .lp\n"
        "memlimit: 512\n"
        "par-factor: 3\n"
        'binary: "python -m clingo"\n'
        "pcs-file: params.yaml\n"
        "runsolver: runsolver\n"
        "verbose-level: DEBUG\n"
        "intensifier: SuccessiveHalving\n"
        "scenario:\n"
        "  runtime_cutoff: 12\n"
        "  walltime_limit: 99\n"
        "  output_directory: results\n"
        "  seed: 42\n"
        f"tae:\n  class: {QUALITY_TAE}\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])

    assert instances == [str(instance_directory / "one.lp")]
    assert (args.fn_suffix, args.memlimit) == (".lp", 512)
    assert args.par_factor == 3
    assert (args.binary, args.runsolver) == ("python -m clingo", "runsolver")
    assert args.pcs_file == tmp_path / "params.yaml"
    assert args.scenario == {
        "seed": 42,
        "walltime_limit": 99,
        "runtime_cutoff": 12,
        "output_directory": "results",
    }
    assert args.verbose_level == logging.DEBUG
    assert args.intensifier == "SuccessiveHalving"


def test_command_reader_resolves_yaml_paths_from_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    config_path = config_directory / "run.yaml"
    config_path.write_text(
        "instance-dir: [instances/one.lp]\n"
        "pcs-file: params.yaml\n"
        "scenario:\n"
        "  output_directory: results\n"
        "binary: ./clingo\n"
        "runsolver: ./runsolver\n"
        "tae:\n"
        "  class: custom_plugin.py\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])

    assert instances == [str(tmp_path / "instances" / "one.lp")]
    assert args.pcs_file == tmp_path / "params.yaml"
    assert args.scenario["output_directory"] == "results"
    assert args.binary == str(tmp_path / "clingo")
    assert args.runsolver == str(tmp_path / "runsolver")
    assert args.tae_class == str(tmp_path / "custom_plugin.py")


def test_command_reader_preserves_custom_tae_options(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "fixture.lp"
    instance.touch()
    plugin = tmp_path / "custom_plugin.py"
    plugin.write_text("class CustomRunner:\n    pass\n", encoding="utf-8")
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    config = tmp_path / "run.yaml"
    config.write_text(
        "instance-dir: .\n"
        "pcs-file: params.yaml\n"
        f"runsolver: {runsolver}\n"
        "tae:\n"
        "  class: custom_plugin.py\n"
        "  encoding: relative/plugin.lp\n"
        "  ta_bin: plugin-solver\n"
        "  type: custom-type\n"
        "  tae-class: custom-class\n"
        "  tae_class: custom_class\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config)])

    assert args.tae_args == {
        "encoding": "relative/plugin.lp",
        "ta_bin": "plugin-solver",
        "type": "custom-type",
        "tae-class": "custom-class",
        "tae_class": "custom_class",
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

    for alias, value in (
        ("-c", "run.yaml"),
        ("-i", str(instance_directory)),
        ("--instance-directory", str(instance_directory)),
        ("--instance", str(instance_directory)),
        ("--instance-list", str(instance_directory)),
        ("--instances", str(instance_directory)),
        ("-s", ".lp"),
        ("--filename-suffix", ".lp"),
        ("--suffix", ".lp"),
        ("-m", "10"),
        ("--memory-limit", "10"),
        ("-b", "10"),
        ("--wall-clock-limit", "10"),
        ("--wallclock-limit", "10"),
        ("-o", "runtime"),
        ("--run-obj", "runtime"),
        ("--run-objective", "runtime"),
        ("--solver", "clingo"),
        ("-p", "params.yaml"),
        ("--parameter-space", "params.yaml"),
        ("-O", "output"),
        ("-r", "runsolver"),
        ("--tae", "runtime"),
        ("--verbose", "INFO"),
        ("--tae-options", "{}"),
    ):
        with pytest.raises(SystemExit):
            CMDReader().read_cmd([alias, value])


@pytest.mark.parametrize(
    "legacy_setting",
    [
        "instances",
        "instance-directory",
        "instance-list",
        "instance_dir",
        "filename-suffix",
        "suffix",
        "fn_suffix",
        "memory-limit",
        "wall-clock-limit",
        "wallclock-limit",
        "ac_budget",
        "run-obj",
        "run-objective",
        "objective",
        "run_obj",
        "par_factor",
        "solver",
        "parameter-space",
        "pcs_file",
        "output_dir",
        "tae-class",
        "tae_class",
        "tae-args",
        "tae-options",
        "tae_args",
        "verbose",
        "verbose_level",
        "target-runner",
        "target_runner",
    ],
)
def test_command_reader_rejects_legacy_yaml_names(tmp_path, legacy_setting):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: instances\n{legacy_setting}: ignored\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Unknown general setting"):
        CMDReader().read_cmd(["--config", str(config_path)])


@pytest.mark.parametrize(
    "legacy_setting",
    ["type", "tae-class", "tae_class", "cost-function", "best-known", "quality"],
)
def test_builtin_runner_rejects_unknown_tae_yaml_names(
    tmp_path, monkeypatch, legacy_setting
):
    monkeypatch.chdir(tmp_path)
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: instances\npcs-file: params.yaml\n"
        f"tae:\n  class: {RUNTIME_TAE}\n  {legacy_setting}: ignored\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])
    assert args.tae_args == {legacy_setting: "ignored"}
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(parameter_space, instances=instances)

    with pytest.raises(ValueError, match=r"Unknown.*TAE setting"):
        ClaspTAE(
            scenario, ta_bin="clingo", runsolver_bin="runsolver", misc=args.tae_args
        )


@pytest.mark.parametrize("prefix", ["", "~/"])
def test_quality_runner_resolves_paths_at_initialization(tmp_path, monkeypatch, prefix):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    encoding_path = tmp_path / "encoding.lp"
    encoding_path.touch()
    (tmp_path / "bounds.csv").write_text("one,100\n", encoding="utf-8")
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(parameter_space, instances=["one.lp"])

    runner = ClaspOptTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        misc={"encoding": prefix + "encoding.lp", "best_known": prefix + "bounds.csv"},
    )

    assert runner.encoding == str(encoding_path.resolve())
    assert runner.best_known == {"one": 100.0}
    other_directory = tmp_path / "other"
    other_directory.mkdir()
    monkeypatch.chdir(other_directory)
    command, _, _ = runner._build_cmd({}, "one.lp", seed=1, cutoff=1, temp_dir=tmp_path)
    assert str(encoding_path.resolve()) in command


@pytest.mark.parametrize("prefix", ["", "~/"])
def test_command_reader_preserves_tae_settings(tmp_path, monkeypatch, prefix):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    (tmp_path / "encoding.lp").touch()
    (tmp_path / "bounds.csv").write_text("one.lp,100\n", encoding="utf-8")
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    config_directory = tmp_path / "config"
    config_directory.mkdir()
    config_path = config_directory / "run.yaml"
    config_path.write_text(
        "instance-dir: instances\n"
        "pcs-file: params.yaml\n"
        "tae:\n"
        f"  class: {QUALITY_TAE}\n"
        f"  encoding: {prefix}encoding.lp\n"
        "  mode: clingo\n"
        "  extra_args: ['--heuristic=domain']\n"
        "  cost_function: deep\n"
        f"  best_known: {prefix}bounds.csv\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.tae_args == {
        "encoding": prefix + "encoding.lp",
        "mode": "clingo",
        "extra_args": ["--heuristic=domain"],
        "cost_function": "deep",
        "best_known": prefix + "bounds.csv",
    }
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(parameter_space, instances=instances)
    runner = ClaspOptTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        misc=args.tae_args,
    )
    assert runner.encoding == str((tmp_path / "encoding.lp").resolve())
    assert runner.best_known == {"one.lp": 100.0}
    assert args.tae_args["encoding"] == prefix + "encoding.lp"
    assert args.tae_args["best_known"] == prefix + "bounds.csv"


def test_builtin_runner_rejects_invalid_tae_settings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    runsolver = tmp_path / "runsolver"
    runsolver.touch(mode=0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: instances\npcs-file: params.yaml\n"
        f"tae:\n  class: {RUNTIME_TAE}\n  extra_args: --heuristic=domain\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(parameter_space, instances=instances)
    with pytest.raises(ValueError, match="extra_args must be a list of strings"):
        ClaspTAE(
            scenario, ta_bin="clingo", runsolver_bin="runsolver", misc=args.tae_args
        )


def test_runtime_runner_rejects_quality_settings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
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
        "instance-dir: instances\npcs-file: params.yaml\ntae:\n"
        f"  class: {RUNTIME_TAE}\n  best_known: bounds.csv\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(parameter_space, instances=instances)
    with pytest.raises(ValueError, match=r"Unknown TAE setting.*best_known"):
        ClaspTAE(
            scenario, ta_bin="clingo", runsolver_bin="runsolver", misc=args.tae_args
        )


def test_command_reader_accepts_tae_quality_options(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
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
        "instance-dir: instances\n"
        "pcs-file: params.yaml\n"
        "tae:\n"
        f"  class: {QUALITY_TAE}\n"
        "  cost_function: deep\n"
        "  best_known: bounds.csv\n",
        encoding="utf-8",
    )

    args, _ = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.tae_args["cost_function"] == "deep"
    assert args.tae_args["best_known"] == "bounds.csv"


def test_command_reader_rejects_unknown_yaml_setting_and_invalid_type(tmp_path):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()

    unknown_config = tmp_path / "unknown.yaml"
    unknown_config.write_text(
        "instance-dir: instances\nmispelled-cutoff: 1\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Unknown general setting"):
        CMDReader().read_cmd(["--config", str(unknown_config)])

    invalid_config = tmp_path / "invalid.yaml"
    invalid_config.write_text(
        f"instance-dir: instances\nscenario: []\ntae:\n  class: {RUNTIME_TAE}\n",
        encoding="utf-8",
    )
    with pytest.raises(TypeError, match="scenario"):
        CMDReader().read_cmd(["--config", str(invalid_config)])


def test_command_reader_resolves_instance_list_entries_relative_to_cwd(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    instance_directory = tmp_path / "lists"
    instance_directory.mkdir()
    instance_path = tmp_path / "nested.lp"
    instance_path.touch()
    list_path = instance_directory / "instances.txt"
    list_path.write_text("nested.lp\n", encoding="utf-8")
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: {list_path}\npcs-file: params.yaml\n"
        f"tae:\n  class: {RUNTIME_TAE}\n",
        encoding="utf-8",
    )

    args, instances = CMDReader().read_cmd(["--config", str(config_path)])

    assert args.instance_dir == list_path.resolve()
    assert instances == [str(instance_path.resolve())]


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
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: {instance_directory}\n"
        "pcs-file: params.yaml\n"
        "scenario:\n"
        "  walltime_limit: 42\n"
        "  runtime_cutoff: 7\n"
        f"  output_directory: {tmp_path / 'smac-output'}\n"
        "  objectives: runtime\n"
        "  n_trials: 7\n"
        f"tae:\n  class: {RUNTIME_TAE}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        ["acclingo", "--config", str(config_path)],
    )

    args, instances = CMDReader().read_cmd()

    assert instances == [str(instance_path)]
    assert args.runsolver == "runsolver"
    assert args.scenario == {
        "seed": 12345,
        "walltime_limit": 42,
        "runtime_cutoff": 7,
        "output_directory": str(tmp_path / "smac-output"),
        "objectives": "runtime",
        "n_trials": 7,
    }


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


def _runtime_scenario(tmp_path, n_trials):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    return Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        seed=17,
        walltime_limit=30,
        n_trials=n_trials,
        # SMAC's default inf crash cost breaks surrogate training; the production value is deferred.
        crash_cost=100.0,
        output_directory=tmp_path / "smac-output",
    )


def _build_runner(runner_class, scenario, tmp_path, **settings):
    misc = dict(settings)
    if runner_class is ClaspOptTAE:
        bounds = tmp_path / "bounds.csv"
        bounds.write_text("fixture-instance,1\n", encoding="utf-8")
        misc["best_known"] = str(bounds)
    return runner_class(scenario, ta_bin="clingo", runsolver_bin="runsolver", misc=misc)


@pytest.mark.parametrize("runner_class", [ClaspTAE, ClaspOptTAE, AsprinTAE])
def test_fatal_tae_error_stops_optimization_without_recording_crash(
    monkeypatch, tmp_path, runner_class
):
    scenario = _runtime_scenario(tmp_path, n_trials=5)
    runner = _build_runner(runner_class, scenario, tmp_path)

    def missing_runsolver(command, **kwargs):
        return SimpleNamespace(
            returncode=127, stderr="setsid: failed to execute runsolver"
        )

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", missing_runsolver)
    facade = AlgorithmConfigurationFacade(
        scenario, target_function=runner, overwrite=True
    )

    with pytest.raises(FatalTAEError, match="failed to execute runsolver"):
        facade.optimize()
    assert StatusType.CRASHED not in {
        value.status for value in facade.runhistory.values()
    }


def test_solver_crash_is_recorded_and_optimization_continues(monkeypatch, tmp_path):
    scenario = _runtime_scenario(tmp_path, n_trials=3)
    runner = _build_runner(ClaspTAE, scenario, tmp_path)
    solver_outputs = iter(["", "SATISFIABLE\n", "SATISFIABLE\n"])

    def crash_then_solve(command, **kwargs):
        Path(command[command.index("-o") + 1]).write_text(
            next(solver_outputs), encoding="utf-8"
        )
        Path(command[command.index("-w") + 1]).write_text(
            "runsolver_walltime: 1.000\nrunsolver_cputime: 1.000\n",
            encoding="utf-8",
        )
        return SimpleNamespace(stderr="")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", crash_then_solve)
    facade = AlgorithmConfigurationFacade(
        scenario, target_function=runner, overwrite=True
    )

    facade.optimize()

    statuses = [value.status for value in facade.runhistory.values()]
    assert statuses == [StatusType.CRASHED, StatusType.SUCCESS, StatusType.SUCCESS]


@pytest.mark.parametrize("runner_class", [ClaspTAE, ClaspOptTAE, AsprinTAE])
def test_crash_limit_stops_optimization_after_recording_last_crash(
    monkeypatch, tmp_path, runner_class
):
    scenario = _runtime_scenario(tmp_path, n_trials=10)
    runner = _build_runner(runner_class, scenario, tmp_path, max_failed_trials=2)
    launches = []

    def solver_crashes(command, **kwargs):
        launches.append(command)
        Path(command[command.index("-w") + 1]).write_text(
            "runsolver_walltime: 1.000\nrunsolver_cputime: 1.000\n",
            encoding="utf-8",
        )
        return SimpleNamespace(stderr="")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", solver_crashes)
    facade = AlgorithmConfigurationFacade(
        scenario, target_function=runner, overwrite=True
    )

    facade.optimize()

    statuses = [value.status for value in facade.runhistory.values()]
    assert statuses == [StatusType.CRASHED, StatusType.CRASHED]
    assert len(launches) == 2
