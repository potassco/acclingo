"""Compile an experimental nested YAML parameter space into ConfigSpace."""

import argparse
from pathlib import Path

import yaml
from ConfigSpace import (
    AndConjunction,
    Categorical,
    ConfigurationSpace,
    EqualsCondition,
    Float,
    ForbiddenAndConjunction,
    ForbiddenEqualsClause,
    ForbiddenInClause,
    GreaterThanCondition,
    InCondition,
    Integer,
    LessThanCondition,
    OrConjunction,
)
from ConfigSpace.conditions import Condition, Conjunction


def build_space(path: str | Path) -> ConfigurationSpace:
    """Build a prototype space using the nested option description."""
    with Path(path).open(encoding="utf-8") as source:
        document = yaml.safe_load(source)

    parameters = []
    conditions: list[Condition | Conjunction] = []
    forbidden_clauses = []
    option_parameters = {}

    def thread_for(definition):
        scope = definition["scope"]
        if scope not in {"global", "local"}:
            raise ValueError(f"Unsupported scope: {scope}")
        return 0 if scope == "global" else 1

    def with_default(name, definition, constructor, *args, **kwargs):
        if "default" in definition:
            kwargs["default"] = definition["default"]
        return constructor(name, *args, **kwargs)

    def numeric_parameter(name, definition):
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

    def categorical_parameter(name, definition, choices=None):
        values = choices if choices is not None else definition["choices"]
        return with_default(name, definition, Categorical, values)

    def make_parameter(name, definition, choices=None):
        if definition["type"] in {"integer", "float"}:
            return numeric_parameter(name, definition)
        if definition["type"] == "categorical":
            return categorical_parameter(name, definition, choices)
        raise ValueError(f"Unsupported parameter type: {definition['type']}")

    def gate_condition(child, parent_name, values):
        parent = option_parameters[parent_name]
        if isinstance(values, dict) and "range" in values:
            lower, upper = values["range"]
            if not isinstance(lower, int) or not isinstance(upper, int):
                raise ValueError("active_when range currently requires integer bounds")
            return InCondition(child, parent, list(range(lower, upper + 1)))
        return InCondition(child, parent, values)

    def condition_with_gates(child, condition, active_when):
        conjuncts = [] if condition is None else [condition]
        if active_when:
            for parameter_name, values in active_when.items():
                conjuncts.append(gate_condition(child, parameter_name, values))
        if not conjuncts:
            return None
        if len(conjuncts) == 1:
            return conjuncts[0]
        return AndConjunction(*conjuncts)

    def active_when_condition(child, active_when):
        if not active_when:
            return None
        gate_conditions = [
            gate_condition(child, name, values)
            for name, values in active_when.items()
        ]
        if len(gate_conditions) == 1:
            return gate_conditions[0]
        return AndConjunction(*gate_conditions)

    def inactive_when_condition(child, active_when):
        if not active_when:
            return None
        gate_conditions = []
        for name, values in active_when.items():
            parent = option_parameters[name]
            if isinstance(values, dict) and "range" in values:
                lower, upper = values["range"]
                gate_conditions.extend(
                    [
                        LessThanCondition(child, parent, lower),
                        GreaterThanCondition(child, parent, upper),
                    ]
                )
                continue
            inactive_values = [
                value for value in getattr(parent, "choices", ()) if value not in values
            ]
            if inactive_values:
                gate_conditions.append(InCondition(child, parent, inactive_values))
        if not gate_conditions:
            return None
        if len(gate_conditions) == 1:
            return gate_conditions[0]
        return OrConjunction(*gate_conditions)

    def component_label(path):
        return ":".join(
            f"choice-{part}" if part.lstrip("+-").isdigit() else part
            for part in path
        )

    def availability_condition(child, parent, choice):
        if parent is None:
            return None
        if isinstance(choice, list):
            return InCondition(child, parent, choice)
        return EqualsCondition(child, parent, choice)

    def add_optional_component(
        thread,
        option,
        component,
        position,
        component_path,
        availability_parent,
        availability_choice,
        active_when,
    ):
        label = component_label(component_path)
        selector_name = f"@{thread}:S:{label}-choice:{option}"
        selector = Categorical(selector_name, ["yes", "no"], default="no")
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
        value_conditions = [EqualsCondition(value, selector, "yes")]
        value_condition = availability_condition(
            value,
            availability_parent,
            availability_choice,
        )
        value_condition = condition_with_gates(value, value_condition, active_when)
        if value_condition is not None:
            value_conditions.append(value_condition)
        conditions.append(AndConjunction(*value_conditions))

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
        return selector, "yes"

    def add_nested_choice(
        thread,
        option,
        component,
        position,
        component_path,
        availability_parent,
        availability_choice,
        active_when,
    ):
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
        thread,
        option,
        component,
        position,
        component_path,
        availability_parent,
        availability_choice,
        active_when,
    ):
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
        thread,
        option,
        components,
        branch_parent,
        branch_choice,
        path,
        start_position,
        active_when=None,
    ):
        position = start_position
        availability_parent = branch_parent
        availability_choice = branch_choice

        for component in components:
            position += 1
            component_path = [*path, component["name"]]

            optional = component.get("optional", "no") in {True, "yes", "true"}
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

            if (
                component["type"] == "categorical"
                and isinstance(component["choices"], dict)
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

        if definition["type"] == "flag":
            flag = with_default(
                f"@{thread}:F:{option}",
                definition,
                Categorical,
                ["yes", "no"],
            )
            parameters.append(flag)
            option_parameters[option] = flag
            condition = active_when_condition(flag, definition.get("active_when"))
            if condition is not None:
                conditions.append(condition)
            continue

        if (
            definition.get("optional") == "yes"
            and definition["type"] != "compound"
        ):
            selector = Categorical(
                f"@{thread}:S:{option}-choice",
                ["yes", "no"],
                default="no",
            )
            parameters.append(selector)
            option_parameters[option] = selector

            active_value = make_parameter(f"@{thread}:{option}", definition)
            parameters.append(active_value)
            conditions.append(EqualsCondition(active_value, selector, "yes"))
            option_parameters[option] = active_value

            inactive_values = definition["inactive"]
            inactive_value = Categorical(
                f"@{thread}:0:{option}", inactive_values, default=inactive_values[0]
            )
            parameters.append(inactive_value)
            conditions.append(EqualsCondition(inactive_value, selector, "no"))
            continue

        if definition["type"] == "compound":
            active_when = definition.get("active_when")
            optional = definition.get("optional") == "yes"
            selector = None
            if optional:
                selector = Categorical(
                    f"@{thread}:S:{option}-choice",
                    ["yes", "no"],
                    default="no",
                )
                parameters.append(selector)

                if active_when:
                    for gate_name, gate_values in active_when.items():
                        gate_parent = option_parameters[gate_name]
                        inactive_values = [
                            value
                            for value in getattr(gate_parent, "choices", ())
                            if value not in gate_values
                        ]
                        if inactive_values:
                            forbidden_clauses.append(
                                ForbiddenAndConjunction(
                                    ForbiddenEqualsClause(selector, "yes"),
                                    ForbiddenInClause(gate_parent, inactive_values),
                                )
                            )

            compound_parent = add_component_list(
                thread,
                option,
                definition["components"],
                selector,
                "yes" if selector is not None else None,
                [],
                0,
                active_when,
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
                        EqualsCondition(inactive_value, selector, "no")
                    )
                inactive_gate_condition = inactive_when_condition(
                    inactive_value, active_when
                )
                if inactive_gate_condition is not None:
                    inactive_conditions.append(inactive_gate_condition)
                if len(inactive_conditions) == 1:
                    conditions.append(inactive_conditions[0])
                elif inactive_conditions:
                    conditions.append(OrConjunction(*inactive_conditions))
            if compound_parent is not None:
                option_parameters[option] = compound_parent
            continue

        if definition["type"] == "categorical" and isinstance(definition["choices"], dict):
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
            condition = active_when_condition(item, definition.get("active_when"))
            if condition is not None:
                conditions.append(condition)
            continue

        item = make_parameter(f"@{thread}:{option}", definition)
        parameters.append(item)
        option_parameters[option] = item
        condition = active_when_condition(item, definition.get("active_when"))
        if condition is not None:
            conditions.append(condition)

    space = ConfigurationSpace(name="nested-yaml-prototype")
    space.add(parameters)
    space.add(conditions)
    space.add(forbidden_clauses)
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
        print(configuration_to_solver_options(configuration, thread_separator=" // "))


if __name__ == "__main__":
    main()
