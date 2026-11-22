import argparse
import shutil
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="acclingo",
        description="Configure and run clingo-based target programs.",
        allow_abbrev=False,
    )
    parser.add_argument("-i", "--instance-dir", "--instance_dir", required=True)
    parser.add_argument("--solver", "--binary", default="clingo")
    parser.add_argument("--runsolver", default="runsolver")
    parser.add_argument("-p", "--pcs-file", "--pcs_file", default=None)
    parser.add_argument("--cutoff", "--run-cutoff", type=int, default=10)
    parser.add_argument("--ac-budget", "--ac_budget", type=float, default=360)
    parser.add_argument(
        "--output-dir", "--output_dir", type=Path, default=Path("smac_output")
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ACClingo command-line application."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        args.solver = resolve_executable(args.solver)
        args.runsolver = resolve_executable(args.runsolver)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))

    from acclingo.acclingo import ACClingo

    ACClingo().main(
        argv=[
            "--instance-dir",
            args.instance_dir,
            "--binary",
            args.solver,
            "--runsolver",
            args.runsolver,
            "--cutoff",
            str(args.cutoff),
            "--ac_budget",
            str(args.ac_budget),
            "--output_dir",
            str(args.output_dir),
        ]
        + (["--pcs_file", args.pcs_file] if args.pcs_file is not None else [])
    )
    return 0
