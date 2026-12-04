import contextlib
import gzip
import math
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest
from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter
from smac import Scenario
from smac.runhistory.dataclasses import TrialInfo
from smac.runhistory.enumerations import StatusType
from smac.runner.abstract_runner import AbstractRunner

from acclingo.tae.clasp_tae import ClaspTAE
from acclingo.tae.errors import FatalTAEError
from acclingo.tae.runtime import evaluate_run_result


def test_success_uses_observed_runtime_and_cpu_time():
    result = evaluate_run_result(
        solver_output="SATISFIABLE\nOptimization: 42\nTime : 1.25s\n",
        runsolver_output=(
            "runsolver_walltime: 1.250\nrunsolver_cputime: 1.100\nChild status: 10\n"
        ),
        cutoff=10,
        par_factor=10,
    )

    status, cost, runtime, cpu_time, additional_info = result
    assert status is StatusType.SUCCESS
    assert cost == 1.25
    assert runtime == 1.25
    assert cpu_time == 1.1
    assert additional_info["quality"] == 42
    assert additional_info["exit_code"] == 10


def test_timeout_uses_penalized_runtime_cost():
    status, cost, runtime, cpu_time, additional_info = evaluate_run_result(
        solver_output="s UNKNOWN\n",
        runsolver_output=(
            "runsolver_max_cpu_time_exceeded\n"
            "runsolver_walltime: 10.000\n"
            "runsolver_cputime: 9.500\n"
            "Child status: 137\n"
        ),
        cutoff=10,
        par_factor=5,
    )

    assert status is StatusType.TIMEOUT
    assert cost == 50
    assert runtime == 10
    assert cpu_time == 9.5
    assert additional_info["failure_reason"] == "cutoff"


def test_memory_limit_is_distinguished_from_timeout():
    status, cost, runtime, _, additional_info = evaluate_run_result(
        solver_output="",
        runsolver_output=(
            "runsolver_max_memory_limit_exceeded\nrunsolver_walltime: 3.000\n"
        ),
        cutoff=10,
        par_factor=5,
    )

    assert status is StatusType.MEMORYOUT
    assert cost == 50
    assert runtime == 3
    assert additional_info["failure_reason"] == "memory_limit"


def test_abort_and_crash_have_distinct_failure_reasons():
    aborted = evaluate_run_result(
        solver_output="clingo aborted by signal\n",
        runsolver_output="Child status: 130\n",
        cutoff=10,
        par_factor=5,
    )
    crashed = evaluate_run_result(
        solver_output="internal error\n",
        runsolver_output="Child status: 1\n",
        cutoff=10,
        par_factor=5,
    )

    assert aborted[0] is StatusType.CRASHED
    assert aborted[4]["failure_reason"] == "abort"
    assert crashed[0] is StatusType.CRASHED
    assert crashed[4]["failure_reason"] == "missing_solver_result"
    assert aborted[4]["failure_reason"] != crashed[4]["failure_reason"]


@pytest.mark.parametrize("memlimit", [0, -1])
def test_clasp_tae_rejects_nonpositive_memory_limit(tmp_path, memlimit):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )

    with pytest.raises(ValueError, match="memlimit"):
        ClaspTAE(
            scenario,
            ta_bin="clingo",
            runsolver_bin="runsolver",
            memlimit=memlimit,
        )


@pytest.mark.parametrize("memlimit", [True, 512.0, "512", math.inf, math.nan])
def test_clasp_tae_rejects_invalid_memory_limit_types(tmp_path, memlimit):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )

    with pytest.raises(TypeError, match="memlimit"):
        ClaspTAE(
            scenario,
            ta_bin="clingo",
            runsolver_bin="runsolver",
            memlimit=memlimit,
        )


@pytest.mark.parametrize("par_factor", [True, "5", None, math.inf, math.nan])
def test_clasp_tae_rejects_invalid_penalty_factor_types(tmp_path, par_factor):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )

    with pytest.raises((TypeError, ValueError), match="par_factor"):
        ClaspTAE(
            scenario,
            ta_bin="clingo",
            runsolver_bin="runsolver",
            par_factor=par_factor,
        )


