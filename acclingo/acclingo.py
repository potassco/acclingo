import logging
from collections.abc import Sequence

from ConfigSpace import Configuration
from smac import AlgorithmConfigurationFacade

from acclingo.configspace import format_incumbent_command, load_parameter_space
from acclingo.io.cmd_reader import CMDReader
from acclingo.tae.clasp_tae import ClaspTAE
from acclingo.tae.clasp_opt_tae import ClaspOptTAE
from acclingo.tae.asprin_tae import AsprinTAE
from acclingo.tae.plugins import load_target_runner
from acclingo.smac_support import build_scenario


__maintainer__ = "Marius Lindauer"
__license__ = "BSD"


def main() -> None:
    ACClingo().main()


class ACClingo:
    """Application entry point for configuring and optimizing a target runner."""

    def main(self, argv: Sequence[str] | None = None) -> Configuration:
        """Run ACClingo and return the incumbent configuration.

        Args:
            argv: Command-line arguments, or ``None`` to read ``sys.argv``.

        Returns:
            The selected incumbent configuration.
        """
        reader = CMDReader()
        args_, instances = reader.read_cmd(argv)

        logging.basicConfig(level=args_.verbose_level)
        root_logger = logging.getLogger()
        root_logger.setLevel(args_.verbose_level)

        parameter_space = load_parameter_space(args_.pcs_file)
        scenario = build_scenario(
            parameter_space,
            instances,
            objective=args_.run_obj,
            seed=args_.seed,
            wallclock_limit=args_.ac_budget,
            runtime_cutoff=args_.cutoff,
            output_directory=args_.output_dir,
        )
        if args_.tae_class:
            class_name = str(args_.tae_class).lower()
            builtin_by_name = {
                "clasp": ClaspTAE,
                "clasp_tae": ClaspTAE,
                "runtime": ClaspTAE,
                "quality": ClaspOptTAE,
                "clasp_opt_tae": ClaspOptTAE,
                "asprin": AsprinTAE,
                "asprin_tae": AsprinTAE,
            }
            if class_name in builtin_by_name:
                runner = builtin_by_name[class_name](
                    scenario,
                    ta_bin=args_.binary,
                    runsolver_bin=args_.runsolver,
                    memlimit=args_.memlimit,
                    run_obj=args_.run_obj,
                    par_factor=args_.par_factor,
                    misc=args_.tae_args,
                )
            elif "clasp_opt_tae.py" in class_name:
                runner = ClaspOptTAE(
                    scenario,
                    ta_bin=args_.binary,
                    runsolver_bin=args_.runsolver,
                    memlimit=args_.memlimit,
                    run_obj=args_.run_obj,
                    par_factor=args_.par_factor,
                    misc=args_.tae_args,
                )
            elif "asprin_tae.py" in class_name:
                runner = AsprinTAE(
                    scenario,
                    ta_bin=args_.binary,
                    runsolver_bin=args_.runsolver,
                    memlimit=args_.memlimit,
                    run_obj=args_.run_obj,
                    par_factor=args_.par_factor,
                    misc=args_.tae_args,
                )
            else:
                runner = load_target_runner(
                    args_.tae_class,
                    scenario,
                    args_.tae_args,
                    runner_options={
                        "ta_bin": args_.binary,
                        "runsolver_bin": args_.runsolver,
                        "memlimit": args_.memlimit,
                        "run_obj": args_.run_obj,
                        "par_factor": args_.par_factor,
                    },
                )
        elif args_.run_obj == "quality":
            runner = ClaspOptTAE(
                scenario,
                ta_bin=args_.binary,
                runsolver_bin=args_.runsolver,
                memlimit=args_.memlimit,
                run_obj=args_.run_obj,
                par_factor=args_.par_factor,
                misc=args_.tae_args,
            )
        else:
            runner = ClaspTAE(
                scenario,
                ta_bin=args_.binary,
                runsolver_bin=args_.runsolver,
                memlimit=args_.memlimit,
                run_obj=args_.run_obj,
                par_factor=args_.par_factor,
                misc=args_.tae_args,
            )
        facade = AlgorithmConfigurationFacade(
            scenario,
            target_function=runner,
            overwrite=True,
        )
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
                thread_separator=" // ",
            )
        )
        print(f"SMAC output directory: {scenario.output_directory}")
        return incumbent
