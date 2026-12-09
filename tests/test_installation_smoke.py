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

    paired_instances = {
        name: outside_directory / name
        for name in ("train-a.lp", "test-a.lp", "train-b.lp")
    }
    for name, instance_path in paired_instances.items():
        instance_path.write_text(name, encoding="utf-8")
    training_a = outside_directory / "training-a.txt"
    training_a.write_text("train-a.lp\n", encoding="utf-8")
    test_a = outside_directory / "test-a.txt"
    test_a.write_text("test-a.lp\n", encoding="utf-8")
    training_b = outside_directory / "training-b.txt"
    training_b.write_text("train-b.lp\n", encoding="utf-8")
    template = outside_directory / "site template.sh"
    template.write_text(
        "#!/usr/bin/env bash\n#SBATCH --partition=short\n"
        "{{ACCLINGO_COMMAND}}\n# installed-site-footer\n",
        encoding="utf-8",
    )
    paired_output = outside_directory / "paired generated jobs"

    subprocess.run(
        [
            str(executable),
            "generate-jobs",
            "--config",
            str(config),
            "--output-dir",
            str(paired_output),
            "--train-test-set",
            str(training_a),
            str(test_a),
            "--train-test-set",
            str(training_b),
            "--template",
            str(template),
            "--runs",
            "2",
        ],
        cwd=outside_directory,
        check=True,
        capture_output=True,
        text=True,
    )

    assert (paired_output / "test-set-01.txt").is_file()
    assert not (paired_output / "test-set-02.txt").exists()
    custom_script = (paired_output / "jobs" / "split-01" / "run-01.pbs").read_text(
        encoding="utf-8"
    )
    assert "#SBATCH --partition=short" in custom_script
    assert "# installed-site-footer" in custom_script
    assert "{{ACCLINGO_COMMAND}}" not in custom_script
    assert "cd -- " in custom_script
    assert "acclingo --config " in custom_script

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
