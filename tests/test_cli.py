import argparse
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter

from acclingo.cli import main, resolve_executable


def test_resolve_executable_accepts_explicit_path(tmp_path):
    executable = tmp_path / "solver"
    executable.touch(mode=0o755)

    assert resolve_executable(str(executable)) == str(executable)


def test_resolve_executable_rejects_missing_name():
    with pytest.raises(argparse.ArgumentTypeError, match="executable not found"):
        resolve_executable("acclingo-definitely-missing-solver")


def test_cli_help_only_includes_config_option(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    assert "--config" in help_text
    assert "generate-jobs" in help_text
    assert "--memlimit" not in help_text
    assert "--objective" not in help_text
    assert "--tae-args" not in help_text


def test_validate_help_documents_optional_inputs(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["validate", "--help"])

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    assert "parameter_yaml" in help_text
    assert "--solver" in help_text
    assert "--instance" in help_text
    assert "clingo" in help_text


def test_validate_cli_accepts_custom_solver_and_reports_success(tmp_path, capsys):
    parameter_yaml = tmp_path / "parameters.yaml"
    parameter_yaml.write_text(
        "parameters:\n"
        "  mode:\n"
        "    scope: global\n"
        "    type: categorical\n"
        "    choices: [fast]\n",
        encoding="utf-8",
    )
    recorder = tmp_path / "solver.py"
    recorder.write_text("print('accepted')\n", encoding="utf-8")

    status = main(
        [
            "validate",
            str(parameter_yaml),
            "--solver",
            f"{sys.executable} {recorder}",
        ]
    )

    assert status == 0
    assert "Validated 1 parameter case successfully" in capsys.readouterr().out


def test_validate_cli_accepts_custom_instance(tmp_path, capsys):
    parameter_yaml = tmp_path / "parameters.yaml"
    parameter_yaml.write_text(
        "parameters:\n"
        "  mode:\n"
        "    scope: global\n"
        "    type: categorical\n"
        "    choices: [fast]\n",
        encoding="utf-8",
    )
    instance = tmp_path / "custom.lp"
    instance.write_text("custom.\n", encoding="utf-8")
    recorder = tmp_path / "solver.py"
    recorder.write_text(
        "import pathlib, sys\n"
        "print(pathlib.Path(sys.argv[1]).read_text())\n",
        encoding="utf-8",
    )

    status = main(
        [
            "validate",
            str(parameter_yaml),
            "--solver",
            f"{sys.executable} {recorder}",
            "--instance",
            str(instance),
        ]
    )

    assert status == 0
    assert "Validated 1 parameter case successfully" in capsys.readouterr().out


def test_validate_cli_reports_failure_details(tmp_path, capsys):
    parameter_yaml = tmp_path / "parameters.yaml"
    parameter_yaml.write_text(
        "parameters:\n"
        "  mode:\n"
        "    scope: global\n"
        "    type: categorical\n"
        "    choices: [fast]\n",
        encoding="utf-8",
    )
    recorder = tmp_path / "reject.py"
    recorder.write_text(
        "import sys\nprint('solver rejection')\n"
        "print('unsupported option', file=sys.stderr)\nsys.exit(7)\n",
        encoding="utf-8",
    )

    status = main(
        [
            "validate",
            str(parameter_yaml),
            "--solver",
            f"{sys.executable} {recorder}",
        ]
    )

    captured = capsys.readouterr()
    assert status != 0
    assert "mode=fast" in captured.err
    assert "--mode=fast" in captured.err
    assert "solver rejection" in captured.err
    assert "unsupported option" in captured.err


def test_validate_cli_rejects_missing_and_invalid_inputs(tmp_path):
    missing = tmp_path / "missing.yaml"
    with pytest.raises(SystemExit) as missing_info:
        main(["validate", str(missing)])
    assert missing_info.value.code == 2

    invalid = tmp_path / "invalid.yaml"
    invalid.write_text("parameters: [\n", encoding="utf-8")
    status = main(["validate", str(invalid), "--solver", sys.executable])
    assert status == 2

    valid = tmp_path / "valid.yaml"
    valid.write_text(
        "parameters:\n"
        "  mode:\n"
        "    scope: global\n"
        "    type: categorical\n"
        "    choices: [fast]\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as solver_info:
        main(["validate", str(valid), "--solver", "acclingo-missing-solver"])
    assert solver_info.value.code == 2


def test_readme_documents_generate_jobs_options(capsys):
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(
        encoding="utf-8"
    )
    documented_options = (
        "--train-test-set",
        "--all-instances",
        "--template",
        "--sampling-seed",
    )
    for option in documented_options:
        assert option in readme

    with pytest.raises(SystemExit) as exit_info:
        main(["generate-jobs", "--help"])

    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    for option in documented_options:
        assert option in help_text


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
def test_cli_rejects_removed_options(tmp_path, option):
    config_path = tmp_path / "run.yaml"
    config_path.write_text("instance-dir: instances\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exit_info:
        main(["--config", str(config_path), option, "value"])

    assert exit_info.value.code == 2


def test_cli_requires_config(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([])

    assert exit_info.value.code == 2
    assert "--config" in capsys.readouterr().err


def test_cli_rejects_unknown_and_abbreviated_options(tmp_path):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()

    with pytest.raises(SystemExit):
        main(["--inst", str(instance_directory)])
    with pytest.raises(SystemExit):
        main(["--unknown", "value"])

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
            main([alias, value])


def test_cli_main_delegates_config(monkeypatch, tmp_path):
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        "instance-dir: instances\ntae:\n  class: runtime\n",
        encoding="utf-8",
    )
    received: Path | None = None

    class StubACClingo:
        def main(self, config_path: Path) -> object:
            nonlocal received
            received = config_path
            return None

    monkeypatch.setattr("acclingo.acclingo.ACClingo", StubACClingo)

    argv = ["--config", str(config_path)]
    assert main(argv) == 0
    assert received == config_path


def test_cli_passes_settings_to_scenario_and_runner(monkeypatch, tmp_path):
    instance_directory = tmp_path / "instances"
    instance_directory.mkdir()
    (instance_directory / "one.lp").touch()
    config_path = tmp_path / "run.yaml"
    runner_file = tmp_path / "runner.py"
    config_path.write_text(
        f"instance-dir: {instance_directory}\n"
        f"pcs-file: {tmp_path / 'params.yaml'}\n"
        "intensifier: SuccessiveHalving\n"
        "scenario:\n"
        "  seed: 17\n"
        "  walltime_limit: 91\n"
        "  runtime_cutoff: 13\n"
        f"  output_directory: {tmp_path / 'output'}\n"
        "  objectives: runtime\n"
        "  n_trials: 7\n"
        f"tae:\n  class: {runner_file}\n  custom: value\n",
        encoding="utf-8",
    )
    received = {}
    parameter_space = object()

    def create_scenario(**options):
        received["scenario"] = options
        return SimpleNamespace(output_directory=tmp_path / "output")

    def build_runner(scenario, **options):
        received["runner"] = options
        return object()

    class StubFacade:
        def __init__(self, scenario, target_function, overwrite, **options):
            received["facade_options"] = options

        def optimize(self):
            return object()

    monkeypatch.setattr(
        "acclingo.acclingo.load_parameter_space", lambda path: parameter_space
    )
    monkeypatch.setattr("acclingo.acclingo.Scenario", create_scenario)
    monkeypatch.setattr(
        "acclingo.acclingo.SuccessiveHalving",
        lambda scenario: "successive-halving",
    )

    def load_runner(path):
        assert Path(path) == runner_file
        return build_runner

    monkeypatch.setattr("acclingo.acclingo.load_tae_class", load_runner)
    monkeypatch.setattr("acclingo.acclingo.AlgorithmConfigurationFacade", StubFacade)
    monkeypatch.setattr(
        "acclingo.acclingo.format_incumbent_command", lambda *args, **kwargs: ""
    )

    assert main(["--config", str(config_path)]) == 0
    assert received["scenario"] == {
        "configspace": parameter_space,
        "instances": [str((instance_directory / "one.lp").resolve())],
        "seed": 17,
        "walltime_limit": 91,
        "runtime_cutoff": 13,
        "output_directory": str(tmp_path / "output"),
        "objectives": "runtime",
        "n_trials": 7,
    }
    assert received["facade_options"]["intensifier"] == "successive-halving"
    assert "objective" not in received["runner"]
    assert received["runner"]["misc"] == {"custom": "value"}


def test_cli_loads_custom_class_from_its_exact_file(monkeypatch, tmp_path):
    runner_file = tmp_path / "clasp_opt_tae.py"
    runner_file.write_text(
        "from acclingo.tae.clasp_tae import ClaspTAE\n"
        "def helper(): return 'loaded'\n"
        "class CustomRunner(ClaspTAE):\n"
        "    def __init__(self, scenario, ta_bin, runsolver_bin, memlimit, par_factor, misc):\n"
        "        self.marker = helper()\n"
        "        self.options = misc\n",
        encoding="utf-8",
    )
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: [instance.lp]\npcs-file: {tmp_path / 'params.yaml'}\n"
        f"tae:\n  class: {runner_file}\n  custom: value\n",
        encoding="utf-8",
    )
    received = {}

    class StubFacade:
        def __init__(self, scenario, target_function, overwrite, **options):
            received["runner"] = target_function
            received["facade_options"] = options

        def optimize(self):
            return object()

    monkeypatch.setattr("acclingo.acclingo.load_parameter_space", lambda path: object())
    monkeypatch.setattr(
        "acclingo.acclingo.Scenario",
        lambda *args, **kwargs: SimpleNamespace(output_directory=tmp_path / "output"),
    )
    monkeypatch.setattr("acclingo.acclingo.AlgorithmConfigurationFacade", StubFacade)
    monkeypatch.setattr(
        "acclingo.acclingo.format_incumbent_command", lambda *args, **kwargs: ""
    )

    assert main(["--config", str(config_path)]) == 0
    assert type(received["runner"]).__name__ == "CustomRunner"
    assert received["runner"].marker == "loaded"
    assert received["runner"].options == {"custom": "value"}
    assert received["facade_options"] == {}


@pytest.mark.parametrize(
    ("filename", "expected_cost"),
    [("clasp_tae.py", 5.0), ("clasp_opt_tae.py", 0.5)],
)
def test_cli_runs_selected_tae_with_default_smac_objective(
    monkeypatch, tmp_path, filename, expected_cost
):
    instance = tmp_path / "fixture.lp"
    instance.touch()
    bounds = tmp_path / "bounds.csv"
    bounds.write_text("fixture,200\n", encoding="utf-8")
    runner_file = Path(__file__).resolve().parents[1] / "acclingo" / "tae" / filename
    config_path = tmp_path / "run.yaml"
    tae_options = (
        f"  best_known: {bounds}\n  cost_function: deep\n"
        if filename == "clasp_opt_tae.py"
        else ""
    )
    config_path.write_text(
        f"instance-dir: [{instance}]\npcs-file: {tmp_path / 'params.yaml'}\n"
        f"tae:\n  class: {runner_file}\n" + tae_options,
        encoding="utf-8",
    )
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    received = {}

    class StubFacade:
        def __init__(self, scenario, target_function, overwrite, **options):
            received["scenario"] = scenario
            received["runner"] = target_function
            received["facade_options"] = options

        def optimize(self):
            return object()

    monkeypatch.setattr(
        "acclingo.acclingo.load_parameter_space", lambda path: parameter_space
    )
    monkeypatch.setattr("acclingo.acclingo.AlgorithmConfigurationFacade", StubFacade)
    monkeypatch.setattr(
        "acclingo.acclingo.format_incumbent_command", lambda *args, **kwargs: ""
    )

    assert main(["--config", str(config_path)]) == 0
    assert received["scenario"].objectives == "cost"
    assert received["facade_options"] == {}
    result = received["runner"].evaluate_result(
        "OPTIMUM FOUND\nOptimization: 100\nTime : 5.00s\n",
        "runsolver_walltime: 5.000\nrunsolver_cputime: 4.500\n",
        cutoff=10,
        instance=str(instance),
    )
    assert result[1] == expected_cost


def test_cli_rejects_runner_alias(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    config_path = tmp_path / "run.yaml"
    config_path.write_text(
        f"instance-dir: [instance.lp]\npcs-file: {tmp_path / 'params.yaml'}\n"
        "tae:\n  class: runtime\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="TAE class file does not exist"):
        main(["--config", str(config_path)])
