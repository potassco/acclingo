import gzip
import logging
import math
import shutil
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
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

from acclingo.tae.errors import FatalTAEError
from acclingo.tae.runtime import evaluate_run_result

__author__ = "Marius Lindauer"
__license__ = "3-clause BSD"


class ClaspTAE(AbstractRunner):
    """Run clingo configurations with resource monitoring."""

    allowed_options = frozenset({"encoding", "mode", "extra_args", "max_failed_trials"})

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

        memlimit, par_factor, cutoff = self._validate_resource_limits(
            scenario, memlimit, par_factor
        )

        self.ta_bin = ta_bin
        self.runsolver_bin = runsolver_bin
        self.memlimit = memlimit
        self.par_factor = float(par_factor)
        self.cutoff = float(cutoff)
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

        self.max_failed_trials = misc.get("max_failed_trials", 10)
        if self.max_failed_trials is not None:
            if isinstance(self.max_failed_trials, bool) or not isinstance(
                self.max_failed_trials, int
            ):
                raise TypeError("max_failed_trials must be an integer or null")
            if self.max_failed_trials <= 0:
                raise ValueError("max_failed_trials must be greater than zero")
        self._crashed_trials = 0

        self.logger = logging.getLogger(__name__)
        self._fatal_error: Exception | None = None

        if "mode" in misc:
            self.mode = misc["mode"]

        self.handle_misc_args(misc)

    @staticmethod
    def _validate_resource_limits(
        scenario: Scenario,
        memlimit: int,
        par_factor: float,
    ) -> tuple[int, float, float]:
        """Validate and normalize resource-limit settings."""
        if isinstance(memlimit, bool) or not isinstance(memlimit, int):
            raise TypeError("memlimit must be an integer")
        if memlimit <= 0:
            raise ValueError("memlimit must be greater than zero")

        if isinstance(par_factor, bool) or not isinstance(par_factor, (int, float)):
            raise TypeError("par_factor must be a number")
        if not math.isfinite(par_factor):
            raise ValueError("par_factor must be finite")
        if par_factor < 1:
            raise ValueError("par_factor must be at least 1")

        cutoff = scenario.runtime_cutoff
        if cutoff is None:
            cutoff = 10
        if isinstance(cutoff, bool) or not isinstance(cutoff, (int, float)):
            raise TypeError("runtime_cutoff must be a number")
        if not math.isfinite(cutoff):
            raise ValueError("runtime_cutoff must be finite")
        if cutoff <= 0:
            raise ValueError("runtime_cutoff must be greater than zero")

        return memlimit, float(par_factor), float(cutoff)

    def submit_trial(self, trial_info: TrialInfo) -> None:
        """Execute and queue one target trial; stop SMAC on fatal errors or the crash limit."""
        self._fatal_error = None
        result = self.run_wrapper(trial_info)
        if self._fatal_error is not None:
            raise self._fatal_error
        self._results_queue.append(result)

        _, trial_value = result
        if trial_value.status is not StatusType.CRASHED:
            return
        self._crashed_trials += 1
        if (
            self.max_failed_trials is not None
            and self._crashed_trials >= self.max_failed_trials
        ):
            self.logger.error(
                "Stopping optimization after %d crashed trials (max_failed_trials).",
                self._crashed_trials,
            )
            # SMBO treats StopIteration from submit_trial as a stop request and still records queued results.
            raise StopIteration

    def iter_results(self) -> Iterator[tuple[TrialInfo, TrialValue]]:
        """Return and clear results currently queued by SMAC."""
        results = self._results_queue.copy()
        self._results_queue.clear()
        return iter(results)

    def wait(self) -> None:
        """Wait for synchronous trial execution to finish."""

    @staticmethod
    def _normalize_stderr(stderr: object) -> str:
        """Convert captured process stderr into bounded text metadata."""
        if isinstance(stderr, bytes):
            return stderr.decode("utf-8", errors="replace")[:4096]
        if isinstance(stderr, str):
            return stderr[:4096]
        return ""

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
        """Execute one clingo trial; any raised error is fatal to the optimization."""
        try:
            return self._run_trial(config, instance, seed)
        except Exception as error:
            # SMAC's run_wrapper converts this into CRASHED; submit_trial re-raises it.
            self._fatal_error = error
            raise

    def _run_trial(
        self,
        config: Configuration | Mapping[str, Any],
        instance: str | None,
        seed: int | None,
    ) -> RunnerResult:
        """Execute one clingo trial and normalize its run result."""
        cutoff = self.cutoff
        seed = self._scenario.seed if seed is None else seed
        with TemporaryDirectory(prefix="acclingo-run-") as temp_dir:
            command, solver_file, watcher_file = self._build_cmd(
                config, instance, seed, cutoff, temp_dir=temp_dir
            )
            process = subprocess.run(
                command, capture_output=True, text=True, check=False
            )
            stderr = self._normalize_stderr(process.stderr)

            # The log file is pre-created, so runsolver that never started leaves it empty.
            runsolver_output = Path(watcher_file).read_text(encoding="utf-8")
            if not runsolver_output:
                raise FatalTAEError(f"runsolver did not start; stderr: {stderr}")

            try:
                solver_output = Path(solver_file).read_text(encoding="utf-8")
            except UnicodeDecodeError as error:
                additional_info: dict[str, object] = {
                    "failure_reason": "execution_error",
                    "error_type": type(error).__name__,
                    "error": str(error),
                }
                if stderr:
                    additional_info["stderr"] = stderr
                return (
                    StatusType.CRASHED,
                    cutoff * self.par_factor,
                    cutoff,
                    0.0,
                    additional_info,
                )
            return self.evaluate_result(
                solver_output, runsolver_output, cutoff, instance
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

    def _build_cmd(
        self,
        config: Configuration | Mapping[str, Any],
        instance: str | None,
        seed: int,
        cutoff: float,
        temp_dir: str | Path | None = None,
    ) -> tuple[list[str], str, str]:
        """Build the isolated runsolver and solver command for one trial.

        Args:
            config: SMAC configuration or a configuration mapping.
            instance: Instance path for the target solver.
            seed: Solver random seed.
            cutoff: Runtime limit in seconds.
            temp_dir: Optional directory for temporary trial files.

        Returns:
            Command arguments and paths for solver output and runsolver log.
        """
        tmp_dir = str(temp_dir) if temp_dir is not None else "."

        solver_instance = instance or ""
        if instance is not None and instance.endswith(".gz"):
            try:
                with (
                    NamedTemporaryFile(
                        suffix=".lp",
                        prefix="instance-",
                        dir=tmp_dir,
                        delete=False,
                    ) as target,
                    gzip.open(instance, "rb") as source,
                ):
                    shutil.copyfileobj(source, target)
            except (OSError, EOFError) as error:
                raise FatalTAEError(
                    f"cannot decompress instance {instance}: {error}"
                ) from error
            solver_instance = target.name

        solver_args = [self.ta_bin]
        if self.encoding:
            solver_args.append(self.encoding)
        solver_args.extend((solver_instance, "--seed", str(seed)))
        solver_args.extend(self.parse_parameters(config))
        solver_args.append(f"--mode={self.mode}")
        solver_args.extend(self.extra_args)
        solver_args.extend(
            (
                "--quiet=2",
                "--stats",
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

        return command, solver_file.name, watcher_file.name

    def parse_parameters(
        self,
        config: Mapping[str, Any],
    ) -> list[str]:
        """Convert a configuration mapping into clingo option arguments, one per item."""

        values_by_name: dict[str, dict[int, str]] = {}

        for name, raw_value in config.items():
            if raw_value is None:
                continue

            name = str(name)
            value = str(raw_value).replace("'", "")
            value = value.replace("__", ",")

            parts = name.split(":")
            parameter_name = parts[-1]

            if len(parts) >= 2 and parts[1] in {"F", "S"}:
                if parts[1] == "S":
                    continue
                if value == "no":
                    parameter_name = f"no-{parameter_name}"
                    value = ""
                elif value == "yes":
                    value = ""
                position = 1
            elif len(parts) >= 2 and parts[1].isdigit():
                position = int(parts[1])
            else:
                position = 1

            if parameter_name == "solver":
                continue

            if parameter_name not in values_by_name:
                values_by_name[parameter_name] = {}

            values_by_name[parameter_name][position] = value

        options: list[str] = []
        for parameter_name, values in values_by_name.items():
            sorted_values = [values[position] for position in sorted(values)]
            joined = ",".join(sorted_values)
            if joined == "":
                options.append(f"--{parameter_name}")
            else:
                options.append(f"--{parameter_name}={joined}")

        return options
