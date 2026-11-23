from typing import Any

from smac import Scenario
from smac.runhistory.enumerations import StatusType

from acclingo.tae.clasp_tae import ClaspTAE


class AsprinTAE(ClaspTAE):
    """Clingo target runner that requires an optimal or final asprin result."""

    def handle_misc_args(self, misc: dict[str, Any]) -> None:
        """Reject quality objective settings unsupported by AsprinTAE."""
        if self.run_obj != "runtime":
            raise ValueError("AsprinTAE only supports the 'runtime' objective")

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


def create_runner(scenario: Scenario, options: dict[str, Any]) -> AsprinTAE:
    """Create an AsprinTAE from shared and TAE-specific options."""
    return AsprinTAE(
        scenario,
        ta_bin=options["ta_bin"],
        runsolver_bin=options["runsolver_bin"],
        memlimit=options["memlimit"],
        run_obj=options["run_obj"],
        par_factor=options["par_factor"],
        misc=options,
    )
