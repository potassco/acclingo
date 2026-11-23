from smac.runhistory.enumerations import StatusType

from acclingo.tae.clasp_tae import ClaspTAE


class AsprinTAE(ClaspTAE):
    """Clingo target runner that requires an optimal or final asprin result."""

    def evaluate_result(
        self,
        solver_output: str,
        runsolver_output: str,
        cutoff: float,
        instance: str | None = None,
    ) -> tuple[StatusType, float, float, float, dict[str, object]]:
        """Convert a run into a timeout unless the solver reports an optimum."""
        result = super().evaluate_result(
            solver_output, runsolver_output, cutoff, instance
        )
        status, _, runtime, cpu_time, additional_info = result
        if (
            status is StatusType.SUCCESS
            and "OPTIMUM FOUND" not in solver_output.upper()
        ):
            additional_info = {**additional_info, "failure_reason": "not_optimal"}
            return (
                StatusType.TIMEOUT,
                cutoff * self.par_factor,
                runtime,
                cpu_time,
                additional_info,
            )
        return result