@pytest.mark.parametrize("par_factor", [0, -1, 0.5])
def test_clasp_tae_rejects_penalty_factor_below_one(tmp_path, par_factor):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )

    with pytest.raises(ValueError, match="par_factor"):
        ClaspTAE(
            scenario,
            ta_bin="clingo",
            runsolver_bin="runsolver",
            par_factor=par_factor,
        )


@pytest.mark.parametrize("cutoff", [0, -1, math.inf, math.nan, True, "10"])
def test_clasp_tae_rejects_invalid_scenario_cutoff(tmp_path, cutoff):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    object.__setattr__(scenario, "runtime_cutoff", cutoff)

    with pytest.raises((TypeError, ValueError), match="runtime_cutoff"):
        ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")


def test_clasp_tae_defaults_missing_scenario_cutoff(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    object.__setattr__(scenario, "runtime_cutoff", None)

    runner = ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")

    assert runner.cutoff == 10.0


def make_clasp_tae(tmp_path: Path, misc=None) -> ClaspTAE:
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    return ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver", misc=misc)


def test_parse_parameters_returns_parameter_arguments(tmp_path):
    runner = make_clasp_tae(tmp_path)

    parameter_arguments = runner.parse_parameters(
        {
            "@0:F:backprop": "yes",
            "@0:F:sign": "no",
            "@0:S:deleted": "yes",
            "@0:1:TAG:restarts": "x",
            "@0:2:restarts": 100,
            "@0:unused": None,
        }
    )

    assert parameter_arguments == ["--backprop", "--no-sign", "--restarts=x,100"]


def test_parse_parameters_formats_ordinary_values(tmp_path):
    runner = make_clasp_tae(tmp_path)

    parameter_arguments = runner.parse_parameters({"@0:option": "value"})

    assert parameter_arguments == ["--option=value"]


def test_parse_parameters_ignores_threads_and_solver_entries(tmp_path):
    runner = make_clasp_tae(tmp_path)

    parameter_arguments = runner.parse_parameters(
        {"@0:solver": "clasp", "@1:F:local-restarts": "yes"}
    )

    assert parameter_arguments == ["--local-restarts"]


def test_run_passes_configuration_values_as_discrete_arguments(monkeypatch, tmp_path):
    runner = make_clasp_tae(tmp_path)
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        Path(command[command.index("-w") + 1]).write_text(
            "runsolver_walltime: 1.000\n", encoding="utf-8"
        )
        return SimpleNamespace(stderr="")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)

    runner.run(
        config={
            "@0:spaced": "a b",
            "@0:separator": "x;echo unsafe",
            "@0:substitution": "$(echo unsafe)",
            "@0:quoted": 'say "hi"',
        },
        instance="fixture-instance",
        seed=3,
    )

    command = captured["command"]
    seed_index = command.index("--seed")
    mode_index = command.index("--mode=clingo")
    assert command[seed_index + 2 : mode_index] == [
        "--spaced=a b",
        "--separator=x;echo unsafe",
        "--substitution=$(echo unsafe)",
        '--quoted=say "hi"',
    ]
    assert "shell" not in captured["kwargs"]


def test_clasp_tae_uses_modern_runner_and_keeps_resource_limits(monkeypatch, tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        memlimit=512,
        par_factor=5,
    )
    monkeypatch.chdir(tmp_path)

    command, solver_file, watcher_file = runner._build_cmd(
        {"@0:solver": "clingo", "@0:F:backprop": "yes", "@1:F:local-restarts": "yes"},
        "fixture-instance",
        seed=3,
        cutoff=6,
    )

    assert isinstance(runner, AbstractRunner)
    assert isinstance(command, list)
    assert command[command.index("-C") + 1] == "6"
    assert command[command.index("-M") + 1] == "512"
    for path in (solver_file, watcher_file):
        Path(path).unlink(missing_ok=True)


