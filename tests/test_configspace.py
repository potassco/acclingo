from pathlib import Path
from typing import cast

import pytest
from ConfigSpace import (
    Categorical,
    Configuration,
    ConfigurationSpace,
    UniformIntegerHyperparameter,
)

from acclingo.configspace import (
    configuration_to_solver_options,
    format_incumbent_command,
    load_parameter_space,
    parse_configuration_options,
)

PARAMETER_FILES = (
    "all_params.pcs",
    "all_params_disc.pcs",
    "limited_params.pcs",
)


@pytest.mark.parametrize("parameter_file", PARAMETER_FILES)
def test_load_parameter_space_reads_maintained_files(parameter_file):
    repository_root = Path(__file__).resolve().parents[1]

    parameter_space = load_parameter_space(
        repository_root / "acclingo" / "resources" / "pcs" / parameter_file
    )

    assert len(parameter_space) > 0
    assert parameter_space.get_default_configuration() is not None


def test_load_default_parameter_space_from_package_resources():
    parameter_space = load_parameter_space(None)

    assert len(parameter_space) > 0
    assert parameter_space.get_default_configuration() is not None
    assert "@0:S:eq-choice" in parameter_space


def test_load_parameter_space_compiles_nested_yaml():
    repository_root = Path(__file__).resolve().parents[1]
    yaml_path = repository_root / "acclingo" / "resources" / "pcs" / "all_params.yaml"

    parameter_space = load_parameter_space(yaml_path)

    assert "@0:S:eq-choice" in parameter_space
    assert "@1:1:algorithm:heuristic" in parameter_space


def test_load_parameter_space_preserves_ranges_conditions_and_forbidden_clauses():
    repository_root = Path(__file__).resolve().parents[1]
    parameter_space = load_parameter_space(
        repository_root / "acclingo" / "resources" / "pcs" / "all_params.pcs"
    )

    sat_prepro_iterations = cast(
        UniformIntegerHyperparameter,
        parameter_space["@0:2:sat-prepro"],
    )
    assert sat_prepro_iterations.lower == 1
    assert sat_prepro_iterations.upper == 50
    assert sat_prepro_iterations.log is True
    assert parameter_space["@0:F:backprop"].default_value == "yes"
    assert len(parameter_space.conditions) == 78
    assert len(parameter_space.forbidden_clauses) == 2


def test_configuration_to_solver_options_formats_parameters():
    parameter_space = ConfigurationSpace()
    parameter_space.add(
        [
            Categorical("backprop", ["yes", "no"], default="yes"),
            Categorical("@0:1:restarts", ["x"], default="x"),
            Categorical("@0:2:restarts", [100], default=100),
        ],
    )
    configuration = Configuration(
        parameter_space,
        values={
            "backprop": "yes",
            "@0:1:restarts": "x",
            "@0:2:restarts": 100,
        },
    )

    assert configuration_to_solver_options(configuration) == (
        "--restarts=x,100 --backprop=yes"
    )


def test_format_incumbent_command_includes_solver_binary():
    parameter_space = ConfigurationSpace()
    parameter_space.add(Categorical("@0:F:backprop", ["yes", "no"], default="yes"))
    configuration = Configuration(parameter_space, values={"@0:F:backprop": "yes"})

    assert format_incumbent_command(configuration, "clingo") == "clingo --backprop"
    assert (
        format_incumbent_command(configuration, "python -m clingo")
        == "python -m clingo --backprop"
    )


def test_configuration_options_omit_flags_without_negative_forms():
    config = {
        "@0:F:learn-explicit": "no",
        "@0:F:eq-dfs": "no",
        "@0:F:no-gamma": "no",
        "@1:F:update-act": "no",
        "@0:F:backprop": "no",
        "@1:F:local-restarts": "no",
    }

    assert parse_configuration_options(config) == [
        "--no-backprop",
        "--no-local-restarts",
    ]
