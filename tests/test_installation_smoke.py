import shutil
import subprocess
from pathlib import Path

import pytest


def test_built_wheel_installs_and_runs_outside_checkout(tmp_path):
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is required for the isolated package smoke test")

    repository_root = Path(__file__).resolve().parents[1]
    wheel_directory = tmp_path / "wheels"
    wheel_directory.mkdir()

    subprocess.run(
        [
            uv,
            "build",
            "--wheel",
            "--out-dir",
            str(wheel_directory),
            str(repository_root),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    wheel = next(wheel_directory.glob("acclingo-*.whl"))
    environment_directory = tmp_path / "venv"
    subprocess.run(
        [uv, "venv", "--python", "3.12", str(environment_directory)],
        check=True,
        capture_output=True,
        text=True,
    )
    python = environment_directory / "bin" / "python"
    executable = environment_directory / "bin" / "acclingo"

    subprocess.run(
        [uv, "pip", "install", "--python", str(python), str(wheel)],
        check=True,
        capture_output=True,
        text=True,
    )

    outside_directory = tmp_path / "outside"
    outside_directory.mkdir()

    help_result = subprocess.run(
        [str(executable), "--help"],
        cwd=outside_directory,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "--config" in help_result.stdout
    assert "--instance-dir" not in help_result.stdout
    assert "generate-jobs" in help_result.stdout

    instance = outside_directory / "one.lp"
    instance.touch()
    training_list = outside_directory / "training.txt"
    training_list.write_text(f"{instance}\n", encoding="utf-8")
    config = outside_directory / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = outside_directory / "generated jobs"
    subprocess.run(
        [
            str(executable),
            "generate-jobs",
            "--config",
            str(config),
            "--output-dir",
            str(output),
            "--training-list",
            str(training_list),
        ],
        cwd=outside_directory,
        check=True,
        capture_output=True,
        text=True,
    )
    job_script = output / "jobs" / "split-01" / "run-01.pbs"
    assert job_script.is_file()
    assert "set -euo pipefail" in job_script.read_text(encoding="utf-8")

    resource_result = subprocess.run(
        [
            str(python),
            "-c",
            "from acclingo.configspace import load_parameter_space; "
            "space=load_parameter_space(None); "
            "assert len(space) > 0",
        ],
        cwd=outside_directory,
        check=True,
        capture_output=True,
        text=True,
    )
    assert resource_result.returncode == 0
