import os
import logging
import glob
import json
from pathlib import Path
from argparse import ArgumentParser, ArgumentDefaultsHelpFormatter, SUPPRESS


class CMDReader(object):
    """
    use argparse to parse command line options

    Attributes
    ----------
    logger : Logger oject
    """

    def __init__(self):
        """
        Constructor
        """
        self.logger = logging.getLogger("CMDReader")
        pass

    def read_cmd(self, argv=None):
        """
        reads command line options

        Returns
        -------
            args_: parsed arguments; return of parse_args of ArgumentParser
        """

        parser = ArgumentParser(
            formatter_class=ArgumentDefaultsHelpFormatter,
            allow_abbrev=False,
        )
        req_opts = parser.add_argument_group("Required Options")
        req_opts.add_argument(
            "-i",
            "--instance-dir",
            "--instance_dir",
            required=True,
            help="directory with instances (not recursive",
        )

        opt_opts = parser.add_argument_group("Optional Options")

        opt_opts.add_argument(
            "--fn_suffix", default=".*", help="suffix of instance file names"
        )
        opt_opts.add_argument(
            "--cutoff", default=10, type=int, help="running time cutoff [sec]"
        )
        opt_opts.add_argument("--memlimit", default=2048, type=int, help="memory limit")
        opt_opts.add_argument(
            "--ac_budget", default=360, type=float, help="configuration budget [sec]"
        )
        opt_opts.add_argument(
            "--run_obj",
            default="runtime",
            choices=["runtime", "quality"],
            help="run objective",
        )
        opt_opts.add_argument(
            "--par-factor",
            default=10,
            type=float,
            help="Factor by which to penalize unsolved instances. Usage may differ based on TAE used.",
        )

        opt_opts.add_argument(
            "--solver", "--binary", dest="binary", default="clingo", help="target binary"
        )
        opt_opts.add_argument(
            "-p",
            "--pcs-file",
            "--pcs_file",
            default=None,
            help="parameter configuration file",
        )
        opt_opts.add_argument(
            "--output_dir",
            type=Path,
            default=Path("smac_output"),
            help="SMAC output directory",
        )
        opt_opts.add_argument(
            "--runsolver", default="runsolver", help="runsolver binary"
        )
        opt_opts.add_argument(
            "--tae_class",
            default=None,
            help="Plugin file exporting target_function(config, instance, cutoff, seed, **aux) or create_runner(scenario, options)",
        )

        opt_opts.add_argument("--seed", default=12345, type=int, help="random seed")
        opt_opts.add_argument(
            "--verbose_level",
            default=logging.INFO,
            choices=["INFO", "DEBUG"],
            help="random seed",
        )
        opt_opts.add_argument(
            "--tae_args", default="{}", help="Miscellaneous options for the TAE"
        )

        args_ = parser.parse_args(argv)
        self._check_args(args_)
        args_.tae_args = json.loads(args_.tae_args)

        instances = self._find_files(dir_=args_.instance_dir, suffix_=args_.fn_suffix)
        return args_, instances

    def _check_args(self, args_):
        """
        checks command line arguments
        (e.g., whether all given files exist)

        Parameters
        ----------
        args_: parsed arguments
            parsed command line arguments

        Raises
        ------
        ValueError
            in case of missing files or wrong configurations
        """

        pass

    def _find_files(self, dir_: str, suffix_: str):
        """
        return list of files in dir_ with given suffix_
        """
        if os.path.isdir(dir_):
            insts = glob.glob(os.path.join(dir_, "*%s" % (suffix_)))
            self.logger.debug("#Instances: %d" % (len(insts)))
        elif os.path.isfile(dir_):
            with open(dir_, "r") as f:
                insts = f.readlines()
            insts = [str(i).strip() for i in insts]
            self.logger.info("#Instances: %d" % (len(insts)))

        return insts
