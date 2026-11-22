import importlib.util
import inspect
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from smac import Scenario
from smac.runhistory.enumerations import StatusType
from smac.runner.abstract_runner import AbstractRunner


class PluginTargetRunner(AbstractRunner):
    def __init__(
        self,
        scenario: Scenario,
        target_function: Callable[..., Any],
        options: dict[str, Any],
    ) -> None:
        super().__init__(scenario)
        self._target_function = target_function
        self._options = options

    def submit_trial(self, trial_info) -> None:
        self._results_queue.append(self.run_wrapper(trial_info))

    def iter_results(self):
        results = self._results_queue.copy()
        self._results_queue.clear()
        return iter(results)

    def wait(self) -> None:
        return None

    def is_running(self) -> bool:
        return False

    def count_available_workers(self) -> int:
        return 1

    def run(
        self,
        config,
        instance: str | None = None,
        budget: float | None = None,
        seed: int | None = None,
        additional_info: dict[str, Any] | None = None,
    ):
        cutoff = self._scenario.runtime_cutoff or 10
        seed = self._scenario.seed if seed is None else seed
        result = self._target_function(
            config=config,
            instance=instance,
            cutoff=cutoff,
            seed=seed,
            **self._options,
        )
        return normalize_plugin_result(result)


def normalize_plugin_result(result: Any):
    if isinstance(result, tuple) and len(result) in {4, 5}:
        status, cost, runtime, *tail = result
        if len(tail) == 1:
            cpu_time = runtime
            additional_info = tail[0]
        else:
            cpu_time, additional_info = tail
        if isinstance(status, str):
            try:
                status = StatusType[status.upper()]
            except KeyError as error:
                raise ValueError(f"Unsupported plugin status: {status!r}") from error
        elif not isinstance(status, StatusType):
            raise TypeError("Plugin status must be an SMAC StatusType or its name")
        if not isinstance(additional_info, dict):
            raise TypeError("Plugin additional information must be a dictionary")
        return status, float(cost), float(runtime), float(cpu_time), additional_info

    if isinstance(result, (int, float)) and not isinstance(result, bool):
        return StatusType.SUCCESS, float(result), 0.0, 0.0, {}

    raise TypeError(
        "Plugin target_function must return a scalar cost, a 4-tuple "
        "(status, cost, runtime, additional_info), or a 5-tuple "
        "(status, cost, runtime, cpu_time, additional_info)"
    )


def load_target_runner(
    plugin_path: str | Path,
    scenario: Scenario,
    options: dict[str, Any] | None = None,
    runner_options: dict[str, Any] | None = None,
) -> AbstractRunner:
    options = options or {}
    runner_options = runner_options or {}
    reserved = {"config", "instance", "cutoff", "seed"}
    conflicts = reserved.intersection(options)
    if conflicts:
        names = ", ".join(sorted(conflicts))
        raise ValueError(
            f"Plugin options cannot override reserved run arguments: {names}"
        )

    path = Path(plugin_path)
    if not path.is_file():
        raise ValueError(f"Plugin file does not exist: {path}")

    spec = importlib.util.spec_from_file_location(
        f"acclingo_plugin_{uuid4().hex}", path
    )
    if spec is None or spec.loader is None:
        raise ValueError(f"Could not load plugin module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    target_function = getattr(module, "target_function", None)
    runner_factory = getattr(module, "create_runner", None)
    if target_function is not None and runner_factory is not None:
        raise ValueError(
            "Plugin must export only one of 'target_function' or 'create_runner'"
        )
    if runner_factory is not None:
        if not callable(runner_factory):
            raise TypeError("Plugin 'create_runner' must be callable")
        factory_options = {**runner_options, **options}
        runner = runner_factory(scenario=scenario, options=factory_options)
        if not isinstance(runner, AbstractRunner):
            raise TypeError("Plugin 'create_runner' must return an SMAC AbstractRunner")
        return runner
    if not callable(target_function):
        raise ValueError(
            "Plugin must export a callable named 'target_function' or 'create_runner'"
        )

    try:
        inspect.signature(target_function).bind(
            config=object(),
            instance="instance",
            cutoff=1,
            seed=1,
            **options,
        )
    except TypeError as error:
        raise TypeError(
            "Plugin target_function must accept config, instance, cutoff, seed, "
            "and the supplied auxiliary options"
        ) from error

    return PluginTargetRunner(scenario, target_function, options)
