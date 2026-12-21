import json
import sys
from pathlib import Path
from typing import cast

import pytest
from ConfigSpace import (
    Categorical,
    Configuration,
    ConfigurationSpace,
    UniformIntegerHyperparameter,
)
from ConfigSpace.util import deactivate_inactive_hyperparameters

from acclingo.configspace import (
    RepresentativeParameterCase,
    configuration_to_solver_options,
    discover_maintained_parameter_files,
    format_incumbent_command,
    generate_representative_cases,
    load_parameter_space,
    parse_configuration_options,
    validate_parameter_cases,
    validate_parameter_space,
)

MAINTAINED_PARAMETER_FILES = discover_maintained_parameter_files()


@pytest.mark.parametrize("parameter_file", MAINTAINED_PARAMETER_FILES)
def test_load_parameter_space_reads_maintained_files(parameter_file):
    parameter_space = load_parameter_space(parameter_file)

    assert len(parameter_space) > 0
    assert parameter_space.get_default_configuration() is not None


def test_discover_maintained_parameter_files(tmp_path):
    (tmp_path / "b.yml").write_text("parameters: {}\n", encoding="utf-8")
    (tmp_path / "a.yaml").write_text("parameters: {}\n", encoding="utf-8")
    (tmp_path / "legacy.pcs").write_text("", encoding="utf-8")

    assert discover_maintained_parameter_files(tmp_path) == (
        tmp_path / "a.yaml",
        tmp_path / "b.yml",
    )


def test_maintained_parameter_files_are_validated_through_public_workflow(tmp_path):
    assert MAINTAINED_PARAMETER_FILES

    recorder = tmp_path / "recorder.py"
    recorder.write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )

    for parameter_file in MAINTAINED_PARAMETER_FILES:
        results = validate_parameter_space(
            parameter_file,
            solver=f"{sys.executable} {recorder}",
        )
        assert results
        assert all(result.status == "accepted" for result in results)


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


def test_generate_representative_cases_for_public_parameters(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    mode:
        scope: global
        type: categorical
        choices: [fast, slow]
        initial: fast
    count:
        scope: global
        type: integer
        range: [2, 10]
        initial: 4
    ratio:
        scope: global
        type: float
        range: [0.0, 1.0]
        initial: 0.5
    cutoff:
        scope: global
        type: integer
        optional: true
        range: [5, 6]
        inactive: [0]
        initial: 5
    tiny:
        scope: global
        type: integer
        range: [2, 3]
        initial: 2
""",
        encoding="utf-8",
    )

    cases = generate_representative_cases(path)

    assert [
        (case.parameter, case.value)
        for case in cases
        if case.parameter.endswith("mode")
    ] == [
        ("@0:mode", "fast"),
        ("@0:mode", "slow"),
    ]
    assert [case.value for case in cases if case.parameter.endswith("count")] == [
        2,
        4,
        6,
        8,
        10,
    ]
    assert [case.value for case in cases if case.parameter.endswith("ratio")] == [
        0.0,
        0.25,
        0.5,
        0.75,
        1.0,
    ]
    assert [case.value for case in cases if case.parameter.endswith("cutoff")] == [5, 6]
    assert [case.value for case in cases if case.parameter.endswith("tiny")] == [2, 3]
    assert all(case.source == path for case in cases)
    assert not any("-choice" in case.parameter for case in cases)


def test_validate_parameter_cases_executes_each_case_in_isolation(tmp_path):
    recorder = tmp_path / "recorder.py"
    recorder.write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    instance = tmp_path / "custom.lp"
    instance.write_text("custom.\n", encoding="utf-8")
    cases = [
        RepresentativeParameterCase("@0:mode", "fast", tmp_path / "parameters.yaml"),
        RepresentativeParameterCase("@0:mode", "slow", tmp_path / "parameters.yaml"),
    ]

    results = validate_parameter_cases(
        cases,
        solver=f"{sys.executable} {recorder}",
        instance=instance,
    )

    assert [result.status for result in results] == ["accepted", "accepted"]
    assert [result.parameter for result in results] == ["@0:mode", "@0:mode"]
    assert [result.value for result in results] == ["fast", "slow"]
    assert [result.translated_option for result in results] == [
        "--mode=fast",
        "--mode=slow",
    ]
    assert [json.loads(result.stdout.strip()) for result in results] == [
        [str(instance), "--mode=fast"],
        [str(instance), "--mode=slow"],
    ]


def test_validate_parameter_cases_uses_default_a_instance(tmp_path):
    recorder = tmp_path / "recorder.py"
    recorder.write_text(
        "import json, pathlib, sys\n"
        "print(json.dumps([sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[1]).read_text()]))\n",
        encoding="utf-8",
    )
    case = RepresentativeParameterCase("@0:mode", "fast", tmp_path / "parameters.yaml")

    result = validate_parameter_cases(
        [case],
        solver=f"{sys.executable} {recorder}",
    )[0]

    instance_argument, option, instance_text = json.loads(result.stdout.strip())
    assert instance_argument.endswith("/instance.lp")
    assert option == "--mode=fast"
    assert instance_text == "a.\n"


def test_validate_parameter_space_tests_inactive_options_without_siblings(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    mode:
        scope: global
        type: categorical
        choices: [fast, slow]
        initial: fast
    cutoff:
        scope: global
        type: integer
        optional: true
        range: [5, 6]
        inactive: [0]
        initial: 5
""",
        encoding="utf-8",
    )
    recorder = tmp_path / "recorder.py"
    recorder.write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )

    results = validate_parameter_space(
        path,
        solver=f"{sys.executable} {recorder}",
        num_interior_samples=1,
    )

    cutoff_results = [
        result for result in results if result.parameter.endswith("cutoff")
    ]
    assert [result.translated_option for result in cutoff_results] == [
        "--cutoff=5",
        "--cutoff=6",
    ]
    for result in cutoff_results:
        arguments = json.loads(result.stdout.strip())
        assert arguments[-1] == result.translated_option
        assert len(arguments) == 2
        assert not any(argument.startswith("--mode") for argument in arguments)


