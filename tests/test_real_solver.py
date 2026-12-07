import os
import subprocess
from pathlib import Path

import pytest

from tests.real_solver import (
    SolverPrerequisiteError,
    resolve_real_solver_prerequisites,
)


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


def test_real_solver_smoke_is_bounded_and_skips_actionably(tmp_path):
    try:
        clingo, runsolver = resolve_real_solver_prerequisites(
            clingo_bin=os.environ.get("ACCLINGO_CLINGO_BIN"),
            runsolver_bin=os.environ.get("ACCLINGO_RUNSOLVER_BIN"),
            environ=os.environ,
        )
    except SolverPrerequisiteError as error:
        pytest.skip(str(error))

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

    assert completed.returncode == 0
    assert "SATISFIABLE" in solver_output.read_text(encoding="utf-8")
    assert Path(watcher).exists()


def test_representative_params_configuration_runs_with_clingo_5(tmp_path):
    try:
        clingo, _ = resolve_real_solver_prerequisites(
            clingo_bin=os.environ.get("ACCLINGO_CLINGO_BIN"),
            runsolver_bin=os.environ.get("ACCLINGO_RUNSOLVER_BIN"),
            environ=os.environ,
        )
    except SolverPrerequisiteError as error:
        pytest.skip(str(error))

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
    non_default_configuration["@0:F:backprop"] = "no"

    instance = tmp_path / "representative.lp"
    instance.write_text("{a}. :- a.\n", encoding="utf-8")

    for configuration in (default_configuration, non_default_configuration):
        options = configuration_to_solver_options(configuration)
        completed = subprocess.run(
            [str(clingo), str(instance), *options.split(), "--quiet=2"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert completed.returncode == 0, completed.stderr
