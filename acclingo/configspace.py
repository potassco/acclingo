import shlex
from importlib import resources
from pathlib import Path

from ConfigSpace import Configuration, ConfigurationSpace
from ConfigSpace.read_and_write.pcs import read

from acclingo import parse_options as option_parser


def load_parameter_space(path: str | Path | None = None) -> ConfigurationSpace:
    """Load a parameter space from a file or the packaged clingo 5 default.

    Args:
        path: Optional parameter-space file. Uses the packaged default when omitted.

    Returns:
        The parsed configuration space.
    """
    if path is None:
        resource = resources.files("acclingo").joinpath(
            "resources", "pcs", "all_params.pcs"
        )
        with resource.open("r", encoding="utf-8") as parameter_file:
            return read(parameter_file)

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