def test_validate_parameter_cases_reports_missing_executable(tmp_path):
    case = RepresentativeParameterCase("@0:mode", "fast", tmp_path / "parameters.yaml")

    result = validate_parameter_cases(
        [case],
        solver="acclingo-definitely-missing-solver",
    )[0]

    assert result.status == "launch_failure"
    assert result.return_code is None
    assert result.stdout == ""
    assert "acclingo-definitely-missing-solver" in result.stderr


def test_validate_parameter_cases_reports_rejected_output(tmp_path):
    solver = tmp_path / "reject.py"
    solver.write_text(
        "import sys\nprint('solver rejection')\nprint('bad option', file=sys.stderr)\nsys.exit(7)\n",
        encoding="utf-8",
    )
    case = RepresentativeParameterCase("@0:mode", "fast", tmp_path / "parameters.yaml")

    result = validate_parameter_cases(
        [case],
        solver=f"{sys.executable} {solver}",
    )[0]

    assert result.status == "rejected"
    assert result.return_code == 7
    assert "solver rejection" in result.stdout
    assert "bad option" in result.stderr


def test_validate_parameter_cases_reports_timeout_with_output(tmp_path):
    solver = tmp_path / "timeout.py"
    solver.write_text(
        "import time, sys\nprint('starting', flush=True)\ntime.sleep(1)\n",
        encoding="utf-8",
    )
    case = RepresentativeParameterCase("@0:mode", "fast", tmp_path / "parameters.yaml")

    result = validate_parameter_cases(
        [case],
        solver=f"{sys.executable} {solver}",
        timeout=0.05,
    )[0]

    assert result.status == "timeout"
    assert result.return_code is None
    assert "starting" in result.stdout


