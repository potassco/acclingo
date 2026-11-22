import importlib.util
import inspect
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from smac import Scenario
from smac.runhistory.enumerations import StatusType
from smac.runner.abstract_runner import AbstractRunner


@dataclass(frozen=True)
class PluginSharedSettings:
    """Run settings shared with every custom target plugin."""

    target_binary: str | None = None
    runsolver_binary: str | None = None
    memlimit: int | None = None
    run_objective: str = "runtime"
    par_factor: float = 1.0

    @property
    def ta_bin(self) -> str | None:
        return self.target_binary

    @property
    def runsolver_bin(self) -> str | None:
        return self.runsolver_binary

    @property
    def run_obj(self) -> str:
        return self.run_objective

    def __getitem__(self, name: str) -> Any:
        return getattr(self, name)

    def get(self, name: str, default: Any = None) -> Any:
        return getattr(self, name, default)


class PluginTargetRunner(AbstractRunner):
    def __init__(
        self,
        scenario: Scenario,
        target_function: Callable[..., Any],
        plugin_options: dict[str, Any],
        shared_settings: PluginSharedSettings | None = None,
    ) -> None:
        super().__init__(scenario)
        self._target_function = target_function
        self._plugin_options = plugin_options
        self._shared_settings = shared_settings or PluginSharedSettings()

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
        new_arguments = {
            "config": config,
            "instance": instance,
            "cutoff": cutoff,
            "seed": seed,
            "shared_settings": self._shared_settings,
            "plugin_options": self._plugin_options,
        }
        try:
            inspect.signature(self._target_function).bind(**new_arguments)
        except TypeError:
            try:
                inspect.signature(self._target_function).bind(
                    config, instance, cutoff, seed,
                    self._shared_settings, self._plugin_options,
                )
            except TypeError:
                pass
            else:
                result = self._target_function(
                    config, instance, cutoff, seed,
                    self._shared_settings, self._plugin_options,
                )
                return normalize_plugin_result(result)
            try:
                inspect.signature(self._target_function).bind(
                    config=config,
                    instance=instance,
                    cutoff=cutoff,
                    seed=seed,
                    **self._plugin_options,
                )
            except TypeError:
                result = self._target_function(
                    config=config,
                    instance=instance,
                    cutoff=cutoff,
                    seed=seed,
                    **self._plugin_options,
                )
            else:
                result = self._target_function(
                    config=config,
                    instance=instance,
                    cutoff=cutoff,
                    seed=seed,
                    **self._plugin_options,
                )
        else:
            result = self._target_function(**new_arguments)
        return normalize_plugin_result(result)


def require_mapping(value: Any, name: str = "plugin options") -> dict[str, Any]:
    """Return a plugin mapping or raise a type error with a field name."""

    if not isinstance(value, Mapping):
        raise TypeError(f"{name} must be a mapping")
    return dict(value)


def normalize_choice(value: Any, choices: Iterable[str] | Mapping[str, str], name: str = "value") -> str:
    """Normalize a string choice, accepting case-insensitive matching for strings."""

    if isinstance(choices, Mapping):
        choices_by_name = dict(choices)
    else:
        choices_by_name = {choice: choice for choice in choices}
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    normalized = value.strip().lower()
    for accepted, output in choices_by_name.items():
        if normalized == accepted.lower():
            return output
    accepted_names = ", ".join(sorted(choices_by_name))
    raise ValueError(f"Unsupported {name}: {value!r}; expected one of {accepted_names}")


def require_string(value: Any, name: str = "value") -> str:
    """Require a non-empty string value."""

    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value:
        raise ValueError(f"{name} must not be empty")
    return value


def normalize_float(value: Any, name: str = "value") -> float:
    """Require and normalize a numeric value to float."""

    if isinstance(value, bool):
        raise TypeError(f"{name} must be a number")
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise TypeError(f"{name} must be a number") from error


def normalize_int(value: Any, name: str = "value") -> int:
    """Require and normalize an integer value."""

    if isinstance(value, bool):
        raise TypeError(f"{name} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        try:
            normalized = int(value)
        except ValueError as error:
            raise TypeError(f"{name} must be an integer") from error
        return normalized
    raise TypeError(f"{name} must be an integer")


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
        if isinstance(cost, bool) or isinstance(runtime, bool) or isinstance(cpu_time, bool):
            raise TypeError("Plugin cost and timing values must be numbers")
        try:
            cost = float(cost)
            runtime = float(runtime)
            cpu_time = float(cpu_time)
        except (TypeError, ValueError) as error:
            raise TypeError("Plugin cost and timing values must be numbers") from error
        return status, cost, runtime, cpu_time, additional_info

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
    options = require_mapping(options or {})
    runner_options = require_mapping(runner_options or {})
    shared_settings = PluginSharedSettings(
        target_binary=runner_options.get("ta_bin"),
        runsolver_binary=runner_options.get("runsolver_bin"),
        memlimit=runner_options.get("memlimit"),
        run_objective=runner_options.get("run_obj", "runtime"),
        par_factor=runner_options.get("par_factor", 1.0),
    )
    reserved = {"config", "instance", "cutoff", "seed", "shared_settings", "plugin_options"}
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
        validator = getattr(module, "validate_options", None) or getattr(module, "validate_plugin_options", None)
        if validator is not None:
            if not callable(validator):
                raise TypeError("Plugin option validator must be callable")
            _call_plugin_validator(validator, shared_settings, options)
        try:
            inspect.signature(runner_factory).bind(
                scenario, shared_settings, options
            )
        except TypeError:
            factory_options = {**runner_options, **options}
            runner = runner_factory(scenario=scenario, options=factory_options)
        else:
            runner = runner_factory(scenario, shared_settings, options)
        if not isinstance(runner, AbstractRunner):
            raise TypeError("Plugin 'create_runner' must return an SMAC AbstractRunner")
        return runner
    if not callable(target_function):
        raise ValueError(
            "Plugin must export a callable named 'target_function' or 'create_runner'"
        )

    validator = getattr(module, "validate_options", None) or getattr(module, "validate_plugin_options", None)
    if validator is not None:
        if not callable(validator):
            raise TypeError("Plugin option validator must be callable")
        _call_plugin_validator(validator, shared_settings, options)

    try:
        inspect.signature(target_function).bind(
            object(), "instance", 1, 1, shared_settings, options
        )
    except TypeError:
        try:
            inspect.signature(target_function).bind(
                config=object(),
                instance="instance",
                cutoff=1,
                seed=1,
                shared_settings=shared_settings,
                plugin_options=options,
            )
        except TypeError:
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
    return PluginTargetRunner(scenario, target_function, options, shared_settings)


def _call_plugin_validator(
    validator: Callable[..., Any],
    shared_settings: PluginSharedSettings,
    plugin_options: dict[str, Any],
) -> None:
    signature = inspect.signature(validator)
    try:
        signature.bind(
            shared_settings=shared_settings,
            plugin_options=plugin_options,
        )
    except TypeError:
        try:
            signature.bind(plugin_options=plugin_options)
        except TypeError:
            try:
                signature.bind(plugin_options)
            except TypeError as error:
                raise TypeError(
                    "Plugin validator must accept shared_settings and plugin_options"
                ) from error
            validator(plugin_options)
        else:
            validator(plugin_options=plugin_options)
    else:
        validator(
            shared_settings=shared_settings,
            plugin_options=plugin_options,
        )
