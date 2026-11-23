import subprocess
import sys
import venv
from pathlib import Path


def test_built_wheel_installs_and_runs_outside_checkout(tmp_path):
    repository_root = Path(__file__).resolve().parents[1]
    wheel_directory = tmp_path / "wheels"
    wheel_directory.mkdir()

    build_python = repository_root / ".venv" / "bin" / "python"
    if not build_python.is_file():
        build_python = Path(sys.executable)

    subprocess.run(
        [
            str(build_python),
            "-m",
            "build",
            "--wheel",
            "--outdir",
            str(wheel_directory),
            str(repository_root),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    wheel = next(wheel_directory.glob("acclingo-*.whl"))
    environment_directory = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True).create(environment_directory)
    python = environment_directory / "bin" / "python"
    executable = environment_directory / "bin" / "acclingo"

    subprocess.run(
        [str(python), "-m", "pip", "install", str(wheel)],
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
    assert "--instance-dir" in help_result.stdout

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