def test_clasp_tae_run_uses_modern_runner_signature(monkeypatch, tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        par_factor=5,
    )
    solver_file = tmp_path / "solver.out"
    watcher_file = tmp_path / "runsolver.out"
    monkeypatch.setattr(
        runner,
        "_build_cmd",
        lambda *args, **kwargs: (
            "command",
            str(solver_file),
            str(watcher_file),
        ),
    )

    captured = {}

    def fake_run(command, **kwargs):
        captured["kwargs"] = kwargs
        solver_file.write_text("SATISFIABLE\nTime : 2.50s\n", encoding="utf-8")
        watcher_file.write_text(
            "runsolver_walltime: 2.500\nrunsolver_cputime: 2.000\nChild status: 10\n",
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=1, stdout="", stderr="")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)

    result = runner.run(
        config={},
        instance="fixture-instance",
        budget=None,
        seed=3,
        additional_info={},
    )

    assert result[:4] == (StatusType.SUCCESS, 2.5, 2.5, 2.0)
    assert result[4]["exit_code"] == 10
    assert captured["kwargs"] == {
        "capture_output": True,
        "text": True,
        "check": False,
    }


def test_run_raises_fatal_error_when_runsolver_does_not_start(monkeypatch, tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="missing-runsolver",
        par_factor=5,
    )

    def setsid_cannot_exec(command, **kwargs):
        return SimpleNamespace(
            returncode=127,
            stderr="setsid: failed to execute missing-runsolver: No such file",
        )

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", setsid_cannot_exec)

    with pytest.raises(FatalTAEError, match="failed to execute missing-runsolver"):
        runner.run(config={}, instance="fixture-instance", seed=3)


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("setsid"),
        OSError("process communication failed"),
        RuntimeError("communication unavailable"),
    ],
    ids=["launch", "os-error", "runtime-error"],
)
def test_run_propagates_process_errors(monkeypatch, tmp_path, error):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")

    def fail_run(*args, **kwargs):
        raise error

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fail_run)

    with pytest.raises(type(error)) as raised:
        runner.run(config={}, instance="fixture-instance", seed=3)
    assert raised.value is error


def test_run_returns_crashed_when_output_is_invalid_utf8(monkeypatch, tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        par_factor=5,
    )

    def fake_run(command, **kwargs):
        watcher_index = command.index("-w")
        solver_index = command.index("-o")
        watcher_file = Path(command[watcher_index + 1])
        solver_file = Path(command[solver_index + 1])
        watcher_file.write_text(
            "runsolver_walltime: 1.000\nrunsolver_cputime: 1.000\n",
            encoding="utf-8",
        )
        solver_file.write_bytes(b"\xff")
        return SimpleNamespace(stderr="invalid solver output")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)

    result = runner.run(config={}, instance="fixture-instance", seed=3)

    assert result[0] is StatusType.CRASHED
    assert result[1:4] == (50.0, 10.0, 0.0)
    assert result[4]["failure_reason"] == "execution_error"
    assert result[4]["error_type"] == "UnicodeDecodeError"
    assert result[4]["stderr"] == "invalid solver output"


def test_run_normalizes_byte_stderr_and_bounds_it(monkeypatch, tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        par_factor=5,
    )

    def fake_run(command, **kwargs):
        Path(command[command.index("-w") + 1]).write_text(
            "runsolver_walltime: 1.000\n", encoding="utf-8"
        )
        Path(command[command.index("-o") + 1]).write_bytes(b"\xff")
        return SimpleNamespace(stderr=b"stderr-" + (b"x" * 5000))

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)

    result = runner.run(config={}, instance="fixture-instance", seed=3)

    assert result[0] is StatusType.CRASHED
    stderr = result[4]["stderr"]
    assert isinstance(stderr, str)
    assert len(stderr) == 4096
    assert stderr == "stderr-" + ("x" * 4089)


def test_build_cmd_uses_argv_and_isolated_files(tmp_path, monkeypatch):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture instance;echo unsafe.lp"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo binary;echo unsafe",
        runsolver_bin="runsolver binary;echo unsafe",
        memlimit=512,
        misc={"extra_args": ["--text=hello world", "$(echo unsafe)"]},
    )
    monkeypatch.chdir(tmp_path)

    configuration = {"@0:F:backprop": "yes"}
    first = runner._build_cmd(
        configuration, "instance name;echo unsafe.lp", seed=3, cutoff=6
    )
    second = runner._build_cmd(
        configuration, "instance name;echo unsafe.lp", seed=3, cutoff=6
    )

    assert isinstance(first[0], list)
    assert first[0][0] == "setsid"
    assert "runsolver binary;echo unsafe" in first[0]
    assert "clingo binary;echo unsafe" in first[0]
    assert "--text=hello world" in first[0]
    assert "$(echo unsafe)" in first[0]
    assert len({first[1], first[2], second[1], second[2]}) == 4

    for path in (first[1], first[2], second[1], second[2]):
        Path(path).unlink(missing_ok=True)


