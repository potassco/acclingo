import re

from smac.runhistory.enumerations import StatusType

FLOAT_PATTERN = r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"


def _read_number(pattern: str, text: str) -> float | None:
    match = re.search(pattern, text, re.MULTILINE)
    return float(match.group(1)) if match else None


def evaluate_run_result(
    solver_output: str,
    runsolver_output: str,
    cutoff: float,
    par_factor: float = 10,
) -> tuple[StatusType, float, float, float, dict[str, object]]:
    """Normalize solver and runsolver output into one SMAC run result.

    Args:
        solver_output: Captured solver stdout.
        runsolver_output: Captured runsolver log.
        cutoff: Runtime cutoff in seconds.
        par_factor: Penalized cost multiplier for unsuccessful runs.

    Returns:
        SMAC status, cost, wall time, CPU time, and additional result metadata.
    """
    walltime = _read_number(
        rf"^runsolver_walltime:\s*({FLOAT_PATTERN})", runsolver_output
    )
    if walltime is None:
        walltime = _read_number(rf"Time\s*:\s*({FLOAT_PATTERN})s", solver_output)

    cpu_time = _read_number(
        rf"^runsolver_cputime:\s*({FLOAT_PATTERN})", runsolver_output
    )
    if cpu_time is None:
        cpu_time = _read_number(
            rf"^CPU time \(s\):\s*({FLOAT_PATTERN})", runsolver_output
        )

    exit_code = _read_number(r"^Child status:\s*(-?\d+)", runsolver_output)
    quality = _read_number(r"Optimization\s*:\s*(-?\d+(?:\.\d+)?)", solver_output)
    normalized_solver_output = solver_output.upper()

    if re.search(
        r"runsolver_max_memory_limit_exceeded|Maximum VSize exceeded", runsolver_output
    ):
        status = StatusType.MEMORYOUT
        failure_reason = "memory_limit"
    elif re.search(
        r"runsolver_max_cpu_time_exceeded|Maximum CPU time exceeded", runsolver_output
    ):
        status = StatusType.TIMEOUT
        failure_reason = "cutoff"
    elif re.search(r"\bABORT(?:ED)?\b", normalized_solver_output):
        status = StatusType.CRASHED
        failure_reason = "abort"
    elif re.search(r"\b(?:UNKNOWN|INDETERMINATE)\b", normalized_solver_output):
        status = StatusType.TIMEOUT
        failure_reason = "unsolved"
    elif re.search(
        r"\b(?:UNSATISFIABLE|SATISFIABLE|OPTIMUM FOUND)\b", normalized_solver_output
    ):
        status = StatusType.SUCCESS
        failure_reason = None
    else:
        status = StatusType.CRASHED
        failure_reason = "missing_solver_result"

    runtime = walltime if walltime is not None else cutoff
    if status is StatusType.SUCCESS and walltime is None:
        runtime = (
            _read_number(rf"Time\s*:\s*({FLOAT_PATTERN})s", solver_output) or cutoff
        )
    cpu_time = cpu_time if cpu_time is not None else runtime
    cost = runtime if status is StatusType.SUCCESS else cutoff * par_factor

    additional_info: dict[str, object] = {
        "exit_code": int(exit_code) if exit_code is not None else None
    }
    if quality is not None:
        additional_info["quality"] = quality
    if failure_reason is not None:
        additional_info["failure_reason"] = failure_reason

    return status, cost, runtime, cpu_time, additional_info
