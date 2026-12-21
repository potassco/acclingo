import math
import shlex
import subprocess
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Any

from ConfigSpace import Configuration, ConfigurationSpace
from ConfigSpace.hyperparameters import (
    CategoricalHyperparameter,
    FloatHyperparameter,
    IntegerHyperparameter,
)
from ConfigSpace.read_and_write.pcs import read

_FLAGS_WITHOUT_NEGATION = frozenset(
    {"learn-explicit", "eq-dfs", "no-gamma", "update-act"}
)


@dataclass(frozen=True)
class RepresentativeParameterCase:
    """One representative value for a public parameter in a parameter space."""

    parameter: str
    value: Any
    source: str | Path


class ValidationStatus(StrEnum):
    """Outcome of testing one parameter/value pair with a solver."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    LAUNCH_FAILURE = "launch_failure"


@dataclass(frozen=True)
class SolverValidationResult:
    """Structured result for one isolated solver option validation."""

    parameter: str
    value: Any
    translated_option: str
    status: ValidationStatus
    return_code: int | None
    stdout: str
    stderr: str


def parse_configuration_options(config: Mapping[str, object]) -> list[str]:
    """Convert a configuration mapping into clingo option arguments, one per item."""
    values_by_name: dict[str, dict[int, str]] = {}

    for name, raw_value in config.items():
        if raw_value is None:
            continue

        name = str(name)
        value = (
            str(raw_value).lower() if isinstance(raw_value, bool) else str(raw_value)
        ).replace("'", "")
        value = value.replace("__", ",")

        parts = name.split(":")
        parameter_name = parts[-1]

        if len(parts) >= 2 and parts[1] in {"F", "B", "N", "S"}:
            if parts[1] == "S":
                continue
            if value in {"no", "false"}:
                if parts[1] == "B" or (
                    parts[1] == "F" and parameter_name in _FLAGS_WITHOUT_NEGATION
                ):
                    continue
                parameter_name = f"no-{parameter_name}"
                value = ""
            elif value in {"yes", "true"}:
                value = ""
            position = 1
        elif len(parts) >= 2 and parts[1].isdigit():
            position = int(parts[1])
        else:
            position = 1

        if parameter_name == "solver":
            continue

        if parameter_name not in values_by_name:
            values_by_name[parameter_name] = {}

        values_by_name[parameter_name][position] = value

    options: list[str] = []
    for parameter_name, values in values_by_name.items():
        sorted_values = [values[position] for position in sorted(values)]
        joined = ",".join(sorted_values)
        if joined == "":
            options.append(f"--{parameter_name}")
        else:
            options.append(f"--{parameter_name}={joined}")

    return options


def list_from_configspace(configuration: Configuration) -> list[str]:
    """Convert a ConfigSpace configuration to parameter ``name=value`` strings."""
    return [f"{name}={configuration[name]}" for name in configuration]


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
            "resources", "pcs", "all_params.yaml"
        )
        with resources.as_file(resource) as parameter_file:
            return build_space(parameter_file)

    parameter_path = Path(path)
    if parameter_path.suffix.lower() in {".yaml", ".yml"}:
        return build_space(parameter_path)

    with parameter_path.open(encoding="utf-8") as parameter_file:
        return read(parameter_file)


def discover_maintained_parameter_files(
    directory: str | Path | None = None,
) -> tuple[Path, ...]:
    """Discover maintained parameter YAML files shipped by the project."""
    parameter_directory = (
        Path(directory)
        if directory is not None
        else Path(__file__).resolve().parent / "resources" / "pcs"
    )
    if not parameter_directory.is_dir():
        return ()

    return tuple(
        sorted(
            path
            for path in parameter_directory.iterdir()
            if path.is_file() and path.suffix.lower() in {".yaml", ".yml"}
        )
    )


def generate_representative_cases(
    path: str | Path,
    num_interior_samples: int = 3,
) -> list[RepresentativeParameterCase]:
    """Compile a parameter space and list representative public values."""
    if num_interior_samples < 0:
        raise ValueError("num_interior_samples must be non-negative")
    divisor = num_interior_samples + 1

    parameter_path = Path(path)
    source = parameter_path
    parameter_space = load_parameter_space(parameter_path)
    cases: list[RepresentativeParameterCase] = []

    for name, hyperparameter in parameter_space.items():
        if hyperparameter.meta and hyperparameter.meta.get("acclingo_internal"):
            continue

        if isinstance(hyperparameter, CategoricalHyperparameter):
            for value in hyperparameter.choices:
                cases.append(RepresentativeParameterCase(name, value, source))
            continue

        if isinstance(hyperparameter, IntegerHyperparameter):
            lower = hyperparameter.lower
            upper = hyperparameter.upper
            samples = [lower, upper]
            if num_interior_samples:
                if hyperparameter.log:
                    ratio = upper / lower
                    for index in range(1, num_interior_samples + 1):
                        samples.append(round(lower * ratio ** (index / divisor)))
                else:
                    diff = upper - lower
                    for index in range(1, num_interior_samples + 1):
                        samples.append(round(lower + diff * index / divisor))
            unique_samples = list(dict.fromkeys(samples))
            cases.extend(
                RepresentativeParameterCase(name, value, source)
                for value in sorted(unique_samples)
            )
            continue

        if isinstance(hyperparameter, FloatHyperparameter):
            lower = hyperparameter.lower
            upper = hyperparameter.upper
            samples = [lower, upper]
            if num_interior_samples:
                if hyperparameter.log:
                    log_lower = math.log(lower)
                    log_diff = math.log(upper) - log_lower
                    for index in range(1, num_interior_samples + 1):
                        samples.append(math.exp(log_lower + log_diff * index / divisor))
                else:
                    diff = upper - lower
                    for index in range(1, num_interior_samples + 1):
                        samples.append(lower + diff * index / divisor)
            unique_samples: list[float] = []
            for value in samples:
                if not any(value == existing for existing in unique_samples):
                    unique_samples.append(value)
            cases.extend(
                RepresentativeParameterCase(name, value, source)
                for value in sorted(unique_samples)
            )

    return cases


def _text_output(output: str | bytes | None) -> str:
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode(errors="replace")
    return output


def validate_parameter_cases(
    cases: Iterable[RepresentativeParameterCase],
    solver: str | Path = "clingo",
    instance: str | Path | None = None,
    timeout: float = 10.0,
) -> list[SolverValidationResult]:
    """Execute each generated parameter/value case as an isolated solver invocation."""
    command_prefix = shlex.split(str(solver))
    if not command_prefix:
        raise ValueError("solver command prefix must not be empty")

    with tempfile.TemporaryDirectory(prefix="acclingo-validation-") as directory:
        default_instance = Path(directory) / "instance.lp"
        default_instance.write_text("a.\n", encoding="utf-8")
        instance_path = Path(instance) if instance is not None else default_instance

        results: list[SolverValidationResult] = []
        for case in cases:
            options = parse_configuration_options({case.parameter: case.value})
            translated_option = options[0] if options else ""
            command = [*command_prefix, str(instance_path), translated_option]

            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                results.append(
                    SolverValidationResult(
                        parameter=case.parameter,
                        value=case.value,
                        translated_option=translated_option,
                        status=ValidationStatus.TIMEOUT,
                        return_code=None,
                        stdout=_text_output(error.stdout),
                        stderr=_text_output(error.stderr),
                    )
                )
                continue
            except (FileNotFoundError, PermissionError, OSError) as error:
                results.append(
                    SolverValidationResult(
                        parameter=case.parameter,
                        value=case.value,
                        translated_option=translated_option,
                        status=ValidationStatus.LAUNCH_FAILURE,
                        return_code=None,
                        stdout="",
                        stderr=str(error),
                    )
                )
                continue

            status = (
                ValidationStatus.ACCEPTED
                if completed.returncode == 0
                else ValidationStatus.REJECTED
            )
            results.append(
                SolverValidationResult(
                    parameter=case.parameter,
                    value=case.value,
                    translated_option=translated_option,
                    status=status,
                    return_code=completed.returncode,
                    stdout=completed.stdout,
                    stderr=completed.stderr,
                )
            )

    return results


def validate_parameter_space(
    path: str | Path,
    solver: str | Path = "clingo",
    instance: str | Path | None = None,
    timeout: float = 10.0,
    num_interior_samples: int = 3,
) -> list[SolverValidationResult]:
    """Generate representative cases and validate each independently."""
    cases = generate_representative_cases(
        path,
        num_interior_samples=num_interior_samples,
    )
    return validate_parameter_cases(
        cases,
        solver=solver,
        instance=instance,
        timeout=timeout,
    )


def configuration_to_solver_options(
    configuration: Configuration,
) -> str:
    """Convert a configuration to clingo command-line options."""
    return " ".join(parse_configuration_options(dict(configuration)))


def format_incumbent_command(
    configuration: Configuration,
    binary: str = "clingo",
) -> str:
    """Build an incumbent command with a safely quoted solver command prefix."""
    options = configuration_to_solver_options(configuration)
    command = shlex.join(shlex.split(binary))
    return " ".join(part for part in (command, options) if part)