def test_run_supports_compressed_instance_and_cleans_run_directory(
    tmp_path, monkeypatch
):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture.lp.gz"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        misc={"extra_args": ["--text=hello world", "$(echo unsafe)"]},
    )
    compressed = tmp_path / "fixture.lp.gz"
    with gzip.open(compressed, "wb") as output:
        output.write(b"a :- not b.\n")

    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        watcher = command[command.index("-w") + 1]
        solver = command[command.index("-o") + 1]
        seed_index = command.index("--seed")
        instance_arg = command[seed_index - 1]
        captured["paths"] = (watcher, solver)
        captured["instance_arg"] = instance_arg
        captured["instance_content"] = Path(instance_arg).read_bytes()
        Path(watcher).write_text(
            "runsolver_walltime: 1.000\nrunsolver_cputime: 0.900\nChild status: 10\n",
            encoding="utf-8",
        )
        Path(solver).write_text("SATISFIABLE\nTime : 1.00s\n", encoding="utf-8")
        return SimpleNamespace(stderr="")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)
    result = runner.run(
        config={"@0:F:backprop": "yes"},
        instance=str(compressed),
        seed=3,
    )

    assert result[0] is StatusType.SUCCESS
    assert "--text=hello world" in captured["command"]
    assert "$(echo unsafe)" in captured["command"]
    assert "shell" not in captured["kwargs"]
    instance_arg = captured["instance_arg"]
    assert captured["instance_content"] == b"a :- not b.\n"
    assert not str(instance_arg).endswith(".gz")
    assert Path(instance_arg).name.startswith("instance-")
    assert not Path(instance_arg).exists()
    for path in captured["paths"]:
        assert not Path(path).exists()


def _raise_os_error(command):
    raise OSError("setsid not executable")


def _runsolver_does_not_start(command):
    return SimpleNamespace(returncode=127, stderr="setsid: failed to execute")


def _solver_crashes(command):
    Path(command[command.index("-w") + 1]).write_text(
        "runsolver_walltime: 1.000\n", encoding="utf-8"
    )
    return SimpleNamespace(stderr="")


@pytest.mark.parametrize(
    "failure", [_raise_os_error, _runsolver_does_not_start, _solver_crashes]
)
def test_failed_trial_cleans_up_decompressed_instance(tmp_path, monkeypatch, failure):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")
    compressed = tmp_path / "fixture.lp.gz"
    with gzip.open(compressed, "wb") as output:
        output.write(b"a :- not b.\n")

    captured = {}

    def fake_run(command, **kwargs):
        captured["instance_arg"] = command[command.index("--seed") - 1]
        return failure(command)

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)
    with contextlib.suppress(OSError, FatalTAEError):
        runner.run(config={}, instance=str(compressed), seed=3)

    assert Path(captured["instance_arg"]).name.startswith("instance-")
    assert not Path(captured["instance_arg"]).exists()


@pytest.mark.parametrize(
    "content",
    [b"not gzip data", gzip.compress(b"a.\n")[:-8]],
    ids=["not-gzip", "truncated"],
)
def test_run_raises_fatal_error_for_unreadable_compressed_instance(
    tmp_path, monkeypatch, content
):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")
    compressed = tmp_path / "broken.lp.gz"
    compressed.write_bytes(content)

    def unexpected_run(*args, **kwargs):
        raise AssertionError("solver must not start")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", unexpected_run)

    with pytest.raises(FatalTAEError, match=r"broken\.lp\.gz"):
        runner.run(config={}, instance=str(compressed), seed=3)


