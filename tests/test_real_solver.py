import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from smac.runhistory.enumerations import StatusType

from acclingo.tae.runtime import evaluate_run_result
from tests.real_solver import (
    SolverPrerequisiteError,
    resolve_real_solver_prerequisites,
)


def require_real_solver():
    try:
        return resolve_real_solver_prerequisites()
    except SolverPrerequisiteError as error:
        if os.environ.get("ACCLINGO_REQUIRE_REAL_SOLVER") == "1":
            pytest.fail(str(error), pytrace=False)
        pytest.skip(str(error))


@pytest.fixture
def real_solver():
    return require_real_solver()


@pytest.mark.parametrize("required", [False, True])
def test_missing_solver_skips_locally_and_fails_when_required(monkeypatch, required):
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("ACCLINGO_CLINGO_BIN", raising=False)
    monkeypatch.delenv("ACCLINGO_RUNSOLVER_BIN", raising=False)
    monkeypatch.setenv("ACCLINGO_REQUIRE_REAL_SOLVER", "1" if required else "0")

    exception = pytest.fail.Exception if required else pytest.skip.Exception
    with pytest.raises(exception, match="Missing clingo"):
        require_real_solver()


def test_missing_clingo_prerequisite_names_how_to_install(tmp_path):
    with pytest.raises(SolverPrerequisiteError, match="ACCLINGO_CLINGO_BIN"):
        resolve_real_solver_prerequisites(
            clingo_bin="missing-clingo",
            runsolver_bin=str(tmp_path / "missing-runsolver"),
            environ={"PATH": ""},
        )


def test_clingo_version_must_report_major_version_5(tmp_path):
    clingo = tmp_path / "clingo"
    clingo.write_text("#!/bin/sh\necho 'clingo version 4.6.0'\n", encoding="utf-8")
    clingo.chmod(0o755)

    runsolver = tmp_path / "runsolver"
    runsolver.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    runsolver.chmod(0o755)

    with pytest.raises(SolverPrerequisiteError, match="clingo 5"):
        resolve_real_solver_prerequisites(
            clingo_bin=str(clingo),
            runsolver_bin=str(runsolver),
            environ={},
        )


def test_real_solver_smoke_is_bounded_and_skips_actionably(tmp_path, real_solver):
    clingo, runsolver = real_solver
    instance = tmp_path / "smoke.lp"
    instance.write_text("a :- not b. b :- not a.\n", encoding="utf-8")
    watcher = tmp_path / "watcher.log"
    solver_output = tmp_path / "solver.log"

    command = [
        str(runsolver),
        "-C",
        "5",
        "-M",
        "512",
        "-w",
        str(watcher),
        "-o",
        str(solver_output),
        str(clingo),
        "--seed",
        "1",
        str(instance),
        "--quiet=2",
        "--stats",
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=10)

    assert completed.returncode == 0, completed.stderr
    solver_text = solver_output.read_text(encoding="utf-8")
    watcher_text = watcher.read_text(encoding="utf-8")
    assert "SATISFIABLE" in solver_text
    assert "runsolver_walltime:" in watcher_text
    assert "runsolver_cputime:" in watcher_text
    status, cost, runtime, cpu_time, _ = evaluate_run_result(
        solver_text, watcher_text, cutoff=5
    )
    assert status is StatusType.SUCCESS
    assert cost == runtime
    assert math.isfinite(runtime) and runtime >= 0
    assert math.isfinite(cpu_time) and cpu_time >= 0


def test_maintained_parameter_files_validate_with_clingo_5(tmp_path, real_solver):
    clingo, _ = real_solver
    from acclingo.configspace import (
        discover_maintained_parameter_files,
        validate_parameter_space,
    )

    instance = tmp_path / "instance.lp"
    instance.write_text("a.\n", encoding="utf-8")

    for parameter_file in discover_maintained_parameter_files():
        results = validate_parameter_space(
            parameter_file,
            solver=str(clingo),
            instance=instance,
            timeout=5,
            num_interior_samples=1,
        )
        assert results
        assert all(result.status == "accepted" for result in results)


def test_representative_params_configuration_runs_with_clingo_5(tmp_path, real_solver):
    clingo, _ = real_solver
    from acclingo.configspace import (
        configuration_to_solver_options,
        load_parameter_space,
    )

    repository_root = Path(__file__).resolve().parents[1]
    parameter_space = load_parameter_space(
        repository_root / "acclingo" / "resources" / "pcs" / "all_params.yaml"
    )
    default_configuration = parameter_space.get_default_configuration()

    non_default_configuration = parameter_space.get_default_configuration()
    non_default_configuration["@0:N:backprop"] = False

    instance = tmp_path / "representative.lp"
    instance.write_text("a.\n", encoding="utf-8")

    for configuration in (default_configuration, non_default_configuration):
        options = configuration_to_solver_options(configuration)
        completed = subprocess.run(
            [str(clingo), str(instance), *options.split(), "--quiet=2"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize("objective", ["runtime", "quality"])
def test_cli_runs_real_solver_trial(tmp_path, real_solver, objective):
    clingo, runsolver = real_solver
    repository_root = Path(__file__).resolve().parents[1]
    instance = tmp_path / "instance.lp"
    instance.write_text("a.\n#minimize { 2@1: a }.\n", encoding="utf-8")
    bounds = tmp_path / "bounds.csv"
    bounds.write_text("instance.lp,2\n", encoding="utf-8")
    output_directory = tmp_path / "smac-output"
    tae = {
        "class": str(
            repository_root
            / "acclingo"
            / "tae"
            / ("clasp_opt_tae.py" if objective == "quality" else "clasp_tae.py")
        )
    }
    if objective == "quality":
        tae.update({"best_known": str(bounds), "cost_function": "deep"})
    config = {
        "instance-dir": [str(instance)],
        "pcs-file": str(repository_root / "acclingo/resources/pcs/all_params.yaml"),
        "binary": str(clingo),
        "runsolver": str(runsolver),
        "scenario": {
            "objectives": objective,
            "seed": 17,
            "n_trials": 1,
            "walltime_limit": 30,
            "runtime_cutoff": 5,
            "output_directory": str(output_directory),
        },
        "tae": tae,
    }
    config_path = tmp_path / "run.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    completed = subprocess.run(
        [str(Path(sys.executable).with_name("acclingo")), "--config", str(config_path)],
        cwd=repository_root,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Best configuration as a clingo-readable command line:" in completed.stdout
    histories = list(output_directory.rglob("runhistory.json"))
    assert len(histories) == 1
    history = json.loads(histories[0].read_text(encoding="utf-8"))
    assert len(history["data"]) == 1
    trial = history["data"][0]
    assert trial["instance"] == str(instance)
    assert trial["status"] == StatusType.SUCCESS.value
    assert math.isfinite(trial["time"]) and trial["time"] >= 0
    if objective == "runtime":
        assert trial["cost"] == pytest.approx(trial["time"])
    else:
        assert trial["additional_info"]["quality"] == 2
        assert trial["cost"] == pytest.approx(trial["time"] / 5 + 1)
