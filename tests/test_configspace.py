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
    yaml_path = (
        repository_root
        / "acclingo"
        / "resources"
        / "pcs"
        / "all_params.yaml"
    )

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


def test_configuration_to_solver_options_preserves_annotations():
    parameter_space = ConfigurationSpace()
    parameter_space.add(
        [
            Categorical("@0:F:backprop", ["yes", "no"], default="yes"),
            Categorical("@0:S:deletion", ["yes", "no"], default="no"),
            Categorical("@0:No:contraction", ["no"], default="no"),
            Categorical("@0:1:restarts", ["x"], default="x"),
            Categorical("@0:2:restarts", [100], default=100),
            Categorical("@1:F:local-restarts", ["yes", "no"], default="yes"),
        ],
    )
    configuration = Configuration(
        parameter_space,
        values={
            "@0:F:backprop": "yes",
            "@0:S:deletion": "no",
            "@0:No:contraction": "no",
            "@0:1:restarts": "x",
            "@0:2:restarts": 100,
            "@1:F:local-restarts": "yes",
        },
    )

    assert configuration_to_solver_options(configuration, thread_separator=" // ") == (
        "--restarts=x,100 --backprop --no-contraction // --local-restarts"
    )


def test_format_incumbent_command_includes_solver_binary():
    parameter_space = ConfigurationSpace()
    parameter_space.add(Categorical("@0:F:backprop", ["yes", "no"], default="yes"))
    configuration = Configuration(parameter_space, values={"@0:F:backprop": "yes"})

    assert format_incumbent_command(configuration, "clingo") == "clingo --backprop"


def test_format_threaded_incumbent_command_includes_thread_separator():
    parameter_space = ConfigurationSpace()
    parameter_space.add(
        [
            Categorical("@0:F:backprop", ["yes", "no"], default="yes"),
            Categorical("@1:F:local-restarts", ["yes", "no"], default="yes"),
        ],
    )
    configuration = Configuration(
        parameter_space,
        values={"@0:F:backprop": "yes", "@1:F:local-restarts": "yes"},
    )

    assert (
        format_incumbent_command(
            configuration,
            "/opt/clingo solver",
            thread_separator=" // ",
        )
        == "'/opt/clingo solver' --backprop // --local-restarts"
    )