def test_compressed_instance_is_streamed_with_bounded_memory(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(scenario, ta_bin="clingo", runsolver_bin="runsolver")
    payload_size = 16 * 1024 * 1024
    line = b"a :- not b.\n"
    payload = line * (payload_size // len(line))
    compressed = tmp_path / "large.lp.gz"
    with gzip.open(compressed, "wb") as output:
        output.write(payload)

    tracemalloc.start()
    try:
        command, _, _ = runner._build_cmd(
            {}, str(compressed), seed=1, cutoff=10, temp_dir=tmp_path
        )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < payload_size // 4
    instance_arg = command[command.index("--seed") - 1]
    assert Path(instance_arg).read_bytes() == payload


def _submit_trial_runner(monkeypatch, tmp_path, solver_output, misc=None):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=10,
        output_directory=tmp_path,
    )
    runner = ClaspTAE(
        scenario,
        ta_bin="clingo",
        runsolver_bin="runsolver",
        par_factor=5,
        misc=misc,
    )

    def fake_run(command, **kwargs):
        Path(command[command.index("-o") + 1]).write_text(
            solver_output, encoding="utf-8"
        )
        Path(command[command.index("-w") + 1]).write_text(
            "runsolver_walltime: 1.000\nrunsolver_cputime: 1.000\n",
            encoding="utf-8",
        )
        return SimpleNamespace(stderr="")

    monkeypatch.setattr("acclingo.tae.clasp_tae.subprocess.run", fake_run)
    trial_info = TrialInfo(
        config=parameter_space.get_default_configuration(),
        instance="fixture-instance",
        seed=3,
    )
    return runner, trial_info


def test_submit_trial_raises_unexpected_tae_errors(monkeypatch, tmp_path):
    runner, trial_info = _submit_trial_runner(monkeypatch, tmp_path, "SATISFIABLE\n")

    def broken_evaluation(*args, **kwargs):
        raise ValueError("defect in result evaluation")

    monkeypatch.setattr(runner, "evaluate_result", broken_evaluation)

    with pytest.raises(ValueError, match="defect in result evaluation"):
        runner.submit_trial(trial_info)
    assert list(runner.iter_results()) == []


def test_submit_trial_queues_solver_crash_as_trial_result(monkeypatch, tmp_path):
    runner, trial_info = _submit_trial_runner(monkeypatch, tmp_path, "")

    runner.submit_trial(trial_info)

    [(queued_info, trial_value)] = list(runner.iter_results())
    assert queued_info == trial_info
    assert trial_value.status is StatusType.CRASHED
    assert trial_value.additional_info["failure_reason"] == "missing_solver_result"


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (True, TypeError),
        (1.5, TypeError),
        ("10", TypeError),
        (0, ValueError),
        (-1, ValueError),
    ],
)
def test_clasp_tae_rejects_invalid_max_failed_trials(tmp_path, value, error):
    with pytest.raises(error, match="max_failed_trials"):
        make_clasp_tae(tmp_path, misc={"max_failed_trials": value})


def test_tenth_crashed_trial_is_queued_and_stops_by_default(monkeypatch, tmp_path):
    runner, trial_info = _submit_trial_runner(monkeypatch, tmp_path, "")

    for _ in range(9):
        runner.submit_trial(trial_info)
    with pytest.raises(StopIteration):
        runner.submit_trial(trial_info)

    statuses = [value.status for _, value in runner.iter_results()]
    assert statuses == [StatusType.CRASHED] * 10


def test_disabled_crash_limit_never_stops(monkeypatch, tmp_path):
    runner, trial_info = _submit_trial_runner(
        monkeypatch, tmp_path, "", misc={"max_failed_trials": None}
    )

    for _ in range(20):
        runner.submit_trial(trial_info)

    assert len(list(runner.iter_results())) == 20


def test_crash_limit_counts_only_cumulative_crashes(monkeypatch, tmp_path):
    runner, trial_info = _submit_trial_runner(
        monkeypatch, tmp_path, "", misc={"max_failed_trials": 2}
    )
    statuses = iter(
        [
            StatusType.CRASHED,
            StatusType.SUCCESS,
            StatusType.TIMEOUT,
            StatusType.MEMORYOUT,
            StatusType.CRASHED,
        ]
    )
    monkeypatch.setattr(
        runner, "run", lambda *args, **kwargs: (next(statuses), 1.0, 1.0, 1.0, {})
    )

    for _ in range(4):
        runner.submit_trial(trial_info)
    with pytest.raises(StopIteration):
        runner.submit_trial(trial_info)

    assert len(list(runner.iter_results())) == 5
