import pytest
from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter
from smac import Scenario
from smac.runhistory.enumerations import StatusType

from acclingo.tae.plugins import (
    load_target_runner,
    normalize_choice,
    normalize_plugin_result,
    require_mapping,
)


def test_target_function_plugin_receives_run_and_auxiliary_arguments(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def target_function(config, instance, cutoff, seed, encoding):\n"
        "    assert config['x'] == 1\n"
        "    return ('SUCCESS', 2.5, 1.25, 1.0, {'encoding': encoding, 'seed': seed})\n",
        encoding="utf-8",
    )
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1, default_value=1))
    scenario = Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=8,
        output_directory=tmp_path / "output",
    )
    runner = load_target_runner(
        plugin_path,
        scenario,
        {"encoding": "fixture.lp"},
    )

    result = runner.run(
        config=parameter_space.get_default_configuration(),
        instance="fixture-instance",
        seed=7,
    )

    assert result == (
        StatusType.SUCCESS,
        2.5,
        1.25,
        1.0,
        {"encoding": "fixture.lp", "seed": 7},
    )


def make_scenario(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    return Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=8,
        output_directory=tmp_path / "output",
    )


def test_target_function_plugin_supports_scalar_and_four_field_results(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def target_function(config, instance, cutoff, seed, mode):\n"
        "    if mode == 'scalar':\n"
        "        return 2.5\n"
        "    return ('SUCCESS', 3.5, 1.75, {'mode': mode})\n",
        encoding="utf-8",
    )
    runner = load_target_runner(
        plugin_path, make_scenario(tmp_path), {"mode": "scalar"}
    )
    configuration = make_scenario(tmp_path).configspace.get_default_configuration()
    scalar_result = runner.run(
        config=configuration, instance="fixture-instance", seed=3
    )
    tuple_runner = load_target_runner(
        plugin_path, make_scenario(tmp_path), {"mode": "tuple"}
    )
    tuple_result = tuple_runner.run(
        config=configuration, instance="fixture-instance", seed=3
    )

    assert scalar_result == (StatusType.SUCCESS, 2.5, 0.0, 0.0, {})
    assert tuple_result == (StatusType.SUCCESS, 3.5, 1.75, 1.75, {"mode": "tuple"})


