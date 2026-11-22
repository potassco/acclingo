import csv
from pathlib import Path

from smac import Scenario

from acclingo.tae.clasp_tae import ClaspTAE
from acclingo.tae.quality import calculate_quality_cost


class ClaspOptTAE(ClaspTAE):
    def handle_misc_args(self, misc):
        if self.run_obj != "quality":
            raise ValueError("ClaspOptTAE only supports the 'quality' objective")

        self.cost_function = misc.get("cost_function", "diverse")
        if self.cost_function not in {"diverse", "deep"}:
            raise ValueError("cost_function must be either 'diverse' or 'deep'")

        bounds_file = misc.get("best_known")
        if bounds_file is None:
            raise ValueError(
                "ClaspOptTAE requires --tae_args with a 'best_known' CSV path"
            )

        self.best_known = {}
        with Path(bounds_file).open(encoding="utf-8", newline="") as csv_file:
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

    def evaluate_result(self, solver_output, runsolver_output, cutoff, instance=None):
        status, _, runtime, cpu_time, additional_info = super().evaluate_result(
            solver_output,
            runsolver_output,
            cutoff,
            instance,
        )
        cost = calculate_quality_cost(
            cost_function=self.cost_function,
            status=status,
            runtime=runtime,
            quality=additional_info.get("quality"),
            cutoff=cutoff,
            par_factor=self.par_factor,
            best_known=next(
                (
                    self.best_known[key]
                    for key in self._instance_keys(instance)
                    if key in self.best_known
                ),
                None,
            ),
        )
        return status, cost, runtime, cpu_time, additional_info

    @staticmethod
    def _instance_keys(instance):
        name = Path(instance).name
        name = name[:-3] if name.endswith(".gz") else name
        return name, Path(name).stem


def create_runner(scenario: Scenario, options: dict):
    return ClaspOptTAE(
        scenario,
        ta_bin=options["ta_bin"],
        runsolver_bin=options["runsolver_bin"],
        memlimit=options["memlimit"],
        run_obj=options["run_obj"],
        par_factor=options["par_factor"],
        misc=options,
    )
