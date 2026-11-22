from math import log2
from typing import Literal

from smac.runhistory.enumerations import StatusType


def calculate_quality_cost(
    *,
    cost_function: Literal["diverse", "deep"],
    status: StatusType,
    runtime: float | None,
    quality: float | None,
    cutoff: float,
    par_factor: float,
    best_known: float | None,
) -> float:
    """Calculate a runtime or quality objective cost.

    Args:
        cost_function: Quality formula to apply.
        status: SMAC status of the target run.
        runtime: Observed wall-clock runtime, if available.
        quality: Observed solver quality, if available.
        cutoff: Runtime cutoff for the target run.
        par_factor: Penalized-average-runtime multiplier.
        best_known: Known best quality bound for the instance.

    Returns:
        The objective cost for SMAC.

    Raises:
        ValueError: If the cost function or successful-run inputs are invalid.
    """
    if cost_function not in {"diverse", "deep"}:
        raise ValueError(f"Unsupported quality cost function: {cost_function!r}")

    failure_cost = cutoff * par_factor if cost_function == "diverse" else par_factor
    if status is not StatusType.SUCCESS or runtime is None or quality is None:
        return failure_cost
    if best_known is None:
        raise ValueError("A best-known bound is required for successful quality runs")

    if cost_function == "diverse":
        scale = best_known / 100.0 if best_known != 0 else 1.0
        return min(failure_cost, runtime * (1 + (quality - best_known) / scale))

    best = best_known if best_known != 0 else 1.0
    observed_quality = quality if quality != 0 else 0.1
    quality_cost = 1 - log2(best / observed_quality)
    runtime_cost = runtime / cutoff
    return min(par_factor, runtime_cost + quality_cost)