def test_generate_representative_cases_uses_log_scale_interior_samples(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    count:
        scope: global
        type: integer
        range: [1, 81]
        log: true
        initial: 9
    ratio:
        scope: global
        type: float
        range: [0.1, 10.0]
        log: true
        initial: 1.0
""",
        encoding="utf-8",
    )

    cases = generate_representative_cases(path)

    count_values = [case.value for case in cases if case.parameter.endswith("count")]
    ratio_values = [case.value for case in cases if case.parameter.endswith("ratio")]
    assert count_values == [1, 3, 9, 27, 81]
    assert ratio_values == pytest.approx([0.1, 0.316228, 1.0, 3.162278, 10.0])


def test_generate_representative_cases_supports_custom_interior_count(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    count:
        scope: global
        type: integer
        range: [2, 3]
        initial: 2
    ratio:
        scope: global
        type: float
        range: [0.0, 1.0]
        initial: 0.5
""",
        encoding="utf-8",
    )

    cases = generate_representative_cases(path, num_interior_samples=1)

    count_values = [case.value for case in cases if case.parameter.endswith("count")]
    ratio_values = [case.value for case in cases if case.parameter.endswith("ratio")]
    assert count_values == [2, 3]
    assert ratio_values == [0.0, 0.5, 1.0]


def test_top_level_categorical_rejects_branching_choices(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    strategy:
        scope: global
        type: categorical
        initial: oll
        choices:
            oll:
                - name: limit
                  type: integer
                  range: [1, 10]
                  initial: 5
            bb: []
""",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="Top-level categorical branching is not supported; use type: compound",
    ):
        load_parameter_space(path)


def test_nested_choice_does_not_affect_following_sibling_component(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    feature:
        scope: global
        type: compound
        components:
            - name: algorithm
              type: categorical
              choices:
                oll: []
                bb: []
            - name: limit
              type: integer
              range: [1, 10]
              initial: 5
""",
        encoding="utf-8",
    )

    space = load_parameter_space(path)
    for algorithm in ("oll", "bb"):
        values = dict(space.get_default_configuration())
        values["@0:1:algorithm:feature"] = algorithm
        enabled = deactivate_inactive_hyperparameters(values, space)
        assert enabled["@0:2:limit:feature"] == 5


def test_nested_branch_activates_only_latest_choice(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    feature:
        scope: global
        type: compound
        components:
            - name: mode
              type: categorical
              choices:
                oll:
                    - name: strategy
                      type: categorical
                      choices:
                        pmres:
                            - name: limit
                              type: integer
                              range: [1, 10]
                              initial: 5
                        oll: []
                bb: []
""",
        encoding="utf-8",
    )

    space = load_parameter_space(path)
    mode_name = "@0:1:mode:feature"
    strategy_name = next(name for name in space if name.endswith(":strategy:feature"))

    values = dict(space.get_default_configuration())
    values.update({mode_name: "oll", strategy_name: "pmres"})
    enabled = deactivate_inactive_hyperparameters(values, space)
    assert any(name.endswith(":limit:feature") for name in enabled)
    assert "--feature=oll,pmres,5" in configuration_to_solver_options(enabled).split()

    values[strategy_name] = "oll"
    disabled = deactivate_inactive_hyperparameters(values, space)
    assert not any(name.endswith(":limit:feature") for name in disabled)

    values.update({mode_name: "bb", strategy_name: "pmres"})
    disabled = deactivate_inactive_hyperparameters(values, space)
    assert not any(name.endswith(":limit:feature") for name in disabled)


def test_optional_component_under_nested_branch(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    feature:
        scope: global
        type: compound
        components:
            - name: mode
              type: categorical
              choices:
                oll:
                    - name: cutoff
                      optional: true
                      type: integer
                      range: [1, 10]
                      initial: 5
                bb: []
""",
        encoding="utf-8",
    )

    space = load_parameter_space(path)
    mode_name = "@0:1:mode:feature"
    selector_name = next(name for name in space if "cutoff-choice" in name)
    value_name = next(
        name for name in space if "cutoff" in name and "choice" not in name
    )

    values = dict(space.get_default_configuration())
    values.update({mode_name: "oll", selector_name: True, value_name: 5})
    enabled = deactivate_inactive_hyperparameters(values, space)
    options = configuration_to_solver_options(enabled).split()
    assert "--feature=oll,5" in options

    values[mode_name] = "bb"
    disabled = deactivate_inactive_hyperparameters(values, space)
    options = configuration_to_solver_options(disabled).split()
    assert "--feature=bb" in options


