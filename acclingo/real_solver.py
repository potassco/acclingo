import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path


class SolverPrerequisiteError(RuntimeError):
    """Raised when the real-solver baseline cannot find or verify prerequisites."""


def _resolve_executable(
    requested: str | None,
    name: str,
    environment_name: str,
    environ: Mapping[str, str],
) -> Path:
    candidates: list[str] = []
    if requested:
        candidates.append(requested)
    else:
        environment_candidate = environ.get(environment_name)
        if environment_candidate:
            candidates.append(environment_candidate)
        resolved_name = shutil.which(name, path=environ.get("PATH"))
        if resolved_name:
            candidates.append(resolved_name)

    for candidate in candidates:
        if candidate:
            path = Path(candidate)
            if path.is_file():
                return path
            resolved = shutil.which(candidate, path=environ.get("PATH"))
            if resolved:
                return Path(resolved)

    raise SolverPrerequisiteError(
        f"Missing {name}. Set {environment_name} to its executable path "
        f"or add {name} to PATH."
    )


def resolve_real_solver_prerequisites(
    clingo_bin: str | None = None,
    runsolver_bin: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> tuple[Path, Path]:
    """Resolve and verify clingo 5 and runsolver executables."""
    resolved_environment: Mapping[str, str]
    resolved_environment = os.environ if environ is None else environ

    clingo = _resolve_executable(
        clingo_bin,
        "clingo",
        "ACCLINGO_CLINGO_BIN",
        resolved_environment,
    )

    runsolver = _resolve_executable(
        runsolver_bin,
        "runsolver",
        "ACCLINGO_RUNSOLVER_BIN",
        resolved_environment,
    )

    try:
        result = subprocess.run(
            [str(clingo), "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SolverPrerequisiteError(
            f"Could not execute clingo at {clingo}: {error}. "
            "Set ACCLINGO_CLINGO_BIN to a clingo 5 executable."
        ) from error

    version_output = f"{result.stdout}\n{result.stderr}"
    version_match = re.search(r"(?<!\d)(\d+)\.\d+(?:\.\d+)?", version_output)
    if result.returncode != 0 or version_match is None:
        raise SolverPrerequisiteError(
            f"Could not determine clingo version from {clingo}. "
            "Set ACCLINGO_CLINGO_BIN to a clingo 5 executable."
        )
    if version_match.group(1) != "5":
        raise SolverPrerequisiteError(
            f"Expected clingo 5, but {clingo} reported: "
            f"{version_output.strip()}. Set ACCLINGO_CLINGO_BIN to clingo 5."
        )

    return clingo, runsolver
