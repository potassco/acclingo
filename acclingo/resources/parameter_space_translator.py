"""Compile an experimental nested YAML parameter space into ConfigSpace."""

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml
from ConfigSpace import (
    AndConjunction,
    Categorical,
    ConfigurationSpace,
    EqualsCondition,
    Float,
    GreaterThanCondition,
    InCondition,
    Integer,
    LessThanCondition,
    NotEqualsCondition,
    OrConjunction,
    UniformIntegerHyperparameter,
)
from ConfigSpace.conditions import Condition, Conjunction
from ConfigSpace.hyperparameters import Hyperparameter


def build_space(path: str | Path) -> ConfigurationSpace:
    """Build a prototype space using the nested option description."""
    with Path(path).open(encoding="utf-8") as source:
        document = yaml.safe_load(source)

    parameters = []
    conditions: list[Condition | Conjunction] = []
    option_parameters = {}
    optional_parents = {}

    def thread_for(definition: dict[str, Any]) -> int:
        scope = definition["scope"]
        if scope not in {"global", "local"}:
            raise ValueError(f"Unsupported scope: {scope}")
        return 0 if scope == "global" else 1

    def with_default(
        name: str,
        definition: dict[str, Any],
        constructor: Callable[..., Hyperparameter[Any, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> Hyperparameter[Any, Any]:
        if "initial" in definition:
            kwargs["default"] = definition["initial"]
        return constructor(name, *args, **kwargs)

    def numeric_parameter(
        name: str, definition: dict[str, Any]
    ) -> Hyperparameter[Any, Any]:
        if definition["type"] == "integer":
            return with_default(
                name,
                definition,
                Integer,
                tuple(definition["range"]),
                log=definition.get("log", False),
            )
        if definition["type"] == "float":
            return with_default(
                name,
                definition,
                Float,
                tuple(definition["range"]),
                log=definition.get("log", False),
            )
        raise ValueError(f"Unsupported parameter type: {definition['type']}")

    def categorical_parameter(
        name: str, definition: dict[str, Any], choices: list[Any] | None = None
    ) -> Hyperparameter[Any, Any]:
        values = choices if choices is not None else definition["choices"]
        return with_default(name, definition, Categorical, values)

    def make_parameter(
        name: str, definition: dict[str, Any], choices: list[Any] | None = None
    ) -> Hyperparameter[Any, Any]:
        if definition["type"] in {"integer", "float"}:
            return numeric_parameter(name, definition)
        if definition["type"] == "categorical":
            return categorical_parameter(name, definition, choices)
        raise ValueError(f"Unsupported parameter type: {definition['type']}")

    def gate_condition(
        child: Hyperparameter[Any, Any],
        parent_name: str,
        values: Any,
        negate: bool = False,
    ) -> Condition | Conjunction:
        parent = option_parameters[parent_name]
        selector, inactive_values = optional_parents.get(parent_name, (None, ()))
        if isinstance(values, dict) and "range" in values:
            if not isinstance(parent, UniformIntegerHyperparameter):
                raise ValueError("Condition range requires an integer parent")
            lower, upper = values["range"]
            if not isinstance(lower, int) or not isinstance(upper, int):
                raise ValueError("Condition range requires integer bounds")
            if lower > upper:
                raise ValueError("Condition range lower bound exceeds upper bound")
            inactive_matches = any(lower <= value <= upper for value in inactive_values)
            if negate:
                active_condition = OrConjunction(
                    LessThanCondition(child, parent, lower),
                    GreaterThanCondition(child, parent, upper),
                )
            else:
                active_condition = AndConjunction(
                    OrConjunction(
                        GreaterThanCondition(child, parent, lower),
                        EqualsCondition(child, parent, lower),
                    ),
                    OrConjunction(
                        LessThanCondition(child, parent, upper),
                        EqualsCondition(child, parent, upper),
                    ),
                )
        else:
            values = values if isinstance(values, list) else [values]
            inactive_matches = any(value in values for value in inactive_values)
            legal_values = [value for value in values if parent.legal_value(value)]
            active_condition = (
                combine(
                    [
                        NotEqualsCondition(child, parent, value)
                        for value in legal_values
                    ],
                    AndConjunction,
                )
                if negate
                else InCondition(child, parent, legal_values)
                if legal_values
                else None
            )

        if selector is None:
            if active_condition is None:
                raise ValueError(f"Condition for {parent_name} has no valid values")
            return active_condition

        alternatives = []
        if inactive_matches != negate:
            alternatives.append(EqualsCondition(child, selector, False))
        if active_condition is not None:
            alternatives.append(
                AndConjunction(EqualsCondition(child, selector, True), active_condition)
            )
        elif negate:
            alternatives.append(EqualsCondition(child, selector, True))
        if not alternatives:
            return AndConjunction(
                EqualsCondition(child, selector, True),
                EqualsCondition(child, selector, False),
            )
        return combine(alternatives, OrConjunction)

    def condition_with_gates(
        child: Hyperparameter[Any, Any],
        condition: Condition | Conjunction | None,
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Condition | Conjunction | None:
        conjuncts = [] if condition is None else [condition]
        gate = active_when_condition(child, gates)
        if gate is not None:
            conjuncts.append(gate)
        if not conjuncts:
            return None
        if len(conjuncts) == 1:
            return conjuncts[0]
        return AndConjunction(*conjuncts)

    def combine(
        conditions: Sequence[Condition | Conjunction],
        conjunction: type[AndConjunction] | type[OrConjunction],
    ) -> Any:
        if not conditions:
            return None
        return conditions[0] if len(conditions) == 1 else conjunction(*conditions)

    def matching_condition(
        child: Hyperparameter[Any, Any], gates: dict[str, Any]
    ) -> Any:
        return combine(
            [gate_condition(child, name, values) for name, values in gates.items()],
            AndConjunction,
        )

    def nonmatching_condition(
        child: Hyperparameter[Any, Any], gates: dict[str, Any]
    ) -> Any:
        return combine(
            [
                gate_condition(child, name, values, negate=True)
                for name, values in gates.items()
            ],
            OrConjunction,
        )

    def active_when_condition(
        child: Hyperparameter[Any, Any],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Condition | Conjunction | None:
        enable, disable = gates
        conditions = []
        if enable:
            conditions.append(matching_condition(child, enable))
        if disable:
            conditions.append(nonmatching_condition(child, disable))
        return combine(conditions, AndConjunction)

    def inactive_when_condition(
        child: Hyperparameter[Any, Any],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Condition | Conjunction | None:
        enable, disable = gates
        conditions = []
        if enable:
            conditions.append(nonmatching_condition(child, enable))
        if disable:
            conditions.append(matching_condition(child, disable))
        return combine(conditions, OrConjunction)

    def component_label(path: list[str]) -> str:
        return ":".join(
            f"choice-{part}" if part.lstrip("+-").isdigit() else part for part in path
        )

    def availability_condition(
        child: Hyperparameter[Any, Any],
        parent: Hyperparameter[Any, Any] | None,
        choice: Any,
    ) -> Condition | None:
        if parent is None:
            return None
        if isinstance(choice, list):
            return InCondition(child, parent, choice)
        return EqualsCondition(child, parent, choice)

    def add_optional_component(
        thread: int,
        option: str,
        component: dict[str, Any],
        position: int,
        component_path: list[str],
        availability_parent: Hyperparameter[Any, Any] | None,
        availability_choice: Any,
        active_when: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> tuple[Hyperparameter[Any, Any], bool]:
        label = component_label(component_path)
        selector_name = f"@{thread}:S:{label}-choice:{option}"
        selector = Categorical(selector_name, [True, False], default=False)
        parameters.append(selector)

        selector_condition = availability_condition(
            selector,
            availability_parent,
            availability_choice,
        )
        selector_condition = condition_with_gates(
            selector, selector_condition, active_when
        )
        if selector_condition is not None:
            conditions.append(selector_condition)

        value_name = f"@{thread}:{position}:{label}:{option}"
        nested_choices = (
            component["choices"]
            if component["type"] == "categorical"
            and isinstance(component["choices"], dict)
            else None
        )
        value = make_parameter(
            value_name,
            component,
            list(nested_choices) if nested_choices is not None else None,
        )
        parameters.append(value)
        value_conditions = [EqualsCondition(value, selector, True)]
        value_condition = availability_condition(
            value,
            availability_parent,
            availability_choice,
        )
        value_condition = condition_with_gates(value, value_condition, active_when)
        if value_condition is not None:
            value_conditions.append(value_condition)
        conditions.append(
            value_conditions[0]
            if len(value_conditions) == 1
            else AndConjunction(*value_conditions)
        )

        if nested_choices is not None:
            for choice, nested_components in nested_choices.items():
                add_component_list(
                    thread,
                    option,
                    nested_components,
                    value,
                    choice,
                    [*component_path, str(choice)],
                    position,
                    active_when,
                )
        return selector, True

    def add_nested_choice(
        thread: int,
        option: str,
        component: dict[str, Any],
        position: int,
        component_path: list[str],
        availability_parent: Hyperparameter[Any, Any] | None,
        availability_choice: Any,
        active_when: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Hyperparameter[Any, Any]:
        label = component_label(component_path)
        value_name = f"@{thread}:{position}:{label}:{option}"
        choices = list(component["choices"])
        selector = categorical_parameter(value_name, component, choices)
        parameters.append(selector)

        branch_condition = availability_condition(
            selector,
            availability_parent,
            availability_choice,
        )
        branch_condition = condition_with_gates(selector, branch_condition, active_when)
        if branch_condition is not None:
            conditions.append(branch_condition)

        for choice, nested_components in component["choices"].items():
            add_component_list(
                thread,
                option,
                nested_components,
                selector,
                choice,
                [*component_path, str(choice)],
                position,
                active_when,
            )
        return selector

    def add_regular_component(
        thread: int,
        option: str,
        component: dict[str, Any],
        position: int,
        component_path: list[str],
        availability_parent: Hyperparameter[Any, Any] | None,
        availability_choice: Any,
        active_when: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> None:
        label = component_label(component_path)
        value_name = f"@{thread}:{position}:{label}:{option}"
        value = make_parameter(value_name, component)
        parameters.append(value)

        branch_condition = availability_condition(
            value,
            availability_parent,
            availability_choice,
        )
        branch_condition = condition_with_gates(value, branch_condition, active_when)
        if branch_condition is not None:
            conditions.append(branch_condition)

    def add_component_list(
        thread: int,
        option: str,
        components: list[dict[str, Any]],
        branch_parent: Hyperparameter[Any, Any] | None,
        branch_choice: Any,
        path: list[str],
        start_position: int,
        active_when: tuple[dict[str, Any] | None, dict[str, Any] | None] = (None, None),
    ) -> Hyperparameter[Any, Any] | None:
        position = start_position
        availability_parent = branch_parent
        availability_choice = branch_choice

        for component in components:
            position += 1
            component_path = [*path, component["name"]]

            optional = component.get("optional") is True
            if optional:
                availability_parent, availability_choice = add_optional_component(
                    thread,
                    option,
                    component,
                    position,
                    component_path,
                    availability_parent,
                    availability_choice,
                    active_when,
                )
                continue

            if component["type"] == "categorical" and isinstance(
                component["choices"], dict
            ):
                availability_parent = add_nested_choice(
                    thread,
                    option,
                    component,
                    position,
                    component_path,
                    availability_parent,
                    availability_choice,
                    active_when,
                )
                continue

            add_regular_component(
                thread,
                option,
                component,
                position,
                component_path,
                availability_parent,
                availability_choice,
                active_when,
            )
        return availability_parent

    for option, definition in document["parameters"].items():
        thread = thread_for(definition)
        gates = (definition.get("enable"), definition.get("disable"))

        if definition["type"] in {"flag", "negatable-flag"}:
            marker = "B" if definition["type"] == "flag" else "N"
            flag = with_default(
                f"@{thread}:{marker}:{option}",
                definition,
                Categorical,
                [True, False],
            )
            parameters.append(flag)
            option_parameters[option] = flag
            condition = active_when_condition(flag, gates)
            if condition is not None:
                conditions.append(condition)
            continue

        if definition.get("optional") is True and definition["type"] != "compound":
            selector = Categorical(
                f"@{thread}:S:{option}-choice",
                [True, False],
                default=False,
            )
            parameters.append(selector)
            option_parameters[option] = selector
            selector_condition = active_when_condition(selector, gates)
            if selector_condition is not None:
                conditions.append(selector_condition)

            active_value = make_parameter(f"@{thread}:{option}", definition)
            parameters.append(active_value)
            conditions.append(EqualsCondition(active_value, selector, True))
            option_parameters[option] = active_value

            inactive_values = definition["inactive"]
            optional_parents[option] = (selector, inactive_values)
            inactive_value = Categorical(
                f"@{thread}:0:{option}", inactive_values, default=inactive_values[0]
            )
            parameters.append(inactive_value)
            inactive_conditions = [EqualsCondition(inactive_value, selector, False)]
            gate_condition_for_inactive = inactive_when_condition(inactive_value, gates)
            if gate_condition_for_inactive is not None:
                inactive_conditions.append(gate_condition_for_inactive)
            conditions.append(combine(inactive_conditions, OrConjunction))
            continue

        if definition["type"] == "compound":
            optional = definition.get("optional") is True
            selector = None
            if optional:
                selector = Categorical(
                    f"@{thread}:S:{option}-choice",
                    [True, False],
                    default=False,
                )
                parameters.append(selector)

                selector_condition = active_when_condition(selector, gates)
                if selector_condition is not None:
                    conditions.append(selector_condition)

            compound_parent = add_component_list(
                thread,
                option,
                definition["components"],
                selector,
                True if selector is not None else None,
                [],
                0,
                gates,
            )

            if definition.get("inactive"):
                inactive_values = definition["inactive"]
                inactive_value = Categorical(
                    f"@{thread}:0:{option}",
                    inactive_values,
                    default=inactive_values[0],
                )
                parameters.append(inactive_value)
                inactive_conditions = []
                if selector is not None:
                    inactive_conditions.append(
                        EqualsCondition(inactive_value, selector, False)
                    )
                inactive_gate_condition = inactive_when_condition(inactive_value, gates)
                if inactive_gate_condition is not None:
                    inactive_conditions.append(inactive_gate_condition)
                if len(inactive_conditions) == 1:
                    conditions.append(inactive_conditions[0])
                elif inactive_conditions:
                    conditions.append(OrConjunction(*inactive_conditions))
            if compound_parent is not None:
                option_parameters[option] = compound_parent
            continue

        if definition["type"] == "categorical" and isinstance(
            definition["choices"], dict
        ):
            choices = list(definition["choices"])
            selector = categorical_parameter(
                f"@{thread}:0:{option}", definition, choices
            )
            parameters.append(selector)
            option_parameters[option] = selector

            for choice, components in definition["choices"].items():
                add_component_list(
                    thread,
                    option,
                    components,
                    selector,
                    choice,
                    [str(choice)],
                    0,
                )
            continue

        if definition["type"] == "categorical":
            item = make_parameter(f"@{thread}:{option}", definition)
            parameters.append(item)
            option_parameters[option] = item
            condition = active_when_condition(item, gates)
            if condition is not None:
                conditions.append(condition)
            continue

        item = make_parameter(f"@{thread}:{option}", definition)
        parameters.append(item)
        option_parameters[option] = item
        condition = active_when_condition(item, gates)
        if condition is not None:
            conditions.append(condition)

    space = ConfigurationSpace(name="nested-yaml-prototype")
    space.add(parameters)
    space.add(conditions)
    return space


def main() -> None:
    """Print example configurations and optionally export native YAML."""
    from acclingo.configspace import configuration_to_solver_options

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(__file__).with_suffix(".yaml"),
    )
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--export", type=Path)
    arguments = parser.parse_args()

    space = build_space(arguments.path)
    space.seed(42)
    if arguments.export is not None:
        space.to_yaml(arguments.export)

    configurations = [space.get_default_configuration()]
    configurations.extend(
        space.sample_configuration() for _ in range(arguments.samples)
    )
    for configuration in configurations:
        print(dict(configuration))
        print(configuration_to_solver_options(configuration))


if __name__ == "__main__":
    main()
