from pathlib import Path
from importlib import resources
import shlex

from ConfigSpace import Configuration, ConfigurationSpace
from ConfigSpace.read_and_write.pcs import read

from acclingo import parse_options as option_parser


def load_parameter_space(path: str | Path | None = None) -> ConfigurationSpace:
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
    options = option_parser.list_from_configspace(configuration)
    return option_parser.parse_options(
        options, thread_separator=thread_separator
    ).strip()


def format_incumbent_command(
    configuration: Configuration,
    binary: str = "clingo",
    thread_separator: str = " ",
) -> str:
    options = configuration_to_solver_options(configuration, thread_separator)
    return " ".join(part for part in (shlex.quote(binary), options) if part)