def test_plugin_without_explicit_callable_is_rejected(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text("class UnnamedRunner: pass\n", encoding="utf-8")

    with pytest.raises(ValueError, match=r"target_function.*create_runner"):
        load_target_runner(plugin_path, make_scenario(tmp_path))


def test_plugin_with_incompatible_signature_is_rejected(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text("def target_function(config): return 1\n", encoding="utf-8")

    with pytest.raises(TypeError, match="must accept config, instance, cutoff, seed"):
        load_target_runner(plugin_path, make_scenario(tmp_path))


def test_plugin_with_unprovided_required_argument_is_rejected(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def target_function(config, instance, cutoff, seed, required): return 1\n",
        encoding="utf-8",
    )

    with pytest.raises(TypeError, match="must accept config, instance, cutoff, seed"):
        load_target_runner(plugin_path, make_scenario(tmp_path))


def test_plugin_with_invalid_result_is_rejected(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def target_function(config, instance, cutoff, seed): return 'not a cost'\n",
        encoding="utf-8",
    )
    scenario = make_scenario(tmp_path)
    runner = load_target_runner(plugin_path, scenario)

    with pytest.raises(TypeError, match="must return a scalar cost"):
        runner.run(
            config=scenario.configspace.get_default_configuration(),
            instance="fixture-instance",
            seed=3,
        )


def test_create_runner_plugin_returns_modern_runner(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "from acclingo.tae.plugins import PluginTargetRunner\n"
        "def create_runner(scenario, options):\n"
        "    assert options['ta_bin'] == 'solver'\n"
        "    return PluginTargetRunner(scenario, lambda config, instance, cutoff, seed: 4.0, {})\n",
        encoding="utf-8",
    )
    runner = load_target_runner(
        plugin_path,
        make_scenario(tmp_path),
        runner_options={"ta_bin": "solver"},
    )

    result = runner.run(
        config=make_scenario(tmp_path).configspace.get_default_configuration(),
        instance="fixture-instance",
        seed=5,
    )

    assert result[:4] == (StatusType.SUCCESS, 4.0, 0.0, 0.0)


def test_target_function_plugin_receives_separate_shared_settings_and_options(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def target_function(config, instance, cutoff, seed, shared_settings, plugin_options):\n"
        "    assert shared_settings.target_binary == 'solver-a'\n"
        "    assert plugin_options == {'encoding': 'relative.lp', 'ta_bin': 'plugin-value'}\n"
        "    return 1.25\n",
        encoding="utf-8",
    )
    runner = load_target_runner(
        plugin_path,
        make_scenario(tmp_path),
        {"encoding": "relative.lp", "ta_bin": "plugin-value"},
        runner_options={"ta_bin": "solver-a", "runsolver_bin": "runsolver-a"},
    )

    result = runner.run(
        config=make_scenario(tmp_path).configspace.get_default_configuration(),
        instance="fixture-instance",
        seed=11,
    )

    assert result == (StatusType.SUCCESS, 1.25, 0.0, 0.0, {})


def test_runner_factory_plugin_receives_separate_shared_settings_and_options(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "from acclingo.tae.plugins import PluginTargetRunner\n"
        "def create_runner(scenario, shared_settings, plugin_options):\n"
        "    assert shared_settings.target_binary == 'solver-a'\n"
        "    assert plugin_options['mode'] == 'unchanged'\n"
        "    return PluginTargetRunner(scenario, lambda config, instance, cutoff, seed: 2.0, {})\n",
        encoding="utf-8",
    )
    runner = load_target_runner(
        plugin_path,
        make_scenario(tmp_path),
        {"mode": "unchanged"},
        runner_options={"ta_bin": "solver-a"},
    )

    assert (
        runner.run(
            config=make_scenario(tmp_path).configspace.get_default_configuration(),
            instance="fixture-instance",
        )[1]
        == 2.0
    )


def test_plugin_startup_validation_runs_before_runner_creation(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def validate_options(shared_settings, plugin_options):\n"
        "    if plugin_options.get('mode') != 'fast':\n"
        "        raise ValueError('mode must be fast')\n"
        "def target_function(config, instance, cutoff, seed, shared_settings, plugin_options):\n"
        "    return 1.0\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="mode must be fast"):
        load_target_runner(
            plugin_path,
            make_scenario(tmp_path),
            {"mode": "slow"},
            runner_options={"ta_bin": "solver-a"},
        )


def test_validation_helpers_return_normalized_values_and_validate_types():
    options = require_mapping({"mode": "FAST"})

    assert normalize_choice(options["mode"], {"fast": "fast", "slow": "slow"}) == "fast"

    with pytest.raises(TypeError, match="must be a mapping"):
        require_mapping(["not", "a", "mapping"])


def test_plugin_shared_settings_preserve_plugin_name_collision_values(tmp_path):
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(
        "def target_function(config, instance, cutoff, seed, shared_settings, plugin_options):\n"
        "    assert plugin_options['ta_bin'] == 'relative/custom.so'\n"
        "    return ('TIMEOUT', 99, 0.5, {'note': 'unchanged'})\n",
        encoding="utf-8",
    )
    runner = load_target_runner(
        plugin_path,
        make_scenario(tmp_path),
        {"ta_bin": "relative/custom.so"},
        runner_options={"ta_bin": "actual-solver"},
    )

    result = runner.run(
        config=make_scenario(tmp_path).configspace.get_default_configuration(),
        instance="fixture-instance",
    )

    assert result == (StatusType.TIMEOUT, 99.0, 0.5, 0.5, {"note": "unchanged"})


def test_plugin_rejects_invalid_status_cost_runtime_and_info():
    with pytest.raises(ValueError, match="Unsupported plugin status"):
        normalize_plugin_result(("NO_SUCH_STATUS", 1, 1, {}))
    with pytest.raises(TypeError, match="cost"):
        normalize_plugin_result((StatusType.SUCCESS, "expensive", 1, {}))
    with pytest.raises(TypeError, match="additional information"):
        normalize_plugin_result((StatusType.SUCCESS, 1, 1, ["bad"]))
