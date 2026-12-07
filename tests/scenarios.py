from pathlib import Path

from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter
from smac import Scenario


def make_scenario(
    output_directory: Path,
    *,
    instance: str | None = "fixture-instance",
    objective: str = "runtime",
    cutoff: int | None = 10,
) -> Scenario:
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    return Scenario(
        parameter_space,
        instances=[instance] if instance is not None else None,
        objectives=objective,
        runtime_cutoff=cutoff,
        output_directory=output_directory,
    )
