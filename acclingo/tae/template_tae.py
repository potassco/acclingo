from typing import Any


def target_function(
    config: dict[str, Any],
    instance: str,
    cutoff: float,
    seed: int,
    **auxiliary_options: Any,
) -> float:
    """Define the target function contract for a custom runner plugin.

    Args:
        config: SMAC configuration for this trial.
        instance: Instance path or identifier.
        cutoff: Runtime cutoff in seconds.
        seed: Trial random seed.
        **auxiliary_options: Plugin-specific options supplied by the caller.

    Raises:
        NotImplementedError: Always; implement this function for a concrete target.

    Returns:
        The scalar trial cost.
    """
    raise NotImplementedError("Implement the solver invocation and return its cost")
