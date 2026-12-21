import argparse
import os
import shlex
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

import yaml


def resolve_executable(value: str) -> str:
    """Resolve an executable name or path and reject missing executables."""
    candidate = Path(value).expanduser()
    if candidate.is_absolute() or candidate.parent != Path("."):
        if not candidate.is_file():
            raise argparse.ArgumentTypeError(f"executable not found: {value}")
        if not os.access(candidate, os.X_OK):
            raise argparse.ArgumentTypeError(f"executable is not executable: {value}")
        return str(candidate)

    resolved = shutil.which(value)
    if resolved is None:
        raise argparse.ArgumentTypeError(f"executable not found on PATH: {value}")
    return resolved


def parameter_yaml_path(value: str) -> Path:
    """Validate a parameter YAML path for argparse."""
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"parameter YAML file not found: {value}")
    if path.suffix.lower() not in {".yaml", ".yml"}:
        raise argparse.ArgumentTypeError(
            f"parameter YAML must have a .yaml or .yml suffix: {value}"
        )
    return path


def instance_path(value: str) -> Path:
    """Validate a custom solver instance path for argparse."""
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"instance file not found: {value}")
    return path


def solver_command(value: str) -> str:
    """Validate the first executable in a solver command prefix."""
    parts = shlex.split(value)
    if not parts:
        raise argparse.ArgumentTypeError("solver command prefix must not be empty")
    resolve_executable(parts[0])
    return value


def positive_timeout(value: str) -> float:
    try:
        timeout = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("timeout must be a number") from error
    if timeout <= 0:
        raise argparse.ArgumentTypeError("timeout must be greater than zero")
    return timeout


def nonnegative_interior_samples(value: str) -> int:
    try:
        count = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "interior sample count must be an integer"
        ) from error
    if count < 0:
        raise argparse.ArgumentTypeError("interior sample count must be non-negative")
    return count


def run_acclingo(arguments: argparse.Namespace) -> int:
    from acclingo.acclingo import ACClingo

    ACClingo().main(config_path=Path(arguments.config))
    return 0


def add_validate_arguments(parser: argparse.ArgumentParser) -> None:
    parser.description = "Validate a parameter YAML file against a solver."
    parser.add_argument(
        "parameter_yaml",
        type=parameter_yaml_path,
        help="Path to the parameter YAML file",
    )
    parser.add_argument(
        "--solver",
        default="clingo",
        type=solver_command,
        help="Solver executable or command prefix (default: clingo)",
    )
    parser.add_argument(
        "--instance",
        type=instance_path,
        help="Solver instance file (default: temporary instance containing a.)",
    )
    parser.add_argument(
        "--timeout",
        type=positive_timeout,
        default=10.0,
        help="Per-case solver timeout in seconds (default: 10)",
    )
    parser.add_argument(
        "--num-interior-samples",
        dest="num_interior_samples",
        type=nonnegative_interior_samples,
        default=3,
        help="Numeric interior samples per range (default: 3)",
    )


def run_validate(arguments: argparse.Namespace) -> int:
    """Generate and execute isolated parameter validation cases."""
    from acclingo.configspace import ValidationStatus, validate_parameter_space

    try:
        solver = solver_command(arguments.solver)
        results = validate_parameter_space(
            arguments.parameter_yaml,
            solver=solver,
            instance=arguments.instance,
            timeout=arguments.timeout,
            num_interior_samples=arguments.num_interior_samples,
        )
    except (
        OSError,
        ValueError,
        TypeError,
        yaml.YAMLError,
        argparse.ArgumentTypeError,
    ) as error:
        print(
            f"acclingo validate: error: invalid parameter YAML or validation setup: {error}",
            file=sys.stderr,
        )
        return 2

    failures = [
        result for result in results if result.status != ValidationStatus.ACCEPTED
    ]
    if not failures:
        label = "case" if len(results) == 1 else "cases"
        print(f"Validated {len(results)} parameter {label} successfully.")
        return 0

    print(
        f"Parameter validation failed: {len(failures)} of {len(results)} case(s) failed.",
        file=sys.stderr,
    )
    for result in failures:
        return_code = (
            "" if result.return_code is None else f", exit status {result.return_code}"
        )
        print(
            f"- {result.parameter}={result.value}: {result.status}"
            f"{return_code}; option {result.translated_option or '<none>'}",
            file=sys.stderr,
        )
        if result.stdout:
            print("  stdout:", file=sys.stderr)
            print("  " + result.stdout.rstrip().replace("\n", "\n  "), file=sys.stderr)
        if result.stderr:
            print("  stderr:", file=sys.stderr)
            print("  " + result.stderr.rstrip().replace("\n", "\n  "), file=sys.stderr)
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ACClingo command-line application.

    Args:
        argv: Command-line arguments, or ``None`` to read ``sys.argv``.

    Returns:
        Exit status for the console entry point.
    """
    arguments = list(argv) if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="acclingo", allow_abbrev=False)
    parser.add_argument("--config", help="Path to the YAML run configuration")
    parser.set_defaults(handler=run_acclingo)
    subparsers = parser.add_subparsers(dest="command")

    from acclingo.job_generation import add_job_generation_arguments, run_job_generation

    job_parser = subparsers.add_parser(
        "generate-jobs", help="Prepare instance lists and jobs"
    )
    add_job_generation_arguments(job_parser)
    job_parser.set_defaults(handler=run_job_generation)

    validate_parser = subparsers.add_parser(
        "validate", help="Validate a parameter YAML file against a solver"
    )
    add_validate_arguments(validate_parser)
    validate_parser.set_defaults(handler=run_validate)

    parsed_arguments = parser.parse_args(arguments)
    if parsed_arguments.command is None and not parsed_arguments.config:
        parser.error("--config is required")
    handler = parsed_arguments.handler
    return handler(parsed_arguments)
