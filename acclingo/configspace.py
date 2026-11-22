import shlex
from pathlib import Path

from ConfigSpace import Configuration, ConfigurationSpace
from ConfigSpace.read_and_write.pcs import read

from acclingo import parse_options as option_parser


def load_parameter_space(path: str | Path) -> ConfigurationSpace:
    """Load a ConfigSpace parameter space from a PCS file.

    Args:
        path: Path to the parameter-space file.

    Returns:
        The parsed configuration space.
    """
    with Path(path).open(encoding="utf-8") as parameter_file:
        return read(parameter_file)


def configuration_to_solver_options(
    configuration: Configuration,
    thread_separator: str = " ",
) -> str:
    """Convert a configuration to clingo command-line options."""
    options = option_parser.list_from_configspace(configuration)
    return option_parser.parse_options(
        options, thread_separator=thread_separator
    ).strip()


def format_incumbent_command(
    configuration: Configuration,
    binary: str = "clingo",
    thread_separator: str = " ",
) -> str:
    """Build an incumbent command with a shell-quoted solver binary."""
    options = configuration_to_solver_options(configuration, thread_separator)
    return " ".join(part for part in (shlex.quote(binary), options) if part)
