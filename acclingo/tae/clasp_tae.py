import gzip
import logging
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from subprocess import PIPE, Popen
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Any

from ConfigSpace import Configuration
from smac import Scenario
from smac.runhistory.dataclasses import TrialInfo, TrialValue
from smac.runhistory.enumerations import StatusType
from smac.runner.abstract_runner import AbstractRunner

type RunnerResult = tuple[
    StatusType,
    float,
    float,
    float,
    dict[str, object],
]

from acclingo.tae.runtime import evaluate_run_result

__author__ = "Marius Lindauer"
__license__ = "3-clause BSD"

float_regex = r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"


class ClaspTAE(AbstractRunner):
    """Run clingo configurations with resource monitoring."""

    allowed_options = frozenset({"encoding", "mode", "extra_args"})

    def __init__(
        self,
        scenario: Scenario,
        ta_bin: str,
        runsolver_bin: str,
        memlimit: int = 2048,
        par_factor: float = 10,
        misc: dict[str, Any] | None = None,
    ) -> None:
        """Initialize a clingo target runner.

        Args:
            scenario: SMAC scenario defining the optimization run.
            ta_bin: Path or name of the clingo executable.
            runsolver_bin: Path or name of the runsolver executable.
            memlimit: Memory limit passed to runsolver, in MB.
            par_factor: Penalized cost multiplier for unsuccessful runs.
            misc: Objective-specific runner options.
        """
        super().__init__(scenario)

        self.ta_bin = ta_bin
        self.runsolver_bin = runsolver_bin
        self.memlimit = memlimit
        self.par_factor = par_factor
        self.encoding = ""

        self.mode = "clingo"
        misc = misc or {}
        unknown = sorted(set(misc) - self.allowed_options)
        if unknown:
            raise ValueError("Unknown TAE setting(s): " + ", ".join(unknown))
        if "encoding" in misc and not isinstance(misc["encoding"], str):
            raise TypeError("encoding must be a string path")
        if "encoding" in misc:
            encoding_path = Path(misc["encoding"]).expanduser().resolve()
            if not encoding_path.is_file():
                raise ValueError(f"Encoding file does not exist: {encoding_path}")
            self.encoding = str(encoding_path)
        if "mode" in misc and not isinstance(misc["mode"], str):
            raise TypeError("mode must be a string")
        if "mode" in misc and misc["mode"] not in {"clasp", "clingo"}:
            raise ValueError("mode must be 'clasp' or 'clingo'")

        self.extra_args = misc.get("extra_args", [])
        if not isinstance(self.extra_args, list) or not all(
            isinstance(argument, str) for argument in self.extra_args
        ):
            raise ValueError("extra_args must be a list of strings")
        self.logger = logging.getLogger(__name__)

        if "mode" in misc:
            self.mode = misc["mode"]

        self.handle_misc_args(misc)

    def submit_trial(self, trial_info: TrialInfo) -> None:
        """Execute and queue one target trial."""
        self._results_queue.append(self.run_wrapper(trial_info))

    def iter_results(self) -> Iterator[tuple[TrialInfo, TrialValue]]:
        """Return and clear results currently queued by SMAC."""
        results = self._results_queue.copy()
        self._results_queue.clear()
        return iter(results)

    def wait(self) -> None:
        """Wait for synchronous trial execution to finish."""

    def is_running(self) -> bool:
        """Report whether asynchronous trial execution is active."""
        return False

    def count_available_workers(self) -> int:
        """Return the number of synchronous worker slots."""
        return 1

    def handle_misc_args(self, misc: dict[str, Any]) -> None:
        """Validate runner-specific miscellaneous options."""

    def run(
        self,
        config: Configuration | Mapping[str, Any],
        instance: str | None = None,
        budget: float | None = None,
        seed: int | None = None,
        additional_info: dict[str, Any] | None = None,
    ) -> RunnerResult:
        """Execute one clingo trial and normalize its run result."""
        cutoff = self._scenario.runtime_cutoff or 10
        seed = self._scenario.seed if seed is None else seed
        with TemporaryDirectory(prefix="acclingo-run-") as temp_dir:
            try:
                command, solver_file, watcher_file, _config_file = self.build_cmd(
                    config,
                    instance,
                    seed,
                    cutoff,
                    temp_dir=temp_dir,
                )
                process = Popen(
                    command,
                    stdout=PIPE,
                    stderr=PIPE,
                    universal_newlines=True,
                )
                process.communicate()
                solver_output = Path(solver_file).read_text(encoding="utf-8")
                runsolver_output = Path(watcher_file).read_text(encoding="utf-8")
                return self.evaluate_result(
                    solver_output, runsolver_output, cutoff, instance
                )
            except OSError as error:
                return (
                    StatusType.CRASHED,
                    cutoff * self.par_factor,
                    cutoff,
                    0.0,
                    {"failure_reason": "execution_error", "error": str(error)},
                )

    def evaluate_result(
        self,
        solver_output: str,
        runsolver_output: str,
        cutoff: float,
        instance: str | None = None,
    ) -> tuple[StatusType, float, float, float, dict[str, object]]:
        """Normalize solver and runsolver output into an SMAC result."""
        return evaluate_run_result(
            solver_output, runsolver_output, cutoff, self.par_factor
        )

    def build_cmd(
        self,
        config: Configuration | Mapping[str, Any],
        instance: str | None,
        seed: int,
        cutoff: float,
        temp_dir: str | Path | None = None,
    ) -> tuple[list[str], str, str, str]:
        """Build the isolated runsolver and solver command for one trial.

        Args:
            config: SMAC configuration or a configuration mapping.
            instance: Instance path for the target solver.
            seed: Solver random seed.
            cutoff: Runtime limit in seconds.
            temp_dir: Optional directory for temporary trial files.

        Returns:
            Command arguments and paths for solver output, runsolver log, and config file.
        """
        tmp_dir = str(temp_dir) if temp_dir is not None else "."

        solver_instance = instance or ""
        if instance is not None and instance.endswith(".gz"):
            compressed_instance = NamedTemporaryFile(
                suffix=".lp",
                prefix="instance-",
                dir=tmp_dir,
                delete=False,
            )
            compressed_instance.close()
            solver_instance = compressed_instance.name
            with gzip.open(instance, "rb") as source:
                Path(solver_instance).write_bytes(source.read())

        params = []
        for name, value in config.items():
            if value is not None:
                params.extend((name, value))
        thread_to_params, _, _ = self.parse_parameters(params)
        thread_count = int(max(thread_to_params)) if thread_to_params else 0

        config_file_handle = NamedTemporaryFile(
            mode="w",
            suffix=".tmp",
            prefix="config-",
            dir=tmp_dir,
            delete=False,
            encoding="utf-8",
        )
        config_file = config_file_handle.name
        with config_file_handle:
            for thread, thread_params in thread_to_params.items():
                if thread == 0:
                    continue

                thread_config = "auto"
                solver_params = []
                for parameter in thread_params:
                    if "--configuration" in parameter:
                        thread_config = parameter.split("=", 1)[1]
                    else:
                        solver_params.append(parameter)
                config_file_handle.write(
                    f"{thread}({thread_config}): {' '.join(solver_params)}\n"
                )

        global_params = thread_to_params.get(0, [])
        solver_args = [self.ta_bin]
        if self.encoding:
            solver_args.append(self.encoding)
        solver_args.extend((solver_instance, "--seed", str(seed)))
        solver_args.extend(global_params)
        solver_args.append(f"--mode={self.mode}")
        solver_args.extend(self.extra_args)
        solver_args.extend(
            (
                f"--configuration={config_file}",
                "--quiet=2",
                "--stats",
                f"--parallel-mode={thread_count}",
            )
        )

        watcher_file = NamedTemporaryFile(
            suffix=".log", prefix="watcher-", dir=tmp_dir, delete=False
        )
        watcher_file.close()
        solver_file = NamedTemporaryFile(
            suffix=".log", prefix="solver-", dir=tmp_dir, delete=False
        )
        solver_file.close()

        command = [
            "setsid",
            self.runsolver_bin,
            "-C",
            str(cutoff),
            "-M",
            str(self.memlimit),
            "-w",
            watcher_file.name,
            "-o",
            solver_file.name,
            *solver_args,
        ]

        return command, solver_file.name, watcher_file.name, config_file

    def parse_parameters(
        self,
        params: list[Any],
        prefix: str = "--",
        separator: str = "=",
    ) -> tuple[
        dict[int, list[str]],
        dict[int, str],
        dict[str, set[str]],
    ]:
        """parse parameters; syntax: -@[Thread]:{[component]:|S|F}*[param] [value]#
        globals parameters at thread-id 0
        Args:
            parameter : parameter list
            prefix: of build parameters, e.g. "--" (can be overwritten by parameter file)
            separator: of build parameters, e.g. "=" for --t=8 or " " for --t 8
        Returns:
            thread_to_params:    thread-id to list of parameters (0 -> global parameters)
            thread_to_solver:    thread-id to solver binary
            params_to_tags:      parameter name to smac like tags
        """
        params_to_tags: dict[str, set[str]] = {}
        thread_to_params: dict[int, list[str]] = {}
        thread_to_solver: dict[int, str] = {}
        parallel_thread_list = []
        threadIndex = 0
        while params:
            localParam: dict[str, Any] = {}
            local_prefix = prefix
            local_separator = separator
            value = ""
            option = ""
            backupparams = []
            while params != []:
                head = params.pop(0)
                value = str(params.pop(0)).replace("'", "")
                if "solver" not in head:
                    value = value.replace("__", ",")
                value_is_int = False
                try:
                    value = int(value)
                    value = str(value)
                    value_is_int = True
                except ValueError:
                    value_is_int = False
                if not value_is_int:
                    try:
                        value = round(
                            float(value), 4
                        )  # some solvers have problems with E notation, e.g. 6,37E8
                        value = str(value)
                    except ValueError:
                        pass
                if head.startswith("@" + str(threadIndex)):
                    option = head[3:]
                    optionSplits = option.split(":")
                    parameterName = (
                        optionSplits.pop()
                    )  # last item in list = parameterName
                    if (
                        parameterName == "solver"
                    ):  # special filter for solver binary path
                        thread_to_solver[threadIndex] = str(value)
                        continue
                    if parameterName == "prefix":
                        local_prefix = value
                        continue
                    if parameterName == "separator":
                        if (
                            value == "W"
                        ):  # parameter with only whitespaces is not allowed by SMAC
                            value = " "
                        local_separator = value
                        continue
                    if len(optionSplits) > 0:  # composed multi parameter
                        skip = False
                        flag = False
                        component = -1
                        if params_to_tags.get(parameterName) is None:
                            params_to_tags[parameterName] = set()
                        for opt in optionSplits:
                            if opt == "F":  # Flag
                                flag = True
                                continue
                            if opt == "S":  # skip
                                skip = True
                                continue
                            try:
                                component = int(opt)
                            except ValueError:
                                params_to_tags[parameterName].add(opt)
                        if skip:
                            continue
                        if flag and value == "no":
                            continue  # won't be passed to solver
                        if flag and value == "yes":
                            value = ""
                        if component != -1:
                            if localParam.get(parameterName) is None:
                                localParam[parameterName] = {}
                            localParam[parameterName][component] = value
                        else:
                            localParam[parameterName] = value
                        tags = params_to_tags[parameterName]
                        if "ITERATIVE" in tags:
                            parallel_thread_list.append(threadIndex)
                    else:
                        localParam[option] = value
                else:
                    backupparams.append(head)  # keep unhandled
                    backupparams.append(value)
            params = backupparams
            if not (len(localParam) == 0 and threadIndex > 0):
                thread_to_params[threadIndex] = self.__dic_to_flat_list(
                    localParam, local_prefix, local_separator
                )
            threadIndex += 1
        # print(thread_to_params)
        self.__join_multi_threading_solver(
            thread_to_params, thread_to_solver, params_to_tags, parallel_thread_list
        )
        return thread_to_params, thread_to_solver, params_to_tags

    def __join_multi_threading_solver(
        self, thread_to_params, thread_to_solver, params_to_tags, parallel_thread_list
    ):
        """
        join all multi threading solvers and increase their thread argument
        Args:
            thread_to_params:    thread-id to list of parameters (0 -> global parameters)
            thread_to_solver:    thread-id to solver binary
            params_to_tags:      parameter name to smac like tags
            parallel_thread_list: list of threadindexes of parallel solvers
        """
        handled_solvers = []
        for parallel_thread in parallel_thread_list:
            try:
                solver = thread_to_solver[parallel_thread]
            except KeyError:
                continue
            params = thread_to_params[parallel_thread]
            dup_dict = {
                thread: candidate == solver
                for thread, candidate in thread_to_solver.items()
            }
            dups = 0
            index = 1
            # remove all duplicates
            for thread, dup in dup_dict.items():
                if dup:
                    dups += 1
                    thread_to_solver.pop(thread)
                    thread_to_params.pop(thread)
                    index += 1

            # modify configuration, resp. threading parameter
            for par_index in range(0, len(params), 2):  # pair (parameter_name, value)
                parameter_name = params[par_index]
                value = params[par_index + 1]
                tags_minus = params_to_tags.get(
                    parameter_name[1:]
                )  # parameter has already prefix attached :-(
                tags_minus_minus = params_to_tags.get("--" + parameter_name[2:])
                if (tags_minus and "ITERATIVE" in tags_minus) or (
                    tags_minus_minus and "ITERATIVE" in tags_minus_minus
                ):
                    # TODO: if a parameter name is used more than once (can happen by using several solver),
                    #      the parameter tag mapping is not unique -> not proper handled right now
                    value = dups  # assumption: number of threads is an integer
                    params[par_index + 1] = str(value)
            handled_solvers.append(solver)
            thread_to_solver[parallel_thread] = solver
            thread_to_params[parallel_thread] = params

    def __sorted_dict_values(self, adict):
        keys = list(adict.keys())
        keys.sort()
        return map(adict.get, keys)

    def __dic_to_flat_list(self, adict, prefix, separator):
        """
        convert dictionary to flat parameter list
        Args:
            adict: dictionary : head -> value
            prefix: prefix of parameter head, e.g. "--"
        """
        allP = []
        for k, v in adict.items():
            if type(v) is dict:
                vsort = self.__sorted_dict_values(v)
                sortedvalues = ",".join(vsort)
                if separator == " ":
                    allP.append(prefix + k)
                    allP.append(sortedvalues)
                else:
                    allP.append(prefix + k + separator + sortedvalues)
            else:
                if type(v) is list:
                    allP.extend(v)
                else:
                    if v == "":  # flag handling
                        allP.append(prefix + k)
                    else:
                        if separator == " ":
                            allP.append(prefix + k)
                            allP.append(v)
                        else:
                            allP.append(prefix + k + separator + v)

        return allP

    def parse_output(self, fn, exit_code):
        """
        Parse a results file to extract the run's status (SUCCESS/CRASHED/etc) and other optional results.

        Args:
            fn: a name to the file containing clasp stdout.
            exit_code : exit code of target algorithm
        Returns:
            dictionary with at least the keys:
            ta_status, ta_quality, clingo_runtime
        """
        self.logger.debug(f"reading solver results from {fn}")
        with open(fn) as fp:
            data = str(fp.read())

        ta_status = None
        ta_quality = None

        match = None

        for match in re.finditer(r"Optimization: ([0-9]+)", data):
            pass

        if match:
            ta_quality = int(match.group(1))

        if (
            re.search("UNSATISFIABLE", data)
            or re.search("SATISFIABLE", data)
            or re.search("OPTIMUM FOUND", data)
        ):
            ta_status = StatusType.SUCCESS
        elif re.search("s UNKNOWN", data) or re.search("INDETERMINATE", data):
            ta_status = StatusType.TIMEOUT

        runtime_match = re.search(r"Time[ ]*:[ ]*(\d+\.\d+)s", data)
        clingo_runtime = runtime_match.group(1) if runtime_match else None

        other_output = self.parse_extra_solver_data(data)

        data_dict = {
            "ta_status": ta_status,
            "ta_quality": ta_quality,
            "clingo_runtime": clingo_runtime,
        }
        data_dict.update(other_output)

        return data_dict

    def parse_extra_solver_data(self, data):
        """
        Use this function to parse extra data from the output of the solver
        It is also possible to overwrite the data from the regular parse_output function

        this has to return a dictionary
        """
        return {}

    def read_runsolver_output(self, watcher_fn: str):
        """
        reads self._watcher_file,
        extracts runtime
        and returns if memout or timeout found

        Arguments
        ---------
        watcher_fn: str
            watcher output file of runsolver

        Returns
        -------
        A dictionary with at least the following keys:
        ta_status, ta_runtime, ta_exit_code

        """

        ta_status = StatusType.CRASHED
        ta_runtime = None
        ta_exit_code = None

        self.logger.debug(f"Reading runsolver output from {watcher_fn}")
        with open(watcher_fn) as fp:
            data = str(fp.read())

        if re.search("runsolver_max_cpu_time_exceeded", data) or re.search(
            "Maximum CPU time exceeded", data
        ):
            ta_status = StatusType.TIMEOUT

        if re.search("runsolver_max_memory_limit_exceeded", data) or re.search(
            "Maximum VSize exceeded", data
        ):
            ta_status = StatusType.TIMEOUT

        cpu_pattern1 = re.compile(f"^runsolver_cputime: ({float_regex})", re.MULTILINE)
        cpu_match1 = re.search(cpu_pattern1, data)

        cpu_pattern2 = re.compile(f"^CPU time \\(s\\): ({float_regex})", re.MULTILINE)
        cpu_match2 = re.search(cpu_pattern2, data)

        if cpu_match1:
            ta_runtime = float(cpu_match1.group(1))
        if cpu_match2:
            ta_runtime = float(cpu_match2.group(1))

        exitcode_pattern = re.compile("Child status: ([0-9]+)")
        exitcode_match = re.search(exitcode_pattern, data)

        if exitcode_match:
            ta_exit_code = int(exitcode_match.group(1))

        other_output = self.parse_extra_runsolver_data(data)

        data_dict = {
            "ta_status": ta_status,
            "ta_runtime": ta_runtime,
            "ta_exit_code": ta_exit_code,
        }
        data_dict.update(other_output)

        return data_dict

    def parse_extra_runsolver_data(self, data):
        """
        Use this function to parse extra data from the output of the runsolver
        It is also possible to overwrite the data from the regular parse_output function

        this has to return a dictionary
        """
        return {}
