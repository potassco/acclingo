from pathlib import Path

from ConfigSpace import ConfigurationSpace
from smac import Scenario


def build_scenario(
    parameter_space: ConfigurationSpace,
    instances: list[str],
    *,
    objective: str,
    seed: int,
    wallclock_limit: float,
    runtime_cutoff: int,
    output_directory: Path,
) -> Scenario:
    return Scenario(
        configspace=parameter_space,
        instances=instances,
        objectives=objective,
        seed=seed,
        walltime_limit=wallclock_limit,
        runtime_cutoff=runtime_cutoff,
        output_directory=output_directory,
    )
