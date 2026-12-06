import logging
from collections.abc import Callable, Sequence
from typing import Any, cast

from ConfigSpace import Configuration
from smac import AlgorithmConfigurationFacade, Scenario
from smac.intensifier.successive_halving import SuccessiveHalving
from smac.runner.abstract_runner import AbstractRunner

from acclingo.configspace import format_incumbent_command, load_parameter_space
from acclingo.io.cmd_reader import CMDReader
from acclingo.tae.loader import load_tae_class

__maintainer__ = "Marius Lindauer"
__license__ = "BSD"


class ACClingo:
    """Application entry point for configuring target algorithms with a TAE."""

    def main(self, argv: Sequence[str] | None = None) -> Configuration:
        """Run ACClingo and return the incumbent configuration.

        Args:
            argv: Command-line arguments, or ``None`` to read ``sys.argv``.

        Returns:
            The selected incumbent configuration.
        """
        reader = CMDReader()
        args_, instances = reader.read_cmd(argv)
        runner_class = cast(
            Callable[..., AbstractRunner], load_tae_class(args_.tae_class)
        )

        logging.basicConfig(level=args_.verbose_level)
        root_logger = logging.getLogger()
        root_logger.setLevel(args_.verbose_level)

        parameter_space = load_parameter_space(args_.pcs_file)
        scenario_options = {
            "configspace": parameter_space,
            "instances": instances,
        }
        scenario_options.update(args_.scenario)
        scenario = Scenario(**cast(Any, scenario_options))
        runner = runner_class(
            scenario,
            ta_bin=args_.binary,
            runsolver_bin=args_.runsolver,
            memlimit=args_.memlimit,
            par_factor=args_.par_factor,
            misc=args_.tae_args,
        )
        facade_options: dict[str, Any] = {
            "target_function": runner,
            "overwrite": True,
        }
        if args_.intensifier == "SuccessiveHalving":
            facade_options["intensifier"] = SuccessiveHalving(scenario)
        facade = AlgorithmConfigurationFacade(scenario, **facade_options)
        incumbent = facade.optimize()
        if isinstance(incumbent, list):
            if len(incumbent) != 1:
                raise RuntimeError(
                    "Expected a single incumbent for the configured objective"
                )
            incumbent = incumbent[0]

        print("\nBest configuration as a clingo-readable command line:\n")
        print(
            format_incumbent_command(
                incumbent,
                binary=args_.binary,
            )
        )
        print(f"SMAC output directory: {scenario.output_directory}")
        return incumbent