def test_load_parameter_space_preserves_ranges_conditions_and_initial_values():
    repository_root = Path(__file__).resolve().parents[1]
    parameter_space = load_parameter_space(
        repository_root / "acclingo" / "resources" / "pcs" / "all_params.yaml"
    )

    sat_prepro_iterations = cast(
        UniformIntegerHyperparameter,
        parameter_space["@0:2:algorithm:choice-1:iterations:sat-prepro"],
    )
    assert sat_prepro_iterations.lower == 1
    assert sat_prepro_iterations.upper == 50
    assert sat_prepro_iterations.log is True
    assert parameter_space["@0:N:backprop"].default_value is True


def test_eq_dfs_is_active_only_when_eq_is_enabled():
    parameter_space = load_parameter_space(None)
    values = dict(parameter_space.get_default_configuration())
    values.update({"@0:S:eq-choice": True, "@0:eq": 5, "@0:B:eq-dfs": True})

    enabled = deactivate_inactive_hyperparameters(values, parameter_space)
    assert enabled["@0:B:eq-dfs"] is True
    assert "--eq-dfs" in configuration_to_solver_options(enabled).split()

    values["@0:S:eq-choice"] = False
    disabled = deactivate_inactive_hyperparameters(values, parameter_space)
    assert "@0:B:eq-dfs" not in disabled
    assert "--eq-dfs" not in configuration_to_solver_options(disabled).split()


def test_deletion_growth_requires_deletion_to_be_enabled():
    parameter_space = load_parameter_space(None)
    values = dict(parameter_space.get_default_configuration())
    values.update(
        {
            "@1:S:del-grow-choice": True,
            "@1:1:grow-factor:del-grow": 1.1,
            "@1:2:grow-size:del-grow": 20.0,
            "@1:S:schedule-choice:del-grow": False,
        }
    )
    enabled = deactivate_inactive_hyperparameters(values, parameter_space)
    assert enabled["@1:1:algorithm:deletion"] == "basic"
    assert enabled["@1:S:del-grow-choice"] is True

    values["@1:1:algorithm:deletion"] = "no"
    disabled = deactivate_inactive_hyperparameters(values, parameter_space)
    assert "@1:S:del-grow-choice" not in disabled
    assert "--del-grow=0" in configuration_to_solver_options(disabled).split()


@pytest.mark.parametrize(
    ("mode", "other", "number", "enable_active", "disable_active", "range_active"),
    [
        ("A", "p", 2, True, False, False),
        ("B", "p", 1, False, False, True),
        ("A", "q", 4, False, True, False),
        ("C", "p", 5, False, True, True),
    ],
)
def test_enable_and_disable_conditions(
    tmp_path, mode, other, number, enable_active, disable_active, range_active
):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    mode:
        scope: global
        type: categorical
        choices: [A, B, C]
        initial: A
    other:
        scope: global
        type: categorical
        choices: [p, q]
        initial: p
    number:
        scope: global
        type: integer
        range: [1, 5]
        initial: 2
    enabled:
        scope: global
        type: compound
        enable:
            mode: [A]
            other: [p]
        inactive: ["no"]
        components:
            -
                name: value
                type: integer
                range: [1, 3]
                initial: 2
    disabled:
        scope: global
        type: compound
        disable:
            mode: [A, B]
            other: [p]
        inactive: ["no"]
        components:
            -
                name: value
                type: integer
                range: [1, 3]
                initial: 3
    range-flag:
        scope: global
        type: flag
        disable:
            number:
                range: [2, 4]
        initial: true
