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


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ACClingo command-line application.

    Args:
        argv: Command-line arguments, or ``None`` to read ``sys.argv``.

    Returns:
        Exit status for the console entry point.
    """
    from acclingo.acclingo import ACClingo

    ACClingo().main(argv=None if argv is None else list(argv))
    return 0
