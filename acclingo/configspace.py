import shlex
from collections.abc import Sequence
from importlib import resources
from pathlib import Path

from ConfigSpace import Configuration, ConfigurationSpace
from ConfigSpace.read_and_write.pcs import read

FLAG = "F"
SKIP = "S"
SPECIAL = -1


def list_from_configspace(configuration: Configuration) -> list[str]:
    """Convert a ConfigSpace configuration to parameter ``name=value`` strings."""
    return [f"{name}={configuration[name]}" for name in configuration]


def parse_options(
    options: Sequence[str],
    thread_separator: str = " ",
) -> str:
    """Convert annotated parameter strings into clingo command-line options."""
    arguments = {}

    for opt in options:
        options, val = opt.split("=")
        thread = options.split(":")[0].replace("@", "")
        options = options.split(":")[1:]
        name = options[-1]
        options = options[:-1]

        if thread not in arguments:
            arguments[thread] = {}

        if len(options) > 0 and options[0] == SKIP:
            continue

        if name not in arguments[thread]:
            arguments[thread][name] = {}

        if len(options) > 0:
            if options[0] == FLAG:
                if val == "no":
                    arguments[thread][name][SPECIAL] = SKIP
            elif options[0].lower() == "no":
                arguments[thread][name][1] = val
                arguments[thread][name][SPECIAL] = "no"
            else:
                arguments[thread][name][int(options[0])] = val
        else:
            arguments[thread][name][1] = val

    arg_str = ""
    threads = sorted(arguments)
    for thread_index, thread in enumerate(threads):
        for name, args in arguments[thread].items():
            option = argstostring(name, args)
            if "no-vsids-progress" in option:
                option = option.replace("--no-vsids-progress", "--vsids-progress=no")
            if "dom-heur" in option:
                option = option.replace(",", " ")
            arg_str += option + " "

        if thread_index < len(threads) - 1:
            arg_str += thread_separator

    return arg_str.replace("  ", " ")


def argstostring(name: str, args: dict[int, str]) -> str:
    """Format one named solver argument and its positional values."""
    if name == "solver":
        return ""

    if SPECIAL in args:
        if args[SPECIAL] == SKIP:
            return ""
        if args[SPECIAL] == "no":
            if args[1] == "no":
                return "--no-" + name
            return (
                "--"
                + name
                + "="
                + ",".join([args[pos] for pos in sorted(args) if pos > 0])
            )
        return ""

    if len(args) > 0:
        return (
            "--"
            + name
            + "="
            + ",".join([args[pos] for pos in sorted(args) if pos != SPECIAL])
        )

    return "--" + name


def load_parameter_space(path: str | Path | None = None) -> ConfigurationSpace:
    """Load a nested YAML parameter space or a legacy PCS file.

    Args:
        path: Optional parameter-space file. Uses the translated YAML default when omitted.

    Returns:
        The parsed configuration space.
    """
    from acclingo.resources.parameter_space_translator import build_space

    if path is None:
        resource = resources.files("acclingo").joinpath(
            "resources", "pcs", "all_params_translated.yaml"
        )
        with resources.as_file(resource) as parameter_file:
            return build_space(parameter_file)

    parameter_path = Path(path)
    if parameter_path.suffix.lower() in {".yaml", ".yml"}:
        return build_space(parameter_path)

    with parameter_path.open(encoding="utf-8") as parameter_file:
        return read(parameter_file)


def configuration_to_solver_options(
    configuration: Configuration,
    thread_separator: str = " ",
) -> str:
    """Convert a configuration to clingo command-line options."""
    options = list_from_configspace(configuration)
    return parse_options(options, thread_separator=thread_separator).strip()


def format_incumbent_command(
    configuration: Configuration,
    binary: str = "clingo",
    thread_separator: str = " ",
) -> str:
    """Build an incumbent command with a shell-quoted solver binary."""
    options = configuration_to_solver_options(configuration, thread_separator)
    return " ".join(part for part in (shlex.quote(binary), options) if part)