""",
        encoding="utf-8",
    )
    space = load_parameter_space(path)
    values = {name: item.default_value for name, item in space.items()}
    values.update({"@0:mode": mode, "@0:other": other, "@0:number": number})
    config = deactivate_inactive_hyperparameters(values, space)
    options = configuration_to_solver_options(config).split()

    assert ("--enabled=2" in options) is enable_active
    assert ("--enabled=no" in options) is not enable_active
    assert ("--disabled=3" in options) is disable_active
    assert ("--disabled=no" in options) is not disable_active
    assert ("--range-flag" in options) is range_active


@pytest.mark.parametrize(
    ("mode", "number", "active"),
    [
        ("A", 0, True),
        ("A", 1, False),
        ("B", 2, False),
        ("B", 3, True),
        ("C", 0, False),
    ],
)
def test_enable_and_disable_conditions_apply_together(tmp_path, mode, number, active):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    mode:
        scope: global
        type: categorical
        choices: [A, B, C]
        initial: A
    number:
        scope: global
        type: integer
        range: [0, 3]
        initial: 0
    feature:
        scope: global
        type: flag
        enable:
            mode: [A, B]
        disable:
            number:
                range: [1, 2]
        initial: true
""",
        encoding="utf-8",
    )
    space = load_parameter_space(path)
    values = {name: item.default_value for name, item in space.items()}
    values.update({"@0:mode": mode, "@0:number": number})

    config = deactivate_inactive_hyperparameters(values, space)
    options = configuration_to_solver_options(config).split()

    assert ("--feature" in options) is active


def test_range_conditions_handle_large_and_full_domains(tmp_path, caplog):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    number:
        scope: global
        type: integer
        range: [0, 2147483647]
        initial: 1
    small-number:
        scope: global
        type: integer
        range: [0, 5]
        initial: 1
    inside:
        scope: global
        type: flag
        enable:
            number:
                range: [1, 2147483646]
        initial: true
    everywhere:
        scope: global
        type: flag
        enable:
            number:
                range: [0, 2147483647]
        initial: true
    never:
        scope: global
        type: flag
        disable:
            number:
                range: [0, 2147483647]
        initial: true
    single-value:
        scope: global
        type: flag
        enable:
            number:
                range: [1, 1]
        initial: true
    small-domain:
        scope: global
        type: flag
        enable:
            small-number:
                range: [0, 5]
        initial: true
""",
        encoding="utf-8",
    )
    space = load_parameter_space(path)
    assert "covers its entire integer domain" not in caplog.text
    values = {name: item.default_value for name, item in space.items()}
    for number in (0, 1, 2147483646, 2147483647):
        values["@0:number"] = number
        config = deactivate_inactive_hyperparameters(values, space)
        options = configuration_to_solver_options(config).split()
        assert ("--inside" in options) is (1 <= number <= 2147483646)
        assert "--everywhere" in options
        assert "--never" not in options
        assert ("--single-value" in options) is (number == 1)
        assert "--small-domain" in options


@pytest.mark.parametrize("gate", ["enable", "disable"])
@pytest.mark.parametrize("lower, upper", [(0, 3), (2, 6), (0, 6)])
def test_range_gate_rejects_bounds_outside_parent(tmp_path, gate, lower, upper):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        f"""\
parameters:
    number:
        scope: global
        type: integer
        range: [1, 5]
        initial: 2
    feature:
        scope: global
        type: flag
        {gate}:
            number:
                range: [{lower}, {upper}]
        initial: true
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="illegal value"):
        load_parameter_space(path)


def test_range_gate_on_optional_parent(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    number:
        scope: global
        type: integer
        optional: true
        range: [1, 5]
        initial: 2
        inactive: [0]
    feature:
        scope: global
        type: flag
        enable:
            number:
                range: [1, 3]
        initial: true
""",
        encoding="utf-8",
    )
    space = load_parameter_space(path)
    values = {name: item.default_value for name, item in space.items()}
    for selected, number, expected in (
        (False, 2, False),
        (True, 2, True),
        (True, 5, False),
    ):
        values.update({"@0:S:number-choice": selected, "@0:number": number})
        config = deactivate_inactive_hyperparameters(values, space)
        assert (
            "--feature" in configuration_to_solver_options(config).split()
        ) is expected


def test_invalid_range_gate_bounds_are_validated_for_optional_parent(tmp_path):
    path = tmp_path / "parameters.yaml"
    path.write_text(
        """\
parameters:
    number:
        scope: global
        type: integer
        optional: true
        range: [1, 5]
        initial: 2
        inactive: [0]
    feature:
        scope: global
        type: flag
        enable:
            number:
                range: [invalid, 3]
        initial: true
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Condition range requires integer bounds"):
        load_parameter_space(path)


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
