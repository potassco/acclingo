import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path


def resolve_executable(value: str) -> str:
    """Resolve an executable name or path and reject missing executables."""
    candidate = Path(value).expanduser()
    if candidate.is_absolute() or candidate.parent != Path("."):
        if not candidate.is_file():
            raise argparse.ArgumentTypeError(f"executable not found: {value}")
        return str(candidate)

    resolved = shutil.which(value)
    if resolved is None:
        raise argparse.ArgumentTypeError(f"executable not found on PATH: {value}")
    return resolved


def run_acclingo(arguments: argparse.Namespace) -> int:
    from acclingo.acclingo import ACClingo

    ACClingo().main(config_path=Path(arguments.config))
    return 0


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

    parsed_arguments = parser.parse_args(arguments)
    if parsed_arguments.command is None and not parsed_arguments.config:
        parser.error("--config is required")
    handler = parsed_arguments.handler
    return handler(parsed_arguments)
