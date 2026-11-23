import csv
from pathlib import Path
from typing import Any

from smac import Scenario
from smac.runhistory.enumerations import StatusType

from acclingo.tae.clasp_tae import ClaspTAE
from acclingo.tae.quality import calculate_quality_cost


class ClaspOptTAE(ClaspTAE):
    """Clasp target runner that optimizes an instance-specific quality bound."""

    allowed_options = ClaspTAE.allowed_options | {"cost_function", "best_known"}

    def handle_misc_args(self, misc: dict[str, Any]) -> None:
        """Validate quality options and load best-known instance bounds."""
        self.cost_function = misc.get("cost_function", "diverse")
        if self.cost_function not in {"diverse", "deep"}:
            raise ValueError("cost_function must be either 'diverse' or 'deep'")

        bounds_file = misc.get("best_known")
        if bounds_file is None:
            raise ValueError(
                "ClaspOptTAE requires a 'tae.best_known' CSV path in the YAML configuration"
            )
        if not isinstance(bounds_file, str):
            raise TypeError("best_known must be a string path")
        bounds_path = Path(bounds_file).expanduser().resolve()
        if not bounds_path.is_file():
            raise ValueError(
                f"Best-known quality bounds file does not exist: {bounds_path}"
            )

        self.best_known = {}
        with bounds_path.open(encoding="utf-8", newline="") as csv_file:
            for row in csv.reader(csv_file):
                if len(row) >= 2:
                    self.best_known[row[0].strip()] = float(row[1])

        missing_bounds = [
            instance
            for instance in self._scenario.instances or []
            if not any(key in self.best_known for key in self._instance_keys(instance))
        ]
        if missing_bounds:
            raise ValueError(
                "Missing best-known quality bounds for instances: "
                + ", ".join(missing_bounds)
            )

    def evaluate_result(
        self,
        solver_output: str,
        runsolver_output: str,
        cutoff: float,
        instance: str | None = None,
    ) -> tuple[StatusType, float, float, float, dict[str, object]]:
        """Evaluate runtime and quality cost for one target run."""
        status, _, runtime, cpu_time, additional_info = super().evaluate_result(
            solver_output,
            runsolver_output,
            cutoff,
            instance,
        )
        quality_value = additional_info.get("quality")
        quality = (
            float(quality_value) if isinstance(quality_value, (int, float)) else None
        )
        cost = calculate_quality_cost(
            cost_function=self.cost_function,
            status=status,
            runtime=runtime,
            quality=quality,
            cutoff=cutoff,
            par_factor=self.par_factor,
            best_known=next(
                (
                    self.best_known[key]
                    for key in self._instance_keys(instance or "")
                    if key in self.best_known
                ),
                None,
            ),
        )
        return status, cost, runtime, cpu_time, additional_info

    @staticmethod
    def _instance_keys(instance: str | None) -> tuple[str, str]:
        """Return the compressed and stemmed forms used for quality-bound lookup."""
        if not instance:
            return "", ""
        name = Path(instance).name
        name = name[:-3] if name.endswith(".gz") else name
        return name, Path(name).stem


def create_runner(scenario: Scenario, options: dict[str, Any]) -> ClaspOptTAE:
    """Create a ClaspOptTAE runner from shared and plugin options."""
    return ClaspOptTAE(
        scenario,
        ta_bin=options["ta_bin"],
        runsolver_bin=options["runsolver_bin"],
        memlimit=options["memlimit"],
        par_factor=options["par_factor"],
        misc={
            key: value
            for key, value in options.items()
            if key not in {"ta_bin", "runsolver_bin", "memlimit", "par_factor"}
        },
    )
